"""`GET /app/cases` and `GET /app/cases/{code}` (#91): the HTTP side of `zm_api.cases`."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import Query, Response
from pydantic import BaseModel, ConfigDict, JsonValue

from zm_api import (
    case_controls,
    cases,
    comments,
    corrections,
    field_history,
    hooks,
    preview,
    repair,
)
from zm_api.context import ClientCtx, Preview, UserId, Viewer, client_router

routes = client_router()


class _Model(BaseModel):
    model_config = ConfigDict(use_attribute_docstrings=True)


class StageOut(_Model):
    key: str
    name: str
    department: str
    state: cases.StageState
    """`closed`: the case was closed in this stage, or the close cancelled it while it ran.
    `skipped`: a repair skipped it, or its run_if didn't hold. `rejected`: an approval rejected
    it and ended only this stage (`on_reject: end_stage`); the case goes on."""
    started_at: datetime | None
    ended_at: datetime | None
    via: str | None = None
    """The sub-flow use holding the stage, or None (S3-54)."""
    via_name: str | None = None
    """That sub-flow's name: shown as a group label over its stages."""


class FieldOption(_Model):
    value: str
    label: str


class ReceivableField(_Model):
    key: str
    label: str
    type: str
    """The field's type: what input to show and what value to send."""
    options: list[FieldOption] = []
    """select: the values it may take."""


class ReceivableOut(_Model):
    key: str
    label: str
    fields: list[ReceivableField]
    """The values the event fills, all optional."""


class CaseRow(_Model):
    code: str
    flow: str
    title: str
    """The case's first text start field (e.g. the site's name), else its code."""
    status: Literal["open", "closing", "completed", "closed", "withdrawn"]
    stages: list[StageOut]
    fields: dict[str, Any]
    """Start-form values, without fields hidden from the user's level."""
    open_tasks: int
    my_tasks: int
    created_at: datetime
    release_version: int
    """The release the case started on, which its start values were captured on."""
    status_key: str | None = None
    status_label: str | None = None
    """The business status the flow's `sets_status` last set (S3-33); null before any."""
    on_hold: bool = False
    """The case is on hold (issue 220): its tasks can't be submitted until it resumes."""


class FieldOut(_Model):
    key: str
    label: str
    """The label in the release the sections follow: a renamed field shows its new one."""
    type: str | None
    value: Any
    since: int | None
    """Set when the case's release didn't have the field: the release that added it (no value;
    the shell shows "added in vN")."""
    property: dict[str, Any] | None = None
    """The field's JSON-schema property in the case's own release (type, options, bounds), for an
    input of its kind; none for a document or computed field."""


class SectionOut(_Model):
    key: str
    title: str
    fields: list[FieldOut]


class OpenTaskOut(_Model):
    id: str
    name: str
    stage: str | None
    assignee: str | None
    can_act: bool
    """The user may submit it (else they see it as their department's lead)."""
    can_reassign: bool = False
    """The user may hand it to someone else (S3-12): it is assigned from a person field, and they
    are level 2 in its stage's department. `POST /app/tasks/{id}/assignee`."""
    item: str | None = None
    """The item the task is for inside a for-each block (a store, a vendor); null outside one."""
    can_escalate: bool = False
    """The user may escalate it by hand (issue 248): `POST /app/tasks/{id}/escalate`."""


class DecisionOut(_Model):
    task: str
    task_name: str
    by: UUID
    by_name: str | None
    outcome: str | None
    comment: str | None
    at: datetime
    outcome_label: str | None = None
    """The outcome as the step names it, e.g. "Send back to Due diligence" (#52)."""
    reason: str | None = None
    """A rejection's reason id (#52)."""
    reason_label: str | None = None


class EventOut(_Model):
    kind: cases.EventKind
    """`stage_closed`: the case was closed in the stage, or the close cut it short."""
    at: datetime
    stage: str | None = None
    task: str | None = None
    """The submitted task's id."""
    task_name: str | None = None
    by: UUID | None = None
    """Who started the case, submitted the task or reassigned it."""
    by_name: str | None = None
    from_name: str | None = None
    """`reassigned` (S3-12): who held the step before; null if nobody did."""
    to_name: str | None = None
    """`reassigned`: who holds it now."""
    action: Literal["move", "skip", "reopen"] | None = None
    """`repaired`: what was done; `stage` is its target."""
    reason: str | None = None
    """`repaired`, `corrected`: why."""
    field: str | None = None
    """`corrected`: the field's key and label, and its values (null when hidden from the user)."""
    label: str | None = None
    old: JsonValue | None = None
    new: JsonValue | None = None
    outcome: Literal["approve", "reject", "send_back", "close_case"] | None = None
    """`sla_breach`: what the breach did."""
    connector: Literal["done", "refused", "by_hand"] | None = None
    """`submitted` by a connector's step (issue 245), not a person's form: how it ended."""


class StartingOut(_Model):
    stage: str
    name: str
    stuck: bool = False
    """The stage's start (or `step`) failed every retry: it waits for the owner (issue 261)."""
    step: str | None = None
    """A step inside the running stage that waits for its job, a rule step (issue 261): the
    stage is continuing, not moving to."""


class LinkedCase(_Model):
    id: UUID
    code: str
    step: str
    """The parent's step that opened the child."""
    result: Literal["completed", "rejected", "withdrawn"] | None = None
    """How the child ended; null while it runs."""


class AutoStart(_Model):
    kind: Literal["date_rule", "schedule"]
    key: str
    """The date rule's key, or the scheduled flow's."""
    label: str
    """What the case header says: the rule key, or "Every <every>"."""


class CaseDetail(CaseRow):
    started_from: LinkedCase | None = None
    """The case whose step opened this one (issue 223), with the child's own result."""
    linked: list[LinkedCase] = []
    """The cases this case's steps opened, oldest first."""
    started_automatically: AutoStart | None = None
    """Set when a date rule or a schedule started the case (issue 246), by the system user."""
    can_repair: bool = False
    """The user may repair the case: move it to a stage, skip one, reopen it. `POST
    /app/cases/{code}/repair`."""
    can_correct: bool = False
    """The user may correct a submitted value: `POST /app/cases/{code}/fields/{field}/correct`."""
    can_withdraw: bool = False
    """The user may withdraw the open case: `POST /app/cases/{code}/withdraw` (issue 220)."""
    withdraw_reason_required: bool = False
    can_hold: bool = False
    """The user may hold the open case, or resume it when `on_hold`: `POST /app/cases/{code}/hold`
    and `/resume`."""
    receivable: list[ReceivableOut] = []
    """Events the user may mark received (issue 244): `POST /app/cases/{code}/events/{key}`. Offered
    while the case is open; 409 there when nothing of it waits for the event now."""
    sections: list[SectionOut]
    """The start form of the newer of the active release and the case's own, as the user sees
    it, filled with the case's values; a removed field shows while the case has a value for it.
    A value whose field that form no longer places comes last, in the section `_other`."""
    tasks: list[OpenTaskOut]
    history: list[DecisionOut]
    """Committed submissions, oldest first."""
    events: list[EventOut]
    """The case's activity (S2-29): created first, then each stage run's start and end and each
    submission, oldest first. No values: only what, which stage or task, who and when."""
    starting: list[StartingOut] = []
    """Stages the case is moving to (issue 261): the step before them is done, and the engine starts
    them within seconds. Show "Moving to <name>…"; `stuck`, "waiting for the owner"."""


def _row(row: cases.CaseRow) -> dict[str, Any]:
    return {**row.__dict__, "stages": [s.__dict__ for s in row.stages]}


@routes.get(
    "/cases",
    responses={
        200: {"headers": {"X-Truncated": {"description": "`true`: more than 500 matched."}}}
    },
)
async def list_cases(
    ctx: ClientCtx,
    uid: Viewer,
    response: Response,
    flow: str | None = None,
    status: Literal["open", "closing", "completed", "closed", "withdrawn"] | None = None,
    status_key: str | None = None,
) -> list[CaseRow]:
    """Every case of the client (newest first, up to 500) with its stage states. `status` is the
    lifecycle; `status_key` a business status of the flow (S3-33). Under a preview token (#42):
    mock cases of the draft (S3-42)."""
    if isinstance(uid, Preview):
        view = await preview.open_view(ctx, uid)
        return [CaseRow(**_row(r)) for r in preview.list_cases(view, flow, status)]
    found, truncated = await cases.list_cases(ctx, uid, flow, status, status_key)
    if truncated:
        response.headers["X-Truncated"] = "true"
    return [CaseRow(**_row(r)) for r in found]


@routes.get("/cases/{code}")
async def get_case(code: str, ctx: ClientCtx, uid: Viewer) -> CaseDetail:
    """One case: its stages with times, values by section, open tasks, decisions and activity."""
    if isinstance(uid, Preview):
        detail = preview.get_case(await preview.open_view(ctx, uid), code)
    else:
        detail = await cases.get_case(ctx, uid, code)
    return CaseDetail(
        **_row(detail.row),
        can_repair=detail.can_repair,
        started_from=None if detail.started_from is None else detail.started_from.__dict__,
        linked=[c.__dict__ for c in detail.linked],
        started_automatically=(
            None if detail.started_automatically is None else detail.started_automatically.__dict__
        ),
        can_correct=detail.can_correct,
        can_withdraw=detail.can_withdraw,
        withdraw_reason_required=detail.withdraw_reason_required,
        can_hold=detail.can_hold,
        receivable=detail.receivable,
        sections=[s.__dict__ for s in detail.sections],
        tasks=[t.__dict__ for t in detail.open_tasks],
        history=[d.__dict__ for d in detail.history],
        events=[e.__dict__ for e in detail.events],
        starting=[s.__dict__ for s in detail.starting],
    )


@routes.get("/cases/{code}/repair/preview")
async def preview_repair(
    code: str,
    ctx: ClientCtx,
    uid: UserId,
    action: Literal["move", "skip", "reopen"],
    stage: str,
    branches: Annotated[list[str] | None, Query()] = None,
) -> repair.RepairPreviewOut:
    """What a repair would cancel (open tasks) and start; changes nothing. 403 unless the user
    may repair the case (the flow's `repair_by`), 409 when the case or stage isn't in a state
    the action needs."""
    return await repair.preview(ctx, uid, "client", code, action, stage, branches)


@routes.post("/cases/{code}/repair")
async def post_repair(
    code: str, body: repair.RepairIn, ctx: ClientCtx, uid: UserId
) -> repair.RepairOut:
    """Move the case to a stage, skip a running stage or reopen a closed case, with a reason that
    the case's activity shows. 422 with the engine's message when it refuses, and nothing is
    recorded."""
    return await repair.repair(ctx, uid, "client", code, body)


@routes.post("/cases/{code}/withdraw")
async def post_withdraw(
    code: str, body: case_controls.WithdrawIn, ctx: ClientCtx, uid: UserId
) -> case_controls.ControlOut:
    """End the case as withdrawn (issue 220): every open task goes. 403 unless the flow's
    `controls.withdraw` admits the user, 422 at `reason` when it needs one, 409 when the case has
    already ended."""
    return await case_controls.withdraw(ctx, uid, code, body)


@routes.post("/cases/{code}/hold")
async def post_hold(
    code: str, body: case_controls.HoldIn, ctx: ClientCtx, uid: UserId
) -> case_controls.ControlOut:
    """Put the case on hold: its tasks can't be submitted and its timers wait until it resumes.
    403 unless the flow's `controls.hold` admits the user, 409 when it is on hold or ended."""
    return await case_controls.hold(ctx, uid, code, body)


@routes.post("/cases/{code}/resume")
async def post_resume(
    code: str, body: case_controls.HoldIn, ctx: ClientCtx, uid: UserId
) -> case_controls.ControlOut:
    """Go on with a held case. 403 as hold, 409 when it isn't on hold."""
    return await case_controls.resume(ctx, uid, code, body)


@routes.post("/cases/{code}/events/{key}")
async def post_received(
    code: str, key: str, body: hooks.ReceivedIn, ctx: ClientCtx, uid: UserId
) -> hooks.ReceivedOut:
    """Mark an event from outside received by hand (issue 244): save the values as the user's
    submission and move on whatever of the case waits for it. 403 unless the user is in the
    department of a stage that waits for it, 422 for a value its field refuses, 409 when nothing
    waits for it now."""
    return await hooks.mark_received(ctx, uid, code, key, body)


@routes.get("/cases/{code}/fields/{field}/correct/preview")
async def preview_correction(
    code: str, field: str, ctx: ClientCtx, uid: UserId, value: str
) -> corrections.CorrectionPreviewOut:
    """What correcting the field to `value` (JSON) touches: whether it reaches the engine, and the
    finished stages that already went by the old value. 404 out of the user's scope, 403 unless the
    flow's `correct_by` admits them or for a field hidden from them."""
    return await corrections.preview(
        ctx, uid, "client", code, field, corrections.parse_value(value)
    )


@routes.post("/cases/{code}/fields/{field}/correct")
async def post_correction(
    code: str, field: str, body: corrections.CorrectionIn, ctx: ClientCtx, uid: UserId
) -> corrections.CorrectionOut:
    """Replace the field's value with a reason; the old one stays in its history. 422 with the
    field's error at `value` when it refuses the value, and for a value equal to the current."""
    return await corrections.correct(ctx, uid, "client", code, field, body)


class FieldChangeOut(_Model):
    field: str
    label: str
    at: datetime
    old: JsonValue | None
    """The value before (raw JSON); null for the first."""
    new: JsonValue | None
    by: UUID | None
    by_name: str | None
    step: str | None
    """The task def key of the step that made the change."""
    step_name: str | None
    source: Literal["start", "submission", "reassign", "correction", "engine"]
    reason: str | None = None
    """A correction's reason."""


class FieldHistoryOut(_Model):
    entries: list[FieldChangeOut]
    """Newest first, at most 500."""


@routes.get("/cases/{code}/history")
async def get_history(
    code: str, ctx: ClientCtx, uid: Viewer, field: str | None = None
) -> FieldHistoryOut:
    """Who changed `field`, from what and when; without `field`, every field the user can see,
    merged by time. 404 out of the user's scope, 403 for a field hidden from them."""
    if isinstance(uid, Preview):
        return FieldHistoryOut(entries=[])
    found = await field_history.history(ctx, uid, code, field)
    return FieldHistoryOut(entries=[FieldChangeOut(**e.__dict__) for e in found])


@routes.get("/cases/{code}/comments")
async def list_comments(
    code: str, ctx: ClientCtx, uid: UserId, task: str | None = None
) -> list[comments.CommentOut]:
    """The case's comments, case and task ones, oldest first; `task` (an Operaton task id)
    narrows them to that task's. 404 for a case outside the user's scope."""
    return await comments.list_comments(ctx, uid, code, task)


@routes.get("/cases/{code}/comments/people")
async def comment_people(
    code: str, ctx: ClientCtx, uid: UserId, q: str | None = None
) -> list[comments.PersonRef]:
    """Whom a comment on the case may mention: the active people who can see it, by name, at
    most 200; `q` keeps those whose name contains it."""
    return await comments.mentionable(ctx, uid, code, q)


@routes.post("/cases/{code}/comments", status_code=201)
async def post_comment(
    code: str, body: comments.CommentIn, ctx: ClientCtx, uid: UserId
) -> comments.CommentOut:
    """Comment on the case, or on one of its open tasks (`task_id`). Anyone who can see the case
    may; a mention of someone who can't is 422 at `mentions.<i>`."""
    return await comments.post(ctx, uid, code, body)


@routes.patch("/cases/{code}/comments/{comment_id}")
async def edit_comment(
    code: str, comment_id: int, body: comments.CommentEdit, ctx: ClientCtx, uid: UserId
) -> comments.CommentOut:
    """Change a comment's body: its author only, within 15 minutes (else 409)."""
    return await comments.edit(ctx, uid, code, comment_id, body.body)
