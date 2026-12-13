"""The sandbox engine (#226): a shared Operaton holding no client data, where a draft is deployed,
tried and deleted before it reaches the client's own engine.

Each call deploys the compiled release as `sandbox-<client>-<uuid>` and deletes it afterwards,
even on failure (`DELETE /deployment/{id}?cascade=true`, its instances and history too). Calls at
once never meet: a case starts from that deployment's own definition (call activities bind to
their deployment) and every query names its business key, a fresh uuid.

`check_publish`: the engine's answer to the draft, as Publish would get it (there is no dry-run
endpoint; a refused deploy persists nothing). `simulate_case`: a case walked by a script, with a
trace of what ran. `explain_flow`: the flow in words, no engine.
"""

import asyncio
import contextlib
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from zm_api import settings, tasks
from zm_api.errors import ApiError, BadRequest, EngineMessage
from zm_api.operaton import OperatonClient, OperatonError
from zm_compiler import Release
from zm_compiler.compile import connector_error, connector_topic
from zm_schema import approvals as policy
from zm_schema import flat_stages
from zm_schema.blocks import stage_steps, steps_in, tasks_in
from zm_schema.conditions import engine_value
from zm_schema.connectors import input_fields

_log = logging.getLogger(__name__)
SOURCE = "zm-sandbox"
INITIATOR = "sim-initiator"
"""The simulated initiator: a fake id, never a person's."""
Json = dict[str, Any]
MAX_STEPS = 200
"""A script's completions at most, `auto` included: a loop that never ends stops here."""
BUDGET_SECONDS = 60.0
"""One simulation's whole time on the engine; a script that needs more is refused."""
PUBLISH_TIMEOUT = 10.0
"""Each call of the publish path: a slow sandbox mustn't hold Publish (and its lock) for long."""
ORPHAN_AGE = timedelta(minutes=15)
"""A sandbox deployment older than this belongs to a call that never cleaned up."""


def client(timeout: float = 30.0) -> OperatonClient | None:
    """The sandbox engine, or None while `SANDBOX_OPERATON_URL` isn't set."""
    found = settings.sandbox_operaton()
    if found is None:
        return None
    url, auth = found
    return OperatonClient(url, auth=auth, client="sandbox", timeout=timeout)


def _messages(e: OperatonError) -> list[EngineMessage]:
    from zm_api.publish import engine_messages  # publish calls this module

    return engine_messages(e.details) if e.details is not None else []


async def sweep(engine: OperatonClient) -> None:
    """Deletes the sandbox's orphans: deployments of ours older than `ORPHAN_AGE` (a failed
    delete, a crash mid-call, a deploy that timed out after the engine committed it). Failures
    only log: the call that asked for the sweep goes on."""
    try:
        old = await engine.deployments_before(SOURCE, datetime.now(UTC) - ORPHAN_AGE)
        for d in old:
            await engine.delete_deployment(d["id"])
    except ApiError:
        _log.warning("sandbox: couldn't clear old deployments", exc_info=True)


@contextlib.asynccontextmanager
async def deployed(engine: OperatonClient, slug: str, release: Release) -> AsyncIterator[Json]:
    """The release deployed to the sandbox for the block, deleted after it whatever happens.
    BadRequest naming the engine's messages when it refuses the release. Older orphans go first."""
    await sweep(engine)
    name = f"sandbox-{slug}-{uuid.uuid4().hex}"
    try:
        deployment = await engine.deploy(name, release.bpmn, source=SOURCE)
    except OperatonError as e:
        messages = _messages(e)
        if not messages:
            raise
        raise BadRequest("The process engine refused the release", engine=messages) from None
    try:
        yield deployment
    finally:
        try:
            await engine.delete_deployment(deployment["id"])
        except ApiError:  # the next call's sweep removes it; it holds no client data
            _log.warning("sandbox: couldn't delete deployment %s", deployment["id"])


async def check_release(
    slug: str, release: Release, *, fail_open: bool = False
) -> list[EngineMessage]:
    """The engine's objections to `release` ([] = it deploys). Empty while no sandbox is set:
    Publish then goes on as before.

    `fail_open` is the publish path: short timeouts, and a sandbox that is down, slow or
    refuses our credentials (an OperatonError with no parse report) is logged and answered with
    [], so Publish goes on; the client's own engine still refuses bad BPMN, atomically."""
    engine = client(PUBLISH_TIMEOUT if fail_open else 30.0)
    if engine is None:
        return []
    try:
        async with deployed(engine, slug, release):
            return []
    except BadRequest as e:
        return list(e.engine or [])
    except OperatonError as e:
        if not fail_open:
            raise
        _log.warning(
            "sandbox: unavailable, publishing without its check (%s, status %s)",
            e.op,
            e.upstream_status,
        )
        return []
    finally:
        await engine.aclose()


# --- simulate ------------------------------------------------------------------------------------


def _all_required(schema: dict[str, Any]) -> None:
    """The agent's tool schema lists every property as required (a model fills them all); the
    defaults only spare the callers that build a step in code."""
    schema["required"] = list(schema.get("properties", {}))


class ScriptStep(BaseModel):
    """One move of a simulated case: complete an open task, run the open tasks on their first
    outcome until none is left (`auto`), or let time pass (`advance`)."""

    model_config = ConfigDict(
        extra="forbid", use_attribute_docstrings=True, json_schema_extra=_all_required
    )

    task: str | None = None
    """The task (or approval step) id to complete; null with `auto` or `advance`."""
    values: dict[str, Any] = Field(default_factory=dict)
    """What its form sends."""
    outcome: str | None = None
    """Its button; null = its first (an approval step: `approve`). A connector's step: null = it
    works, `refused` = the other side refused the data."""
    auto: bool = False
    advance: str | None = None
    """An ISO duration, e.g. `P2D`: timers due by then fire."""

    @model_validator(mode="after")
    def _one_move(self) -> "ScriptStep":
        moves = [
            name
            for name, on in (("task", self.task), ("auto", self.auto), ("advance", self.advance))
            if on
        ]
        if len(moves) != 1:
            raise ValueError(
                "a step is exactly one of `task`, `auto` or `advance`"
                + (f" (got {' and '.join(moves)})" if moves else "")
            )
        if self.task is None and (self.values or self.outcome is not None):
            raise ValueError("`values` and `outcome` belong to a `task` step")
        return self


class Script(BaseModel):
    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True)

    start: dict[str, Any]
    """The start form's values."""
    initiator_groups: list[str]
    """The initiator's level groups, e.g. `["bd__L1"]`; empty = the flow's first starter's."""
    steps: list[ScriptStep] = Field(max_length=MAX_STEPS)


class Traced(BaseModel):
    task: str
    name: str
    groups: list[str]
    assignee: str | None
    outcome: str | None


class Trace(BaseModel):
    steps: list[Traced]
    """Each task completed, in order, with whom it was offered to."""
    path: list[str]
    """Every step, gateway and stage the case passed, in order, by name: the branches taken."""
    timers: list[str]
    """Timers that fired (`advance`), by activity."""
    open_tasks: list[Traced]
    case_status: str | None
    stages: dict[str, str]
    """Stage key → `in progress` / `done`, as the case reads them."""


def _duration(iso: str) -> timedelta:
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", iso)
    if m is None or not any(m.groups()):
        raise BadRequest(f"'{iso}' isn't a duration like P2D or PT4H")
    days, hours, minutes = (int(x or 0) for x in m.groups())
    return timedelta(days=days, hours=hours, minutes=minutes)


def _first_outcome(workflow: Mapping[str, Any], task_def_key: str) -> str | None:
    """The button `auto` presses: an approval step's approve, else a task's first outcome."""
    if "__appr_" in task_def_key:
        return "approve"
    for flow in tasks.flat_flows(workflow):
        for st in flow["stages"]:
            for t in tasks_in(stage_steps(st)):
                if t["id"] == task_def_key:
                    outcomes = t.get("outcomes") or []
                    return outcomes[0]["id"] if outcomes else None
    return None


class _Case:
    def __init__(
        self, engine: OperatonClient, workflow: Mapping[str, Any], release: Release, key: str
    ) -> None:
        self.engine, self.workflow, self.release, self.key = engine, workflow, release, key
        self.done: list[Traced] = []
        self.timers: list[str] = []
        self.offset = timedelta()
        """Time passed so far: `advance` adds to it, so P1D then P1D reaches a 2-day timer."""
        self.began = time.monotonic()
        self.connectors = {
            i["id"]: i
            for flow in tasks.flat_flows(workflow)
            for st in flow["stages"]
            for i in steps_in(st["tasks"])
            if "integration" in i
        }

    def check_budget(self) -> None:
        if time.monotonic() - self.began > BUDGET_SECONDS:
            raise BadRequest(
                f"The simulation ran past its {BUDGET_SECONDS:.0f} s budget; use fewer steps"
            )

    async def settle(self, definitions: Sequence[str]) -> None:
        """Runs the async continuations (a stage's start, #261) until none is left, so the open
        tasks are those a person would see."""
        for _ in range(50):
            found = [
                j
                for d in definitions
                for j in await self.engine.jobs(
                    {"processDefinitionId": d, "messages": "true", "executable": "true"}
                )
            ]
            if not found:
                return
            for job in found:
                with contextlib.suppress(ApiError):  # the job executor took it first
                    await self.engine.execute_job(job["id"])
            await asyncio.sleep(0.05)

    async def open_tasks(self) -> list[Json]:
        """The open tasks, then the connectors' steps (#245), which no worker runs here: the script
        answers for the other system. Locked for 1 ms, so the next call finds them again."""
        found = await self.engine.all_tasks({"processInstanceBusinessKey": self.key})
        if not self.connectors:
            return found
        topics = {connector_topic(s["integration"]["connector"]) for s in self.connectors.values()}
        waiting = await self.engine.fetch_and_lock(SOURCE, sorted(topics), 1, 50, self.key)
        return found + [
            {
                "id": t["id"],
                "taskDefinitionKey": t["activityId"],
                "name": self.connectors[t["activityId"]]["name"],
            }
            for t in waiting
        ]

    async def traced(self, task: Json, outcome: str | None) -> Traced:
        step = task["taskDefinitionKey"] in self.connectors  # nobody's task
        links = [] if step else await self.engine.identity_links(task["id"])
        return Traced(
            task=task["taskDefinitionKey"],
            name=task.get("name") or task["taskDefinitionKey"],
            groups=sorted({x["groupId"] for x in links if x.get("groupId")}),
            assignee=task.get("assignee"),
            outcome=outcome,
        )

    async def complete(self, task: Json, values: Mapping[str, Any], outcome: str | None) -> None:
        key = task["taskDefinitionKey"]
        outcome = outcome or _first_outcome(self.workflow, key)
        sent = dict(values)
        if key in self.connectors:
            return await self.answer(task, sent, outcome)
        if outcome is not None:
            sent[f"{key}_outcome"] = outcome
        names = self.release.routing_vars.get(key, [])
        engine_values = tasks.routing_values(
            [*names, f"{key}_outcome"],
            sent,
            encode=tasks.encodes_lists(self.workflow),
            counts=tasks.count_names(self.workflow),
        )
        self.done.append(await self.traced(task, outcome))
        await self.engine.complete(task["id"], engine_values)

    async def answer(self, task: Json, values: Mapping[str, Any], outcome: str | None) -> None:
        """What the other system said to a connector's step: it worked, or `refused`."""
        key = task["taskDefinitionKey"]
        it = self.connectors[key]["integration"]
        self.done.append(await self.traced(task, outcome))
        if outcome is None:
            names = self.release.routing_vars.get(key, [])
            engine_values = tasks.routing_values(
                names, values, encode=tasks.encodes_lists(self.workflow)
            )
            return await self.engine.complete_external(task["id"], SOURCE, engine_values)
        if outcome != "refused" or not it.get("on_error"):
            raise BadRequest(
                f"'{key}' is a connector's step: its outcome is null"
                + (" or `refused`" if it.get("on_error") else " (it has no `on_error`)")
            )
        await self.engine.external_bpmn_error(
            task["id"], SOURCE, connector_error(it["connector"]), "Refused in the simulation"
        )

    async def advance(self, by: timedelta, definitions: Sequence[str]) -> None:
        self.offset += by
        due = (
            (datetime.now(UTC) + self.offset)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "+0000")
        )
        for d in definitions:
            for job in await self.engine.jobs(
                {"processDefinitionId": d, "timers": "true", "dueDates": f"lt_{due}"}
            ):
                await self.engine.execute_job(job["id"])
                self.timers.append(job.get("activityId") or job["id"])


async def simulate(
    engine: OperatonClient,
    slug: str,
    workflow: Mapping[str, Any],
    release: Release,
    flow_key: str,
    script: Script,
) -> Trace:
    """Walks one case of `flow_key` by `script` on the sandbox; the deployment goes afterwards."""
    flow = next((f for f in workflow["flows"] if f["key"] == flow_key), None)
    if flow is None:
        raise BadRequest(f"No flow '{flow_key}'")
    groups = script.initiator_groups or _starter_groups(flow)
    async with deployed(engine, slug, release) as deployment:
        definitions = [d["id"] for d in await engine.definitions_in(deployment["id"])]
        main = await engine.definition_in(deployment["id"], release.process_keys[flow_key])
        start_key = f"start:{flow_key}"
        values = {
            **dict.fromkeys(tasks.flow_routing_names(release.routing_vars, flow)),
            **tasks.routing_values(
                release.routing_vars.get(start_key, []),
                script.start,
                encode=tasks.encodes_lists(workflow),
                counts=tasks.count_names(workflow),
            ),
            "initiator": INITIATOR,
            "initiator_groups": tasks.initiator_groups(groups),
            **tasks.initiator_up(workflow, flow, groups),
        }
        key = f"SIM-{uuid.uuid4().hex[:12]}"
        n = 0  # the script step being run, from 1 (0 = the start)
        try:
            instance = await engine.start(main["id"], business_key=key, values=values)
            case = _Case(engine, workflow, release, key)
            await case.settle(definitions)
            moves = 0
            for n, step in enumerate(script.steps, 1):  # noqa: B007
                case.check_budget()
                if step.advance:
                    await case.advance(_duration(step.advance), definitions)
                elif step.auto:
                    while moves < MAX_STEPS and (open_now := await case.open_tasks()):
                        case.check_budget()
                        await case.complete(open_now[0], {}, None)
                        moves += 1
                        await case.settle(definitions)
                    continue
                elif step.task:
                    matching = [
                        t for t in await case.open_tasks() if t["taskDefinitionKey"] == step.task
                    ]
                    if not matching:
                        open_ids = [t["taskDefinitionKey"] for t in await case.open_tasks()]
                        raise BadRequest(
                            f"'{step.task}' isn't open (step {n}); open: "
                            + (", ".join(open_ids) or "nothing")
                        )
                    await case.complete(matching[0], step.values, step.outcome)
                    moves += 1
                await case.settle(definitions)
                if moves >= MAX_STEPS:
                    break
            open_tasks = [await case.traced(t, None) for t in await case.open_tasks()]
            names = ["case_status", *(f"m_{st['key']}" for st in flow["stages"])]
            found = {
                v["name"]: v.get("value")
                for v in await engine.history_variables([instance["id"]], names)
            }
            n = 0  # the reads below are no step's
            path = await _path(engine, key)
        except OperatonError as e:
            if e.upstream_message is None and e.upstream_status is None:
                raise  # the sandbox itself didn't answer: a 502, not the draft's fault
            where = f"step {n}" if n else "the start or the final reads"
            raise BadRequest(
                f"The process engine failed at {where}: {e.upstream_message or e.op}"
            ) from None
        status = found.get("case_status")
        stages = {
            st["key"]: found[f"m_{st['key']}"]
            for st in flow["stages"]
            if found.get(f"m_{st['key']}")
        }
        return Trace(
            steps=case.done,
            timers=case.timers,
            open_tasks=open_tasks,
            case_status=status,
            stages=stages,
            path=path,
        )


def _starter_groups(flow: Mapping[str, Any]) -> list[str]:
    for p in flow["start"]["performers"]:
        if "department" in p:
            return [f"{p['department']}__L{p['level']}"]
    return []


async def _path(engine: OperatonClient, key: str) -> list[str]:
    """Every activity of the case and its stages, by start time, named."""
    acts: list[Json] = []
    for inst in await engine.history_instances(key):
        for kind in (
            "userTask",
            "businessRuleTask",
            "exclusiveGateway",
            "parallelGateway",
            "callActivity",
            "serviceTask",  # a connector's step, or one that opens a case
        ):
            acts += await engine.history_activities(inst["id"], kind)
    acts.sort(key=lambda a: (a.get("startTime") or "", a.get("id") or ""))
    return [a.get("activityName") or a["activityId"] for a in acts]


# --- rule tables (issue 228) ---------------------------------------------------------------------


async def test_rule(
    engine: OperatonClient, slug: str, release: Release, rule: str, values: Mapping[str, Any]
) -> Json:
    """Rule table `rule` of `release`, deployed to the sandbox and evaluated over REST on
    `values` (its inputs by field key, as forms hold them): `{row, outputs}`, `row` counting from 1
    and null when no row matched (`outputs` is then empty)."""
    from zm_compiler.dmn import ROW, decision_key  # only this call needs the compiler's names

    plain = {k: engine_value(v) for k, v in values.items()}
    async with deployed(engine, slug, release) as deployment:
        found = await engine.evaluate_decision(
            await engine.decision_id(deployment["id"], decision_key(slug, rule)), plain
        )
    if not found:
        return {"row": None, "outputs": {}}
    outputs = {k: v.get("value") for k, v in found[0].items()}
    return {"row": outputs.pop(ROW, None), "outputs": outputs}


# --- explain -------------------------------------------------------------------------------------

_OPS = {
    "eq": "is",
    "ne": "is not",
    "gt": "is more than",
    "gte": "is at least",
    "lt": "is less than",
    "lte": "is at most",
    "between": "is between",
    "contains": "contains",
    "in": "is one of",
    "not_in": "is none of",
    "contains_any": "has any of",
    "contains_all": "has all of",
}
_UNARY = {
    "is_set": "is filled",
    "is_empty": "is empty",
    "is_true": "is ticked",
    "is_false": "isn't ticked",
    "is_uploaded": "is uploaded",
}


def rule_words(
    rule: Any,
    fields: Mapping[str, Any],
    names: Mapping[str, str] = {},  # noqa: B006
    steps: Mapping[str, str] = {},  # noqa: B006
) -> str:
    """A condition (schema v2+) in plain words; `names`: department key → name, `steps`: task id
    → name."""
    if not isinstance(rule, dict):
        return str(rule)

    def label(key: str) -> str:
        return (fields.get(key) or {}).get("label") or key

    if "all" in rule:
        return " and ".join(f"({rule_words(r, fields, names, steps)})" for r in rule["all"])
    if "any" in rule:
        return " or ".join(f"({rule_words(r, fields, names, steps)})" for r in rule["any"])
    if "not" in rule:
        return f"not ({rule_words(rule['not'], fields, names, steps)})"
    if "outcome" in rule:
        task = rule["outcome"]["task"]
        return f"{steps.get(task, task)} chose {rule['outcome']['is']}"
    if "stage" in rule:
        return f"stage {rule['stage']} was {rule['is']}"
    if "initiator_at_least" in rule:
        at = rule["initiator_at_least"]
        dept = names.get(at["department"], at["department"])
        return f"the initiator is at least {dept} L{at['level']}"
    if "initiator_in" in rule:
        return f"the initiator is in {rule['initiator_in']}"
    if "rule" in rule:  # issue 228: an output of a rule table
        return f"rule table {rule['rule']} gave {rule['output']} {rule['is']}"
    if "legacy" in rule:
        return f"`{rule['legacy']}`"
    op = rule.get("op", "")
    if op in _UNARY:
        return f"{label(rule['field'])} {_UNARY[op]}"
    value = rule.get("value")
    if isinstance(value, dict) and "field" in value:
        value = label(value["field"])
    return f"{label(rule['field'])} {_OPS.get(op, op)} {value}"


def _who(p: Mapping[str, Any], fields: Mapping[str, Any], names: Mapping[str, str]) -> str:
    if p.get("initiator"):
        return "whoever started the case"
    if "from_field" in p:
        return (
            f"the person in {(fields.get(p['from_field']) or {}).get('label') or p['from_field']}"
        )
    if "people_from_field" in p:  # #251: any one of several people
        key = p["people_from_field"]
        return f"one of the people in {(fields.get(key) or {}).get('label') or key}"
    if "role" in p:
        return f"the {p['role']} role"
    return f"{names.get(p['department'], p['department'])} L{p['level']}" + (
        " or above" if p.get("or_above") else ""
    )


def _approver(link: Mapping[str, Any], fields: Mapping[str, Any], names: Mapping[str, str]) -> str:
    a = policy.approver(link)
    if "relative" in a:
        return f"{a['up']} level{'s' if a['up'] > 1 else ''} above the initiator"
    if "rule" in a:
        return f"the {a['output']} rule table {a['rule']} gives"
    if "manager_of" in a:  # issue 256
        whose = a["manager_of"]
        whose = (
            "the initiator"
            if whose == "initiator"
            else f"the person in {(fields.get(whose) or {}).get('label') or whose}"
        )
        boss = "manager" if a.get("up", 1) == 1 else "manager's manager"
        return f"the {boss} of {whose}"
    if "region_from" in a:  # issue 256
        key = a["region_from"]
        label = (fields.get(key) or {}).get("label") or key
        return f"{_who(a, fields, names)} of the region in {label}"
    return _who(a, fields, names)


def _items(
    items: Sequence[Json],
    fields: Mapping[str, Any],
    names: Mapping[str, str],
    pad: str,
    steps: Mapping[str, str] = {},  # noqa: B006
    version: int = policy.ALLOW_SELF_FROM,
) -> list[str]:
    """`steps`: task id → name; `version`: the document's schema version."""
    out: list[str] = []
    for item in items:
        if "lanes" in item:
            out.append(f"{pad}- At once, then wait for all:")
            for i, lane in enumerate(item["lanes"], 1):
                out.append(f"{pad}  - Lane {i}:")
                out += _items(lane, fields, names, pad + "    ", steps, version)
        elif "branches" in item:
            how = "every branch that holds" if item.get("mode") == "all" else "the first that holds"
            out.append(f"{pad}- {item['name']} ({how}):")
            for b in item["branches"]:
                when = rule_words(b["when"], fields, names, steps)
                out.append(f"{pad}  - {b['label']}, if {when}:")
                out += _items(b["steps"], fields, names, pad + "    ", steps, version)
            other = item.get("otherwise") or []
            out.append(f"{pad}  - Otherwise:" + ("" if other else " go on"))
            out += _items(other, fields, names, pad + "    ", steps, version)
        elif "parallel" in item:
            out.append(f"{pad}- At once: " + ", ".join(t["name"] for t in item["parallel"]))
        elif "rule" in item:  # issue 228: the engine looks the case up in a rule table
            out.append(f"{pad}- {item['name']}: looks the case up in rule table {item['rule']}")
        elif "for_each" in item:  # issue 218: every item at once, then wait for all
            key = item["for_each"]
            label = (fields.get(key) or {}).get("label") or key
            until = item.get("until")  # issue 262; a draft isn't checked here
            stop = rule_words(until, fields, names, steps) if until else ""
            if item.get("order") == "sequential":
                how = "one at a time, in order" + (f", stopping once {stop}" if stop else "")
            elif stop:
                how = f"at once, until {stop} (the items still open end)"
            else:
                how = "at once, then wait for all"
            out.append(f"{pad}- For each item of {label}, {how}:")
            out += _items(item["steps"], fields, names, pad + "  ", steps, version)
        elif "wait" in item:  # issue 220: a timer
            w = item["wait"]
            if "until" in w:
                when = f"until {(fields.get(w['until']) or {}).get('label') or w['until']}"
            elif "event" in w:  # issue 244: a webhook or "Mark received"
                when = f"for the event {w['event']} from outside"
                if w.get("timeout"):
                    on = w["on_timeout"]
                    then = (
                        "a follow-up task each time, while it still waits for the event"
                        if on == "remind"
                        else "the case closes"
                        if on == "close_case"
                        else f"goes to {steps.get(on['to'], on['to'])}"
                    )
                    when += f", whichever comes first: it or {w['timeout']}, then {then}"
            else:
                when = f"for {w['after']}"
            out.append(f"{pad}- {item['name']}: waits {when}")
        elif "start_case" in item:  # #223: no performer, the worker opens the case
            sc = item["start_case"]
            wait = ", and waits until it ends" if sc.get("wait") else ""
            out.append(f"{pad}- {item['name']}: opens a {sc['flow']} case{wait}")
        elif "integration" in item:  # #245: the worker runs it
            out.append(f"{pad}- {item['name']}: {_connector(item['integration'], fields, steps)}")
        else:
            out += _task(item, fields, names, pad, steps, version)
    return out


def _connector(it: Json, fields: Mapping[str, Any], steps: Mapping[str, str]) -> str:
    """`sends data to erp from Rent, City and fills Vendor code; if it is refused, goes to Fix
    it`."""

    def labels(keys: Iterable[str]) -> str:
        return ", ".join((fields.get(k) or {}).get("label") or k for k in dict.fromkeys(keys))

    sent = labels(f for v in it["inputs"].values() for f in input_fields(v))
    filled = labels((it.get("outputs") or {}).values())
    does = {"email": "sends an e-mail", "pdf_letter": "writes a PDF letter"}.get(it["connector"])
    out = does or f"sends data to {it.get('connection')}"
    out += f" from {sent}" if sent else ""
    out += f" and fills {filled}" if filled else ""
    on = (it.get("on_error") or {}).get("to")
    return out + (f"; if it is refused, goes to {steps.get(on, on)}" if on else "")


def _task(
    t: Json,
    fields: Mapping[str, Any],
    names: Mapping[str, str],
    pad: str,
    steps: Mapping[str, str] = {},  # noqa: B006
    version: int = policy.ALLOW_SELF_FROM,
) -> list[str]:
    out = [f"{pad}- {t['name']}: {_who(t['performer'], fields, names)}"]
    if t.get("skip_if"):
        out.append(f"{pad}  skipped if {rule_words(t['skip_if'], fields, names, steps)}")
    for o in t.get("outcomes") or []:
        to = o.get("to")
        where = {None: "goes on", "@close": "closes the case", "@end": "ends the stage"}.get(
            to, f"goes to {steps.get(to, to)}"
        )
        out.append(f"{pad}  [{o['label']}] {where}")
    for r in t.get("route") or []:
        when = rule_words(r["when"], fields, names, steps)
        out.append(f"{pad}  if {when}: goes to {steps.get(r['to'], r['to'])}")
    approval = t.get("approval")
    if approval:
        approvers = []
        for link in approval["chain"]:
            words = _approver(link, fields, names)
            mode = link.get("mode", "one")
            # issue 218; a draft isn't checked here, so a count may be missing
            of, k = link.get("of", "?"), link.get("k", "?")
            if mode == "all":
                words += f" (all {of} of them, each a different person)"
            elif mode == "at_least":
                words += f" ({k} of {of}, each a different person)"
            if mode in ("all", "at_least") and (of == "?" or (mode == "at_least" and k == "?")):
                words += " (its count is missing)"
            if link.get("when"):
                words += f" (only if {rule_words(link['when'], fields, names, steps)})"
            approvers.append(words)
        self_ok = "" if policy.allows_self(approval, version) else "; not by whoever submitted it"
        on_reject = approval.get("on_reject", "close_case")
        if on_reject == "end_stage":
            self_ok += "; a reject ends only this stage"
        elif isinstance(on_reject, dict):
            self_ok += f"; a reject sends it back to {steps.get(on_reject['to'], on_reject['to'])}"
        out.append(f"{pad}  then approved by: {' → '.join(approvers)}{self_ok}")
    return out


def explain(workflow: Mapping[str, Any], flow_key: str) -> str:
    """The flow in plain words: who starts it, each stage (and what it waits for), each step and
    who does it, every condition, approvals, SLAs and exits."""
    flow = next((f for f in workflow["flows"] if f["key"] == flow_key), None)
    if flow is None:
        raise BadRequest(f"No flow '{flow_key}'")
    fields = workflow.get("fields", {})
    names = {d["key"]: d["name"] for d in workflow["org"]["departments"]}
    version = workflow.get("schema_version") or policy.ALLOW_SELF_FROM
    stages = flat_stages(workflow, flow)
    steps = {t["id"]: t["name"] for st in stages for t in steps_in(stage_steps(st))}
    starters = ", ".join(_who(p, fields, names) for p in flow["start"]["performers"])
    lines = [f"{flow['name']}: started by {starters}."]
    for kind, verb in (("withdraw", "withdrawn"), ("hold", "put on hold and resumed")):
        control = (flow.get("controls") or {}).get(kind)
        if control:  # issue 220
            who = ", ".join(_who(p, fields, names) for p in control["who"])
            why = " with a reason" if control.get("reason_required") else ""
            lines.append(f"A case may be {verb} by {who}{why}.")
    for st in stages:
        after = st.get("after") or []
        head = f"Stage {st['name']} ({names.get(st['department'], st['department'])})"
        head += f", after {', '.join(after)}" if after else ", from the start"
        if st.get("sla_days"):
            head += f", due in {st['sla_days']} days"
        if st.get("run_if"):
            head += f", only if {rule_words(st['run_if'], fields, names)} (else skipped)"
        lines.append(head + ":")
        lines += _items(st["tasks"], fields, names, "  ", steps, version)
        for w in st.get("watch") or []:
            lines += _watch(w, fields, names, "  ", steps, version)
        if st.get("cleanup"):  # issue 247
            lines.append("  If the case closes or is withdrawn after this stage, first clean up:")
            for t in st["cleanup"]:
                lines += _task(t, fields, names, "    ", steps, version)
    for w in flow.get("watch") or []:
        lines += _watch(w, fields, names, "", steps, version)
    return "\n".join(lines)


def _watch(
    w: Json,
    fields: Mapping[str, Any],
    names: Mapping[str, str],
    pad: str,
    steps: Mapping[str, str],
    version: int,
) -> list[str]:
    """A watch rule (issue 249) in words: when it fires, and what it does."""
    how = "each time" if w.get("repeat") else "the first time"
    head = f"{pad}- Watch {w['key']}: {how} {rule_words(w['when'], fields, names)} mid-stage"
    then = w["then"]
    if then.get("add_step"):  # `add_step: null` is none
        return [
            f"{head}, opens at once:",
            *_task(then["add_step"], fields, names, pad + "  ", steps, version),
        ]
    who = [
        "the initiator" if n["to"] == "initiator" else _who(n["to"], fields, names)
        for n in then.get("notify") or []
    ]
    return [f"{head}, notifies {', '.join(who)}"]
