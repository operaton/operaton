"""`workflow.json` schema v2 (v1 documents upgrade on read, `versioning.py`): the Pydantic
models are the source of truth (#16, S1-07).

One document per client holds the org (departments and their levels), any number of flows, the
shared fields and forms, the UI arrangement (`apps`) and KPIs. The exported JSON Schema
(`workflow.schema.json`) and the TS types (`ts/workflow.d.ts`) are generated from these models.
Cross-reference rules live in `semantics.py`; a constructed `WorkflowV1` has passed both.
"""

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    AllowInfNan,
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    Tag,
    ValidationInfo,
    model_validator,
)

# Ids that end up in BPMN element ids and form keys (`zm:<task id>`): an XML-name-safe subset.
Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")]
Text = Annotated[str, StringConstraints(min_length=1, max_length=200)]
HelpText = Annotated[str, StringConstraints(min_length=1, max_length=2000)]
LevelNo = Annotated[int, Field(ge=1)]


def _dedupe(v: list[str]) -> list[str]:
    # drafts and releases built from matrix-retail hold a group twice: keep the first
    return list(dict.fromkeys(v))


Audience = Annotated[list[str], AfterValidator(_dedupe)]

# Blueprint §09 field catalogue. v1 renders a subset (S1-15); the rest are valid in documents.
FieldType = Literal[
    "text",
    "textarea",
    "number",
    "currency",
    "percent",
    "date",
    "date_range",
    "select",
    "multi_select",
    "yes_no",
    "rating",
    "user",
    "address",
    "checklist",
    "line_items",
    "computed",
    "document",
    "info",
    "lookup",
]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True)


# ── org ─────────────────────────────────────────────────────────────────────


class Level(_Model):
    n: LevelNo
    name: Text
    scope: Literal["own", "department", "all"] = "all"
    """Which cases this level sees (#56, S3-D4): `own` (started, submitted in, or with an open
    task of theirs), `department` (own, plus every case that has reached a stage of the
    department) or `all`. Someone in several departments gets the widest of their levels."""


class Department(_Model):
    key: Annotated[str, StringConstraints(min_length=1, max_length=40)]
    """Department key; Operaton candidate groups are derived as `<key>__L<n>`."""
    name: Text
    levels: list[Level] = Field(min_length=1)
    """Contiguous from 1 (L1 = most junior)."""


class Role(_Model):
    key: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
    """Operaton group `role__<key>`."""
    name: Text
    department: str | None = None
    """Display only: the department it sits in, if any."""


class Region(_Model):
    key: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9]{0,29}$")]
    """Operaton groups `<dept>__L<n>__r_<key>` (issue 256)."""
    name: Text


Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _timezone(v: str) -> str:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(v)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError(f"'{v}' is not an IANA timezone, e.g. Asia/Kolkata") from e
    return v


class Calendar(_Model):
    """Issue 257: the client's working week, for `count: working` SLAs and the dates people see.
    Holidays are data (`app.holidays`), not part of the workflow."""

    timezone: Annotated[str, AfterValidator(_timezone)] = "Asia/Kolkata"
    """IANA name: deadlines and the times people see are in it."""
    weekly_off: Annotated[list[Weekday], Field(max_length=6)] = ["sun"]
    """The days nobody works, e.g. ["sat", "sun"]."""
    region_field: str | None = None
    """With regions set: a `select` field whose option ids are the region keys; a regional
    holiday then moves only the deadlines of cases in that region. None: company-wide only."""


class Org(_Model):
    departments: list[Department] = Field(min_length=1)
    roles: list[Role] = []
    regions: list[Region] = []
    """Issue 256, opt-in: set only for region-wise groups (`region_from` approvers); none, and
    no region group, column or approver exists."""
    calendar: Calendar | None = None
    """Issue 257; unset: Asia/Kolkata, Sunday off."""


class DeptLevel(_Model):
    department: str
    level: LevelNo


# ── performers and rules ────────────────────────────────────────────────────


class LevelPerformer(_Model):
    department: str
    level: LevelNo
    or_above: bool = False
    """Higher levels of the same department may also do the task."""


class InitiatorPerformer(_Model):
    initiator: Literal[True]
    """The person who started the case."""


class FieldPerformer(_Model):
    from_field: str
    """A `user`-type field filled earlier in the case."""


class PeopleFromFieldPerformer(_Model):
    people_from_field: str
    """A `user` field with `multiple: true`: each person named in it may take the task (#250)."""


class RolePerformer(_Model):
    role: str
    """A role of org.roles: whoever holds it when the task is created."""


def _performer_tag(v: Any) -> str | None:
    keys = (
        set(v)
        if isinstance(v, dict)
        else set(type(v).model_fields)
        if isinstance(v, BaseModel)
        else set()
    )
    if "initiator" in keys:
        return "InitiatorPerformer"
    if "from_field" in keys:
        return "FieldPerformer"
    if "people_from_field" in keys:
        return "PeopleFromFieldPerformer"
    if "role" in keys:
        return "RolePerformer"
    if "department" in keys:
        return "LevelPerformer"
    return None


Performer = Annotated[
    Annotated[LevelPerformer, Tag("LevelPerformer")]
    | Annotated[InitiatorPerformer, Tag("InitiatorPerformer")]
    | Annotated[FieldPerformer, Tag("FieldPerformer")]
    | Annotated[PeopleFromFieldPerformer, Tag("PeopleFromFieldPerformer")]
    | Annotated[RolePerformer, Tag("RolePerformer")],
    Discriminator(
        _performer_tag,
        custom_error_type="performer",
        custom_error_message=(
            "performer must be {department, level[, or_above]}, {initiator: true} "
            "{from_field: <user field>}, {people_from_field: <user field>} or {role: <key>}"
        ),
    ),
]


PolicyPerformer = Annotated[
    Annotated[LevelPerformer, Tag("LevelPerformer")]
    | Annotated[RolePerformer, Tag("RolePerformer")],
    Discriminator(_performer_tag),
]
"""Who a flow policy names: a department level (with `or_above`) or a role's holders."""


ControlPerformer = Annotated[
    Annotated[LevelPerformer, Tag("LevelPerformer")]
    | Annotated[RolePerformer, Tag("RolePerformer")]
    | Annotated[InitiatorPerformer, Tag("InitiatorPerformer")],
    Discriminator(_performer_tag),
]
"""Who a case control names (issue 220): a department level (that level or above), a role's
holders, or whoever started the case."""


class WithdrawControl(_Model):
    who: list[ControlPerformer] = Field(min_length=1)
    reason_required: bool = False


class HoldControl(_Model):
    who: list[ControlPerformer] = Field(min_length=1)


class FlowControls(_Model):
    """What may be done to a running case besides its steps (issue 220); unset: nothing."""

    withdraw: WithdrawControl | None = None
    """Ends the case as `withdrawn`: every open task goes."""
    hold: HoldControl | None = None
    """Pauses the case (its tasks can't be done and its timers wait) until resumed."""


def _escalate_target_tag(v: Any) -> str | None:
    tag = _escalate_tag(v)
    return tag if tag in ("next_level", "DeptLevel", "RolePerformer") else None


ManualEscalateTo = Annotated[
    Annotated[Literal["next_level"], Tag("next_level")]
    | Annotated[DeptLevel, Tag("DeptLevel")]
    | Annotated[RolePerformer, Tag("RolePerformer")],
    Discriminator(
        _escalate_target_tag,
        custom_error_type="escalate_to",
        custom_error_message=('escalate to "next_level", {department, level} or {role: <key>}'),
    ),
]
"""Who a step may be escalated to by hand (issue 248): the level above the step's, a level of a
department (that level and above), or a role's holders."""


class ReassignPolicy(_Model):
    by: Literal["level_above", "same_or_above"] | list[PolicyPerformer] = "level_above"
    reason_required: bool = True


class InitiatorAtLeastRule(_Model):
    initiator_at_least: DeptLevel


# A rule is a typed `Condition` (#214, schema v2); the compiler is the only producer of the JUEL
# the engine runs. Ops per field type and what each means: `zm_schema.conditions`.
Op = Literal[
    "eq",
    "ne",
    "gt",
    "gte",
    "lt",
    "lte",
    "between",
    "is_set",
    "is_empty",
    "contains",
    "in",
    "not_in",
    "contains_any",
    "contains_all",
    "is_true",
    "is_false",
    "before",
    "after",
    "on_or_before",
    "on_or_after",
    "is_uploaded",
]
Number = StrictInt | Annotated[StrictFloat, AllowInfNan(False)]


EventPath = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*$", max_length=200)
]
"""A dot path into a JSON payload, e.g. `data.signed_on`; a number picks a list item."""
EventKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
"""One name in a JSON object."""
InputText = Annotated[StrictStr, StringConstraints(min_length=1, max_length=10000)]


class FieldRef(_Model):
    field: str
    """Compare with another field's value instead of a literal."""


class FieldCondition(_Model):
    field: str
    op: Op
    value: Number | StrictStr | list[Number] | list[StrictStr] | FieldRef | None = None
    """A literal, a list (`between`: [low, high]; `in`, `not_in`, `contains_any`,
    `contains_all`: option ids) or `{field}`; absent for the `is_*` ops."""


class AllOf(_Model):
    all: list["Condition"] = Field(min_length=1)


class AnyOf(_Model):
    any: list["Condition"] = Field(min_length=1)


class NotOf(_Model):
    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)

    not_: "Condition" = Field(alias="not")


class InitiatorInRule(_Model):
    initiator_in: str
    """A department key: the person who started the case is in it, at any level."""


class OutcomeRef(_Model):
    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)

    task: str
    is_: str = Field(alias="is")
    """One of the task's outcome ids, or a waiting start-case step's result: completed, rejected or
    withdrawn."""


class OutcomeRule(_Model):
    outcome: OutcomeRef


StageResult = Literal["completed", "rejected", "skipped"]


class StageRule(_Model):
    """A stage's result (#216): `completed`, `rejected` (an approval with `on_reject:
    end_stage`) or `skipped` (its `run_if` didn't hold). Only a later stage's `run_if` reads it."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)

    stage: str
    is_: StageResult = Field(alias="is")


class RuleOutputRule(_Model):
    """An output of a rule table (#228), as the table's `rule` step set it: `{rule, output, is}`."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)

    rule: str
    """The key of a `rules` table; a `rule` step for it runs before this point."""
    output: str
    is_: StrictBool | Number | StrictStr = Field(alias="is")


class LegacyRule(_Model):
    legacy: Annotated[str, StringConstraints(min_length=1)]
    """A schema v1 rule the migration couldn't type: JUEL the compiler passes through, so live
    releases keep working. A draft or Publish refuses it: the next release rewrites it."""


_CONDITION_TAGS = {
    "all": "AllOf",
    "any": "AnyOf",
    "not": "NotOf",
    "initiator_at_least": "InitiatorAtLeastRule",
    "initiator_in": "InitiatorInRule",
    "outcome": "OutcomeRule",
    "stage": "StageRule",
    "rule": "RuleOutputRule",
    "legacy": "LegacyRule",
    "field": "FieldCondition",
}


def _condition_tag(v: Any) -> str | None:
    if isinstance(v, BaseModel):
        return type(v).__name__
    if isinstance(v, dict):
        return next((tag for key, tag in _CONDITION_TAGS.items() if key in v), None)
    return None


Condition = Annotated[
    Annotated[FieldCondition, Tag("FieldCondition")]
    | Annotated[AllOf, Tag("AllOf")]
    | Annotated[AnyOf, Tag("AnyOf")]
    | Annotated[NotOf, Tag("NotOf")]
    | Annotated[InitiatorAtLeastRule, Tag("InitiatorAtLeastRule")]
    | Annotated[InitiatorInRule, Tag("InitiatorInRule")]
    | Annotated[OutcomeRule, Tag("OutcomeRule")]
    | Annotated[StageRule, Tag("StageRule")]
    | Annotated[RuleOutputRule, Tag("RuleOutputRule")]
    | Annotated[LegacyRule, Tag("LegacyRule")],
    Discriminator(
        _condition_tag,
        custom_error_type="condition",
        custom_error_message=(
            "a rule is {field, op, value?}, {all: [...]}, {any: [...]}, {not: ...}, "
            "{initiator_at_least: ...}, {initiator_in: ...}, {outcome: {task, is}}, "
            "{stage, is} or {rule, output, is}"
        ),
    ),
]
for _m in (AllOf, AnyOf, NotOf):
    _m.model_rebuild()

Rule = Condition


# ── priority (#250) ─────────────────────────────────────────────────────────

PriorityLevel = Literal["low", "normal", "high", "urgent"]
"""Operaton task priority 25, 50, 75 or 100."""
PRIORITY_VALUES: dict[str, int] = {"low": 25, "normal": 50, "high": 75, "urgent": 100}


class PriorityRule(_Model):
    when: Rule
    then: PriorityLevel
    otherwise: PriorityLevel = "normal"


# ── flows ───────────────────────────────────────────────────────────────────


class Outcome(_Model):
    id: Id
    label: Text
    to: str | None = None
    """A task id in the same stage, `@close` (close the case) or `@end`; default: next step."""
    comment_required: bool = False
    sets_status: Id | None = None
    """A key of the flow's `statuses`: choosing this outcome sets it (wins over the task's)."""


class Option(_Model):
    id: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    label: Text


# ── SLAs (#219) ─────────────────────────────────────────────────────────────

# Weeks, days, hours, minutes, seconds; no months or years, so a duration has a fixed length.
# `semantics.duration_seconds` is the one parser. The lookahead needs the `re` engine.
Duration = Annotated[
    str,
    StringConstraints(pattern=r"^P(?!$)(\d+W)?(\d+D)?(T(?=\d)(\d+H)?(\d+M)?(\d+S)?)?$"),
]


class _SlaModel(_Model):
    model_config = ConfigDict(regex_engine="python-re")


class DueField(_SlaModel):
    field: str
    """A `date` field: the task is due on that date."""


def _escalate_tag(v: Any) -> str | None:
    if v in ("next_level", "initiator", "holders_manager"):
        return v
    keys = (
        set(v)
        if isinstance(v, dict)
        else set(type(v).model_fields)
        if isinstance(v, BaseModel)
        else set()
    )
    if "role" in keys:
        return "RolePerformer"
    if "from_field" in keys:
        return "FieldPerformer"
    if "department" in keys:
        return "DeptLevel"
    return None


EscalateTo = Annotated[
    Annotated[Literal["next_level"], Tag("next_level")]
    | Annotated[Literal["initiator"], Tag("initiator")]
    | Annotated[Literal["holders_manager"], Tag("holders_manager")]
    | Annotated[DeptLevel, Tag("DeptLevel")]
    | Annotated[RolePerformer, Tag("RolePerformer")]
    | Annotated[FieldPerformer, Tag("FieldPerformer")],
    Discriminator(
        _escalate_tag,
        custom_error_type="escalate_to",
        custom_error_message=(
            'escalate to "next_level", "initiator", "holders_manager", {department, level}, '
            "{role: <key>} or {from_field: <user field>}"
        ),
    ),
]


class Escalation(_SlaModel):
    after: Duration
    """Time since the task was created."""
    to: EscalateTo
    """`next_level`: the level above the performer's (each chain link's, for an approval).
    `holders_manager` (issue 256): the reporting manager of whoever holds the task then, added by
    the worker."""
    action: Literal["add", "reassign"] = "add"
    """`add`: the target may also do the task. `reassign`: only the target may."""


class Breach(_SlaModel):
    after: Duration
    do: Literal["approve", "reject", "send_back", "close_case"]
    """On a task only `close_case`; on an approval, the outcome it takes."""


class Sla(_SlaModel):
    due: Duration | DueField | None = None
    """A duration from the task's creation, or a date field."""
    remind: list[Duration] = []
    """Due-soon reminders: how long before `due` the worker sends each."""
    escalate: list[Escalation] = []
    on_breach: Breach | None = None
    count: Literal["calendar", "working"] = "calendar"
    """Issue 257: `working` counts days on the client's working days (`org.calendar`, holidays
    skipped) and is set by the worker; `calendar` counts every hour, as the engine does."""


class ApprovalStatuses(_Model):
    """Each a key of the flow's `statuses` (#231)."""

    approved: Id | None = None
    """Set by the last approval of the chain."""
    rejected: Id | None = None
    sent_back: Id | None = None


# ── approval policies (#217) ────────────────────────────────────────────────


class RelativeApprover(_Model):
    relative: Literal["initiator"]
    up: Annotated[int, Field(ge=1, le=9)]
    """Levels above the initiator's, in the flow's starting department (#217)."""


class FieldApprover(_Model):
    from_field: str
    """A `user`-type field filled by the approved task or earlier."""


class ManagerApprover(_Model):
    manager_of: str
    """Issue 256: whose reporting manager approves, the initiator's or a `user` field's person."""
    up: Literal[1, 2] = 1
    """1: their manager; 2: their manager's manager."""
    fallback: DeptLevel | None = None
    """Who gets the step when there's no such manager; null: the start or submit is refused."""


class RegionApprover(_Model):
    department: str
    level: LevelNo
    region_from: str
    """Issue 256: a `select` field whose option ids are the `org.regions` keys; the step goes to
    `<dept>__L<n>__r_<region>`, that level's members in the case's region."""


class RuleApprover(_Model):
    rule: str
    """A `rules` table whose `rule` step runs before the approval (#228)."""
    output: str
    """Its `group` output: the candidate group, e.g. `finance__L3`, the step goes to."""


def _approver_tag(v: Any) -> str | None:
    keys = (
        set(v)
        if isinstance(v, dict)
        else set(type(v).model_fields)
        if isinstance(v, BaseModel)
        else set()
    )
    if "relative" in keys:
        return "RelativeApprover"
    if "manager_of" in keys:
        return "ManagerApprover"
    if "region_from" in keys:
        return "RegionApprover"
    if "from_field" in keys:
        return "FieldApprover"
    if "rule" in keys:
        return "RuleApprover"
    if "department" in keys:
        return "DeptLevel"
    return None


Approver = Annotated[
    Annotated[DeptLevel, Tag("DeptLevel")]
    | Annotated[RelativeApprover, Tag("RelativeApprover")]
    | Annotated[FieldApprover, Tag("FieldApprover")]
    | Annotated[RuleApprover, Tag("RuleApprover")]
    | Annotated[ManagerApprover, Tag("ManagerApprover")]
    | Annotated[RegionApprover, Tag("RegionApprover")],
    Discriminator(
        _approver_tag,
        custom_error_type="approver",
        custom_error_message=(
            "approver must be {department, level}, {relative: initiator, up}, {from_field}, "
            "{rule, output}, {manager_of, up, fallback} or {department, level, region_from}"
        ),
    ),
]


class ApprovalStep(_Model):
    approver: Approver
    when: Condition | None = None
    """The step runs only when this holds (#217); null: always."""
    mode: Literal["one", "all", "at_least"] = "one"
    """Issue 218. `one`: one person of the approver's group decides. `all`: `of` people of the
    group each decide, and all must approve; `at_least`: `k` approvals of `of` are enough. Each
    is a different person; a reject or a send-back by any one of them ends the step."""
    of: Annotated[int, Field(ge=2, le=20)] | None = None
    """`all` and `at_least`: how many people decide."""
    k: Annotated[int, Field(ge=1, le=20)] | None = None
    """`at_least`: how many approvals are enough, at most `of`."""


class RejectTo(_Model):
    to: str
    """A task of the same stage: a reject sends the case back there to rework (#216)."""


class Approval(_Model):
    chain: list[ApprovalStep] = Field(min_length=1)
    """Approvers in order; each can approve, reject (if allowed) or send back."""
    allow_self: bool = False
    """Whoever submitted the task may approve it too (#217); off: separation of duties."""
    send_back_to: str | list[str] | None = None
    """Where Send back goes: a task of the stage (default: the approved task itself), or several
    (#52, S3-D6), each a choice the approver makes (outcome `send_back__<task>`)."""
    allow_reject: bool = True
    reject_reasons: list[Option] = []
    """Reasons an approver picks one of when rejecting (with a comment); none: just the comment."""
    on_reject: Literal["close_case", "end_stage"] | RejectTo = "close_case"
    """What a reject does (#216): `close_case` ends the whole case; `end_stage` ends this stage
    with the result `rejected` (later stages decide with `run_if`); `{to: <task>}` sends it back
    to a task of the stage."""
    sla: Sla | None = None
    """Applies to every approval step of the chain (#219)."""
    sets_status: ApprovalStatuses | None = None


class Route(_Model):
    when: Rule
    to: str
    label: Text


class Task(_Model):
    id: Id
    name: Text
    performer: Performer
    form: str | None = None
    show: list[str] = []
    """Read-only fields from earlier steps shown on this task."""
    outcomes: list[Outcome] = []
    approval: Approval | None = None
    skip_if: Rule | None = None
    route: list[Route] = []
    sla: Sla | None = None
    """Due date, reminders, escalation and breach of the performer's step (#219)."""
    priority: PriorityLevel | PriorityRule | None = None
    """None: Operaton's default, 50 (#250)."""
    delegable: bool = True
    """False: nobody may ask a colleague to help with this step (#232)."""
    sets_status: Id | None = None
    """A key of the flow's `statuses`: the case shows it once the task completes (#231)."""


class Parallel(_Model):
    """Lanes that run at once; the stage goes on once every lane is done (#215)."""

    key: Id
    lanes: list[Annotated[list["StageItem"], Field(min_length=1)]] = Field(min_length=2)
    """Each lane is a sequence of steps, blocks included."""


class Branch(_Model):
    label: Text
    when: Condition
    steps: list["StageItem"] = Field(min_length=1)


class Decision(_Model):
    """A choice among branches (#215). `first`: the first branch whose rule holds, else
    `otherwise`; `all`: every branch whose rule holds, at once, else `otherwise`. An empty
    `otherwise` goes on with the next step."""

    key: Id
    name: Text
    mode: Literal["first", "all"] = "first"
    branches: list[Branch] = Field(min_length=1)
    otherwise: list["StageItem"] = []


class StartCase(_Model):
    flow: str
    """The key of the flow whose case this step opens."""
    map: dict[str, str] = {}
    """Child start-form field <- field of this case filled before the step."""
    wait: bool = False
    """True: the stage waits until the opened case ends, then routes on `<step>_result`."""


class TimeoutTo(_Model):
    to: str
    """A step of the same stage the case goes to instead."""


class WaitFor(_SlaModel):
    until: str | None = None
    """A `date` field filled before the step: the stage goes on on that date."""
    after: Duration | None = None
    """How long the stage waits, from when it reaches the step."""
    event: Id | None = None
    """A key of `events` (issue 244): the stage waits until that event arrives for the case."""
    timeout: Duration | None = None
    """With `event`: how long to wait for it, from reaching the step; then `on_timeout`."""
    on_timeout: Literal["remind", "close_case"] | TimeoutTo | None = None
    """With `timeout`: `remind` opens a follow-up task for the stage's department, then waits
    again; `close_case` closes the case; `{to}` goes to that step."""

    @model_validator(mode="after")
    def _exactly_one(self) -> "WaitFor":
        if sum(x is not None for x in (self.until, self.after, self.event)) != 1:
            raise ValueError("a wait needs exactly one of `until`, `after` and `event`")
        if self.event is None and (self.timeout is not None or self.on_timeout is not None):
            raise ValueError("`timeout` and `on_timeout` go with `event` only")
        if (self.timeout is None) != (self.on_timeout is None):
            raise ValueError("`timeout` and `on_timeout` go together")
        return self


class WaitStep(_Model):
    """A step with no performer: the stage waits until a date, for a while (issue 220), or for an
    event from outside (issue 244)."""

    id: Id
    name: Text
    wait: WaitFor


class StartCaseStep(_Model):
    """A step with no performer: the worker opens a case of another flow (#223)."""

    id: Id
    name: Text
    start_case: StartCase


class Integration(_Model):
    connector: Literal["http_post", "email", "pdf_letter"]
    """Which built-in connector runs the step (`zm_schema.connectors` describes each)."""
    connection: Id | None = None
    """`http_post` only: the name of the client's endpoint, e.g. `erp`. The owner sets its URL and
    secret in the console under this name; the workflow never holds them."""
    inputs: dict[EventKey, FieldRef | StrictBool | Number | InputText] = Field(min_length=1)
    """What the connector gets: param <- a field filled before the step, or a literal, in whose
    text `{{field}}` puts that field's value."""
    outputs: dict[EventPath, str] = {}
    """What it gives back: result -> the field it fills."""
    on_error: TimeoutTo | None = None
    """Where the case goes when the other side refuses the data (e.g. an invalid GSTIN), so a
    person can correct it. Null: the step waits under "Needs attention"."""


class IntegrationStep(_Model):
    """A step with no performer: the worker runs a connector (#245)."""

    id: Id
    name: Text
    integration: Integration


# ── rule tables (#228) ──────────────────────────────────────────────────────

RuleCellOp = Literal[
    "any", "eq", "ne", "gt", "gte", "lt", "lte", "between", "in", "not_in", "is_true", "is_false"
]
RuleValue = StrictBool | Number | StrictStr


class RuleCell(_Model):
    """A test of one input: a #214 op (which ones suit which field type:
    `zm_schema.rules.CELL_OPS`) or `any`; never free FEEL."""

    op: RuleCellOp = "any"
    value: Number | StrictStr | list[Number] | list[StrictStr] | None = None
    """As a condition's: absent for `any` and the `is_*` ops."""


class RuleOutput(_Model):
    key: Id
    type: Literal["text", "number", "yes_no", "select", "group"]
    """`group`: an Operaton candidate group (`<dept>__L<n>` or `role__<key>`), for an approver."""
    options: list[Option] | None = None
    """select: the values a row may give."""


class RuleRow(_Model):
    when: list[RuleCell]
    """One cell per input, in the table's input order."""
    then: dict[str, RuleValue]
    """Every output's value."""


class RuleTable(_Model):
    """A decision table (#228): compiled to DMN and deployed with the release; a `rule` step
    looks a case up in it and sets `<key>__<output>` for each output."""

    name: Text
    inputs: list[str] = Field(min_length=1)
    """Field keys, filled before every `rule` step of the table."""
    outputs: list[RuleOutput] = Field(min_length=1)
    hit: Literal["first", "unique"] = "first"
    """`first`: the first row that matches wins. `unique`: rows may not overlap."""
    rows: list[RuleRow] = Field(min_length=1)


class RuleStep(_Model):
    """A step with no performer: the engine looks the case up in a rule table (#228)."""

    id: Id
    name: Text
    rule: str
    """The key of a `rules` table."""


class ForEachBlock(_Model):
    """The steps once per item of a list (issue 218); the stage goes on once each item's steps
    are done, or once `until` holds. Its steps can't jump out of the block."""

    key: Id
    for_each: str
    """A multi_select (its picked options), checklist (its ticked items) or line_items (its rows)
    field filled before the block."""
    steps: list["StageItem"] = Field(min_length=1)
    order: Literal["parallel", "sequential"] = "parallel"
    """`parallel`: every item at once. `sequential` (issue 262): one item at a time, in the
    order `blocks.for_each_items` lists them, the next once the one before is done."""
    until: Condition | None = None
    """Issue 262, sequential only: checked after each item is done, over what the block's steps
    fill or decide; once it holds, no further item starts and the stage goes on. Each item
    starts the fields it reads that the block fills as empty."""


def _stage_item_tag(v: Any) -> str:
    if isinstance(v, dict):
        if "lanes" in v:
            return "Parallel"
        if "branches" in v:
            return "Decision"
        if "for_each" in v:
            return "ForEachBlock"
        if "wait" in v:
            return "WaitStep"
        if "integration" in v:
            return "IntegrationStep"
        if "rule" in v:
            return "RuleStep"
        return "StartCaseStep" if "start_case" in v else "Task"
    return type(v).__name__


StageItem = Annotated[
    Annotated[Task, Tag("Task")]
    | Annotated[Parallel, Tag("Parallel")]
    | Annotated[Decision, Tag("Decision")]
    | Annotated[StartCaseStep, Tag("StartCaseStep")]
    | Annotated[ForEachBlock, Tag("ForEachBlock")]
    | Annotated[WaitStep, Tag("WaitStep")]
    | Annotated[IntegrationStep, Tag("IntegrationStep")]
    | Annotated[RuleStep, Tag("RuleStep")],
    Discriminator(_stage_item_tag),
]
for _m in (Parallel, Branch, Decision, ForEachBlock):
    _m.model_rebuild()


def _recipient_tag(v: Any) -> str | None:
    if v in ("performer", "initiator"):
        return v
    keys = (
        set(v)
        if isinstance(v, dict)
        else set(type(v).model_fields)
        if isinstance(v, BaseModel)
        else set()
    )
    if "role" in keys:
        return "RolePerformer"
    if "from_field" in keys:
        return "FieldPerformer"
    if "department" in keys:
        return "DeptLevel"
    return None


Recipient = Annotated[
    Annotated[Literal["performer"], Tag("performer")]
    | Annotated[Literal["initiator"], Tag("initiator")]
    | Annotated[DeptLevel, Tag("DeptLevel")]
    | Annotated[RolePerformer, Tag("RolePerformer")]
    | Annotated[FieldPerformer, Tag("FieldPerformer")],
    Discriminator(
        _recipient_tag,
        custom_error_type="recipient",
        custom_error_message=(
            'notify "performer", "initiator", {department, level}, {role: <key>} '
            "or {from_field: <user field>}"
        ),
    ),
]


class WatchNotice(_Model):
    to: Recipient
    channel: Literal["email", "in_app"]


class WatchThen(_Model):
    """What a watch does when its rule starts to hold: exactly one of these."""

    add_step: Task | None = None
    """A step that opens at once beside the stage's own (its stage waits for it too). A stage's
    watch only; its outcomes and routes stay within it (no `to` a task, no `@end`)."""
    notify: list[WatchNotice] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _one(self) -> "WatchThen":
        if (self.add_step is None) == (self.notify is None):
            raise ValueError("a watch does exactly one thing: add_step or notify")
        return self


class Watch(_Model):
    """React when a value changes mid-stage (issue 249): when `when` starts to hold while a stage
    runs, do `then`. Compiled as a non-interrupting conditional event subprocess of the stage's
    process (a flow's watch: of each stage whose forms fill a field it reads)."""

    key: Id
    when: Condition
    """Fields only: no outcome, stage or initiator rule."""
    then: WatchThen
    repeat: bool = False
    """Fire each time a write leaves the rule holding, not once per case; needs a `when` that
    reads one field."""


class StageStatuses(_Model):
    """Each a key of the flow's `statuses` (#231)."""

    start: Id | None = None
    end: Id | None = None


StageIcon = Literal[
    "badge-check",
    "banknote",
    "building-2",
    "calendar",
    "camera",
    "clipboard-check",
    "file-check",
    "file-signature",
    "file-text",
    "flag",
    "gavel",
    "hammer",
    "handshake",
    "hard-hat",
    "key",
    "landmark",
    "mail",
    "map-pin",
    "package",
    "paint-roller",
    "palette",
    "pen-tool",
    "phone",
    "rocket",
    "ruler",
    "scale",
    "search",
    "shield-check",
    "store",
    "truck",
    "users",
    "wrench",
]
"""The Lucide icons a stage may show (S3-40): the case cards' stage strip draws them."""


class Stage(_Model):
    key: Id
    name: Text
    short: Annotated[str, StringConstraints(min_length=1, max_length=12)] | None = None
    """A short name for tight places (S3-40), e.g. "LOI", "CA CODE"; null: the name."""
    icon: StageIcon | None = None
    """The stage's icon (S3-40), a Lucide name; null: a generic one."""
    department: str
    after: list[str] = []
    """Stage keys of the same flow that must finish first; several = parallel join."""
    tasks: list[StageItem] = Field(min_length=1)
    sla_days: Annotated[int, Field(ge=1)] | None = None
    """Days a case may spend in this stage; longer shows it as overdue (S2-29)."""
    run_if: Condition | None = None
    """The stage runs only when this holds (#216); else it is skipped (result `skipped`) and its
    successors go on. Null: always."""
    sets_status: StageStatuses | None = None
    watch: list[Watch] = []
    """Watch rules while this stage runs (issue 249)."""
    cleanup: list[Task] = []
    """Steps that undo this stage's work if the case closes (or is withdrawn) after the stage
    finished, e.g. refund a deposit (issue 247). Each stage's steps run in order; the cleanup of
    every finished stage opens at the same time, and the case ends once all are done. A stage
    still running at the close gets none; a stage an `end_stage` reject ended did finish, so it
    gets its cleanup; a stage that ran twice (moved back) gets it twice. A flow's own stages
    only, and a cleanup step can't close the case or end a stage."""


class Subflow(_Model):
    """A set of stages several flows use (S3-54); one process, called by each user."""

    name: Text
    stages: list[Stage] = Field(min_length=1)
    """Their `after` names stages of this sub-flow only."""


class SubflowUse(_Model):
    use: str
    """The key of a `subflows` entry."""
    key: Id
    """What the flow's other stages put in `after`; also its call activity's name."""
    after: list[str] = []
    """Stage keys of the flow that must finish before the sub-flow starts."""


def _stage_entry_tag(v: Any) -> str:
    if isinstance(v, dict):
        return "SubflowUse" if "use" in v else "Stage"
    return type(v).__name__


StageEntry = Annotated[
    Annotated[Stage, Tag("Stage")] | Annotated[SubflowUse, Tag("SubflowUse")],
    Discriminator(_stage_entry_tag),
]


class CaseCode(_Model):
    pattern: Annotated[str, StringConstraints(pattern=r"\{seq:[1-9]\}")]
    """e.g. `MX-{seq:4}`; must contain `{seq:N}`."""


class Start(_Model):
    performers: list[Performer] = Field(min_length=1)
    form: str


class ForEach(_Model):
    flow: str
    """The flow whose cases each get one scheduled case."""
    status: Literal["completed", "open", "any"] = "completed"
    """Which of them: ended well, still running, or every one."""


class Schedule(_Model):
    """Start a case of the flow every period (issue 246), by the system user."""

    every: str
    """`P<n>Y|M|W|D`, one unit, positive, e.g. `P3M`."""
    starts: date | None = None
    """The cycles' anchor; unset, 2000-01-01 (calendar-aligned). A future date runs nothing."""
    for_each: ForEach | None = None
    """One case per matching case of that flow, instead of one case per cycle."""
    copy_fields: list[str] = []
    """With `for_each`: fields copied from that case, under the same ids."""


class StatusDef(_Model):
    key: Id
    label: Text
    """What the case header and the case table show."""


NotifyOn = str
"""One of `task_assigned`, `approved`, `rejected`, `sent_back`, `stage_completed`, `case_completed`,
`case_withdrawn`, `due_soon`, `escalated` or `status_changed:<key>` (checked in semantics)."""


class NotifyRule(_Model):
    on: NotifyOn
    to: Recipient
    channel: Literal["email", "in_app"]


class Broadcast(_Model):
    """A step sent to many running cases at once (issue 248), e.g. "Re-check FSSAI" on every open
    due diligence. Compiled as a non-interrupting message event subprocess of each listed stage's
    process; the step opens in each case that is in one of those stages when it is sent."""

    key: Id
    label: Text
    """What the console and the client admin see, e.g. "Re-check FSSAI"."""
    stages: list[str] = Field(min_length=1)
    """Keys of the flow's own stages (not a sub-flow's) the step opens in."""
    step: Task
    """Done by a department level or a role; no approval, routes, skip rule or jump."""


class Flow(_Model):
    key: Id
    name: Text
    case_label: Text
    """What one case is called, e.g. "Site"."""
    case_code: CaseCode
    start: Start
    stages: list[StageEntry] = Field(min_length=1)
    repair_by: list[LevelPerformer] | None = None
    """Who may repair a case of this flow (move it to a stage, skip a stage, reopen it, #243): a
    user in the department of an entry at its level or above. Unset: the top level of the
    `management` department; without that department, only platform owners."""
    reassign: ReassignPolicy | None = None
    """Who may reassign or delegate this flow's steps (#232). Unset: `level_above`."""
    correct_by: list[PolicyPerformer] | None = None
    """Who may correct a submitted value (#260). Unset: client admins only."""
    schedule: Schedule | None = None
    """Cases of this flow start by themselves, every period (issue 246)."""
    statuses: list[StatusDef] = []
    """The business statuses a case of this flow passes through, set by `sets_status` (#231)."""
    controls: FlowControls | None = None
    """Withdraw and hold a running case (issue 220). Unset: neither."""
    notify: list[NotifyRule] | None = None
    """Who hears about what (#231). Unset: the defaults (task assigned to its performer in the
    app, approved and rejected to the initiator by email, escalated to its targets in the app);
    `[]`: nobody."""
    watch: list[Watch] = []
    """Watch rules over the whole flow (issue 249): each runs in the stages that can change a
    field it reads. Notify only: a step needs a stage's watch."""
    escalate_to: list[ManualEscalateTo] | None = Field(default=None, min_length=1)
    """Who a person may escalate an open step of this flow to, by hand (issue 248): the step
    stays open and the target gets an "Escalation" task with the reason. Unset: steps can't be
    escalated by hand (and the flow's stage processes compile without the escalation event)."""
    broadcasts: list[Broadcast] = []
    """Steps the console or a client admin may send to many running cases at once (issue 248)."""


# ── fields and forms ────────────────────────────────────────────────────────


class DocumentRule(_Model):
    accept: list[Annotated[str, StringConstraints(min_length=1)]] = Field(min_length=1)
    """Allowed file extensions, e.g. `["pdf", "jpg"]`."""
    max_mb: Annotated[int, Field(ge=1, le=100)] = 25
    keep_versions: bool = False
    min_files: Annotated[int, Field(ge=1, le=50)] | None = None
    """At least this many files (#221). Either count makes the value a list of files, unless
    `max_files` is 1."""
    max_files: Annotated[int, Field(ge=1, le=50)] | None = None
    """At most this many files (#221)."""


DateBound = Annotated[str, StringConstraints(pattern=r"^(today|[+-]?P\d{1,4}[DWMY])$")] | FieldRef
"""`today`, an offset from today (`P30D`, `-P1Y`: days, weeks, months or years) or `{field}`, a
date field of the same form."""


class FieldValidate(_Model):
    """Checks on a value (#221), in the form and, authoritatively, in the API."""

    min: Number | None = None
    """number, currency, percent: the least value."""
    max: Number | None = None
    min_length: Annotated[int, Field(ge=0, le=10000)] | None = None
    """text, textarea: the fewest characters."""
    max_length: Annotated[int, Field(ge=1, le=10000)] | None = None
    pattern: Annotated[str, StringConstraints(min_length=1, max_length=200)] | None = None
    """text: a regular expression the whole value matches, e.g. `[0-9]{2}[A-Z]{5}[0-9]{4}`; no
    look-arounds, back-references or nested repeats (RE2-safe)."""
    min_date: DateBound | None = None
    """date: the earliest day."""
    max_date: DateBound | None = None
    message: Text | None = None
    """What a value that fails `pattern` is told, e.g. "Enter a 15-character GSTIN"."""


class PickFrom(_Model):
    """Who a `user` field may pick (#221): members of `department` at `level` (or above)."""

    department: str
    level: LevelNo = 1
    or_above: bool = True


# ── data lists and lookups (S3-56) ──────────────────────────────────────────

ListColumnType = Literal["text", "number", "currency", "date", "select", "yes_no", "user"]


class ListColumn(_Model):
    key: Id
    label: Text
    type: ListColumnType = "text"


class DataList(_Model):
    """Master data the client keeps (S3-56): its columns are config here, its rows are data in
    `app.list_rows`, edited by the client admin on the Lists page, so a new row needs no publish."""

    key: Id
    label: Text
    columns: list[ListColumn] = Field(min_length=1)


class ListSource(_Model):
    list: str
    """A `lists` key: the pick is one of its active rows."""


CaseState = Literal["open", "completed", "closed", "withdrawn"]
"""A case's state as its `case_status` says, as the cases list reads it (S3-56 review): `open`
while it runs (on hold too), `completed` once its last stage is done, `closed` when a stage or an
approval closed it (`@close`, a rejection), `withdrawn` when its initiator withdrew it (its own
state, as on the cases list: a lookup to onboarded vendors asks for `completed` only)."""


class FlowSource(_Model):
    flow: str
    """A flow key: the pick is one of its cases."""
    status: list[CaseState] = Field(default=["open", "completed"], min_length=1)
    """The states a picked case may be in (`CaseState`); open and completed by default."""
    where: Condition | None = None
    """Only cases whose values pass this (the source flow's fields)."""


class Fill(_Model):
    from_: str = Field(alias="from")
    """A column of the list, or a field of the flow (`code` for the case code)."""
    to: str
    """A field of this form: the picked record's value is copied into it at submit."""


class OptionsFrom(_Model):
    """A `select` or `multi_select` whose options are a list's active rows (S3-56): they change
    with the list, with no publish."""

    list: str
    label: str
    """The column each option shows; it is also what the field stores (a snapshot, as a fixed
    option's id), and the API checks it against the list's active rows at submit."""


class FieldDef(_Model):
    type: FieldType
    label: Text
    required: bool = False
    options: list[Option] | None = None
    document: DocumentRule | None = None
    template_rows: list[Text] = []
    """line_items: the rows' labels a new list starts with (amounts left blank), #53."""
    seed_from: str | None = None
    """line_items: an earlier line_items field whose rows (labels and amounts) a new list starts
    with, when the case has it; else `template_rows`."""
    formula: Annotated[str, StringConstraints(min_length=1, max_length=500)] | None = None
    """computed: arithmetic over this form's number, currency, percent and computed fields and
    `sum(<line_items field>)` or `count(<line_items field>)` (zm_schema.formula); the API computes
    it on start and submit."""
    since: Annotated[int, Field(ge=1)] | None = None
    """Release version that added the field (additive versioning, S2-25); publish sets it."""
    required_from_version: Annotated[int, Field(ge=1)] | None = None
    """Release version from which the field is required; publish sets it. Sites started on an
    older release keep its forms (S2-25)."""
    hidden: bool = False
    """Hidden from new forms; stored values are kept."""
    validate_: FieldValidate | None = Field(default=None, alias="validate")
    visible_if: Condition | None = None
    """Shown only when this holds over the form's values (#221); hidden, it is never required
    and its value is cleared on submit."""
    required_if: Condition | None = None
    """Required when this holds over the form's values (#221)."""
    pick_from: PickFrom | None = None
    """user: who may be picked; unset, the department of the step it assigns, else anyone."""
    multiple: bool = False
    """user: several people (a list of user ids), for a `people_from_field` performer (#250)."""
    help: HelpText | None = None
    """Guidance shown under the field's input; an `info` field's body (S3-55). Light formatting:
    paragraphs (a blank line), `**bold**`, `[links](https://...)` and `- ` bullets."""
    source: ListSource | FlowSource | None = None
    """lookup: where the pick comes from, a list's rows or a flow's cases (S3-56)."""
    show: list[str] = []
    """lookup: the picker's columns (list columns or flow fields, `code` for the case code); the
    first is the pick's label."""
    fills: list[Fill] = []
    """lookup: values copied from the picked record into this form's fields at submit: a
    snapshot, so the case keeps what it was decided with."""
    allow_self: bool = False
    """lookup: may pick a case of the flow the field is used in."""
    options_from: OptionsFrom | None = None
    """select, multi_select: options from a list's active rows instead of `options` (S3-56)."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)


class Cell(_Model):
    field: str
    span: Annotated[int, Field(ge=1, le=12)] = 12


class Section(_Model):
    key: Id
    title: Text
    hidden_below_level: DeptLevel | None = None
    visible_to: Audience | None = Field(default=None, min_length=1)
    """Who sees the section (#56): `"<dept>"`, `"<dept>:<n>"` (level n or above) or `"*"`;
    absent = everyone. Its fields drop out of the form and the case's values for anyone else."""
    rows: list[list[Cell]] = Field(min_length=1)
    visible_if: Condition | None = None
    """The section shows only when this holds over the form's values (#221)."""
    required_if: Condition | None = None
    """Every field of the section is required when this holds (#221)."""


class Form(_Model):
    sections: list[Section] = Field(min_length=1)


# ── apps (UI arrangement) and KPIs ──────────────────────────────────────────


class BlockRef(_Model):
    block: Annotated[str, StringConstraints(min_length=1)]
    props: dict[str, Any] = {}


class NavItem(_Model):
    page: str
    label: Text
    visible_to: Audience = Field(min_length=1)
    """`"<dept>"` (any level), `"<dept>:<n>"` (level n or above), or `"*"` for everyone (#56)."""


class Page(_Model):
    key: Id
    layout: Annotated[str, StringConstraints(min_length=1)]
    department: str | None = None
    flow: str | None = None
    """Required for the `case` layout."""
    visible_to: Audience | None = Field(default=None, min_length=1)
    """Who may open the page (#56), as a nav item's; absent = whoever its nav items show to."""
    regions: dict[str, list[BlockRef]] = {}


AssetKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}\.(svg|png|webp)$")]
"""A brand asset's name in the client's bucket, under `brand/` (S3-39): never a URL."""
ImageKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")]

BRAND_IMAGES = 12
FILLER_SEEDS = 6


class Focal(_Model):
    """The point a crop keeps in view, as fractions of the width and height from the top left."""

    x: Annotated[float, Field(ge=0, le=1)]
    y: Annotated[float, Field(ge=0, le=1)]


class BrandImage(_Model):
    key: ImageKey
    """What a block's `image` prop names; stored as `<key>-1600.webp` and `<key>-800.webp`."""
    alt: Text
    """Required: what a screen reader says for the image."""
    focal: Focal | None = None
    """Absent: the centre."""


class Brand(_Model):
    """The client's logo, square mark and photos (S3-39), each a key in its bucket."""

    logo: AssetKey | None = None
    """Absent: the generated mark (the client's initials on a pattern seeded by its slug)."""
    mark: AssetKey | None = None
    """The square mark for the collapsed sidebar and the favicon; absent: the generated one."""
    images: list[BrandImage] = Field(default=[], max_length=BRAND_IMAGES)
    filler_seed: Annotated[int, Field(ge=0, lt=FILLER_SEEDS)] = 0
    """Which of the generated mark's patterns the owner kept."""


class Apps(_Model):
    theme: Annotated[str, StringConstraints(min_length=1)] = "quartz"
    """Theme preset key (D19)."""
    accent: str | None = None
    nav: list[NavItem] = []
    pages: list[Page] = []
    brand: Brand = Brand()


KpiScope = Literal["viewer", "client"]
"""Over whose cases a KPI is counted (S3-41): `viewer`, the cases the person may see (their
level's scope, as their case list); `client`, every case of the client."""

KpiScopeSetting = Literal["viewer", "client", "switchable"]
"""The client's KPI scope (S3-41): `viewer` or `client` for everyone, or `switchable`: each
person picks Mine (`viewer`), Department (the cases that reached their departments) or All."""


class Kpi(_Model):
    """A number the client app shows (blueprint §12), computed in the client's database from
    stage milestones: never SQL. `count`: cases reaching `to` (its first completed run) in the
    period; `duration`: days from `from` starting to `to` completing, per case reaching `to`;
    `open`: cases still running at the period's end; `overdue`: of those, cases longer in an
    open stage than its `sla_days`; `stage_duration`: days a stage run takes, overall and per
    stage."""

    key: Id
    label: Text
    type: Literal["duration", "count", "open", "overdue", "stage_duration"]
    from_: str | None = Field(default=None, alias="from")
    """Stage key the measurement starts at (`duration` only)."""
    to: str | None = None
    """Stage key the measurement ends at (`count`, `duration`)."""
    flow: str | None = None
    """Only this flow's cases; null: every flow's."""
    per: Literal["month", "week"] | None = None
    """A series of one point per month or week over the range; null: the value only."""
    compare: Literal["previous_period"] | None = None
    """Also the value over the range just before (the tile's delta)."""
    stat: Literal["median", "mean"] = "median"
    """How durations are summed up."""
    visible_to: Audience | None = Field(default=None, min_length=1)
    """Who gets the KPI, as a nav item's (S3-41); absent: every user."""
    scope: KpiScope | None = None
    """Over whose cases, for this KPI only, whatever the person picks; absent: the document's
    `kpi_scope`."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)


class DateRule(_Model):
    """When a case's date field falls due, start a case of another flow (issue 246)."""

    key: Id
    flow: str
    """The flow whose cases the rule watches."""
    field: str
    """A `date` field filled in `flow`; its latest value plus `offset` is the due date."""
    offset: str = "P0D"
    """`[-]P<n>Y|M|W|D`, e.g. `-P30D` for 30 days before."""
    start_flow: str
    copy_fields: list[str] = []
    """Fields copied from the source case, under the same ids."""
    link: bool = True
    """Show the new case as started from the source case."""


class EventSet(_Model):
    from_: EventPath = Field(alias="from")
    """Where the value is in the payload."""
    field: str
    """The field it fills, checked against the field's type."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)


class EventDef(_Model):
    """Something another system tells the platform about a case (issue 244), by webhook
    (`POST /hooks/{client}/{key}`) or by hand ("Mark received"); a wait step can wait for it."""

    key: Id
    label: Text
    """What people see, e.g. "Vendor signed"."""
    case_code_from: EventPath
    """Where the case code is in the payload."""
    sets: list[EventSet] = []
    """Values it fills, saved as a submission by the system user."""


# ── document ────────────────────────────────────────────────────────────────


class WorkflowV1(_Model):
    """One client's `workflow.json` (the class keeps its v1 name; documents are schema v2)."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, title="WorkflowV1")

    schema_version: Literal[4]
    org: Org
    flows: list[Flow] = Field(min_length=1)
    subflows: dict[Id, Subflow] = {}
    fields: dict[str, FieldDef] = {}
    forms: dict[str, Form] = {}
    apps: Apps = Apps()
    kpis: list[Kpi] = []
    kpi_scope: KpiScopeSetting | None = None
    """Over whose cases the client's KPIs are counted (S3-41); absent: `viewer`. A KPI's own
    `scope` wins."""
    date_rules: list[DateRule] = []
    lists: list[DataList] = []
    """Master data lists (S3-56): their columns; their rows are the client's data."""
    rules: dict[Id, RuleTable] = {}
    """Rule tables (#228): matrices such as region × category × amount → approver level."""
    events: list[EventDef] = []
    """Events from outside (issue 244): webhooks a wait step can wait for."""

    @model_validator(mode="after")
    def _semantics(self, info: ValidationInfo) -> "WorkflowV1":
        if isinstance(info.context, dict) and info.context.get("structural_only"):
            return self
        from zm_schema.semantics import semantic_errors

        rules = not isinstance(info.context, dict) or info.context.get("rules", True)
        errors = semantic_errors(self, rules=rules)
        if errors:
            raise ValueError("; ".join(f"{e.path}: {e.message}" for e in errors))
        return self
