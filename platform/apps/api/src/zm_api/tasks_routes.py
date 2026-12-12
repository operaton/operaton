"""`/app/cases` and `/app/tasks` (#26): the HTTP side of `zm_api.tasks`."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import Header, Response
from pydantic import BaseModel, ConfigDict, Field

from zm_api import approvals, delegation, preview, reassign, releases, tasks
from zm_api import scope as case_scope
from zm_api.context import ClientCtx, Preview, UserId, Viewer, client_router
from zm_api.errors import BadRequest

routes = client_router()


class _Model(BaseModel):
    model_config = ConfigDict(use_attribute_docstrings=True, populate_by_name=True)


class CaseIn(_Model):
    flow: str
    """Key of one of the workflow's flows."""
    values: dict[str, Any] = {}
    """The flow's start form, field key → value."""


class CaseOut(_Model):
    id: UUID
    code: str
    """e.g. `MX-0001`; also the Operaton business key."""
    flow: str
    release_version: int
    process_instance_id: str
    created_at: datetime


class TaskItem(_Model):
    id: str
    name: str
    flow: str
    case_code: str
    stage: str | None
    """Key of the stage the task belongs to."""
    created: datetime
    assignee: str | None
    form_key: str | None
    """Operaton's form key, `zm:<task id>`."""
    due: datetime | None = None
    """When the task is due (its SLA); null without one."""
    assignee_name: str | None = None
    """Who holds it, by name (S3-34)."""
    priority: int = 50
    """Operaton's task priority: 25 low, 50 normal, 75 high, 100 urgent."""
    follow_up: datetime | None = None
    """Until when the holder put it aside; null: no follow-up."""
    item: str | None = None
    """The item the task is for inside a for-each block (a store, a vendor); null outside one."""


class FormOut(_Model):
    form_schema: dict[str, Any] = Field(alias="schema")
    """JSON Schema 2020-12 for the submission, without sections hidden from this user."""
    layout: list[dict[str, Any]]


class ApprovalLinkOut(_Model):
    name: str
    """Who approves, in words: "Legal L2", "One level above the initiator", a field's label."""
    department: str | None = None
    department_name: str | None = None
    level: int | None = None
    """Set for a fixed department level approver only (issue 217)."""
    status: Literal["approved", "pending", "sent_back", "rejected", "skipped"]
    """This approver's decision in the current round (a send back starts a new one)."""
    by: UUID | None = None
    by_name: str | None = None
    at: datetime | None = None


class ReasonOut(_Model):
    id: str
    label: str


class SendBackTargetOut(_Model):
    task_id: str
    name: str


class ApprovalOut(_Model):
    """On an approval step (#52): the chain's progress, the reject reasons and where Send back
    can go. With one target the outcome is `send_back`; with several, `send_back__<task_id>`."""

    chain: list[ApprovalLinkOut]
    reasons: list[ReasonOut]
    send_back_targets: list[SendBackTargetOut]


class TaskDetail(_Model):
    task: TaskItem
    case: CaseOut
    editable: bool
    """False when the user may only read the task (level 2+ in its department)."""
    read_only_reason: str | None = None
    """Why a step the user is a candidate for is read-only to them: separation of duties."""
    form: FormOut
    show: dict[str, Any]
    """Read-only values from earlier steps, by field key."""
    show_labels: dict[str, str]
    """The label of each field `show` may hold, from the release."""
    prefill: dict[str, Any] = {}
    """Starting values for the form (#53): a line_items field with `x-zm-seed-from` gets the
    rows the case recorded for that field, when the user may see it."""
    approval: ApprovalOut | None = None
    """Only on an approval step (#52)."""
    delegation: "DelegationOut | None" = None
    """The colleague asked about this step and their answers, for whoever asked or was asked
    (S3-34); the form is prefilled from the answers."""


class SubmitIn(_Model):
    values: dict[str, Any] = {}
    outcome: str | None = None
    """One of the task's outcome ids, when it has outcomes."""
    comment: str | None = None
    reason: str | None = None
    """A rejection's reason id, when the approval lists reasons (#52): required then, and only
    with `reject`."""


class DelegationOut(_Model):
    by_name: str
    """The colleague asked."""
    values: dict[str, Any] | None
    resolved_at: datetime | None


class SubmitOut(_Model):
    submission_id: UUID | None
    """Null when a colleague's answer went back to the step's owner (`resolved`)."""
    status: Literal["pending", "completed", "committed", "failed", "resolved"]
    """`committed` normally; `pending`/`completed` while a repeated request's first is running."""
    case_id: UUID | None
    release_version: int | None


class PersonOut(_Model):
    id: UUID
    name: str
    email: str
    """Tells two people of the same name apart."""


class PeopleOut(_Model):
    department: str | None
    """The name of the department whose active members may be picked; null when anyone active
    may. With `people` empty, nobody there can be picked yet."""
    people: list[PersonOut]
    """By name."""


def _task(item: tasks.TaskItem) -> TaskItem:
    return TaskItem(**item.__dict__)


@routes.post(
    "/cases",
    status_code=201,
    responses={200: {"model": CaseOut, "description": "A repeat: the case its key started"}},
)
async def start_case(
    body: CaseIn,
    ctx: ClientCtx,
    uid: UserId,
    response: Response,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=1, max_length=200)
    ] = None,
) -> CaseOut:
    """Start a case of one of the workflow's flows, with its start form's values. With an
    `Idempotency-Key` (one per opened form, kept across retries), sending it again returns the
    case the first request started, 200 instead of 201; the same key for another flow is 409."""
    case, started = await tasks.start_case(ctx, uid, body.flow, body.values, idempotency_key)
    if not started:
        response.status_code = 200
    return CaseOut(**case.__dict__)


@routes.get("/tasks")
async def list_tasks(
    ctx: ClientCtx,
    uid: Viewer,
    scope: Literal["mine", "team"] = "mine",
    flow: str | None = None,
    case: str | None = None,
) -> list[TaskItem]:
    """`mine`: the user's tasks and their groups' unclaimed ones. `team` (level 2+): every task
    of their departments. `flow` and `case` (a case code) narrow the list. Under a preview token
    (#42): the draft's tasks for the role, on made-up cases."""
    if isinstance(uid, Preview):
        view = await preview.open_view(ctx, uid)
        return [_task(t) for t in preview.list_tasks(view, scope, flow, case)]
    found = await tasks.list_tasks(ctx, uid, scope, flow, case)
    if scope == "team":  # only what opening it would show (#56): its case in their scope
        async with ctx.db.connect() as conn:
            me = await tasks.person(conn, uid)
            who = await case_scope.viewer(conn, uid, me.levels, ())
            active = await releases.active_release(conn)
        if who.scope != "all":
            inbox = {t.case_code for t in await tasks.list_tasks(ctx, uid, "mine", flow, case)}
            # a team task's stage is open, so its department counts as reached: kept where their
            # level there reaches department-wide (a mixed-level lead: Ops L2 `department` but
            # Legal L2 `own` sees Ops' team tasks, and only their own cases' in Legal)
            departments = {
                st["key"]: st["department"]
                for fl in (tasks.flat_flows(active.workflow) if active else [])
                for st in fl["stages"]
            }
            found = [
                t
                for t in found
                if t.case_code in who.own | inbox
                or departments.get(t.stage or "") in who.departments
            ]
    return [_task(t) for t in found]


@routes.get("/tasks/{task_id}")
async def get_task(task_id: str, ctx: ClientCtx, uid: Viewer) -> TaskDetail:
    """One task with its case, its form as this user sees it, and the values it shows."""
    made_up = None
    if isinstance(uid, Preview):
        view, made_up = preview.open_task(await preview.open_view(ctx, uid), task_id)
    else:
        view = await tasks.open_task(ctx, uid, task_id)  # 404 outside the user's scope (#56)
    # the task's release's rules and the active one's (#56), read once with the task
    hidden = (
        view.hidden
        if made_up is None
        else tasks.hidden_fields(view.release.workflow, view.me.levels)
    )
    # issue 218: inside a for-each the case's latest value of a field the block fills may be
    # another item's; a release compiled before the compiler left those off still lists them
    unsure = hidden | tasks.each_filled(view.release.workflow, view.form_key)
    fields = [f for f in view.form["schema"].get("x-zm-show", []) if f not in unsure]
    defs = view.release.workflow.get("fields", {})
    show = (
        made_up
        if made_up is not None
        else await tasks.shown_values(ctx, view.case.id, fields, defs)
    )
    seeds = {
        k: p["x-zm-seed-from"]
        for k, p in view.form["schema"].get("properties", {}).items()
        if p.get("x-zm-seed-from") and p["x-zm-seed-from"] not in hidden
    }
    prefill: dict[str, Any] = {}
    if seeds and made_up is None:
        found = await tasks.shown_values(ctx, view.case.id, sorted(set(seeds.values())), defs)
        prefill = {k: found[src] for k, src in seeds.items() if isinstance(found.get(src), list)}
    asked = None
    if made_up is None:
        asked = await delegation.for_task(ctx, uid, view.task["id"])
        if asked is not None and asked.values:
            props = view.form["schema"].get("properties", {})
            prefill |= {k: v for k, v in asked.values.items() if k in props and k not in hidden}
    # the form key is the step id (`zm:<id>`; preview tasks carry only that)
    step = approvals.step_of(view.release.workflow, view.form_key)
    approval = None
    if step is not None:
        wf = view.release.workflow
        # issue 218: inside a for-each the chain has one step, this open one, and the decisions
        # of the same id are other items'
        each = tasks.for_each_field(wf, view.form_key) is not None
        decided = [] if made_up is not None or each else await tasks.decisions(ctx, view.case.id)
        approval = ApprovalOut(
            chain=[
                ApprovalLinkOut(**link.__dict__)
                for link in approvals.chain(
                    step,
                    decided,
                    {d["key"]: d["name"] for d in wf["org"]["departments"]},
                    tasks.field_labels(wf, wf.get("fields", {})),
                    view.form_key,
                )
            ],
            reasons=[ReasonOut(**r) for r in step.reasons],
            send_back_targets=[SendBackTargetOut(**t) for t in step.targets()],
        )
    return TaskDetail(
        task=_task(view.item),
        case=CaseOut(**view.case.__dict__),
        editable=view.editable,
        read_only_reason=view.read_only_reason,
        form=FormOut(**view.form),
        show=show,
        show_labels=tasks.field_labels(view.release.workflow, fields),
        prefill=prefill,
        approval=approval,
        delegation=DelegationOut(**asked.__dict__) if asked is not None else None,
    )


@routes.get("/fields/{field}/people")
async def people_to_pick(
    field: str,
    ctx: ClientCtx,
    uid: UserId,
    task_id: str | None = None,
    flow: str | None = None,
) -> PeopleOut:
    """Who may be picked for a `user` field, by name: on an open task the user may submit
    (`task_id`, by the task's own release) or on the start form of a flow they may start
    (`flow`); send exactly one. The active members of the department of the earliest stage, in
    the flow's order, that holds a step the field assigns, or anyone active when it assigns none.
    Any other task, flow or field: 404."""
    if task_id is not None and flow is None:
        found = await tasks.people_for_task(ctx, uid, task_id, field)
    elif flow is not None and task_id is None:
        found = await tasks.people_for_start(ctx, uid, flow, field)
    else:
        raise BadRequest("Send exactly one of task_id or flow")
    return PeopleOut(
        department=found.department,
        people=[PersonOut(id=UUID(p.id), name=p.name, email=p.email) for p in found.people],
    )


@routes.post("/tasks/{task_id}/submit")
async def submit_task(
    task_id: str,
    body: SubmitIn,
    ctx: ClientCtx,
    uid: UserId,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> SubmitOut:
    """Submit a task. Send a fresh `Idempotency-Key` per submission; repeating a key returns the
    first result instead of submitting again."""
    if not idempotency_key or len(idempotency_key) > 200:
        raise BadRequest("Send an Idempotency-Key header (up to 200 characters)")
    resolved = await delegation.submit_as_delegate(
        ctx,
        uid,
        task_id,
        body.values,
        outcome=body.outcome,
        comment=body.comment,
        reason=body.reason,
    )
    if resolved is not None:  # a colleague's answer: it goes back to the owner, nothing is booked
        return SubmitOut(submission_id=None, status="resolved", case_id=None, release_version=None)
    sub = await tasks.submit(
        ctx,
        uid,
        task_id,
        body.values,
        outcome=body.outcome,
        comment=body.comment,
        reason=body.reason,
        idempotency_key=idempotency_key,
    )
    return SubmitOut(
        submission_id=sub.id,
        status=sub.status,
        case_id=sub.case_id,
        release_version=sub.release_version,
    )


class ReassignIn(_Model):
    user_id: UUID | None = None
    """Who takes the step: someone who could do it. Leave out with `to_group`."""
    to_group: bool | None = None
    """Send the step back to its group (not for a step assigned from a person field)."""
    reason: str | None = None
    """Required unless the flow's policy says otherwise."""


class ReassignOut(_Model):
    task_id: str
    assignee: UUID | None
    """Null: it went back to its group."""
    assignee_name: str | None


class CandidatesOut(PeopleOut):
    holder_name: str | None
    """Who holds the step now, whatever their status; null if nobody does."""
    moves_field: bool
    """True: the field changes for the whole case, so its later steps (and the holder's other
    open ones) follow. False: only this step moves."""
    reason_required: bool = True
    """The flow's policy asks for a reason."""
    has_group: bool = False
    """True: the step can go back to its group."""


@routes.get("/tasks/{task_id}/assignee/candidates")
async def reassign_candidates(task_id: str, ctx: ClientCtx, uid: UserId) -> CandidatesOut:
    """Who an open step may be handed to: the people its person field could pick, or those who
    could do it. Whoever the flow's policy lets reassign it (403); one the user can't see is
    404."""
    found = await reassign.candidates(ctx, uid, task_id)
    return CandidatesOut(
        department=found.pickable.department,
        people=[
            PersonOut(id=UUID(p.id), name=p.name, email=p.email) for p in found.pickable.people
        ],
        holder_name=found.holder_name,
        moves_field=found.moves_field,
        reason_required=found.reason_required,
        has_group=found.has_group,
    )


@routes.post("/tasks/{task_id}/assignee")
async def reassign_task(task_id: str, body: ReassignIn, ctx: ClientCtx, uid: UserId) -> ReassignOut:
    """Hand an open step to someone else, or back to its group (`to_group`): it leaves the
    current person's inbox and the case's activity records who did it and why. A step assigned
    from a person field also changes the field (so the later steps it assigns follow). Someone
    who couldn't do it is 422; access as for the candidates."""
    done = await reassign.reassign(
        ctx, uid, task_id, body.user_id, to_group=bool(body.to_group), reason=body.reason
    )
    return ReassignOut(
        task_id=done.task_id,
        assignee=UUID(done.assignee) if done.assignee else None,
        assignee_name=done.assignee_name,
    )


class FollowUpIn(_Model):
    at: datetime | None
    """When the task returns to the holder's Now list: in the future; null clears it."""


@routes.put("/tasks/{task_id}/follow-up")
async def set_follow_up(task_id: str, body: FollowUpIn, ctx: ClientCtx, uid: UserId) -> TaskItem:
    """Put a step I hold aside until `at` (or back with null). 409 "Take it first" when nobody
    holds it and "With <name>" for another person's; 422 for a time that isn't in the future."""
    return _task(await tasks.set_follow_up(ctx, uid, task_id, body.at))


class HeldOut(_Model):
    task_id: str
    assignee: UUID | None
    assignee_name: str | None


@routes.post("/tasks/{task_id}/claim")
async def claim_task(task_id: str, ctx: ClientCtx, uid: UserId) -> HeldOut:
    """Take the step for me; 409 "With <name>" if someone else holds it."""
    done = await delegation.claim(ctx, uid, task_id)
    return HeldOut(
        task_id=done.task_id,
        assignee=UUID(done.assignee) if done.assignee else None,
        assignee_name=done.assignee_name,
    )


@routes.post("/tasks/{task_id}/unclaim")
async def unclaim_task(task_id: str, ctx: ClientCtx, uid: UserId) -> HeldOut:
    """Give the step back to its group: the holder, or someone who may reassign it."""
    done = await delegation.unclaim(ctx, uid, task_id)
    return HeldOut(task_id=done.task_id, assignee=None, assignee_name=None)


class DelegateIn(_Model):
    to: UUID
    reason: str | None = None


@routes.post("/tasks/{task_id}/delegate")
async def delegate_task(task_id: str, body: DelegateIn, ctx: ClientCtx, uid: UserId) -> HeldOut:
    """Ask a colleague to help with the step I hold: they get the task, I stay its owner and
    submit it after their answer."""
    done = await delegation.delegate(ctx, uid, task_id, body.to, body.reason)
    return HeldOut(
        task_id=done.task_id, assignee=UUID(done.assignee), assignee_name=done.assignee_name
    )


@routes.get("/tasks/{task_id}/colleagues")
async def colleagues(task_id: str, ctx: ClientCtx, uid: UserId) -> list[PersonOut]:
    """Whom I may ask about the step I hold, by name (for an approval step, only those who could
    do it); 403 unless I hold it."""
    found = await delegation.colleagues(ctx, uid, task_id)
    return [PersonOut(id=UUID(p.id), name=p.name, email=p.email) for p in found]


class TeamTaskOut(TaskItem):
    age_hours: int
    """How long the step has been open."""


@routes.get("/team/tasks")
async def team_tasks(ctx: ClientCtx, uid: UserId) -> list[TeamTaskOut]:
    """The open steps of the departments where I am above level 1 and may reassign, with their
    holder, age and stage."""
    return [
        TeamTaskOut(**t.item.__dict__, age_hours=t.age_hours)
        for t in await delegation.team_tasks(ctx, uid)
    ]
