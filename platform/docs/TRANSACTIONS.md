# Transaction boundaries (#261)

When a user completes a step, Operaton runs everything up to the next wait state in that same request and database
transaction. If anything on that path fails, the user's submit is rolled back, even when the cause is a step after theirs.
This note decides where that path is cut.

## The boundaries

| Where | Async? | Why |
|---|---|---|
| Each stage's call activity in the main process (`call_<stage>`) | `asyncBefore`, retry `R3/PT1M` | Finishing a stage commits the user's work. The next stage starts as a job seconds later, so a failure there doesn't undo the submit. |
| Business rule tasks (#228) | `asyncBefore`, retry `R3/PT1M` | Same reason: work after the user's step. A decision that throws is an incident on the rule step. |
| The start event of a stage's cleanup process `<flow>__<stage>__cleanup` (#247) | `asyncBefore`, retry `R3/PT1M` | A close commits the reject (or withdraw); a failing cleanup start is then retried, then an incident, never the reject's rollback. Not on the compensation handler `cleanup-<stage>`: the engine starts a handler in the throwing transaction and ignores its `asyncBefore`. |
| User tasks, gateways, routes and `skip_if` inside a stage | no | A branch is decided in the user's request, so a bad condition fails there, where the person can see it. Except a stage's **first** step: see below. |

The job runs the call activity, and with it the stage process up to its first wait state. So the first step's `skip_if`
gateway and the creation of its task (a `from_field` assignee, candidate groups) run inside the job: a rule that
throws there, or an assignee that resolves to null, doesn't fail the previous user's submit. It becomes an incident on
`call_<stage>`, like any other failed start. Every later step's `skip_if`, routes and outcomes still run in the request
of the person who finishes the step before them.

The compiler emits these attributes (`zm_compiler.compile`, `bpmn.RETRY_CYCLE`). No other node is async. Two tests
(`test_only_a_stage_start_is_asynchronous`, `test_a_rule_step_is_asynchronous`) hold that rule.

A rule step's job also runs what follows it up to the next wait state: the routes that read its outputs and the
creation of the next task. So a bad route right after a rule step fails in the job, as an incident on the rule step,
not in the user's request. While that job waits, the stage reads as in progress with no open task. `GET
/app/cases/{code}` lists it in `starting` too, with the step's name in `step`, so the case header says "Continuing
<stage>…" and keeps reading the case until the next task exists; once the job is an incident (on the stage's own
instance), it says "<step> couldn't run: waiting for the owner". The engine's message is for #245's view (below).

When a rule step is the last step of a lane, its job can reach the lanes' parallel join while a person finishes the
other lane. The engine locks the join's parent execution, so one of the two loses with an optimistic lock. Both
recover: a job retried after a lost lock keeps its retries, and the API completes the task again (`tasks.py`).

## What it changes

- **The next stage appears a moment later.** After the last step of a stage, the submit returns at once. The next
  stage's first task appears once the job executor has run the job, usually within a second or two. This also applies
  to the first stage when a case starts. The job executor stays on (`infra/operaton/default.yml`).
- **"Moving to <stage>…" on the case page.** While the job waits, the main process holds a *transition instance*
  before `call_<stage>`. That stage's start listeners haven't run yet, so it still reads as `queued`. `GET
  /app/cases/{code}` lists such stages in `starting`. The case header shows "Moving to <stage>…" and reads the case again
  every 3 s until the stage has started.
- **A failure becomes an incident instead of a rollback.** A job that fails runs 3 times in all, one minute apart
  (about 2 minutes). After that, it becomes an incident on `call_<stage>`. The case page then says the stage "couldn't start: waiting for the
  owner". It does not show the engine's message, which can carry internals. That message is for the owner's view (#245).
  The owner fixes the cause and retries (see below). The integration test
  `test_a_stage_that_fails_to_start_is_an_incident_not_the_users_rollback` walks through this, and
  `test_a_rule_step_that_throws_is_an_incident_not_the_users_rollback` does the same for a rule step.
- **Repair (#243) and sub-flows (#252).** A stage waiting to start (or stuck) counts as running for a repair: a move
  or skip cancels its transition instance (`transitionInstanceId`). A stage a repair starts, and a sub-flow's use and
  inner stages, start as jobs too.
- **Migration (#66).** A case parked at an async point has a transition instance, not a task. `migration.activities`
  already walks transition instances, so the parked stage needs an instruction like a running one. The case moves
  cleanly, or the impact lists it as not movable.
- **Deleting a just-started instance** (the duplicate-start cleanup) can race the job executor and hit an optimistic
  lock; `delete_process_instance` tries again a few times.
- **Tests.** Anything that reads "the next task" right after a start or a complete has to wait for it. The tests use
  `eventually(...)`. Production code never assumes the next task exists at once.

## Needs attention (#245)

`GET /app/admin/attention` (client admins) and `GET /owner/clients/{id}/attention` (us) list every incident with its
case, stage and step (`zm_api.attention`). The engine copies a stage's incident to the case's main process; only the
root one is listed. Client admins see the count in the nav, and the owner sees it on the client's card.

- **Retry** gives the failed work one more try, at once: `PUT /job/{id}/retries` with `{retries: 1, dueDate: null}`, or
  `PUT /external-task/{id}/retries`. Without `dueDate: null` the job would wait out the minute its last failure added.
  One that fails again is a new incident within seconds.
- **Who reads the reason.** The engine's message can carry internals, so only the owner reads it. The worker's own
  reasons (an external task's) go to both; `external_tasks.reason` keeps any other error's text out of them.
- **Finding a stage from a process.** Read `definitionKey`, never the definition id: the engine's ids are at most 64
  characters, and it drops the key from a longer one, as ours nearly always are.

## Connector steps (#245)

A step with `integration` is an external task on the topic `zm.<connector>`: `http_post`, `email` or `pdf_letter`
(`zm_schema.connectors` describes them, `zm_worker.connectors` runs them). One run, in order:

1. The worker locks the task for 5 minutes and reads the step from the case's own release.
2. It runs the connector.
3. It saves the outputs as a submission by the client's system user: `form_key = integration:<connector>`,
   `operaton_task_id` = the external task's id, so there is one per run.
4. It completes the task with only the outputs a rule reads (D5).

| What went wrong | What happens |
|---|---|
| A crash after 3 | The next run finds the submission and only completes: nothing is sent twice. |
| A crash between 2 and 3 | It is sent again with the same `X-Zm-Delivery` (or mail key), so the other side can drop the repeat. |
| No answer, 5xx, 408, 425, 429 | 3 tries, waiting 1 minute, then 10. Then an incident. |
| 400, 409, 422: the data was refused | The BPMN error `ZM_<connector>_FAILED`, which the step's `on_error` catches. Without one, an incident. The reason is the submission's comment. |
| Any other answer, or one without an output we need | An incident at once: trying again would change nothing. |

An incident shows under Needs attention, with Retry and, for a client admin, **Do it by hand**: it locks the task (so no
try runs meanwhile), saves the values as that person's submission (`outcome = by_hand`) and completes the task. A step
that writes a document can only be retried.

- **The last failure gives its lock back.** `failure` keeps the lock for `retryTimeout`, even at 0 retries; the worker
  sends 0 then, or Retry and Do it by hand would wait a minute.
- **Where it can send.** Only to a connection's URL, which a platform owner sets in the console. The worker refuses a
  name that leads to a private address, connects to the address it checked, and follows no redirect.
- **The sandbox has no worker.** `simulate_case` answers a connector's step from its script.
