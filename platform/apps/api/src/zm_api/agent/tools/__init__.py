"""The agent's tools v1 (#36, S2-04a; blueprint §10): read, org, flow, forms and checks; and
the UI tools (#39, S2-04b): pages, their blocks and the menu, which the draft's validation checks
against the layout and block manifests (catalogue.json, #37). The look (theme preset, accent) is
picked in the owner console, so no tool sets it (D19).

Each tool is a Pydantic model of its arguments, sent to Claude as a JSON schema with no extra
properties and every property required (null only where it means "none"), and a handler. The
edits' schemas are strict, but for the two taking a block's free-form props, which a strict schema
can't hold; the reads' aren't, to stay inside the API's limits. An edit's handler
is a pure function from the draft to an RFC 6902 patch: `drafts.apply_change` builds it from the
locked draft, validates the result and logs it under the tool's name, with undo. An edit names the
`draft_sha256` its last read or edit returned and is refused when the draft has changed since, so
it never overwrites a person's edit it hasn't seen. No tool publishes, migrates, manages people or
takes a client: the caller passes the ClientContext of the console's client. `call` answers
`{ok, summary, errors?}`, plus `data` for a read and `draft_sha256`, cut to a size (`truncated`);
an edit's `summary` is its change chip, and a done edit adds its `change_id` (the log row).
"""

import copy
import json
import re
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import asdict, dataclass
from typing import Any, Literal, get_args
from uuid import UUID

import jsonpatch
from jsonpointer import JsonPointer
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator
from sqlalchemy import text

from zm_api import connections, drafts, releases, sandbox, templates
from zm_api.agent import fragments
from zm_api.context import ClientContext
from zm_api.errors import (
    ApiError,
    Conflict,
    FieldError,
    Forbidden,
    NotFound,
    UnprocessableContent,
)
from zm_compiler import process_key
from zm_schema import SchemaVersionError, audience, catalogue, conditions, flat_stages, migrate
from zm_schema import approvals as policy
from zm_schema import rules as rule_tables
from zm_schema.blocks import blocks_in, is_step, stage_steps, tasks_in
from zm_schema.connectors import CONNECTORS
from zm_schema.errors import loc_to_path
from zm_schema.models import (
    Condition,
    FieldCondition,
    FieldDef,
    FieldType,
    Id,
    LegacyRule,
    NotifyRule,
    OutcomeRule,
    RuleOutputRule,
    RuleTable,
    StageRule,
    StatusDef,
)

Doc = dict[str, Any]
Patch = drafts.Patch
Result = dict[str, Any]


# --- arguments: strict schemas, every value given (null only where it means "none") -------------


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True)


class _Edit(_Args):
    draft_sha256: str = Field(exclude=True)
    """The `draft_sha256` your last read or edit returned; if the draft has changed since, the
    edit is refused and you read it again."""


class NoArgs(_Args):
    pass


class TaskRef(_Args):
    task_id: str


class TaskToRemove(_Edit):
    task_id: str


class FormRef(_Args):
    form: str
    """Form key, as a task's `form` names it."""


class TemplateRef(_Edit):
    template: str
    """Template key from list_templates."""


class ResetSource(_Args):
    template: str | None
    """A template key from list_templates."""
    client: str | None
    """Another client's slug; with `version`."""
    version: int | None
    """That client's published release number."""

    @model_validator(mode="after")
    def _one(self) -> "ResetSource":
        if (self.template is None) == (self.client is None) or (self.client is None) != (
            self.version is None
        ):
            raise ValueError("give a template, or a client with its version, not both")
        return self


class ResetDraft(_Args):
    source: ResetSource
    confirmed: bool
    """True only after the owner agreed to replace the whole draft."""
    draft_sha256: str | None = Field(exclude=True)
    """The `draft_sha256` your last read or edit returned; if the draft has changed since, the
    reset is refused and you read it again. Null skips the check."""


class FragmentSource(_Args):
    draft: bool
    """True: this client's draft."""
    template: str | None
    client: str | None
    version: int | None

    @model_validator(mode="after")
    def _one(self) -> "FragmentSource":
        kinds = [self.draft, self.template is not None, self.client is not None]
        if sum(kinds) != 1 or (self.client is None) != (self.version is None):
            raise ValueError("give exactly one of draft, template, or client with its version")
        return self


class StagePick(_Args):
    flow: str
    key: str
    """A stage key, or a sub-flow use's key."""


class Pick(_Args):
    flow: str | None
    """Copy a whole flow."""
    stage: StagePick | None
    """Copy one stage."""

    @model_validator(mode="after")
    def _one(self) -> "Pick":
        if (self.flow is None) == (self.stage is None):
            raise ValueError("pick a flow or a stage, not both")
        return self


class Into(_Args):
    flow: str
    """A flow: the new flow's key when copying a flow, else an existing flow."""
    after: list[str]
    """A copied stage's `after` (stage keys of that flow)."""


class ImportFragment(_Args):
    source: FragmentSource
    pick: Pick
    into: Into
    prefix: Id | None
    """Colliding ids become `<prefix>_<id>`; needed only when some collide."""
    draft_sha256: str | None = Field(exclude=True)
    """The `draft_sha256` your last read or edit returned; if the draft has changed since, the
    import is refused and you read it again. Null skips the check."""


class NewDepartment(_Edit):
    key: str
    """Short key, e.g. `legal`; it names the Operaton groups (`legal__L1`), so it never changes."""
    name: str
    levels: list[str]
    """Level names, L1 (most junior) first."""


class RenameDepartment(_Edit):
    department: str
    name: str


class NewRole(_Edit):
    key: str
    """Lowercase letters, digits and `_`, starting with a letter; it names the Operaton group
    (`role__<key>`), so it never changes."""
    name: str
    department: str | None
    """The department it sits in, shown only; null = none."""


class RoleChanges(_Edit):
    role: str
    name: str
    department: str | None
    """Null = none."""


class RoleRef(_Edit):
    role: str


class RegionIn(_Args):
    key: str
    """Lowercase letters and digits, starting with a letter (e.g. `west`); it names the Operaton
    groups `<dept>__L<n>__r_<key>`, so keep it once people are placed in it."""
    name: str


class Regions(_Edit):
    regions: list[RegionIn]
    """Every region, replacing the list; [] turns regions off."""


class CalendarIn(_Edit):
    timezone: str
    """IANA name, e.g. `Asia/Kolkata` (the default)."""
    weekly_off: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]]
    """The days nobody works, e.g. ["sat", "sun"]; the default is ["sun"]."""
    region_field: str | None
    """With regions set: the `select` field (options = the region keys) saying a case's region,
    so a regional holiday moves only its cases' deadlines. Null: holidays are company-wide."""


class NewDateRule(_Edit):
    key: str
    """Short id, e.g. `renewal`; it never changes."""
    flow: str
    """The flow whose cases the rule watches."""
    field: str
    """A `date` field filled in that flow."""
    offset: str
    """`P0D` (the day itself), or `[-]P<n>D|W|M|Y` with one unit: `-P30D` is 30 days before."""
    start_flow: str
    """The flow to start a case of when the date comes."""
    copy_fields: list[str]
    """Fields copied from the case, under the same ids; every required field of the new flow's
    start form must be here (nobody fills it in)."""
    link: bool
    """True: the new case shows the case it came from."""


class DateRuleChanges(NewDateRule):
    """Every value is set, the key names the rule."""


class DateRuleRef(_Edit):
    key: str


class NewKpi(_Edit):
    key: str
    """Short id, e.g. `loi_to_launch`; it never changes."""
    label: str
    """What the tile says, e.g. "LOI to launch (days)"."""
    type: Literal["count", "duration", "open", "overdue", "stage_duration"]
    """count: cases reaching `to` (its first completed run) per period. duration: days from
    `from` starting to `to` completing, per case reaching `to`. open: cases running at the
    period's end. overdue: of those, cases longer in an open stage than its sla_days.
    stage_duration: days a stage run takes, overall and per stage."""
    from_: str | None = Field(alias="from")
    """duration only: the stage key it starts at; null for every other type."""
    to: str | None
    """count and duration: the stage key it ends at; null for the other types."""
    flow: str | None
    """Only this flow's cases; null: every flow's."""
    per: Literal["month", "week"] | None
    """A series, one point per month or week (a trend chart); null: the number only."""
    compare: Literal["previous_period"] | None
    """previous_period: also the number over the period before (the tile's change)."""
    stat: Literal["median", "mean"]
    """How durations are summed up; median unless the owner asks for the average."""
    visible_to: list[str] | None
    """As a menu item's `visible_to`; null: every user."""
    scope: Literal["viewer", "client"] | None
    """Pins whose cases it counts, whatever the client's `kpi_scope`: viewer, the cases the
    person may see; client, every case (e.g. a management figure). Null: the client's setting."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)

    def value(self) -> Doc:
        """The KPI as workflow.json holds it, unset members left out; 422 when its milestones
        don't fit its type."""
        takes = {"duration": ("from", "to"), "count": ("to",)}.get(self.type, ())
        for name, given in (("from", self.from_), ("to", self.to)):
            if (given is None) == (name in takes):
                need = "needs" if name in takes else "takes no"
                raise UnprocessableContent(
                    f"A {self.type} KPI {need} '{name}'",
                    errors=[FieldError(path=f"/{name}", message=f"{need} '{name}'")],
                )
        out = self.model_dump(by_alias=True, exclude={"draft_sha256"})
        if out["stat"] == "median":
            del out["stat"]
        return {k: v for k, v in out.items() if v is not None}


class KpiChanges(NewKpi):
    """Every value is set, the key names the KPI."""


class KpiRef(_Edit):
    key: str


class KpiScopeIn(_Edit):
    scope: Literal["viewer", "client", "switchable"] | None
    """viewer: each person's KPIs count the cases they may see; client: every case, for
    everyone; switchable: each person picks Mine, Department or All. Null: back to viewer."""


class FlowSchedule(_Edit):
    flow: str
    schedule: dict[str, Any] | None
    """`{"every": "P1M", "starts": "2026-01-01" (optional), "for_each": {"flow": <flow>,
    "status": "completed"|"open"|"any"} (optional), "copy_fields": [<field>, ...] (optional)}`;
    null removes the schedule."""


class RuleTableIn(_Edit):
    key: str
    """The table's key (a letter, then letters, digits or _), as rule steps, conditions and
    approvers name it."""
    table: dict[str, Any] | None
    """{name, inputs: [field key…], outputs: [{key, type, options}], hit, rows: [{when, then}]}.
    `type`: text, number, yes_no, select (with options) or group (a candidate group such as
    `finance__L3`, for an approver). `hit`: `first` (the first matching row wins) or `unique`
    (rows may not overlap). `when`: one cell per input, `{op: "any"}` or a condition op with its
    value (`eq`, `ne`, `in`, `not_in`, `gt`, `gte`, `lt`, `lte`, `between` [low, high],
    `is_true`, `is_false`); `then`: every output's value. null removes the table."""


class RuleTableRef(_Args):
    key: str


class RuleTableTry(_Args):
    key: str
    values: dict[str, Any]
    """The table's inputs by field key, as a form fills them."""


class ConditionTry(_Args):
    condition: dict[str, Any]
    """A rule, as `set_skip_if` takes it."""
    values: dict[str, Any]
    """Made-up values by field key, as a form fills them. An outcome is `<task>_outcome`, a stage's
    result `<stage>_result`, a rule table's output `<rule>__<output>`, and the starter's levels
    `initiator_groups`, e.g. `["legal__L2"]`. A field left out counts as not filled."""


class LevelIn(_Args):
    name: str
    scope: Literal["own", "department", "all"] | None
    """Which cases people at this level see (#56): `own` (they started, submitted in or have an
    open task in), `department` (own, plus every case that reached their department's stage) or
    `all`. Null keeps the level's scope as it is (a new level: `all`); set it only when asked."""


class Levels(_Edit):
    department: str
    levels: list[LevelIn]
    """Every level, L1 (most junior) first; replaces the ladder."""


class LevelPerformer(_Args):
    department: str
    level: int
    or_above: bool
    """Higher levels of the department may do it too."""


class InitiatorPerformer(_Args):
    initiator: Literal[True]
    """The person who started the case."""


class FieldPerformer(_Args):
    from_field: str
    """A user-type field filled earlier in the case."""


class RolePerformer(_Args):
    role: str
    """A role of the draft's `org.roles`: whoever holds it when the task is created."""


Performer = LevelPerformer | InitiatorPerformer | FieldPerformer | RolePerformer


class ReassignPolicy(_Args):
    by: Literal["level_above", "same_or_above"] | list[LevelPerformer | RolePerformer]
    """`level_above`: a member of the stage's department above the step's level;
    `same_or_above`: at its level or above; a list: anyone it names (a department level and
    above, or a role's holders)."""
    reason_required: bool


class EscalateLevel(_Args):
    department: str
    level: int
    """That level and the ones above it get the escalation."""


class FlowPolicy(_Edit):
    """Only the keys you give change; a key given as null is removed (back to its default)."""

    flow: str
    repair_by: list[LevelPerformer] | None = None
    """Who may repair a case: a user at or above an entry's level; unset: the top level of
    `management`."""
    reassign: ReassignPolicy | None = None
    """Who may reassign or delegate its steps; unset: `level_above`, with a reason."""
    correct_by: list[LevelPerformer | RolePerformer] | None = None
    """Who may correct a submitted value; unset: client admins only."""
    escalate_to: list[Literal["next_level"] | EscalateLevel | RolePerformer] | None = None
    """Who a person may escalate an open step to by hand, with a reason (the step stays open):
    `next_level` (the level above the step's), a department level, or a role; unset: nobody."""


class WithdrawControl(_Args):
    who: list[LevelPerformer | RolePerformer | InitiatorPerformer]
    """Who may withdraw: a department level (that level or above), a role's holders, or whoever
    started the case."""
    reason_required: bool


class HoldControl(_Args):
    who: list[LevelPerformer | RolePerformer | InitiatorPerformer]


class FlowControlsIn(_Edit):
    flow: str
    withdraw: WithdrawControl | None
    """Who may end a running case as withdrawn (every open task goes); null = nobody."""
    hold: HoldControl | None
    """Who may put a case on hold (its tasks and timers wait) and resume it; null = nobody."""


class EventSetIn(_Args):
    from_: str = Field(alias="from")
    """A dot path into the payload, e.g. `data.signed_on`; a number picks a list item."""
    field: str
    """The field it fills: text, textarea, number, currency, percent, date, select, yes_no or
    rating."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)


class NewEvent(_Edit):
    key: str
    """Short id, e.g. `vendor_signed`; it never changes and names the webhook."""
    label: str
    """What people see, e.g. "Vendor signed"."""
    case_code_from: str
    """A dot path to the case code in the payload, e.g. `data.case_code`."""
    sets: list[EventSetIn]
    """The values it fills, each into a field of the draft; [] = none."""


class EventChanges(NewEvent):
    """Every value is set, the key names the event."""


class EventRef(_Edit):
    key: str


class WaitTimeoutTo(_Args):
    to: str
    """A task of the same stage."""


class WaitIn(_Edit):
    flow: str
    stage: str
    before: str | None
    """Insert before this task or block; null = the end of the sequence."""
    into: Into | None
    """Inside a block; null = the stage's own sequence."""
    id: str
    """Unique among the draft's task and step ids."""
    name: str
    """What the case shows while it waits, e.g. "Until the contract starts"."""
    until: str | None
    """A date field filled before the wait: the stage goes on on that date. Null with `after`."""
    after: str | None
    """How long to wait from reaching it, as an ISO duration (P7D, PT4H). Null with `until`."""
    event: str | None
    """An event's key (`add_event`): the stage waits until it arrives. Null with `until` or
    `after`."""
    timeout: str | None
    """With `event`: how long to wait for it (ISO duration, e.g. P14D); null = forever."""
    on_timeout: Literal["remind", "close_case"] | WaitTimeoutTo | None
    """With `timeout`: `remind` (a follow-up task for the stage's department, then wait again),
    `close_case`, or `{to: <task>}`; null without a timeout."""


class Delegable(_Edit):
    flow: str
    task: str
    delegable: bool
    """False: nobody may ask a colleague to help with this step."""


class Statuses(_Edit):
    flow: str
    statuses: list[StatusDef]
    """The flow's business statuses, replacing any it has; empty = none."""


class StatusTarget(_Args):
    """What sets the status: a task (`task`), a task's outcome (`task` and `outcome`), an
    approval's result (`task` and `result`) or a stage's edge (`stage` and `at`)."""

    flow: str
    task: str | None
    outcome: str | None
    stage: str | None
    at: Literal["start", "end"] | None
    result: Literal["approved", "rejected", "sent_back"] | None


class SetsStatus(_Edit):
    target: StatusTarget
    key: str | None
    """A key of the flow's statuses; null clears what the target sets."""


class Notifications(_Edit):
    flow: str
    rules: list[NotifyRule] | None
    """Who hears about what; null = the defaults, empty = nobody."""


class NewTask(_Args):
    id: str
    """Unique in the draft: a letter, then letters, digits or `_`."""
    name: str
    performer: Performer
    form: str | None
    """Key of the form it fills; null = none."""
    show: list[str]
    """Fields filled by earlier steps, shown read-only; empty = none."""


class BroadcastIn(_Args):
    key: str
    """Unique in the flow: a letter, then letters, digits or `_`."""
    label: str
    """What the console and the client admin see, e.g. "Re-check FSSAI"."""
    stages: list[str]
    """Keys of the flow's own stages the step opens in."""
    step: NewTask
    """Done by a department level or a role; it shows only start-form fields."""


class BroadcastsIn(_Edit):
    flow: str
    broadcasts: list[BroadcastIn]
    """Every broadcast of the flow; empty removes them."""


class NewStage(_Edit):
    flow: str
    """Flow key, from get_overview."""
    key: str
    name: str
    department: str
    after: list[str]
    """Stage keys that must finish first; empty = it starts with the case."""
    tasks: list[NewTask]
    """At least one, in order."""


StartPerformer = LevelPerformer | RolePerformer
"""Who starts a case: a level only (an initiator or a field means nothing before it exists)."""


class FirstStage(_Args):
    key: str
    name: str
    department: str
    tasks: list[NewTask]
    """At least one, in order."""


class NewFlow(_Edit):
    key: str
    name: str
    case_label: str
    case_code: str
    """e.g. `VN-{seq:4}`; must contain `{seq:N}`."""
    start_performers: list[StartPerformer]
    start_form: str
    """Key of the form that starts a case; a new key makes one titled with `case_label` that asks
    for a Title, an existing one is used as it is."""
    first_stage: FirstStage
    """A flow needs a stage to be saved; add more with add_stage."""


class FlowChanges(_Edit):
    flow: str
    name: str
    case_label: str
    case_code: str


class FlowStart(_Edit):
    flow: str
    performers: list[StartPerformer]
    form: str
    """As `start_form` of add_flow."""


class FlowRef(_Edit):
    flow: str


class SubflowStage(_Args):
    key: str
    name: str
    department: str
    after: list[str]
    """Keys of stages of this sub-flow that must finish first; empty = it starts with the flow."""
    tasks: list[NewTask]
    """At least one, in order."""


class NewSubflow(_Edit):
    key: str
    name: str
    stages: list[SubflowStage]
    """At least one. `after` names stages of this sub-flow only."""


class SubflowChanges(_Edit):
    key: str
    name: str | None
    """Null keeps the name."""
    stages: list[SubflowStage] | None
    """Null keeps the stages; a list replaces them all (how a step is added to a sub-flow)."""


class SubflowRef(_Edit):
    key: str


class SubflowUseRef(_Edit):
    flow: str
    """Flow key, from get_overview."""
    key: str
    """The use's key in the flow, from get_overview."""


class SubflowUseIn(_Edit):
    flow: str
    """Flow key, from get_overview."""
    subflow: str
    """Sub-flow key, from get_overview."""
    key: str
    """What the flow's other stages put in `after` to run after the sub-flow."""
    after: list[str]
    """Stages of the flow that must finish before the sub-flow starts; empty = none."""


class StageAfter(_Edit):
    flow: str
    """Flow key, from get_overview."""
    stage: str
    after: list[str]
    """Stage keys that must all finish first (several = they run in parallel); empty = none."""


class TaskIn(_Edit):
    flow: str
    """Flow key, from get_overview."""
    stage: str
    task: NewTask
    before: str | None
    """Insert before this task of the stage; null = at its end."""


class StepIn(_Edit):
    flow: str
    """Flow key, from get_overview."""
    stage: str
    step: dict[str, Any]
    """The step: a start-case step is {id, name, start_case: {flow, map, wait}}, `map` being the
    child's start-form field <- a field of this case filled before the step; a connector's is
    {id, name, integration: {connector, connection, inputs, outputs, on_error}}, as
    list_connectors describes; the draft's validation checks it."""
    before: str | None
    """Insert before this task of the stage; null = at its end."""


class TaskChanges(_Edit):
    task_id: str
    name: str
    performer: Performer
    form: str | None
    """Null = no form."""
    show: list[str]
    """Empty = none."""


class Into(_Args):
    """A sequence inside a block (#215): one lane of a parallel block, one branch of a decision,
    or its otherwise; a for-each's steps (issue 218: lane and branch null)."""

    block: str
    """The block's key, from get_overview."""
    lane: int | None
    """A parallel block's lane, from 0; else null."""
    branch: int | None
    """A decision's branch, from 0; null with `otherwise` false for a parallel block."""
    otherwise: bool
    """True: the decision's otherwise."""


class TaskMove(_Edit):
    task_id: str
    flow: str
    """Flow key, from get_overview."""
    stage: str
    before: str | None
    """Put it before this task or block (in the same sequence); null = at the end."""
    into: Into | None
    """Inside a block (#215); null = the stage's own sequence (or `before`'s)."""


class BranchIn(_Args):
    label: str
    when: dict[str, Any]
    """The rule, as a task's skip_if: e.g. `{"field": "spend", "op": "gt", "value": 1000000}`,
    `{"outcome": {"task": "review", "is": "approve"}}`, `{"all": [...]}`. It reads only fields
    filled earlier."""
    steps: list[NewTask]
    """The branch's new tasks, in order: at least one."""


class DecisionIn(_Edit):
    flow: str
    stage: str
    before: str | None
    """Insert before this task or block; null = the stage's end."""
    key: str
    """Unique among the stage's tasks and blocks: a letter, then letters, digits or `_`."""
    name: str
    mode: Literal["first", "all"]
    """first: the first branch that holds, else otherwise. all: every branch that holds, at
    once, else otherwise."""
    branches: list[BranchIn]
    otherwise: list[NewTask]
    """New tasks when no branch holds; empty = go on with the next step."""


class BranchChanges(_Args):
    label: str
    when: dict[str, Any]
    steps: list[NewTask] | None
    """Null keeps the branch at this position as it is (its steps stay); a list makes a new
    branch with these new tasks (only past the existing ones)."""


class DecisionChanges(_Edit):
    flow: str
    stage: str
    key: str
    name: str
    mode: Literal["first", "all"]
    branches: list[BranchChanges]
    """Every branch, in order. A branch left out is removed with its tasks: only if confirmed."""
    confirmed: bool
    """True once the owner agreed to remove the tasks of the branches left out."""


class ParallelIn(_Edit):
    flow: str
    stage: str
    before: str | None
    """Insert before this task or block; null = the stage's end."""
    key: str
    lanes: list[list[NewTask]]
    """At least two lanes, each its new tasks in order."""


class ForEachIn(_Edit):
    flow: str
    stage: str
    before: str | None
    """Insert before this task or block; null = the stage's end."""
    key: str
    """Unique among the stage's tasks and blocks: a letter, then letters, digits or `_`."""
    field: str
    """A multi_select, checklist or line_items field filled before the block: its steps run once
    per picked option, ticked item or row."""
    steps: list[NewTask]
    """New tasks each item goes through, in order: at least one."""
    order: Literal["parallel", "sequential"]
    """`parallel`: every item at once. `sequential`: one item at a time, in the list's order,
    the next once the one before is done."""
    until: dict[str, Any] | None
    """Stop early (sequential only): a rule as a task's skip_if, checked once each item is done,
    reading at least one field or outcome the block's tasks fill or decide, e.g. `{"field":
    "site_ok", "op": "is_true"}`; once it holds no further item starts and the stage goes on.
    Null: every item runs."""


class LaneIn(_Edit):
    flow: str
    stage: str
    block: str
    steps: list[NewTask]


class LaneRef(_Edit):
    flow: str
    stage: str
    block: str
    lane: int
    confirmed: bool
    """True once the owner agreed to remove the lane's tasks; an empty lane needs none."""


class StepBlockRef(_Edit):
    flow: str
    stage: str
    block: str
    keep_steps: bool
    """True: the block goes and its tasks stay in its place, in order (lanes one after the
    other, branches then otherwise); false: its tasks go too."""
    confirmed: bool
    """True once the owner agreed."""


class OutcomeIn(_Args):
    id: str
    label: str
    to: str | None
    """A task of the same stage, `@close` (ends the case) or `@end`; null = the next step."""
    comment_required: bool


class Outcomes(_Edit):
    task_id: str
    outcomes: list[OutcomeIn]
    """The task's decision buttons, replacing any it has; empty = a plain submit."""


class DeptLevel(_Args):
    department: str
    level: int


class ReasonIn(_Args):
    id: str
    """Short id, e.g. `title`; stored with each rejection."""
    label: str


class ChainStep(_Args):
    department: str
    level: int
    mode: Literal["one", "all", "at_least"]
    """one: one person of the level decides (usually). all: `of` people of the level each
    decide, all must approve. at_least: `k` approvals of `of` people are enough. A reject or a
    send-back by any one of them ends the step."""
    of: int
    """all and at_least: how many people decide, 2-20; 1 for one."""
    k: int
    """at_least: how many approvals are enough, at most `of`; else the same as `of`."""


class ApprovalChain(_Edit):
    task_id: str
    chain: list[ChainStep]
    """Approvers in order, each one step after the task; empty removes the task's approval."""
    send_back_to: list[str]
    """Tasks of the same stage an approver can send it back to: [] = the task itself, one = that
    task, several = the approver picks one (#52)."""
    allow_reject: bool
    """Usually true."""
    reject_reasons: list[ReasonIn]
    """Reasons an approver picks one of when rejecting (with a comment); [] = just the comment.
    Needs allow_reject."""
    on_reject: str
    """What a reject does: `close_case` (usually; ends the whole case), `end_stage` (ends only
    this stage, as rejected: later stages decide with their run_if, so a vendor rejected at KYC
    doesn't stop the site work) or a task id of the same stage (sends it back there to rework).
    Needs allow_reject unless `close_case`."""


class SlaIn(_Edit):
    task_id: str
    on: Literal["task", "approval"]
    """`task`: the performer's step. `approval`: every approval step of the task's chain."""
    sla: dict[str, Any] | None
    """`{due, remind, escalate, on_breach}` (zm_schema's Sla; the draft's validation checks it);
    null removes it. `due`: a duration like "P2D" (from the task's creation) or `{field}` of a date
    field. `remind`: durations before due. `escalate`: `[{after, to, action}]`, `to` being
    "next_level", "initiator", `{department, level}`, `{role}` or `{from_field}`, `action` `add`
    (default) or `reassign`. `on_breach`: `{after, do}`, `do` being `close_case` (the only one on a
    task) or, on an approval, `approve`, `reject` or `send_back`. `count`: `calendar` (default,
    every hour) or `working` (days on the client's working days, set_calendar; no weeks)."""


class DocumentSlot(_Edit):
    task_id: str
    """The task whose form gets the slot (the task needs a form)."""
    key: str
    """New field key: lowercase letters, digits and `_`, 2 to 41 characters."""
    label: str
    accept: list[str]
    """File extensions, e.g. `["pdf", "jpg"]`."""
    max_mb: int
    """1 to 100; usually 25."""
    required: bool
    keep_versions: bool
    section: str | None
    """Key of the form's section that gets the slot's row; null = its `Documents` section (one
    with no audience; made when the form has none)."""
    required_if: dict[str, Any] | None
    """Required when this rule holds over fields of the form, e.g. `{"field":
    "msme_registered", "op": "is_true"}`; null = as `required` says."""
    min_files: int | None
    """At least this many files, e.g. 2 site photos; null = none. Either count makes the slot
    take several files (unless max_files is 1)."""
    max_files: int | None
    """At most this many files; null = no limit."""


class OptionIn(_Args):
    id: str
    label: str


class NewField(_Edit):
    key: str
    """Lowercase letters, digits and `_`, 2 to 41 characters; it never changes."""
    type: FieldType
    """From list_field_types; a document field comes from add_document_slot."""
    label: str
    required: bool
    options: list[OptionIn]
    """For select, multi_select and checklist; empty for the other types."""
    template_rows: list[str]
    """line_items: the labels a new list starts with; empty for any other type."""
    seed_from: str
    """line_items: an earlier line_items field whose rows a new list starts with; "" = none."""
    formula: str
    """computed: arithmetic over this form's number, currency, percent and computed fields, and
    `sum(<line_items field>)` or `count(<line_items field>)`, e.g. `sum(capex) * (1 + gst / 100)`;
    "" for any other type."""
    help: str
    """Guidance shown under the field's input, and an `info` field's text (its only content):
    paragraphs, `**bold**`, `[links](https://...)`, `- ` bullets; "" = none."""
    validate_: dict[str, Any] | None = Field(alias="validate")
    """Checks on the value, null = none: `min`, `max` (number, currency, percent), `min_length`,
    `max_length`, `pattern` with its `message` (text, e.g. `{"pattern":
    "[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", "message": "Enter a 15-character GSTIN"}`),
    `min_date`, `max_date` (date: `"today"`, an offset like `"-P7D"` or `{"field": <date
    field>}`)."""
    visible_if: dict[str, Any] | None
    """Shown only when this rule holds over fields of the same form, as a task's skip_if, e.g.
    `{"field": "msme_registered", "op": "is_true"}`; hidden, it is never required and its value
    is cleared. Null = always shown."""
    required_if: dict[str, Any] | None
    """Required when this rule holds over fields of the same form; null = as `required` says."""
    lookup: dict[str, Any] | None
    """lookup (S3-56): `{"source": {"list": <list>} | {"flow": <flow>, "status": ["open",
    "completed", "closed", "withdrawn"], "where": <rule over its fields> | null}, "show":
    [<columns or fields, "code" for the case code; the first is the label>], "fills": [{"from":
    <column or field>, "to": <field on the same form>}], "allow_self": false}`; null for any
    other type. The client admin keeps the list's rows; you never read or edit them."""
    options_from: dict[str, Any] | None
    """select, multi_select (S3-56): `{"list": <list>, "label": <its column>}` instead of
    `options`, so the options change with the list, with no publish; null = none."""


class ListColumnIn(_Args):
    key: str
    label: str
    type: Literal["text", "number", "currency", "date", "select", "yes_no", "user"]


class NewList(_Edit):
    key: str
    """Short id, e.g. `cost_centres`; it never changes."""
    label: str
    """What the client admin's Lists page calls it, e.g. "Cost centres"."""
    columns: list[ListColumnIn]
    """Its columns, the first usually the name a picker shows, e.g. `[{"key": "name", "label":
    "Name", "type": "text"}, {"key": "owner", "label": "Budget owner", "type": "user"}]`."""


class FieldChanges(_Edit):
    key: str
    """The field to change; its key itself never changes."""
    label: str
    options: list[OptionIn]
    """Empty = none."""
    required: bool
    template_rows: list[str]
    """line_items: the labels a new list starts with; empty for any other type."""
    seed_from: str
    """line_items: an earlier line_items field whose rows a new list starts with; "" = none
    (sending "" removes it)."""
    formula: str
    """computed: arithmetic over this form's number, currency, percent and computed fields, and
    `sum(<line_items field>)`; "" = none (sending "" removes it)."""
    help: str
    """Guidance shown under the field's input, and an `info` field's text (its only content):
    paragraphs, `**bold**`, `[links](https://...)`, `- ` bullets; "" = none (sending ""
    removes it)."""
    validate_: dict[str, Any] | None = Field(alias="validate")
    """Checks on the value, null = none: `min`, `max` (number, currency, percent), `min_length`,
    `max_length`, `pattern` with its `message` (text, e.g. `{"pattern":
    "[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", "message": "Enter a 15-character GSTIN"}`),
    `min_date`, `max_date` (date: `"today"`, an offset like `"-P7D"` or `{"field": <date
    field>}`)."""
    visible_if: dict[str, Any] | None
    """Shown only when this rule holds over fields of the same form, as a task's skip_if, e.g.
    `{"field": "msme_registered", "op": "is_true"}`; hidden, it is never required and its value
    is cleared. Null = always shown."""
    required_if: dict[str, Any] | None
    """Required when this rule holds over fields of the same form; null = as `required` says."""
    lookup: dict[str, Any] | None
    """lookup (S3-56): `{"source": {"list": <list>} | {"flow": <flow>, "status": ["open",
    "completed", "closed", "withdrawn"], "where": <rule over its fields> | null}, "show":
    [<columns or fields, "code" for the case code; the first is the label>], "fills": [{"from":
    <column or field>, "to": <field on the same form>}], "allow_self": false}`; null for any
    other type. The client admin keeps the list's rows; you never read or edit them."""
    options_from: dict[str, Any] | None
    """select, multi_select (S3-56): `{"list": <list>, "label": <its column>}` instead of
    `options`, so the options change with the list, with no publish; null = none."""


class FieldRef(_Edit):
    key: str


class CellIn(_Args):
    field: str
    span: int
    """Columns out of 12; 12 = the whole row."""


class SectionIn(_Args):
    key: str
    title: str
    rows: list[list[CellIn]]
    """Rows of cells; a row's spans add up to 12 at most."""
    hidden_below_level: DeptLevel | None
    """Hide the section from levels below this one; null = shown to all."""
    visible_to: list[str] | None
    """Who sees the section: `"<dept>"`, `"<dept>:<n>"` (level n or above) or `"*"`; null = all
    (sending null removes a rule the section had). Its fields drop out of the form and the case's
    values for anyone else. Never empty."""


class FormLayout(_Edit):
    form: str
    """Form key; a new key makes a new form (point a task at it with update_task)."""
    sections: list[SectionIn]


class BlockName(_Args):
    block: str
    """From list_blocks."""


class PageRef(_Args):
    page: str
    """Page key, from get_overview."""


class PageIn(_Edit):
    key: str
    """A letter, then letters, digits or `_`; an existing page's key changes that page."""
    layout: str
    """From list_layouts."""
    department: str | None
    """The department the page is for; null = none."""
    flow: str | None
    """Flow key, from get_overview; a `case` page needs one. Null = none."""
    visible_to: list[str] | None
    """Who may open the page, as a nav item's `visible_to`; null = whoever its menu items show
    to, and sending null removes a rule the page had: send its current one (get_page) to keep
    it. Never empty. Not on a `case` page (cases follow scope)."""


class NewBlock(_Edit):
    page: str
    region: str
    """A region of the page's layout that takes the block (list_layouts)."""
    block: str
    """From list_blocks."""
    props: dict[str, Any]
    """As get_block_manifest describes them; {} = the block's defaults."""
    index: int | None
    """Its place in the region, 0 first; null = at the end."""


class BlockAt(_Edit):
    page: str
    region: str
    index: int
    """The block's place in the region, 0 first, as get_page lists them."""


class BlockProps(BlockAt):
    props: dict[str, Any]
    """Every prop, as get_block_manifest describes them; replaces the old ones."""


class NavItem(_Args):
    page: str
    """Page key, from get_overview."""
    label: str
    visible_to: list[str]
    """Who sees the item: `"<dept>"` (any level), `"<dept>:<n>"` (level n or above), or `["*"]`
    for everyone."""


class Nav(_Edit):
    items: list[NavItem]
    """The whole menu, in order."""


class StageChanges(_Edit):
    flow: str
    """Flow key, from get_overview."""
    stage: str
    name: str | None
    """Null keeps the name."""
    department: str | None
    """The department that owns the stage; null keeps it. Every task keeps its performer."""
    sla_days: int | None
    """Days a case may spend in the stage; null keeps it."""
    short: str | None
    """A short name (at most 12 characters, e.g. "LOI") the case cards' stage strip shows;
    null keeps it, "" removes it."""
    icon: str | None
    """A Lucide icon for the stage, one of the schema's stage icons (e.g. "scale", "rocket");
    null keeps it, "" removes it."""
    run_if: dict[str, Any] | None
    """The stage runs only when this rule holds, else it is skipped and the stages after it go
    on: a rule as a task's skip_if, or a result of a stage it runs after, e.g. `{"stage":
    "compliance_kyc", "is": "completed"}` (`is`: completed, rejected or skipped). `{}` removes
    it; null keeps it."""


class NewWatch(_Edit):
    flow: str
    """Flow key, from get_overview."""
    stage: str | None
    """The stage whose watch it is (needed to add a step); null: the whole flow's (it runs in each
    stage whose forms fill a field it reads)."""
    key: str
    """Unique in the draft: a letter, then letters, digits or `_`."""
    when: dict[str, Any]
    """The rule, over fields only, as a task's skip_if, e.g. `{"field": "bud_total", "op":
    "gt", "value": 5000000}`. It fires when a submit or a correction leaves it holding."""
    add_step: NewTask | None
    """The step it opens at once, beside the stage's own steps (the stage waits for it too); null
    when it notifies."""
    notify: list[dict[str, Any]] | None
    """Whom it tells, `[{"to": ..., "channel": "email" | "in_app"}]`, `to` as in a flow's notify
    rules (not `performer`); null when it adds a step."""
    repeat: bool
    """False: once per case. True: each time a write leaves the rule holding (one field only)."""


class WatchChanges(_Edit):
    flow: str
    """Flow key, from get_overview."""
    stage: str | None
    """The stage whose watch it is; null: the flow's own."""
    key: str
    when: dict[str, Any] | None
    """Null keeps the rule."""
    add_step: NewTask | None
    """Replaces what it does with this step; null keeps it."""
    notify: list[dict[str, Any]] | None
    """Replaces what it does with these notices; null keeps it."""
    repeat: bool | None
    """Null keeps it."""


class WatchRef(_Edit):
    flow: str
    """Flow key, from get_overview."""
    stage: str | None
    """The stage whose watch it is; null: the flow's own."""
    key: str


class CleanupIn(_Edit):
    flow: str
    """Flow key, from get_overview."""
    stage: str
    """A stage of the flow itself (a sub-flow's stages can't have cleanup)."""
    steps: list[NewTask]
    """The steps that undo the stage's work (refund a deposit, cancel a PO) if the case closes
    or is withdrawn after the stage finished, in order; they replace any it had. Empty removes
    them."""


class StageRef(_Edit):
    flow: str
    """Flow key, from get_overview."""
    stage: str


class DepartmentRef(_Edit):
    key: str
    """Department key, from get_overview."""


class SkipIn(_Edit):
    task_id: str
    skip_if: dict[str, Any] | None
    """The task is skipped when this rule holds as the case reaches it, e.g. `{"field": "spend",
    "op": "lte", "value": 1000000}`, `{"outcome": {"task": "review", "is": "approve"}}`,
    `{"initiator_at_least": {"department": "legal", "level": 2}}`, `{"all": [...]}`, `{"any":
    [...]}`, `{"not": {...}}`. It reads only fields filled earlier. Null = never skipped."""


class RouteIn(_Args):
    label: str
    when: dict[str, Any]
    """A rule as a task's skip_if; it may also read this task's own form."""
    to: str
    """A task of the same stage, `@close` (ends the case) or `@end` (ends the stage)."""


class RoutesIn(_Edit):
    task_id: str
    routes: list[RouteIn]
    """Where the case goes once the task is done: the first rule that holds, else the next step.
    Replaces any the task has; empty = always the next step."""


class ShowIn(_Edit):
    task_id: str
    show: list[str]
    """Fields shown read-only on the task; empty = none."""


class PerformerIn(_Edit):
    task_id: str
    performer: Performer


class NavItemAt(_Edit):
    page: str
    """Page key, from get_overview."""
    label: str
    visible_to: list[str] | None
    """As a menu item's `visible_to`; null = everyone."""
    index: int | None
    """Its place in the menu, 0 first; null = at the end."""


class NavRef(_Edit):
    page: str
    """Page key: its menu items are removed."""


class DocumentSlotChanges(_Edit):
    key: str
    """Key of a document field."""
    label: str | None
    """Null keeps the current value, as each member does."""
    accept: list[str] | None
    max_mb: int | None
    keep_versions: bool | None
    required: bool | None


class FormToRemove(_Edit):
    form: str


class PageToRemove(_Edit):
    page: str


class LevelMove(_Args):
    from_n: int
    """The level's number now."""
    to_n: int
    """Its number after."""


class Op(_Args):
    tool: str
    args: dict[str, Any]
    """The tool's own arguments, without draft_sha256."""


class Batch(_Edit):
    label: str
    """The change chip for the whole batch."""
    ops: list[Op] = Field(min_length=1, max_length=200)


class FlowName(_Args):
    flow: str


class ChangeCount(_Args):
    limit: int = Field(ge=1, le=100)


class Renumber(_Edit):
    department: str
    mapping: list[LevelMove]
    """The levels that move; the numbers after must run 1..N without a gap."""


# --- where things are in the draft --------------------------------------------------------------


def _ptr(*parts: str | int) -> str:
    return JsonPointer.from_parts(parts).path


def _index(items: list[Doc], key: str, what: str) -> int:
    keys = [x["key"] for x in items]
    if key not in keys:
        raise NotFound(f"No {what} '{key}'")
    return keys.index(key)


def _flow(doc: Doc, flow: str) -> int:
    return _index(doc["flows"], flow, "flow")


def _stage(doc: Doc, flow: str, stage: str) -> str:
    fi = _flow(doc, flow)
    si = _index(doc["flows"][fi]["stages"], stage, "stage")
    if "use" in doc["flows"][fi]["stages"][si]:
        raise UnprocessableContent(f"'{stage}' uses a sub-flow: change it with update_subflow")
    return _ptr("flows", fi, "stages", si)


def _stage_keys(doc: Doc, flow: Doc) -> set[str]:
    """Every stage key of a flow: its own, its sub-flow uses and their stages."""
    return {s["key"] for s in flat_stages(doc, flow)} | {e["key"] for e in flow["stages"]}


def _tasks(doc: Doc, *, steps: bool = False) -> Iterator[tuple[str, Doc]]:
    """(pointer, task) for every task of every flow, and of every sub-flow; `steps`: the steps
    that are no task (`STEP_KINDS`) too."""
    holders = [(_ptr("subflows", k), sub) for k, sub in doc.get("subflows", {}).items()]
    holders += [(_ptr("flows", fi), flow) for fi, flow in enumerate(doc["flows"])]
    for base, holder in holders:
        for si, stage in enumerate(holder["stages"]):
            if "use" in stage:  # a use holds the sub-flow's tasks, listed once under it
                continue
            yield from _seq_tasks(f"{base}/stages/{si}/tasks", stage["tasks"], steps)
            for wi, w in enumerate(stage.get("watch", [])):  # the step a watch adds (issue 249)
                if (w.get("then") or {}).get("add_step"):  # `add_step: null` is none
                    yield f"{base}/stages/{si}/watch/{wi}/then/add_step", w["then"]["add_step"]


def _seq_tasks(at: str, items: list[Doc], steps: bool = False) -> Iterator[tuple[str, Doc]]:
    """(pointer, task) for every task of a sequence, those in its blocks included (#215)."""
    for i, item in enumerate(items):
        here = f"{at}/{i}"
        if "lanes" in item:
            for li, lane in enumerate(item["lanes"]):
                yield from _seq_tasks(f"{here}/lanes/{li}", lane, steps)
        elif "branches" in item:
            for bi, branch in enumerate(item["branches"]):
                yield from _seq_tasks(f"{here}/branches/{bi}/steps", branch["steps"], steps)
            yield from _seq_tasks(f"{here}/otherwise", item.get("otherwise", []), steps)
        elif "for_each" in item:  # issue 218
            yield from _seq_tasks(f"{here}/steps", item["steps"], steps)
        elif is_step(item):  # no performer or form (#223, #228, #245, issue 220)
            if steps:
                yield here, item
        elif "parallel" in item:  # a draft from before #215
            yield from ((f"{here}/parallel/{j}", t) for j, t in enumerate(item["parallel"]))
        else:
            yield here, item


def _task(doc: Doc, task_id: str, *, steps: bool = False) -> tuple[str, Doc]:
    found = next(((at, t) for at, t in _tasks(doc, steps=steps) if t["id"] == task_id), None)
    if found is None:
        raise NotFound(f"No task '{task_id}'")
    return found


def _department(doc: Doc, key: str) -> str:
    return _ptr("org", "departments", _index(doc["org"]["departments"], key, "department"))


def _role_uses(doc: Doc) -> dict[str, list[str]]:
    """Role key -> `start of <flow>` / `task <id>`, as `semantics.roles_used`, on the doc dict."""
    out: dict[str, list[str]] = {}
    for flow in doc["flows"]:
        for p in flow["start"]["performers"]:
            if "role" in p:
                out.setdefault(p["role"], []).append(f"start of {flow['key']}")
    for _, t in _tasks(doc):
        if "role" in t["performer"]:
            out.setdefault(t["performer"]["role"], []).append(f"task {t['id']}")
    return out


def _flow_uses(doc: Doc, flow: str) -> list[str]:
    """What names flow `flow`: `date rule <key>`, `schedule of <flow>` (another flow's)."""
    out = [
        f"date rule {r['key']}"
        for r in doc.get("date_rules", [])
        if flow in (r["flow"], r["start_flow"])
    ]
    out += [
        f"schedule of {f['key']}"
        for f in doc["flows"]
        if f["key"] != flow
        and ((f.get("schedule") or {}).get("for_each") or {}).get("flow") == flow
    ]
    return out


def _field_uses(doc: Doc, field: str) -> list[str]:
    """What copies or watches a field: `date rule <key>`, `schedule of <flow>`."""
    out = [
        f"date rule {r['key']}"
        for r in doc.get("date_rules", [])
        if field == r["field"] or field in (r.get("copy_fields") or [])
    ]
    out += [
        f"schedule of {f['key']}"
        for f in doc["flows"]
        if field in ((f.get("schedule") or {}).get("copy_fields") or [])
    ]
    return out


def _role(doc: Doc, key: str) -> str:
    return _ptr("org", "roles", _index(doc["org"].get("roles", []), key, "role"))


def _field(doc: Doc, key: str) -> str:
    if key not in doc.get("fields", {}):
        raise NotFound(f"No field '{key}'")
    return _ptr("fields", key)


def _form(doc: Doc, key: str) -> Doc:
    if key not in doc.get("forms", {}):
        raise NotFound(f"No form '{key}'")
    return doc["forms"][key]


def _page(doc: Doc, key: str) -> tuple[int, Doc]:
    pages = doc.get("apps", {}).get("pages", [])
    i = _index(pages, key, "page")
    return i, pages[i]


def _block(doc: Doc, a: BlockAt) -> str:
    i, page = _page(doc, a.page)
    if not 0 <= a.index < len(page.get("regions", {}).get(a.region, [])):
        raise NotFound(f"No block {a.index} in region '{a.region}' of page '{a.page}'")
    return _ptr("apps", "pages", i, "regions", a.region, a.index)


def _insert_at(doc: Doc, flow: str, stage: str, before: str | None) -> str:
    """Where a task goes: before `before`, a task of the stage, else at the stage's end."""
    at = _stage(doc, flow, stage)
    if before is None:
        return f"{at}/tasks/-"
    path, _ = _task(doc, before, steps=True)
    if not path.startswith(f"{at}/tasks/"):
        raise NotFound(f"No task '{before}' in stage '{stage}'")
    return path


def _splice(at: str, items: list[Doc]) -> Patch:
    """Puts `items` where the item at `at` is, in its place."""
    seq, _, i = at.rpartition("/")
    return [{"op": "replace", "path": at, "value": items[0]}] + [
        {"op": "add", "path": f"{seq}/{int(i) + k}", "value": item}
        for k, item in enumerate(items[1:], 1)
    ]


def _take(doc: Doc, task_id: str) -> Patch:
    """Takes a task (or a start-case or rule step) out of its stage. A lane it leaves empty goes;
    a block left with one lane becomes that lane's steps (#215)."""
    path, _ = _task(doc, task_id, steps=True)
    group, _, j = path.rpartition("/parallel/")
    if group:  # a draft from before #215
        siblings = JsonPointer(group).resolve(doc)["parallel"]
        if len(siblings) == 2:
            return [{"op": "replace", "path": group, "value": siblings[1 - int(j)]}]
        return [{"op": "remove", "path": path}]
    seq = path.rpartition("/")[0]
    if len(JsonPointer(seq).resolve(doc)) > 1:
        return [{"op": "remove", "path": path}]
    if seq.endswith("/steps") and "for_each" in JsonPointer(seq[: -len("/steps")]).resolve(doc):
        block = JsonPointer(seq[: -len("/steps")]).resolve(doc)["key"]
        raise UnprocessableContent(
            f"'{task_id}' is the only step of for-each '{block}': add another step to it first,"
            " or remove the block with remove_step_block"
        )
    if in_lane := re.fullmatch(r"(.*)/lanes/(\d+)", seq):  # the lane's own sequence
        block_at, lane = in_lane.groups()
        lanes = JsonPointer(block_at).resolve(doc)["lanes"]
        if len(lanes) > 2:
            return [{"op": "remove", "path": seq}]
        return _splice(block_at, lanes[1 - int(lane)])
    if seq.endswith("/steps"):
        block_at = seq.rpartition("/branches/")[0]
        raise UnprocessableContent(
            f"'{task_id}' is the only step of its branch of decision "
            f"'{JsonPointer(block_at).resolve(doc)['key']}': change the branch with"
            " update_decision, or remove the block with remove_step_block"
        )
    return [{"op": "remove", "path": path}]  # the last step of an otherwise, or of the stage


def _new_field(doc: Doc, key: str, field: Doc) -> Patch:
    if key in doc.get("fields", {}):
        raise Conflict(f"Field '{key}' already exists (a key is never reused, even when hidden)")
    return [{"op": "add", "path": _ptr("fields", key), "value": field}]


def _levels(names: list[str]) -> list[Doc]:
    return [{"n": n, "name": name} for n, name in enumerate(names, 1)]


def _set(at: str, current: Doc, values: Doc) -> Patch:
    """`add` (sets a member, whether there or not) for each value; a null or empty one removes
    the member, if it is there."""
    return [
        {"op": "add", "path": f"{at}/{k}", "value": v}
        if v not in (None, [])
        else {"op": "remove", "path": f"{at}/{k}"}
        for k, v in values.items()
        if v not in (None, []) or k in current
    ]


def _hit(department: Any, level: Any, key: str, n: int | None) -> bool:
    return department == key and (n is None or level == n)


def _rule_groups(doc: Doc) -> Iterator[tuple[Doc, str, str]]:
    """(holder, key, phrase) for each department level group a rule table (#228) gives or a
    rule-output condition compares to: `holder[key]` is a `<dept>__L<n>` string, maybe."""
    tables = doc.get("rules", {})
    groups = {
        k: {o["key"] for o in t["outputs"] if o["type"] == "group"} for k, t in tables.items()
    }
    for k, t in tables.items():
        for ri, row in enumerate(t["rows"]):
            for o in groups[k] & row["then"].keys():
                yield row["then"], o, f"rule table {k} (row {ri + 1})"
    stack: list[Any] = [{x: v for x, v in doc.items() if x != "rules"}]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack += node
        elif isinstance(node, dict):
            stack += node.values()
            if "is" in node and node.get("output") in groups.get(node.get("rule"), ()):
                yield node, "is", f"a condition on rule table {node['rule']}"


def _level_of(group: Any, key: str) -> int | None:
    """n of a `<key>__L<n>` group, else None."""
    n = group.removeprefix(f"{key}__L") if isinstance(group, str) else ""
    return int(n) if n != group and n.isdigit() else None


def _audience_hit(entries: list[str] | None, key: str, n: int | None) -> bool:
    for entry in entries or []:
        try:
            rule = audience.parse(entry)
        except ValueError:
            continue  # refused by validation
        if rule is not None and _hit(rule[0], rule[1], key, n):
            return True
    return False


def _escalations(t: Doc) -> Iterator[tuple[Doc, Doc]]:
    """(escalation, its `to` as a dict) for each of a task's and its approval's SLA (#219):
    `next_level`, `initiator` and the other string targets name no level, so they're left out."""
    for sla in (t.get("sla"), t.get("approval", {}).get("sla")):
        for e in (sla or {}).get("escalate", []):
            if isinstance(e["to"], dict):
                yield e, e["to"]


def _rule_levels(node: Any) -> Iterator[Doc]:
    """The `{department, level}` of every `initiator_at_least` rule under `node`, however deep."""
    if isinstance(node, dict):
        if isinstance(at := node.get("initiator_at_least"), dict):
            yield at
    for child in (
        node.values() if isinstance(node, dict) else node if isinstance(node, list) else []
    ):
        yield from _rule_levels(child)


def _department_uses(doc: Doc, key: str, n: int | None = None) -> list[str]:
    """Everything in the draft that names department `key` (its level `n`, when given), each as
    a phrase the agent can read out: performers, approval chains, rules, section and page
    and menu audiences; with no level also each stage and page of the department."""
    uses: list[str] = []

    def ruled(node: Any, phrase: str) -> None:
        if any(_hit(at["department"], at["level"], key, n) for at in _rule_levels(node)):
            uses.append(phrase)

    for flow in doc["flows"]:
        for p in flow["start"]["performers"]:
            if _hit(p.get("department"), p.get("level"), key, n):
                uses.append(f"start of flow {flow['key']} (performer)")
        for st in flow["stages"] if n is None else []:
            if st.get("department") == key:
                uses.append(f"stage '{st['key']}'")
    for sk, sub in doc.get("subflows", {}).items():
        for st in sub["stages"] if n is None else []:
            if st["department"] == key:
                uses.append(f"stage '{st['key']}' of sub-flow '{sk}'")
    for _, t in _tasks(doc):
        p = t["performer"]
        if _hit(p.get("department"), p.get("level"), key, n):
            uses.append(f"task {t['id']} (performer)")
        if any(
            (d := policy.dept_level(c)) and _hit(d["department"], d["level"], key, n)
            for c in t.get("approval", {}).get("chain", [])
        ):
            uses.append(f"approval chain of {t['id']}")
        if any(_hit(to.get("department"), to.get("level"), key, n) for _, to in _escalations(t)):
            uses.append(f"escalation of {t['id']}")
        ruled(t.get("skip_if"), f"skip rule of {t['id']}")
        ruled({k: v for k, v in t.items() if k != "skip_if"}, f"rule of {t['id']}")
    for holder in [*doc["flows"], *doc.get("subflows", {}).values()]:
        for st in holder["stages"]:
            ruled({k: v for k, v in st.items() if k != "tasks"}, f"rule of stage '{st['key']}'")
            for b in blocks_in(st.get("tasks", [])):
                rules = [b.get("until"), *(br.get("when") for br in b.get("branches", []))]
                ruled(rules, f"rule of '{b['key']}'")
    for fk, form in doc.get("forms", {}).items():
        for sec in form["sections"]:
            below = sec.get("hidden_below_level")
            if (below and _hit(below["department"], below["level"], key, n)) or _audience_hit(
                sec.get("visible_to"), key, n
            ):
                uses.append(f"section '{sec['key']}' of form {fk} (audience)")
    for pg in doc.get("apps", {}).get("pages", []):
        if n is None and pg.get("department") == key:
            uses.append(f"page '{pg['key']}' (department)")
        if _audience_hit(pg.get("visible_to"), key, n):
            uses.append(f"page '{pg['key']}' (audience)")
    for item in doc.get("apps", {}).get("nav", []):
        if _audience_hit(item["visible_to"], key, n):
            uses.append(f"menu item '{item['page']}'")
    for holder, at, phrase in _rule_groups(doc):
        if (got := _level_of(holder[at], key)) is not None and n in (None, got):
            if phrase not in uses:
                uses.append(phrase)
    for kpi in doc.get("kpis", []):
        if _audience_hit(kpi.get("visible_to"), key, n):
            uses.append(f"KPI '{kpi['key']}' (audience)")
    return uses


def _must_be_unused(uses: list[str], what: str) -> None:
    if uses:
        raise UnprocessableContent(f"{what} is still used by: " + "; ".join(uses))


def _task_forms(doc: Doc) -> dict[str, str]:
    """Form key -> a phrase naming each of its users (tasks, a flow's start)."""
    users: dict[str, list[str]] = {}
    for flow in doc["flows"]:
        users.setdefault(flow["start"]["form"], []).append(f"start of flow {flow['key']}")
    for _, t in _tasks(doc):
        if t.get("form"):
            users.setdefault(t["form"], []).append(f"task {t['id']}")
    return {k: "; ".join(v) for k, v in users.items()}


def _form_fields(doc: Doc, form: str | None) -> set[str]:
    sections = doc.get("forms", {}).get(form or "", {}).get("sections", [])
    return {c["field"] for sec in sections for row in sec["rows"] for c in row}


# --- edits: draft -> patch (pure) ----------------------------------------------------------------


def load_template(doc: Doc, a: TemplateRef) -> Patch:
    found = {t.key: t.workflow for t in templates.load_templates()}
    if a.template not in found:
        raise NotFound(f"No template '{a.template}'")
    if doc not in found.values():
        raise Conflict("The draft has work in it: a template only replaces an unchanged template")
    return [{"op": "replace", "path": "", "value": found[a.template]}]


def add_department(doc: Doc, a: NewDepartment) -> Patch:
    value = {"key": a.key, "name": a.name, "levels": _levels(a.levels)}
    return [{"op": "add", "path": "/org/departments/-", "value": value}]


def update_department(doc: Doc, a: RenameDepartment) -> Patch:
    return [{"op": "replace", "path": f"{_department(doc, a.department)}/name", "value": a.name}]


def _dept(doc: Doc, key: str) -> Doc:
    return doc["org"]["departments"][_index(doc["org"]["departments"], key, "department")]


def add_role(doc: Doc, a: NewRole) -> Patch:
    roles = doc["org"].get("roles", [])
    if any(r["key"] == a.key for r in roles):
        raise Conflict(f"Role '{a.key}' already exists")
    value = {
        "key": a.key,
        "name": a.name,
        **({} if a.department is None else {"department": a.department}),
    }
    if "roles" in doc["org"]:
        return [{"op": "add", "path": "/org/roles/-", "value": value}]
    return [{"op": "add", "path": "/org/roles", "value": [value]}]


def update_role(doc: Doc, a: RoleChanges) -> Patch:
    at = _role(doc, a.role)
    current = JsonPointer(at).resolve(doc)
    return [
        {"op": "replace", "path": f"{at}/name", "value": a.name},
        *_set(at, current, {"department": a.department}),
    ]


def remove_role(doc: Doc, a: RoleRef) -> Patch:
    at = _role(doc, a.role)
    if used := _role_uses(doc).get(a.role):
        raise Conflict(f"Role '{a.role}' is used by: {', '.join(used)}")
    return [{"op": "remove", "path": at}]


def set_regions(doc: Doc, a: Regions) -> Patch:
    """Issue 256: `org.regions`, opt-in; none removes the key, so the draft is as before."""
    value = [r.model_dump() for r in a.regions]
    if len({r["key"] for r in value}) != len(value):
        raise UnprocessableContent("Each region needs its own key")
    if not value:
        return [{"op": "remove", "path": "/org/regions"}] if "regions" in doc["org"] else []
    return [{"op": "add", "path": "/org/regions", "value": value}]


def set_calendar(doc: Doc, a: CalendarIn) -> Patch:
    """Issue 257: `org.calendar`; holidays are the client admin's data, not the draft's."""
    value: dict[str, Any] = {"timezone": a.timezone, "weekly_off": a.weekly_off}
    if a.region_field is not None:
        value["region_field"] = a.region_field
    return [{"op": "add", "path": "/org/calendar", "value": value}]


def explain_regions(doc: Doc, a: Regions) -> str:
    """The `region_from` fields whose options would no longer be the region keys."""
    keys = [r.key for r in a.regions]
    used = sorted(
        {
            str(policy.approver(c)["region_from"])
            for _, t in _tasks(doc)
            for c in (t.get("approval") or {}).get("chain", [])
            if "region_from" in policy.approver(c)
        }
    )
    broken = []
    for key in used:
        ids = [o.get("id") for o in (doc.get("fields", {}).get(key) or {}).get("options") or []]
        if not keys or sorted(ids) != sorted(keys):
            broken.append(key)
    if not broken:
        return ""
    return "breaks region_from field(s) " + ", ".join(broken) + ": set their options to the keys"


def add_date_rule(doc: Doc, a: NewDateRule) -> Patch:
    if any(r["key"] == a.key for r in doc.get("date_rules", [])):
        raise Conflict(f"Date rule '{a.key}' already exists")
    value = a.model_dump()
    if "date_rules" in doc:
        return [{"op": "add", "path": "/date_rules/-", "value": value}]
    return [{"op": "add", "path": "/date_rules", "value": [value]}]


def _date_rule(doc: Doc, key: str) -> str:
    return _ptr("date_rules", _index(doc.get("date_rules", []), key, "date rule"))


def update_date_rule(doc: Doc, a: DateRuleChanges) -> Patch:
    return [{"op": "replace", "path": _date_rule(doc, a.key), "value": a.model_dump()}]


def remove_date_rule(doc: Doc, a: DateRuleRef) -> Patch:
    return [{"op": "remove", "path": _date_rule(doc, a.key)}]


def set_rule_table(doc: Doc, a: RuleTableIn) -> Patch:
    held = doc.get("rules", {})
    if a.table is not None:
        if not held:
            return [{"op": "add", "path": "/rules", "value": {a.key: a.table}}]
        return [{"op": "add", "path": _ptr("rules", a.key), "value": a.table}]
    if a.key not in held:
        raise NotFound(f"No rule table '{a.key}'")
    if found := rule_tables.uses(doc, a.key):
        raise Conflict(f"Rule table '{a.key}' is used at: {', '.join(found)}")
    if len(held) == 1:  # no `rules` left: the draft compiles as one that never had any
        return [{"op": "remove", "path": "/rules"}]
    return [{"op": "remove", "path": _ptr("rules", a.key)}]


def explain_rule_table(doc: Doc, a: RuleTableIn) -> str:
    """Rows a `first` table never reaches: a warning, not an error (issue 228)."""
    try:
        table = RuleTable.model_validate(a.table)
        fields = {k: FieldDef.model_validate(f) for k, f in doc.get("fields", {}).items()}
    except (ValidationError, TypeError):
        return ""  # the draft's validation says what is wrong
    return "; ".join(
        p.message for p in rule_tables.table_problems(table, fields, set()) if p.warning
    )


def add_kpi(doc: Doc, a: NewKpi) -> Patch:
    if any(k["key"] == a.key for k in doc.get("kpis", [])):
        raise Conflict(f"KPI '{a.key}' already exists")
    if "kpis" in doc:
        return [{"op": "add", "path": "/kpis/-", "value": a.value()}]
    return [{"op": "add", "path": "/kpis", "value": [a.value()]}]


def _kpi(doc: Doc, key: str) -> str:
    return _ptr("kpis", _index(doc.get("kpis", []), key, "KPI"))


def update_kpi(doc: Doc, a: KpiChanges) -> Patch:
    return [{"op": "replace", "path": _kpi(doc, a.key), "value": a.value()}]


def set_kpi_scope(doc: Doc, a: KpiScopeIn) -> Patch:
    if a.scope is None:
        return [{"op": "remove", "path": "/kpi_scope"}] if "kpi_scope" in doc else []
    return [{"op": "add", "path": "/kpi_scope", "value": a.scope}]


def _kpi_tiles(doc: Doc, key: str) -> list[str]:
    """The blocks that show the KPI, by page: a kpi_strip or welcome_hero tile, or a
    trend_chart's `measure` (S3-40)."""

    def shows(b: Doc) -> bool:
        props = b.get("props", {})
        if b["block"] == "trend_chart":
            return props.get("measure", {}).get("kpi") == key
        tiles = props.get("tiles", []) if b["block"] in ("kpi_strip", "welcome_hero") else []
        return any(t.get("kpi") == key for t in tiles)

    return [
        f"{b['block']} block on page '{page['key']}'"
        for page in doc.get("apps", {}).get("pages", [])
        for blocks in page.get("regions", {}).values()
        for b in blocks
        if shows(b)
    ]


def remove_kpi(doc: Doc, a: KpiRef) -> Patch:
    at = _kpi(doc, a.key)
    if used := _kpi_tiles(doc, a.key):
        raise Conflict(f"KPI '{a.key}' is shown by: {', '.join(used)}")
    return [{"op": "remove", "path": at}]


def set_schedule(doc: Doc, a: FlowSchedule) -> Patch:
    at = _ptr("flows", _flow(doc, a.flow), "schedule")
    if a.schedule is None:
        return (
            [{"op": "remove", "path": at}] if "schedule" in doc["flows"][_flow(doc, a.flow)] else []
        )
    return [{"op": "add", "path": at, "value": a.schedule}]


def set_levels(doc: Doc, a: Levels) -> Patch:
    at = _department(doc, a.department)
    dept = _dept(doc, a.department)
    old = [lv["name"] for lv in dept["levels"]]
    new = [lv.name for lv in a.levels]
    if any(name in new and new.index(name) != n for n, name in enumerate(old)):
        raise UnprocessableContent(
            "Inserting below an existing level, or moving a level's name to another number,"
            " renumbers it: use renumber_levels"
        )
    for n in range(len(new) + 1, len(old) + 1):  # taken off the top
        _must_be_unused(_department_uses(doc, a.department, n), f"Level {a.department}:{n}")
    # a null scope keeps the level's own, found by its name (a level inserted or removed shifts
    # the numbers), by its number only when it is renamed in place. Memberships hold a number, so
    # an implicit scope is never wider than the one that number had: inserting a level below
    # `own` must not hand its members `all`. Only a scope the owner gave widens anything.
    by_name = {lv["name"]: lv.get("scope", "all") for lv in dept["levels"]}
    by_n = {lv["n"]: lv.get("scope", "all") for lv in dept["levels"]}
    renamed_in_place = len(a.levels) == len(dept["levels"])
    width = {"own": 0, "department": 1, "all": 2}
    levels = []
    for n, lv in enumerate(a.levels, 1):
        if lv.scope is not None:
            scope = lv.scope
        else:
            if lv.name in by_name:
                scope = by_name[lv.name]
            elif renamed_in_place:
                scope = by_n.get(n, "all")
            else:
                scope = "all"  # a new level
            if n in by_n and width[by_n[n]] < width[scope]:
                scope = by_n[n]
        levels.append({"n": n, "name": lv.name, **({} if scope == "all" else {"scope": scope})})
    return [{"op": "replace", "path": f"{at}/levels", "value": levels}]


def add_stage(doc: Doc, a: NewStage) -> Patch:
    value = a.model_dump(exclude={"flow"}, exclude_none=True)
    return [{"op": "add", "path": _ptr("flows", _flow(doc, a.flow), "stages", "-"), "value": value}]


def _start_form(doc: Doc, form: str, label: str) -> Patch:
    """What makes the start form `form` exist: nothing if it does; else a one-row form asking for
    a Title (the field added too, unless the draft has one)."""
    if form in doc.get("forms", {}):
        return []
    title = {"type": "text", "label": "Title", "required": True}
    new = [] if "title" in doc.get("fields", {}) else _new_field(doc, "title", title)
    value = {"sections": [{"key": "main", "title": label, "rows": [[{"field": "title"}]]}]}
    return [*new, {"op": "add", "path": _ptr("forms", form), "value": value}]


def add_flow(doc: Doc, a: NewFlow) -> Patch:
    if a.key in [f["key"] for f in doc["flows"]]:
        raise Conflict(f"Flow '{a.key}' already exists")
    flow = {
        "key": a.key,
        "name": a.name,
        "case_label": a.case_label,
        "case_code": {"pattern": a.case_code},
        "start": {
            "performers": [p.model_dump() for p in a.start_performers],
            "form": a.start_form,
        },
        "stages": [a.first_stage.model_dump(exclude_none=True)],
    }
    form = _start_form(doc, a.start_form, a.case_label)
    return [*form, {"op": "add", "path": "/flows/-", "value": flow}]


def update_flow(doc: Doc, a: FlowChanges) -> Patch:
    at = _ptr("flows", _flow(doc, a.flow))
    return [
        {"op": "replace", "path": f"{at}/name", "value": a.name},
        {"op": "replace", "path": f"{at}/case_label", "value": a.case_label},
        {"op": "replace", "path": f"{at}/case_code", "value": {"pattern": a.case_code}},
    ]


def set_flow_start(doc: Doc, a: FlowStart) -> Patch:
    i = _flow(doc, a.flow)
    start = {"performers": [p.model_dump() for p in a.performers], "form": a.form}
    form = _start_form(doc, a.form, doc["flows"][i]["case_label"])
    return [*form, {"op": "replace", "path": _ptr("flows", i, "start"), "value": start}]


def set_statuses(doc: Doc, a: Statuses) -> Patch:
    """#231: the flow's statuses; a `sets_status` or rule naming one that goes is left for
    validation to name."""
    at = _ptr("flows", _flow(doc, a.flow))
    return _set(
        at, doc["flows"][_flow(doc, a.flow)], {"statuses": [s.model_dump() for s in a.statuses]}
    )


def _flow_task(doc: Doc, flow: str, task_id: str) -> tuple[str, Doc]:
    """A task of `flow` or of a sub-flow it uses."""
    fi = _flow(doc, flow)
    prefixes = (_ptr("flows", fi) + "/",) + tuple(
        _ptr("subflows", e["use"]) + "/" for e in doc["flows"][fi]["stages"] if "use" in e
    )
    found = next(((at, t) for at, t in _tasks(doc) if t["id"] == task_id), None)
    if found is None or not found[0].startswith(prefixes):
        raise NotFound(f"No task '{task_id}' in flow '{flow}'")
    return found


def _member(at: str, holder: Doc, key: str, value: Any) -> Patch:
    """`holder[key] = value`, or the member gone for None, if it was there."""
    if value is None:
        return [{"op": "remove", "path": f"{at}/{key}"}] if key in holder else []
    return (
        [] if holder.get(key) == value else [{"op": "add", "path": f"{at}/{key}", "value": value}]
    )


def _edge(at: str, holder: Doc, key: str, edge: str, status: str | None) -> Patch:
    """One entry of a `sets_status` object (`holder[key]`), which goes when it empties."""
    current = dict(holder.get(key) or {})
    if status is None:
        current.pop(edge, None)
    else:
        current[edge] = status
    return _member(at, holder, key, current or None)


def set_sets_status(doc: Doc, a: SetsStatus) -> Patch:
    t = a.target
    flow = doc["flows"][_flow(doc, t.flow)]
    if a.key is not None and a.key not in {s["key"] for s in flow.get("statuses", [])}:
        raise NotFound(f"No status '{a.key}' in flow '{t.flow}'")
    if t.task is not None:
        if t.stage is not None or t.at is not None or (t.outcome and t.result):
            raise UnprocessableContent("Name a task alone, with an outcome, or with a result")
        at, task = _flow_task(doc, t.flow, t.task)
        if t.outcome is not None:
            i = next(
                (n for n, o in enumerate(task.get("outcomes", [])) if o["id"] == t.outcome), None
            )
            if i is None:
                raise NotFound(f"No outcome '{t.outcome}' on task '{t.task}'")
            return _member(f"{at}/outcomes/{i}", task["outcomes"][i], "sets_status", a.key)
        if t.result is not None:
            if "approval" not in task:
                raise NotFound(f"Task {t.task} has no approval")
            return _edge(f"{at}/approval", task["approval"], "sets_status", t.result, a.key)
        return _member(at, task, "sets_status", a.key)
    if t.stage is not None and t.at is not None and t.outcome is None and t.result is None:
        at = _stage(doc, t.flow, t.stage)
        return _edge(at, JsonPointer(at).resolve(doc), "sets_status", t.at, a.key)
    raise UnprocessableContent("Name a task, or a stage with `at`")


def set_notifications(doc: Doc, a: Notifications) -> Patch:
    at = _ptr("flows", _flow(doc, a.flow))
    flow = doc["flows"][_flow(doc, a.flow)]
    if a.rules is None:  # the defaults
        return [{"op": "remove", "path": f"{at}/notify"}] if "notify" in flow else []
    rules = [r.model_dump() for r in a.rules]
    return (
        []
        if flow.get("notify") == rules
        else [{"op": "add", "path": f"{at}/notify", "value": rules}]
    )


def _kpis_going(doc: Doc, flow: str) -> list[tuple[int, Doc]]:
    """(index, kpi) of the KPIs of `flow` or measuring a stage only `flow` has: validation
    checks a KPI's stages against every flow's, so removing the flow would leave them unknown."""
    keep = {k for f in doc["flows"] if f["key"] != flow for k in _stage_keys(doc, f)}
    gone = {k for f in doc["flows"] if f["key"] == flow for k in _stage_keys(doc, f)} - keep
    return [
        (n, k)
        for n, k in enumerate(doc.get("kpis", []))
        if {k.get("from"), k.get("to")} & gone or k.get("flow") == flow
    ]


def remove_flow(doc: Doc, a: FlowRef) -> Patch:
    """The flow, every page bound to it (case or standard; no `remove_page` could clear one left
    behind) and their menu items; each list's removes run last index first so the pointers hold."""
    i = _flow(doc, a.flow)
    if used := _flow_uses(doc, a.flow):
        raise Conflict(f"Flow '{a.flow}' is used by: {', '.join(used)}")
    apps = doc.get("apps", {})
    pages = [(n, p["key"]) for n, p in enumerate(apps.get("pages", [])) if p.get("flow") == a.flow]
    gone = {key for _, key in pages}
    nav = [n for n, item in enumerate(apps.get("nav", [])) if item["page"] in gone]
    kpis = _kpis_going(doc, a.flow)
    return [
        *({"op": "remove", "path": _ptr("kpis", n)} for n, _ in reversed(kpis)),
        *({"op": "remove", "path": _ptr("apps", "nav", n)} for n in reversed(nav)),
        *({"op": "remove", "path": _ptr("apps", "pages", n)} for n, _ in reversed(pages)),
        {"op": "remove", "path": _ptr("flows", i)},
    ]


def set_flow_policy(doc: Doc, a: FlowPolicy) -> Patch:
    """Each key given sets the flow's member (null removes it, if there); the others stay."""
    at = _ptr("flows", _flow(doc, a.flow))
    current = doc["flows"][_flow(doc, a.flow)]
    patch: Patch = []
    for key in sorted(a.model_fields_set - {"flow", "draft_sha256"}):
        value = getattr(a, key)
        if value is not None:
            dumped = (
                value.model_dump()
                if isinstance(value, BaseModel)
                else [v if isinstance(v, str) else v.model_dump() for v in value]
            )
            patch.append({"op": "add", "path": f"{at}/{key}", "value": dumped})
        elif key in current:
            patch.append({"op": "remove", "path": f"{at}/{key}"})
    return patch


def set_flow_controls(doc: Doc, a: FlowControlsIn) -> Patch:
    """The flow's `controls`, replaced; neither given removes them."""
    fi = _flow(doc, a.flow)
    at = f"{_ptr('flows', fi)}/controls"
    value = {
        k: v.model_dump() for k, v in (("withdraw", a.withdraw), ("hold", a.hold)) if v is not None
    }
    if any(not c["who"] for c in value.values()):
        raise UnprocessableContent("Name who may: `who` needs an entry")
    if value:
        return [{"op": "add", "path": at, "value": value}]
    return [{"op": "remove", "path": at}] if "controls" in doc["flows"][fi] else []


def set_broadcasts(doc: Doc, a: BroadcastsIn) -> Patch:
    """The flow's `broadcasts`, replaced; an empty list removes them."""
    fi = _flow(doc, a.flow)
    at = f"{_ptr('flows', fi)}/broadcasts"
    value = [
        {"key": b.key, "label": b.label, "stages": b.stages, "step": _new([b.step])[0]}
        for b in a.broadcasts
    ]
    if value:
        return [{"op": "add", "path": at, "value": value}]
    return [{"op": "remove", "path": at}] if "broadcasts" in doc["flows"][fi] else []


def add_wait(doc: Doc, a: WaitIn) -> Patch:
    if sum(x is not None for x in (a.until, a.after, a.event)) != 1:
        raise UnprocessableContent("A wait needs exactly one of `until`, `after` and `event`")
    wait: Doc = (
        {"until": a.until}
        if a.until is not None
        else {"after": a.after}
        if a.after is not None
        else {"event": a.event}
    )
    if a.timeout is not None or a.on_timeout is not None:
        on = a.on_timeout.model_dump() if isinstance(a.on_timeout, WaitTimeoutTo) else a.on_timeout
        wait |= {"timeout": a.timeout, "on_timeout": on}
    value = {"id": a.id, "name": a.name, "wait": wait}
    return _insert(_place(doc, a.flow, a.stage, a.before, a.into), value)


def _event(doc: Doc, key: str) -> str:
    return _ptr("events", _index(doc.get("events", []), key, "event"))


def add_event(doc: Doc, a: NewEvent) -> Patch:
    if any(e["key"] == a.key for e in doc.get("events", [])):
        raise Conflict(f"An event {a.key} already exists")
    value = a.model_dump(by_alias=True)
    if "events" in doc:
        return [{"op": "add", "path": "/events/-", "value": value}]
    return [{"op": "add", "path": "/events", "value": [value]}]


def update_event(doc: Doc, a: EventChanges) -> Patch:
    return [{"op": "replace", "path": _event(doc, a.key), "value": a.model_dump(by_alias=True)}]


def _event_waits(doc: Doc, key: str) -> list[str]:
    return [
        f"wait {t['id']}"
        for _, t in _tasks(doc, steps=True)
        if (t.get("wait") or {}).get("event") == key
    ]


def remove_event(doc: Doc, a: EventRef) -> Patch:
    at = _event(doc, a.key)
    _must_be_unused(_event_waits(doc, a.key), f"event {a.key}")
    return [{"op": "remove", "path": at}]


def set_delegable(doc: Doc, a: Delegable) -> Patch:
    fi = _flow(doc, a.flow)
    prefixes = (_ptr("flows", fi) + "/",) + tuple(  # its own tasks and those of its sub-flows
        _ptr("subflows", e["use"]) + "/" for e in doc["flows"][fi]["stages"] if "use" in e
    )
    found = next(((at, t) for at, t in _tasks(doc) if t["id"] == a.task), None)
    if found is None or not found[0].startswith(prefixes):
        raise NotFound(f"No task '{a.task}' in flow '{a.flow}'")
    at, task = found
    if a.delegable:  # the default: the member goes
        return [{"op": "remove", "path": f"{at}/delegable"}] if "delegable" in task else []
    return [{"op": "add", "path": f"{at}/delegable", "value": False}]


def _subflow(doc: Doc, key: str) -> str:
    if key not in doc.get("subflows", {}):
        raise NotFound(f"No sub-flow '{key}'")
    return _ptr("subflows", key)


def _subflow_users(doc: Doc, key: str) -> list[str]:
    """The flows that use sub-flow `key`, in order."""
    return [f["key"] for f in doc["flows"] if any(e.get("use") == key for e in f["stages"])]


def add_subflow(doc: Doc, a: NewSubflow) -> Patch:
    if a.key in doc.get("subflows", {}):
        raise Conflict(f"Sub-flow '{a.key}' already exists")
    value = {
        "name": a.name,
        "stages": [s.model_dump(exclude_none=True) for s in a.stages],
    }
    if "subflows" in doc:
        return [{"op": "add", "path": _ptr("subflows", a.key), "value": value}]
    return [{"op": "add", "path": "/subflows", "value": {a.key: value}}]


def update_subflow(doc: Doc, a: SubflowChanges) -> Patch:
    at = _subflow(doc, a.key)
    patch: Patch = []
    if a.name is not None:
        patch.append({"op": "add", "path": f"{at}/name", "value": a.name})
    if a.stages is not None:
        value = [s.model_dump(exclude_none=True) for s in a.stages]
        patch.append({"op": "add", "path": f"{at}/stages", "value": value})
    return patch


def remove_subflow(doc: Doc, a: SubflowRef) -> Patch:
    at = _subflow(doc, a.key)
    if users := _subflow_users(doc, a.key):
        raise Conflict(f"Sub-flow '{a.key}' is used by flows: {', '.join(users)}")
    return [{"op": "remove", "path": at}]


def use_subflow(doc: Doc, a: SubflowUseIn) -> Patch:
    fi = _flow(doc, a.flow)
    _subflow(doc, a.subflow)
    value = {"use": a.subflow, "key": a.key, "after": a.after}
    return [{"op": "add", "path": _ptr("flows", fi, "stages", "-"), "value": value}]


def remove_subflow_use(doc: Doc, a: SubflowUseRef) -> Patch:
    fi = _flow(doc, a.flow)
    stages = doc["flows"][fi]["stages"]
    si = _index(stages, a.key, "stage")
    if "use" not in stages[si]:
        raise UnprocessableContent(f"'{a.key}' is a stage, not a sub-flow use: use remove_stage")
    blockers = [f"stage '{s['key']}' runs after it" for s in stages if a.key in s.get("after", [])]
    _must_be_unused(blockers, f"Sub-flow use '{a.key}'")
    if len(stages) == 1:
        raise Conflict(f"'{a.key}' is the only stage of flow '{a.flow}': a flow needs a stage")
    return [{"op": "remove", "path": _ptr("flows", fi, "stages", si)}]


def set_after(doc: Doc, a: StageAfter) -> Patch:
    return [{"op": "add", "path": f"{_stage(doc, a.flow, a.stage)}/after", "value": a.after}]


def add_task(doc: Doc, a: TaskIn) -> Patch:
    value = a.task.model_dump(exclude_none=True)
    return [{"op": "add", "path": _insert_at(doc, a.flow, a.stage, a.before), "value": value}]


def add_step(doc: Doc, a: StepIn) -> Patch:
    return [{"op": "add", "path": _insert_at(doc, a.flow, a.stage, a.before), "value": a.step}]


def update_task(doc: Doc, a: TaskChanges) -> Patch:
    at, task = _task(doc, a.task_id, steps=True)
    return _set(at, task, a.model_dump(exclude={"task_id"}))


def move_task(doc: Doc, a: TaskMove) -> Patch:
    if a.into is not None:
        return move_task_into(doc, a)
    _, task = _task(doc, a.task_id, steps=True)
    out = _take(doc, a.task_id)
    at = _insert_at(jsonpatch.apply_patch(doc, out), a.flow, a.stage, a.before)
    return [*out, {"op": "add", "path": at, "value": task}]


def remove_task(doc: Doc, a: TaskRef) -> Patch:
    return _take(doc, a.task_id)


def _step_blocks(at: str, items: list[Doc]) -> Iterator[tuple[str, Doc]]:
    """(pointer, block) for every block of a sequence, nested ones included (#215)."""
    for i, item in enumerate(items):
        here = f"{at}/{i}"
        if "lanes" in item:
            yield here, item
            for li, lane in enumerate(item["lanes"]):
                yield from _step_blocks(f"{here}/lanes/{li}", lane)
        elif "branches" in item:
            yield here, item
            for bi, branch in enumerate(item["branches"]):
                yield from _step_blocks(f"{here}/branches/{bi}/steps", branch["steps"])
            yield from _step_blocks(f"{here}/otherwise", item.get("otherwise", []))
        elif "for_each" in item:  # issue 218
            yield here, item
            yield from _step_blocks(f"{here}/steps", item["steps"])


def _step_block(doc: Doc, flow: str, stage: str, key: str) -> tuple[str, Doc]:
    at = _stage(doc, flow, stage)
    tasks = JsonPointer(at).resolve(doc)["tasks"]
    found = next(((p, b) for p, b in _step_blocks(f"{at}/tasks", tasks) if b["key"] == key), None)
    if found is None:
        raise NotFound(f"No block '{key}' in stage '{stage}'")
    return found


def _place(doc: Doc, flow: str, stage: str, before: str | None, into: Into | None = None) -> str:
    """Where a new item goes: before `before` (a task or block, in `into`'s sequence when
    given), else at the end of that sequence or of the stage."""
    seq = f"{_stage(doc, flow, stage)}/tasks"
    if into is not None:
        at, block = _step_block(doc, flow, stage, into.block)
        if "lanes" in block:
            if into.lane is None or not 0 <= into.lane < len(block["lanes"]):
                raise NotFound(f"No lane {into.lane} in block '{into.block}'")
            seq = f"{at}/lanes/{into.lane}"
        elif "for_each" in block:  # issue 218: its one sequence
            seq = f"{at}/steps"
        elif into.otherwise:
            seq = f"{at}/otherwise"
            if "otherwise" not in block:  # an empty one: made by the first step put there
                return seq
        else:
            if into.branch is None or not 0 <= into.branch < len(block["branches"]):
                raise NotFound(f"No branch {into.branch} in decision '{into.block}'")
            seq = f"{at}/branches/{into.branch}/steps"
    if before is None:
        return f"{seq}/-"
    items = JsonPointer(seq).resolve(doc)
    for i, item in enumerate(items):
        if item.get("id") == before or item.get("key") == before:
            return f"{seq}/{i}"
    raise NotFound(f"No task or block '{before}' in that sequence of stage '{stage}'")


def _rule(when: dict[str, Any]) -> dict[str, Any]:
    try:
        return (
            TypeAdapter(Condition)
            .validate_python(when)
            .model_dump(mode="json", by_alias=True, exclude_none=True)
        )
    except ValidationError as e:
        raise UnprocessableContent(f"Not a rule: {e.errors()[0]['msg']}") from None


def _new(steps: list[NewTask]) -> list[Doc]:
    return [t.model_dump(exclude_none=True) for t in steps]


def _insert(at: str, value: Any) -> Patch:
    """An add at `at`; an `/otherwise` that isn't there yet is made holding the value."""
    if at.endswith("/otherwise"):
        return [{"op": "add", "path": at, "value": [value]}]
    return [{"op": "add", "path": at, "value": value}]


def move_task_into(doc: Doc, a: TaskMove) -> Patch:
    _, task = _task(doc, a.task_id)
    out = _take(doc, a.task_id)
    at = _place(jsonpatch.apply_patch(doc, out), a.flow, a.stage, a.before, a.into)
    return [*out, *_insert(at, task)]


def add_decision(doc: Doc, a: DecisionIn) -> Patch:
    if not a.branches or any(not b.steps for b in a.branches):
        raise UnprocessableContent("A decision needs a branch, and each branch a step")
    value: Doc = {
        "key": a.key,
        "name": a.name,
        "mode": a.mode,
        "branches": [
            {"label": b.label, "when": _rule(b.when), "steps": _new(b.steps)} for b in a.branches
        ],
    }
    if a.otherwise:
        value["otherwise"] = _new(a.otherwise)
    return _insert(_place(doc, a.flow, a.stage, a.before), value)


def update_decision(doc: Doc, a: DecisionChanges) -> Patch:
    at, block = _step_block(doc, a.flow, a.stage, a.key)
    if "branches" not in block:
        kind = "for-each" if "for_each" in block else "parallel block"
        raise UnprocessableContent(f"'{a.key}' is a {kind}, not a decision")
    old = block["branches"]
    if not a.branches:
        raise UnprocessableContent("A decision needs a branch: remove it with remove_step_block")
    dropped = old[len(a.branches) :]
    if dropped and not a.confirmed:
        gone = [t["id"] for b in dropped for t in tasks_in(b["steps"])]
        raise UnprocessableContent(
            f"Leaving out branches removes their tasks ({', '.join(gone)}): ask the owner, then"
            " send confirmed: true"
        )
    branches = []
    for i, b in enumerate(a.branches):
        if b.steps is None:
            if i >= len(old):
                raise UnprocessableContent(f"Branch {i} is new: give its steps")
            steps = old[i]["steps"]
        elif i < len(old):
            raise UnprocessableContent(
                f"Branch {i} exists: send steps null to keep them, and move tasks with move_task"
            )
        elif not b.steps:
            raise UnprocessableContent(f"Branch {i} needs a step")
        else:
            steps = _new(b.steps)
        branches.append({"label": b.label, "when": _rule(b.when), "steps": steps})
    return [
        {"op": "add", "path": f"{at}/name", "value": a.name},
        {"op": "add", "path": f"{at}/mode", "value": a.mode},
        {"op": "add", "path": f"{at}/branches", "value": branches},
    ]


def add_parallel(doc: Doc, a: ParallelIn) -> Patch:
    if len(a.lanes) < 2 or any(not lane for lane in a.lanes):
        raise UnprocessableContent("A parallel block needs two lanes, each with a step")
    value = {"key": a.key, "lanes": [_new(lane) for lane in a.lanes]}
    return _insert(_place(doc, a.flow, a.stage, a.before), value)


def add_for_each(doc: Doc, a: ForEachIn) -> Patch:
    """Issue 218: a for-each block of new tasks over a list field."""
    if not a.steps:
        raise UnprocessableContent("A for-each needs a step")
    value = {"key": a.key, "for_each": a.field, "steps": _new(a.steps)}
    if a.order == "sequential":  # issue 262; parallel is the default, left out
        value["order"] = a.order
    if a.until:
        value["until"] = _rule(a.until)
    return _insert(_place(doc, a.flow, a.stage, a.before), value)


def add_lane(doc: Doc, a: LaneIn) -> Patch:
    at, block = _step_block(doc, a.flow, a.stage, a.block)
    if "for_each" in block:
        raise UnprocessableContent(f"'{a.block}' is a for-each: it has no lanes")
    if "lanes" not in block:
        raise UnprocessableContent(f"'{a.block}' is a decision: add a branch with update_decision")
    if not a.steps:
        raise UnprocessableContent("A lane needs a step")
    return [{"op": "add", "path": f"{at}/lanes/-", "value": _new(a.steps)}]


def remove_lane(doc: Doc, a: LaneRef) -> Patch:
    at, block = _step_block(doc, a.flow, a.stage, a.block)
    lanes = block.get("lanes")
    if lanes is None or not 0 <= a.lane < len(lanes):
        raise NotFound(f"No lane {a.lane} in block '{a.block}'")
    if lanes[a.lane] and not a.confirmed:
        gone = ", ".join(t["id"] for t in tasks_in(lanes[a.lane]))
        raise UnprocessableContent(
            f"The lane holds {gone}: ask the owner, then send confirmed: true"
        )
    if len(lanes) == 2:  # one lane left: the block becomes its steps
        return _splice(at, lanes[1 - a.lane])
    return [{"op": "remove", "path": f"{at}/lanes/{a.lane}"}]


def remove_step_block(doc: Doc, a: StepBlockRef) -> Patch:
    at, block = _step_block(doc, a.flow, a.stage, a.block)
    if not a.confirmed:
        raise UnprocessableContent("Ask the owner first, then send confirmed: true")
    if not a.keep_steps:
        return [{"op": "remove", "path": at}]
    if "lanes" in block:
        steps = [x for lane in block["lanes"] for x in lane]
    elif "for_each" in block:
        steps = list(block["steps"])
    else:
        steps = [x for b in block["branches"] for x in b["steps"]]
        steps += block.get("otherwise", [])
    return _splice(at, steps) if steps else [{"op": "remove", "path": at}]


def _batch_steps(doc: Doc, a: Batch):
    """Yield (i, op, tool, args, work, patch) per op: `work` is the copy before its patch, which
    is applied before the next. An op that doesn't fit or is refused raises, named by its index."""
    work = doc
    for i, op in enumerate(a.ops):
        who = f"op {i} ({op.tool})"
        t = TOOLS.get(op.tool)
        if t is None:
            raise UnprocessableContent(f"{who}: no such tool")
        if (
            t.edit is None
            or t.check is not None
            or op.tool == "apply_batch"
            or op.tool.startswith("remove_")
        ):
            raise UnprocessableContent(f"{who}: can't be part of a batch")
        at = f"ops[{i}].args."
        try:
            args = t.args.model_validate({**op.args, "draft_sha256": a.draft_sha256})
            patch = t.edit(work, args)
        except ValidationError as e:
            errors = [
                FieldError(path=at + loc_to_path(x["loc"]), message=x["msg"]) for x in e.errors()
            ]
            raise UnprocessableContent(f"{who}: the arguments don't fit", errors=errors) from None
        except ApiError as e:
            errors = [FieldError(path=at + x.path, message=x.message) for x in e.errors or []]
            raise UnprocessableContent(f"{who}: {e.detail}", errors=errors) from None
        yield i, op, t, args, work, patch
        work = jsonpatch.apply_patch(work, patch)


def apply_batch(doc: Doc, a: Batch) -> Patch:
    """Each op's own edit on a working copy; the patches concatenated. An op that doesn't fit or
    is refused aborts the batch, named by its 0-based index."""
    out: Patch = []
    for *_, patch in _batch_steps(doc, a):
        out += patch
    return out


def explain_batch(doc: Doc, a: Batch) -> str:
    """Each op's own explanation, taken on the working copy just before its edit. A failing op
    stops the walk; apply_batch reports the error."""
    notes = []
    try:
        for i, op, t, args, work, _ in _batch_steps(doc, a):
            if t.explain is not None and (text := t.explain(work, args)):
                notes.append(f"op {i} ({op.tool}): {text}")
    except ApiError:
        pass
    return "; ".join(notes)


def update_stage(doc: Doc, a: StageChanges) -> Patch:
    at = _stage(doc, a.flow, a.stage)
    if a.department is not None:
        _department(doc, a.department)
    values = {"name": a.name, "department": a.department, "sla_days": a.sla_days}
    values |= {"short": a.short or None, "icon": a.icon or None}
    if a.run_if:
        values["run_if"] = _rule(a.run_if)
    patch: Patch = [
        {"op": "add", "path": f"{at}/{k}", "value": v} for k, v in values.items() if v is not None
    ]
    stage = JsonPointer(at).resolve(doc)
    cleared = {"run_if": a.run_if == {}, "short": a.short == "", "icon": a.icon == ""}
    patch += [
        {"op": "remove", "path": f"{at}/{k}"} for k, on in cleared.items() if on and k in stage
    ]
    return patch


def _watches(doc: Doc, flow: str, stage: str | None) -> str:
    """The stage (or flow) holding the watches."""
    return _stage(doc, flow, stage) if stage else _ptr("flows", _flow(doc, flow))


def _watch(doc: Doc, a: WatchChanges | WatchRef) -> tuple[str, Doc]:
    at = _watches(doc, a.flow, a.stage)
    found = JsonPointer(at).resolve(doc).get("watch", [])
    i = _index(found, a.key, "watch")
    return f"{at}/watch/{i}", found[i]


def _then(add_step: NewTask | None, notify: list[dict[str, Any]] | None) -> Doc:
    if (add_step is None) == (notify is None):
        raise UnprocessableContent("A watch does one thing: give add_step or notify")
    return {"add_step": _new([add_step])[0]} if add_step else {"notify": notify}


def add_watch(doc: Doc, a: NewWatch) -> Patch:
    at = _watches(doc, a.flow, a.stage)
    watch = {"key": a.key, "when": _rule(a.when), "then": _then(a.add_step, a.notify)}
    watch |= {"repeat": True} if a.repeat else {}
    if "watch" in JsonPointer(at).resolve(doc):
        return [{"op": "add", "path": f"{at}/watch/-", "value": watch}]
    return [{"op": "add", "path": f"{at}/watch", "value": [watch]}]


def update_watch(doc: Doc, a: WatchChanges) -> Patch:
    at, watch = _watch(doc, a)
    new = dict(watch)
    if a.when is not None:
        new["when"] = _rule(a.when)
    if a.add_step is not None or a.notify is not None:
        new["then"] = _then(a.add_step, a.notify)
    if a.repeat is not None:
        new.pop("repeat", None)
        new |= {"repeat": True} if a.repeat else {}
    return [{"op": "replace", "path": at, "value": new}]


def set_cleanup(doc: Doc, a: CleanupIn) -> Patch:
    """Issue 247: the stage's `cleanup`, replaced; no steps removes it."""
    at = _stage(doc, a.flow, a.stage)
    if a.steps:
        return [{"op": "add", "path": f"{at}/cleanup", "value": _new(a.steps)}]
    stage = JsonPointer(at).resolve(doc)
    return [{"op": "remove", "path": f"{at}/cleanup"}] if "cleanup" in stage else []


def remove_watch(doc: Doc, a: WatchRef) -> Patch:
    return [{"op": "remove", "path": _watch(doc, a)[0]}]


def explain_stage(doc: Doc, a: StageChanges) -> str:
    stage = JsonPointer(_stage(doc, a.flow, a.stage)).resolve(doc)
    if a.department is None or a.department == stage["department"]:
        return ""
    others = [
        f"{t['id']} ({t['performer']['department']} L{t['performer']['level']})"
        for t in tasks_in(stage_steps(stage))
        if t["performer"].get("department", a.department) != a.department
    ]
    if not others:
        return ""
    return "Tasks keep their performers; these name another department: " + ", ".join(others)


def remove_stage(doc: Doc, a: StageRef) -> Patch:
    at = _stage(doc, a.flow, a.stage)
    stage = JsonPointer(at).resolve(doc)
    flow = doc["flows"][_flow(doc, a.flow)]
    blockers = [
        f"stage '{s['key']}' runs after it" for s in flow["stages"] if a.stage in s.get("after", [])
    ]
    mine = list(tasks_in(stage_steps(stage)))
    here = {t["id"] for t in mine}
    held = set().union(*(_form_fields(doc, t.get("form")) for t in mine)) if mine else set()
    held -= _form_fields(doc, flow["start"]["form"])
    for _, t in _tasks(doc):
        if t["id"] not in here:
            held -= _form_fields(doc, t.get("form"))
    blockers += [
        f"task '{t['id']}' shows field '{f}', which only stage '{a.stage}' collects"
        for _, t in _tasks(doc)
        if t["id"] not in here
        for f in t.get("show", [])
        if f in held
    ]
    others = {k for f in doc["flows"] if f is not flow for k in _stage_keys(doc, f)}
    if a.stage not in others:  # a KPI's stages are checked against every flow's
        blockers += [
            f"KPI '{k['key']}' measures it"
            for k in doc.get("kpis", [])
            if a.stage in (k.get("from"), k.get("to"))
        ]
    first = doc["flows"][0]["key"]
    for page in doc.get("apps", {}).get("pages", []):
        for blocks in page.get("regions", {}).values():
            for b in blocks:
                props = b.get("props", {})
                if props.get("flow", first) != a.flow:
                    continue
                named = (
                    [t.get("stage") for t in props.get("tiles", [])]
                    if b["block"] in ("kpi_strip", "welcome_hero")
                    else props.get("stages", [])
                    if b["block"] == "case_table"
                    else [props.get("measure", {}).get("stage_done")]
                    if b["block"] == "trend_chart"
                    else []
                )
                if a.stage in named:
                    blockers.append(f"{b['block']} block on page '{page['key']}' names it")
    _must_be_unused(blockers, f"Stage '{a.stage}'")
    return [{"op": "remove", "path": at}]


def remove_department(doc: Doc, a: DepartmentRef) -> Patch:
    at = _department(doc, a.key)
    _must_be_unused(_department_uses(doc, a.key), f"Department '{a.key}'")
    return [{"op": "remove", "path": at}]


def set_show(doc: Doc, a: ShowIn) -> Patch:
    at, task = _task(doc, a.task_id)
    return _set(at, task, {"show": a.show})


def set_skip_if(doc: Doc, a: SkipIn) -> Patch:
    at, task = _task(doc, a.task_id)
    return _set(at, task, {"skip_if": _rule(a.skip_if) if a.skip_if is not None else None})


def set_routes(doc: Doc, a: RoutesIn) -> Patch:
    at, task = _task(doc, a.task_id)
    if a.routes and task.get("outcomes"):  # the compiler follows the buttons and drops the routes
        raise UnprocessableContent(
            f"{a.task_id} has outcomes, which already say where each button leads: set their `to`"
            " with set_outcomes, or remove the outcomes first"
        )
    return _set(
        at,
        task,
        {"route": [{"when": _rule(r.when), "to": r.to, "label": r.label} for r in a.routes]},
    )


def set_performer(doc: Doc, a: PerformerIn) -> Patch:
    at, _ = _task(doc, a.task_id)
    return [{"op": "add", "path": f"{at}/performer", "value": a.performer.model_dump()}]


def renumber_levels(doc: Doc, a: Renumber) -> Patch:
    dept = _dept(doc, a.department)
    move: dict[int, int] = {}
    for m in a.mapping:
        if m.from_n in move:
            raise UnprocessableContent(f"Level {m.from_n} is moved twice")
        move[m.from_n] = m.to_n
    have = sorted(lv["n"] for lv in dept["levels"])
    if missing := sorted(set(move) - set(have)):
        raise UnprocessableContent(f"{a.department} has no level {missing[0]}")
    if bad := sorted(to for to in move.values() if not 1 <= to <= len(have)):
        raise UnprocessableContent(f"Level {bad[0]} is outside 1..{len(have)}")
    after = [move.get(n, n) for n in have]
    if len(set(after)) != len(after):
        raise UnprocessableContent("Two levels would get the same number")
    if after != sorted(after) and (found := _threshold_uses(doc, a.department)):
        raise UnprocessableContent(
            "These levels would change order, and a threshold (level n or above) wouldn't keep"
            " its meaning: " + "; ".join(found)
        )
    done = copy.deepcopy(doc)
    _renumber(done, a.department, move)
    return jsonpatch.make_patch(doc, done).patch


def _threshold_uses(doc: Doc, key: str) -> list[str]:
    """Where department `key` is a threshold ("<key>:n" or hidden_below_level), not a level
    that is simply named."""

    def has(entries: list[str] | None) -> bool:
        return any(e.partition(":")[0] == key and ":" in e for e in entries or [])

    found = []
    for fk, form in doc.get("forms", {}).items():
        for sec in form["sections"]:
            below = sec.get("hidden_below_level")
            if (below and below["department"] == key) or has(sec.get("visible_to")):
                found.append(f"section '{sec['key']}' of form {fk}")
    found += [
        f"page '{p['key']}'"
        for p in doc.get("apps", {}).get("pages", [])
        if has(p.get("visible_to"))
    ]
    found += [
        f"menu item '{n['page']}'"
        for n in doc.get("apps", {}).get("nav", [])
        if has(n["visible_to"])
    ]
    found += [f"KPI '{k['key']}'" for k in doc.get("kpis", []) if has(k.get("visible_to"))]
    ruled = _rule_levels([doc["flows"], doc.get("subflows", {})])
    if any(at["department"] == key for at in ruled):
        found.append("a rule on the level of whoever started the case")
    return found


def _renumber(doc: Doc, key: str, move: dict[int, int]) -> None:
    def level(at: Doc, name: str = "level") -> None:
        if at.get("department") == key and at.get(name) in move:
            at[name] = move[at[name]]

    def entries(found: list[str] | None) -> list[str] | None:
        out = []
        for entry in found or []:
            try:
                rule = audience.parse(entry)
            except ValueError:
                rule = None
            if rule is None or rule[0] != key or ":" not in entry or rule[1] not in move:
                out.append(entry)  # a plain "<dept>" is every level: it stays
            else:
                out.append(f"{key}:{move[rule[1]]}")
        return found and out

    for d in doc["org"]["departments"]:
        if d["key"] == key:
            for lv in d["levels"]:
                lv["n"] = move.get(lv["n"], lv["n"])
            d["levels"].sort(key=lambda lv: lv["n"])
    for flow in doc["flows"]:
        for p in flow["start"]["performers"]:
            level(p)
    for _, t in _tasks(doc):
        level(t["performer"])
        for c in t.get("approval", {}).get("chain", []):
            level(policy.approver(c))
        for _, to in _escalations(t):
            level(to)
    for at in _rule_levels([doc["flows"], doc.get("subflows", {})]):
        level(at)
    for form in doc.get("forms", {}).values():
        for sec in form["sections"]:
            if sec.get("hidden_below_level"):
                level(sec["hidden_below_level"])
            if "visible_to" in sec:
                sec["visible_to"] = entries(sec["visible_to"])
    for pg in doc.get("apps", {}).get("pages", []):
        if "visible_to" in pg:
            pg["visible_to"] = entries(pg["visible_to"])
    for item in doc.get("apps", {}).get("nav", []):
        item["visible_to"] = entries(item["visible_to"])
    for holder, at, _ in list(_rule_groups(doc)):
        if (n := _level_of(holder[at], key)) in move:
            holder[at] = f"{key}__L{move[n]}"


def explain_renumber(doc: Doc, a: Renumber) -> str:
    dept = _dept(doc, a.department)
    names = {lv["n"]: lv["name"] for lv in dept["levels"]}
    parts = []
    for m in a.mapping:
        if m.from_n == m.to_n:
            continue
        uses = _department_uses(doc, a.department, m.from_n)
        parts.append(
            f"{a.department}:{m.from_n} ({names.get(m.from_n, '?')}) becomes "
            f"{a.department}:{m.to_n}" + (f", used by {'; '.join(uses)}" if uses else ", not used")
        )
    return "; ".join(parts)


def explain_levels(doc: Doc, a: Levels) -> str:
    dept = _dept(doc, a.department)
    new = [lv.name for lv in a.levels]
    parts = []
    for n, name in enumerate(lv["name"] for lv in dept["levels"]):
        n += 1
        if n > len(new):  # set_levels refuses a removal while it is in use
            parts.append(f"{a.department}:{n} ({name}) removed")
            continue
        if new[n - 1] == name:
            continue
        change = f"renamed {new[n - 1]}"
        uses = _department_uses(doc, a.department, n)
        parts.append(
            f"{a.department}:{n} ({name}) {change}"
            + (f", used by {'; '.join(uses)}" if uses else ", not used")
        )
    return "; ".join(parts)


def set_outcomes(doc: Doc, a: Outcomes) -> Patch:
    at, task = _task(doc, a.task_id)
    value = a.model_dump(exclude_none=True)["outcomes"]
    kept = {o["id"]: o["sets_status"] for o in task.get("outcomes", []) if o.get("sets_status")}
    for o in value:  # an outcome that stays keeps the status it sets (#231)
        if o["id"] in kept:
            o["sets_status"] = kept[o["id"]]
    return _set(at, task, {"outcomes": value})  # none: the key goes


def set_approval_chain(doc: Doc, a: ApprovalChain) -> Patch:
    at, task = _task(doc, a.task_id)
    if a.chain:
        old = task.get("approval") or {}
        # #217: what this tool can't say, it mustn't drop
        if any(c.get("when") or policy.dept_level(c) is None for c in old.get("chain", [])):
            raise UnprocessableContent(
                f"The approval of {a.task_id} has conditional, relative or by-field steps; change"
                " it in the editor"
            )
        value = a.model_dump(exclude={"task_id", "send_back_to", "reject_reasons", "on_reject"})
        value["chain"] = [_chain_step(c) for c in a.chain]
        # written always: a draft still at schema v2 migrates at publish, and a missing key would
        # become `allow_self: true` there (#217); only the owner turns separation of duties off
        value["allow_self"] = bool(old.get("allow_self", False))
        if len(a.send_back_to) == 1:
            value["send_back_to"] = a.send_back_to[0]
        elif a.send_back_to:
            value["send_back_to"] = a.send_back_to
        if sla := task.get("approval", {}).get("sla"):
            value["sla"] = sla  # replacing the chain keeps its SLA (#219)
        if sets := task.get("approval", {}).get("sets_status"):
            value["sets_status"] = sets  # and the statuses it sets (#231)
        if a.reject_reasons:
            for x in a.reject_reasons:  # as zm_schema's Option (the strict schema can't say it)
                if not 1 <= len(x.id) <= 80 or not 1 <= len(x.label) <= 200:
                    raise UnprocessableContent(
                        "A reason needs an id of 1-80 and a label of 1-200 characters"
                    )
            value["reject_reasons"] = [x.model_dump() for x in a.reject_reasons]
        if a.on_reject == "end_stage":
            value["on_reject"] = "end_stage"
        elif a.on_reject != "close_case":  # the default, left out
            value["on_reject"] = {"to": a.on_reject}
        return [{"op": "add", "path": f"{at}/approval", "value": value}]
    return [{"op": "remove", "path": f"{at}/approval"}] if "approval" in task else []


def _chain_step(c: ChainStep) -> Doc:
    """A chain link as the schema has it; issue 218's `mode` only when it isn't `one`."""
    step: Doc = {"approver": {"department": c.department, "level": c.level}}
    if c.mode == "all":
        step |= {"mode": "all", "of": c.of}
    elif c.mode == "at_least":
        step |= {"mode": "at_least", "of": c.of, "k": c.k}
    return step


def _chain_words(c: ChainStep) -> str:
    who = f"{c.department} L{c.level}"
    if c.mode == "all":
        return f"{who} (all {c.of})"
    return f"{who} ({c.k} of {c.of})" if c.mode == "at_least" else who


def set_sla(doc: Doc, a: SlaIn) -> Patch:
    at, task = _task(doc, a.task_id)
    holder = task
    if a.on == "approval":
        if "approval" not in task:
            raise NotFound(f"Task {a.task_id} has no approval")
        at, holder = f"{at}/approval", task["approval"]
    if a.sla is not None:
        return [{"op": "add", "path": f"{at}/sla", "value": a.sla}]
    return [{"op": "remove", "path": f"{at}/sla"}] if "sla" in holder else []


def _slot_section(doc: Doc, task: Doc, a: DocumentSlot) -> tuple[int | None, Doc]:
    """The form's section that gets the slot: (its index, it), or (None, the one to make)."""
    sections = _form(doc, task["form"])["sections"]
    if a.section is not None:
        found = [i for i, sec in enumerate(sections) if sec["key"] == a.section]
        if not found:
            raise UnprocessableContent(f"Form '{task['form']}' has no section '{a.section}'")
        return found[0], sections[found[0]]
    for i, sec in enumerate(sections):
        if (
            sec["title"] == "Documents"
            and not sec.get("visible_to")
            and not sec.get("hidden_below_level")
        ):
            return i, sec
    taken = {sec["key"] for sec in sections}
    key = next(
        k for k in ("documents", *(f"documents_{i}" for i in range(2, 99))) if k not in taken
    )
    return None, {"key": key, "title": "Documents", "rows": []}


def _slot_task(doc: Doc, a: DocumentSlot) -> Doc:
    _, task = _task(doc, a.task_id)
    if task.get("form") is None:
        raise UnprocessableContent(
            f"Task '{a.task_id}' has no form: arrange one, then set it with update_task"
        )
    return task


def add_document_slot(doc: Doc, a: DocumentSlot) -> Patch:
    task = _slot_task(doc, a)
    rule = a.model_dump(include={"accept", "max_mb", "keep_versions", "min_files", "max_files"})
    rule = {k: v for k, v in rule.items() if v is not None}
    field = {"type": "document", "label": a.label, "required": a.required, "document": rule}
    if a.required_if:
        field["required_if"] = _rule(a.required_if)
    i, section = _slot_section(doc, task, a)
    if i is None:
        at = _ptr("forms", task["form"], "sections", "-")
        row = {"op": "add", "path": at, "value": {**section, "rows": [[{"field": a.key}]]}}
    else:
        at = _ptr("forms", task["form"], "sections", i, "rows", "-")
        row = {"op": "add", "path": at, "value": [{"field": a.key}]}
    return [*_new_field(doc, a.key, field), row]


def explain_document_slot(doc: Doc, a: DocumentSlot) -> str:
    _, section = _slot_section(doc, _slot_task(doc, a), a)
    who = ", ".join(section.get("visible_to") or []) or "everyone"
    return f"in section {section['title']}, visible to {who}"


def update_document_slot(doc: Doc, a: DocumentSlotChanges) -> Patch:
    at = _field(doc, a.key)
    if doc["fields"][a.key]["type"] != "document":
        raise UnprocessableContent(f"Field '{a.key}' is not a document slot")
    values = a.model_dump(exclude={"key"})
    return [
        {
            "op": "add",
            "path": f"{at}/{k if k in ('label', 'required') else 'document/' + k}",
            "value": v,
        }
        for k, v in values.items()
        if v is not None
    ]


def _field_rules(a: NewField | FieldChanges) -> Doc:
    """A field's checks and rules (issue 221) as the draft holds them; null ones as None."""
    return {
        "validate": a.validate_ or None,
        "visible_if": _rule(a.visible_if) if a.visible_if else None,
        "required_if": _rule(a.required_if) if a.required_if else None,
    }


LOOKUP_KEYS = ("source", "show", "fills", "allow_self")


def _picks_from(a: NewField | FieldChanges) -> Doc:
    """A field's lookup and list options (S3-56) as the draft holds them; unset ones as None."""
    lookup = a.lookup or {}
    out: Doc = {k: lookup.get(k) or None for k in LOOKUP_KEYS}
    out["options_from"] = a.options_from or None
    return out


def add_field(doc: Doc, a: NewField) -> Patch:
    field = a.model_dump(
        exclude={"key", "validate_", "visible_if", "required_if", "lookup", "options_from"}
    )
    field |= _field_rules(a)
    # S3-56: checked by the draft's validation; unset ones not written
    field |= {k: v for k, v in _picks_from(a).items() if v is not None}
    for empty in ("options", "template_rows", "seed_from", "formula", "help", *_field_rules(a)):
        if not field[empty]:
            del field[empty]
    return _new_field(doc, a.key, field)


def _list(doc: Doc, key: str) -> str:
    return _ptr("lists", _index(doc.get("lists", []), key, "List"))


def add_list(doc: Doc, a: NewList) -> Patch:
    """A data list (S3-56): its columns; its rows are the client admin's to keep."""
    if any(x["key"] == a.key for x in doc.get("lists", [])):
        raise Conflict(f"List '{a.key}' already exists")
    value = a.model_dump(mode="json")
    if "lists" in doc:
        return [{"op": "add", "path": "/lists/-", "value": value}]
    return [{"op": "add", "path": "/lists", "value": [value]}]


def update_list(doc: Doc, a: NewList) -> Patch:
    """A list's label and columns, all of them; its rows keep their values."""
    return [{"op": "replace", "path": _list(doc, a.key), "value": a.model_dump(mode="json")}]


def update_field(doc: Doc, a: FieldChanges) -> Patch:
    values = a.model_dump(
        exclude={"key", "validate_", "visible_if", "required_if", "lookup", "options_from"}
    )
    for unset in ("seed_from", "formula", "help"):  # "" = none: removed, never stored empty
        values[unset] = values[unset] or None
    return _set(_field(doc, a.key), doc["fields"][a.key], values | _field_rules(a) | _picks_from(a))


def remove_field(doc: Doc, a: FieldRef) -> Patch:
    """Hides it from new forms (S2-25): the key and every stored value stay, so it is safe for
    fields running cases have filled."""
    if used := _field_uses(doc, a.key):
        raise Conflict(f"Field '{a.key}' is used by: {', '.join(used)}")
    return [{"op": "add", "path": f"{_field(doc, a.key)}/hidden", "value": True}]


def arrange_form(doc: Doc, a: FormLayout) -> Patch:
    for section in a.sections:
        _no_empty_audience(section.visible_to, f"Section {section.key}")
    value = a.model_dump(include={"sections"}, exclude_none=True)
    return [{"op": "add", "path": _ptr("forms", a.form), "value": value}]


def remove_form(doc: Doc, a: FormToRemove) -> Patch:
    _form(doc, a.form)
    if users := _task_forms(doc).get(a.form):
        raise UnprocessableContent(f"Form '{a.form}' is still used by: {users}")
    return [{"op": "remove", "path": _ptr("forms", a.form)}]


# ponytail: these take a draft's `apps.pages`/`nav` and a page's `regions` as there (every
# template has them); without them a change is refused as "the patch doesn't apply".
def _no_empty_audience(visible_to: list[str] | None, what: str) -> None:
    # an empty list would be dropped as "no rule" (everyone): refuse it rather than widen access
    if visible_to == []:
        raise UnprocessableContent(f"{what}: visible_to can't be empty; null shows it to everyone")


def set_page(doc: Doc, a: PageIn) -> Patch:
    _no_empty_audience(a.visible_to, f"Page {a.key}")
    if a.key not in [p["key"] for p in doc.get("apps", {}).get("pages", [])]:
        page = {**a.model_dump(exclude_none=True), "regions": {}}
        return [{"op": "add", "path": "/apps/pages/-", "value": page}]
    i, page = _page(doc, a.key)
    return _set(_ptr("apps", "pages", i), page, a.model_dump(exclude={"key"}))


def place_block(doc: Doc, a: NewBlock) -> Patch:
    i, page = _page(doc, a.page)
    placed = [*page.get("regions", {}).get(a.region, [])]
    at = len(placed) if a.index is None else a.index
    if not 0 <= at <= len(placed):
        raise NotFound(f"No position {a.index} in region '{a.region}' of page '{a.page}'")
    placed.insert(at, {"block": a.block, "props": a.props})
    return [{"op": "add", "path": _ptr("apps", "pages", i, "regions", a.region), "value": placed}]


def update_block(doc: Doc, a: BlockProps) -> Patch:
    return [{"op": "add", "path": f"{_block(doc, a)}/props", "value": a.props}]


def remove_block(doc: Doc, a: BlockAt) -> Patch:
    return [{"op": "remove", "path": _block(doc, a)}]


def remove_page(doc: Doc, a: PageToRemove) -> Patch:
    i, _ = _page(doc, a.page)
    items = [f"menu item '{n['label']}'" for n in doc["apps"].get("nav", []) if n["page"] == a.page]
    _must_be_unused(items, f"Page '{a.page}'")
    return [{"op": "remove", "path": _ptr("apps", "pages", i)}]


def add_nav_item(doc: Doc, a: NavItemAt) -> Patch:
    menu = doc.get("apps", {}).get("nav", [])
    at = len(menu) if a.index is None else a.index
    if not 0 <= at <= len(menu):
        raise NotFound(f"No position {a.index} in the menu of {len(menu)} items")
    _no_empty_audience(a.visible_to, f"Menu item {a.page}")
    item = {
        "page": a.page,
        "label": a.label,
        "visible_to": ["*"] if a.visible_to is None else a.visible_to,
    }
    return [{"op": "add", "path": _ptr("apps", "nav", at), "value": item}]


def remove_nav_item(doc: Doc, a: NavRef) -> Patch:
    found = [i for i, n in enumerate(doc.get("apps", {}).get("nav", [])) if n["page"] == a.page]
    if not found:
        raise NotFound(f"No menu item for page '{a.page}'")
    return [{"op": "remove", "path": _ptr("apps", "nav", i)} for i in reversed(found)]


def set_nav(doc: Doc, a: Nav) -> Patch:
    return [{"op": "add", "path": "/apps/nav", "value": a.model_dump()["items"]}]


# --- reads ---------------------------------------------------------------------------------------


async def _draft(ctx: ClientContext) -> tuple[Doc, str]:
    """The draft and the sha256 an edit names to say it read this one."""
    async with ctx.db.connect() as conn:
        return await drafts.read(conn)


def overview(doc: Doc) -> Doc:
    """The pages without their blocks and the menu, first so that a cut overview still names
    them; departments, every flow's stages and tasks, and the fields. get_page, get_task and
    get_form then open them."""

    uses = _role_uses(doc)
    return {
        "pages": [
            {k: v for k, v in p.items() if k != "regions"}
            for p in doc.get("apps", {}).get("pages", [])
        ],
        "nav": doc.get("apps", {}).get("nav", []),
        "kpis": doc.get("kpis", []),
        "kpi_scope": doc.get("kpi_scope", "viewer"),
        "lists": doc.get("lists", []),
        "departments": [
            {"key": d["key"], "name": d["name"], "levels": [lv["name"] for lv in d["levels"]]}
            for d in doc["org"]["departments"]
        ],
        "roles": [{**r, "used_by": uses.get(r["key"], [])} for r in doc["org"].get("roles", [])],
        "flows": [
            {
                "key": f["key"],
                "name": f["name"],
                "case_label": f["case_label"],
                "case_code": f["case_code"]["pattern"],
                "starters": [
                    f"{p['department']} L{p['level']}{'+' if p.get('or_above') else ''}"
                    if "department" in p
                    else json.dumps(p, separators=(",", ":"))
                    for p in f["start"]["performers"]
                ],
                "stages": [
                    {"use": s["use"], "key": s["key"], "after": s.get("after", [])}
                    if "use" in s
                    else _stage_brief(s)
                    for s in f["stages"]
                ],
            }
            for f in doc["flows"]
        ],
        "subflows": [
            {
                "key": k,
                "name": sub["name"],
                "used_by": _subflow_users(doc, k),
                "stages": [_stage_brief(s) for s in sub["stages"]],
            }
            for k, sub in doc.get("subflows", {}).items()
        ],
        "fields": {
            k: {x: f[x] for x in ("type", "label", "hidden") if x in f}
            for k, f in doc.get("fields", {}).items()
        },
        "forms": {
            k: [
                {
                    "key": s["key"],
                    **{x: s[x] for x in ("visible_to", "hidden_below_level") if x in s},
                }
                for s in form["sections"]
            ]
            for k, form in sorted(doc.get("forms", {}).items())
        },
        "rules": {
            k: {
                "name": t["name"],
                "inputs": t["inputs"],
                "outputs": [o["key"] for o in t["outputs"]],
                "rows": len(t["rows"]),
                "used_at": rule_tables.uses(doc, k),
            }
            for k, t in sorted(doc.get("rules", {}).items())
        },
    }


def brief(t: Doc) -> Doc:
    parts = [
        f"appr:{len(t['approval']['chain'])}" if "approval" in t else "",
        f"out:{len(t['outcomes'])}" if t.get("outcomes") else "",
        "skip" if "skip_if" in t else "",
        "route" if t.get("route") else "",
        "sla" if t.get("sla") or t.get("approval", {}).get("sla") else "",
    ]
    flags = ",".join(p for p in parts if p)
    more = {"rule": t["rule"]} if "rule" in t else {}  # a rule step (#228)
    return {"id": t["id"], "name": t["name"], **more, **({"flags": flags} if flags else {})}


def _stage_brief(s: Doc) -> Doc:
    return {
        "key": s["key"],
        "name": s["name"],
        "department": s["department"],
        "after": s.get("after", []),
        "tasks": _items_brief(s["tasks"]),
    }


def _items_brief(items: list[Doc]) -> list[Doc]:
    """A sequence as the overview shows it: tasks by id and name, blocks with their steps."""
    out: list[Doc] = []
    for i in items:
        if "lanes" in i:
            out.append({"parallel": i["key"], "lanes": [_items_brief(x) for x in i["lanes"]]})
        elif "for_each" in i:  # issue 218
            each = {"for_each": i["for_each"], "key": i["key"], "steps": _items_brief(i["steps"])}
            out.append(each | {k: i[k] for k in ("order", "until") if k in i})  # issue 262
        elif "branches" in i:
            out.append(
                {
                    "decision": i["key"],
                    "name": i["name"],
                    "mode": i.get("mode", "first"),
                    "branches": [
                        {"label": b["label"], "when": b["when"], "steps": _items_brief(b["steps"])}
                        for b in i["branches"]
                    ],
                    "otherwise": _items_brief(i.get("otherwise", [])),
                }
            )
        elif "parallel" in i:
            out.append({"parallel": [brief(t) for t in i["parallel"]]})
        else:
            out.append(brief(i))
    return out


def _ok(summary: str, data: Any, **more: Any) -> Result:
    return {"ok": True, "summary": summary, "data": data, **more}


async def get_overview(ctx: ClientContext, _: NoArgs) -> Result:
    doc, sha = await _draft(ctx)
    return _ok("The draft", overview(doc), draft_sha256=sha)


async def get_task(ctx: ClientContext, a: TaskRef) -> Result:
    doc, sha = await _draft(ctx)
    return _ok(f"Task {a.task_id}", _task(doc, a.task_id, steps=True)[1], draft_sha256=sha)


async def get_rule_table(ctx: ClientContext, a: RuleTableRef) -> Result:
    doc, sha = await _draft(ctx)
    table = doc.get("rules", {}).get(a.key)
    if table is None:
        raise NotFound(f"No rule table '{a.key}' in the draft")
    return _ok(f"Rule table {a.key}", table, draft_sha256=sha)


async def get_flow(ctx: ClientContext, a: FlowName) -> Result:
    doc, sha = await _draft(ctx)
    return _ok(f"Flow {a.flow}", doc["flows"][_flow(doc, a.flow)], draft_sha256=sha)


async def list_changes(ctx: ClientContext, a: ChangeCount) -> Result:
    async with ctx.db.connect() as conn:
        found = await drafts.changes(conn, a.limit)
    keep = {"id", "at", "tool", "summary", "author_owner_id", "undoes"}
    return _ok("Changes, newest first", [c.model_dump(mode="json", include=keep) for c in found])


async def undo_change(ctx: ClientContext, author: UUID, _: NoArgs) -> Result:
    change = await drafts.undo(ctx, author, own_only=True)
    return {
        "ok": True,
        "summary": change.summary,
        "draft_sha256": change.after_sha256,
        "change_id": change.id,
    }


NEEDS_OWNER = "Another client's release can only be read by an owner"


async def _release_of(ctx: ClientContext, client: str, version: int) -> Doc:
    if ctx.sources is None:
        raise Forbidden(NEEDS_OWNER)
    return await ctx.sources.release(client, version)


async def _template_of(ctx: ClientContext, key: str) -> tuple[Doc, bool]:
    """A template's workflow, and whether it is another client's (a saved one)."""
    found = {t.key: t.workflow for t in templates.load_templates()}
    if key in found:
        return found[key], False
    if ctx.sources is not None:
        for row in await ctx.sources.templates():
            if row.key == key:
                return row.workflow, True
    raise NotFound(f"No template '{key}'")


async def reset_draft(ctx: ClientContext, author: UUID, a: ResetDraft) -> Result:
    if not a.confirmed:
        raise Conflict(
            "This replaces the whole draft. Ask the owner, then call again with confirmed: true"
            " (undo_change restores it)"
        )
    s = a.source
    other = True
    if s.template is not None:
        src, other = await _template_of(ctx, s.template)
        summary = f"Reset the draft to template {s.template}"
    else:
        assert s.client is not None and s.version is not None
        src = await _release_of(ctx, s.client, s.version)
        summary = f"Reset the draft: copied from {s.client} v{s.version}"
    async with ctx.db.connect() as conn:
        published = await releases.published_fields(conn)
    current = (await _draft(ctx))[0]
    doc, notes = fragments.reset_doc(src, current, published, keep_look=other)
    if notes:
        summary += "; " + "; ".join(notes)
    change = await drafts.apply_change(
        ctx,
        author,
        "reset_draft",
        [{"op": "replace", "path": "", "value": doc}],
        summary,
        draft_sha256=a.draft_sha256,
    )
    if change is None:
        return {"ok": True, "summary": "Nothing changed"}
    diff = (await drafts.diff_vs_live(ctx)).model_dump()
    return {
        "ok": True,
        "summary": summary,
        "draft_sha256": change.after_sha256,
        "change_id": change.id,
        "diff": diff,
    }


async def import_fragment(ctx: ClientContext, author: UUID, a: ImportFragment) -> Result:
    s = a.source
    draft = (await _draft(ctx))[0]
    if s.draft:
        src, name = draft, "this draft"
    elif s.template is not None:
        src, name = (await _template_of(ctx, s.template))[0], f"template {s.template}"
    else:
        assert s.client is not None and s.version is not None
        src, name = await _release_of(ctx, s.client, s.version), f"{s.client} v{s.version}"
    what = f"flow {a.pick.flow}" if a.pick.flow else f"stage {a.pick.stage.key}"  # type: ignore[union-attr]
    first = fragments.plan(draft, src, a.pick, a.into, a.prefix)
    detail = "added " + (", ".join(first.added) if first.added else "nothing else")
    if first.remaps:
        detail += "; renamed " + ", ".join(f"{k}→{v}" for k, v in first.remaps.items())
    if first.dropped:
        detail += "; dropped show: " + ", ".join(first.dropped)
    summary = f"Imported {what} from {name} into {a.into.flow}: {detail}"
    change = await drafts.apply_change(
        ctx,
        author,
        "import_fragment",
        lambda doc: (
            fragments.plan(doc, src if s.draft is False else doc, a.pick, a.into, a.prefix).patch
        ),
        summary,
        draft_sha256=a.draft_sha256,
    )
    if change is None:
        return {"ok": True, "summary": "Nothing changed"}
    return {
        "ok": True,
        "summary": summary,
        "draft_sha256": change.after_sha256,
        "change_id": change.id,
    }


async def get_form(ctx: ClientContext, a: FormRef) -> Result:
    doc, sha = await _draft(ctx)
    form = _form(doc, a.form)
    used = {c["field"] for s in form["sections"] for row in s["rows"] for c in row}
    fields = {k: f for k, f in doc.get("fields", {}).items() if k in used}
    return _ok(f"Form {a.form}", {"form": form, "fields": fields}, draft_sha256=sha)


async def get_page(ctx: ClientContext, a: PageRef) -> Result:
    doc, sha = await _draft(ctx)
    return _ok(f"Page {a.page}", _page(doc, a.page)[1], draft_sha256=sha)


async def list_field_types(_ctx: ClientContext, _: NoArgs) -> Result:
    types = [{"type": t, "v1_renders": t in drafts.FILLABLE} for t in get_args(FieldType)]
    return _ok("Field types", types)


async def list_connectors(ctx: ClientContext, _: NoArgs) -> Result:
    async with ctx.db.connect() as conn:
        found = await connections.listed(conn)
    return _ok(
        "Connectors",
        {
            "connectors": {k: asdict(c) for k, c in CONNECTORS.items()},
            "input": "a field filled before the step as {field: <key>}, or a literal, in whose text"
            " {{<key>}} puts that field's value",
            "on_error": "{to: <task of the stage>}: where the case goes when the data is refused;"
            " null: it waits for the client admin under Needs attention",
            "connections": [
                {"key": c.key, "used_by": c.used_by, "set_up": c.host is not None} for c in found
            ],
        },
    )


async def list_templates(ctx: ClientContext, _: NoArgs) -> Result:
    found = [
        {"key": t.key, "name": t.name, "origin": "disk", "source": None}
        for t in templates.load_templates()
    ]
    if ctx.sources is not None:
        for row in await ctx.sources.templates():
            source = f"{row.source_client} v{row.source_version}" if row.source_client else None
            found.append({"key": row.key, "name": row.name, "origin": row.origin, "source": source})
    return _ok("Templates", found)


def _newest(versions: Doc) -> Doc:
    """A block's newest manifest: a page names no version, and the shell draws the newest."""
    return max(versions.values(), key=lambda m: m["version"])


def _goes_in(block: str) -> Doc:
    """`{layout: [region]}`: where a page takes the block, by each layout's `allowed_blocks`, as
    validation reads them (a manifest's own `regions` name no layout, and only its version's)."""
    return {
        name: found
        for name, layout in catalogue.load()["layouts"].items()
        if (found := [r["key"] for r in layout["regions"] if block in r["allowed_blocks"]])
    }


async def list_brand_assets(ctx: ClientContext, _: NoArgs) -> Result:
    doc, sha = await _draft(ctx)
    brand = (doc.get("apps") or {}).get("brand") or {}
    found = {
        "logo": brand.get("logo") is not None,
        "mark": brand.get("mark") is not None,
        "images": [{"key": i["key"], "alt": i["alt"]} for i in brand.get("images", [])],
    }
    return _ok("Brand assets", found, draft_sha256=sha)


async def list_layouts(_ctx: ClientContext, _: NoArgs) -> Result:
    return _ok("Layouts", list(catalogue.load()["layouts"].values()))


async def list_blocks(_ctx: ClientContext, _: NoArgs) -> Result:
    found = [
        {
            "name": name,
            "versions": sorted(m["version"] for m in versions.values()),
            "description": _newest(versions)["description"],
            "goes_in": _goes_in(name),
        }
        for name, versions in catalogue.load()["blocks"].items()
    ]
    return _ok("Blocks", found)


async def get_block_manifest(_ctx: ClientContext, a: BlockName) -> Result:
    versions = catalogue.load()["blocks"].get(a.block)
    if not versions:
        raise NotFound(f"No block '{a.block}'")
    manifest = {k: v for k, v in _newest(versions).items() if k != "regions"}
    return _ok(f"Block {a.block}", {**manifest, "goes_in": _goes_in(a.block)})


async def validate_draft(ctx: ClientContext, _: NoArgs) -> Result:
    errors = await drafts.validate_draft(ctx)
    if not errors:
        out: Result = {"ok": True, "summary": "The draft is valid"}
        # advice Publish doesn't refuse: a watch no stage can set off (issue 249)
        if warnings := await drafts.draft_warnings(ctx):
            out["warnings"] = [w.model_dump() for w in warnings]
        return out
    found = [e.model_dump() for e in errors]
    return {"ok": False, "summary": f"{len(errors)} problems in the draft", "errors": found}


async def diff_vs_live(ctx: ClientContext, _: NoArgs) -> Result:
    found = await drafts.diff_vs_live(ctx)
    return _ok("The draft against the live release", found.model_dump())


class FlowToRead(_Args):
    flow: str


class CaseScript(_Args):
    flow: str
    script: sandbox.Script


NO_SANDBOX = "The sandbox engine isn't set up here; Publish still checks the draft itself"


async def _compiled(ctx: ClientContext) -> tuple[Doc, Any]:
    """The draft compiled as Publish compiles it (published fields, migration decisions)."""
    from zm_api import decisions, publish  # publish imports drafts, which these tools use

    async with ctx.db.connect() as conn:
        draft = await drafts._draft(conn)
        published = await releases.published_fields(conn)
        decided = await decisions.load(conn)
    wf, release = publish._compile(ctx.client.slug, draft, published, decided)
    return wf.model_dump(mode="json", by_alias=True, exclude_unset=True), release


async def check_publish(ctx: ClientContext, _: NoArgs) -> Result:
    _, release = await _compiled(ctx)
    if sandbox.client() is None:
        return {"ok": False, "summary": NO_SANDBOX}
    messages = await sandbox.check_release(ctx.client.slug, release)
    if not messages:
        return {"ok": True, "summary": "The process engine takes the draft"}
    found = [m.model_dump() for m in messages]
    return {"ok": False, "summary": "The process engine refused the draft", "engine": found}


async def simulate_case(ctx: ClientContext, a: CaseScript) -> Result:
    workflow, release = await _compiled(ctx)
    engine = sandbox.client()
    if engine is None:
        return {"ok": False, "summary": NO_SANDBOX}
    try:
        trace = await sandbox.simulate(engine, ctx.client.slug, workflow, release, a.flow, a.script)
    finally:
        await engine.aclose()
    return _ok(f"A case of '{a.flow}' walked on the sandbox", trace.model_dump())


async def test_rule_table(ctx: ClientContext, a: RuleTableTry) -> Result:
    if a.key not in (await _draft(ctx))[0].get("rules", {}):
        raise NotFound(f"No rule table '{a.key}' in the draft")
    _, release = await _compiled(ctx)
    engine = sandbox.client()
    if engine is None:
        return {"ok": False, "summary": NO_SANDBOX}
    try:
        found = await sandbox.test_rule(engine, ctx.client.slug, release, a.key, a.values)
    finally:
        await engine.aclose()
    said = f"Row {found['row']} matched" if found["row"] else "No row matched"
    return _ok(f"{said} in rule table '{a.key}'", found)


def _rule_problem(cond: Condition, fields: Doc) -> str | None:
    """Why `cond` can't be tried on the draft's fields. Where in the flow each is filled is
    validate_draft's to check: a rule tried here has no place yet."""
    for c in conditions.leaves(cond):
        if isinstance(c, LegacyRule):
            return "a v1 text rule runs only in the engine: write it as a condition"
        if not isinstance(c, FieldCondition):
            continue
        f = fields.get(c.field)
        if f is None:
            return f"no field '{c.field}' in the draft"
        ops = conditions.OPS.get(f["type"], ())
        if c.op not in ops:
            return f"'{c.op}' doesn't suit '{c.field}', a {f['type']} field: " + (
                f"use {', '.join(ops)}" if ops else "no rule can test one"
            )
        listed = None if f.get("options_from") else [o["id"] for o in f.get("options") or []]
        if problem := conditions.value_problem(c, f["type"], listed):
            return f"{c.field}: {problem}"
    return None


def _rule_reads(c: Condition) -> set[str]:
    """The names one leaf of a rule looks up in a case's values."""
    if isinstance(c, FieldCondition):
        return {k for k in (c.field, getattr(c.value, "field", None)) if k}
    if isinstance(c, OutcomeRule):
        return {f"{c.outcome.task}_outcome", f"{c.outcome.task}_result"}
    if isinstance(c, StageRule):
        return {f"{c.stage}_result"}
    if isinstance(c, RuleOutputRule):
        return {f"{c.rule}__{c.output}"}
    return {"initiator_groups"}


async def test_condition(ctx: ClientContext, a: ConditionTry) -> Result:
    doc = (await _draft(ctx))[0]
    rule, fields = _rule(a.condition), doc.get("fields", {})
    cond = TypeAdapter(Condition).validate_python(rule)
    if problem := _rule_problem(cond, fields):
        raise UnprocessableContent(f"Can't try this rule: {problem}")
    reads = {k for c in conditions.leaves(cond) for k in _rule_reads(c)}
    if unknown := sorted(a.values.keys() - fields.keys() - reads):
        raise UnprocessableContent(
            f"Can't try this rule: it reads no value '{unknown[0]}', and no field has that key"
        )
    depts = doc["org"]["departments"]
    try:
        holds = conditions.evaluate(
            cond,
            a.values,
            {k: f["type"] for k, f in fields.items()},
            {d["key"]: [lv["n"] for lv in d["levels"]] for d in depts},
        )
    except TypeError:  # text where the rule compares a number
        raise UnprocessableContent(
            "Can't try this rule: a value isn't of its field's type"
        ) from None
    said = sandbox.rule_words(
        rule,
        fields,
        {d["key"]: d["name"] for d in depts},
        {t["id"]: t["name"] for _, t in _tasks(doc)},
    )
    blank = sorted(k for k in reads & fields.keys() if a.values.get(k) in (None, "", []))
    why = f"{'Holds' if holds else 'Does not hold'}: {said}"
    if blank:
        why += f" (not filled: {', '.join(blank)})"
    return _ok(why, {"holds": holds})


async def explain_flow(ctx: ClientContext, a: FlowToRead) -> Result:
    doc = (await _draft(ctx))[0]
    try:
        workflow = migrate(doc).model_dump(mode="json", by_alias=True, exclude_unset=True)
    except (SchemaVersionError, ValueError) as e:
        raise UnprocessableContent(f"The draft can't be read: {e}") from None
    return _ok(f"Flow '{a.flow}' in words", sandbox.explain(workflow, a.flow))


async def _no_open_cases(ctx: ClientContext, a: FlowRef) -> str:
    n = await ctx.operaton.count_instances(process_key(ctx.client.slug, a.flow))
    if n:
        raise Conflict(f"Flow '{a.flow}' has {n} open cases; remove it once they close")
    doc = (await _draft(ctx))[0]
    gone = doc["flows"][_flow(doc, a.flow)]
    rest = {
        "flows": [f for f in doc["flows"] if f is not gone],
        "subflows": doc.get("subflows", {}),
    }
    used = {f["start"]["form"] for f in rest["flows"]} | {
        t["form"] for _, t in _tasks(rest) if t.get("form")
    }
    forms = {gone["start"]["form"]} | {
        t["form"] for _, t in _tasks({"flows": [gone]}) if t.get("form")
    }
    unused = sorted(forms - used)
    placed = {  # fields a remaining form places or a remaining task shows
        c["field"]
        for k, form in doc.get("forms", {}).items()
        if k not in unused
        for s in form["sections"]
        for row in s["rows"]
        for c in row
    } | {x for _, t in _tasks(rest) for x in t.get("show", [])}
    fields = sorted(
        {
            c["field"]
            for k in unused
            for s in doc["forms"][k]["sections"]
            for row in s["rows"]
            for c in row
        }
        - placed
    )
    notes = [f"forms {', '.join(unused)}"] if unused else []
    if fields:
        notes.append(
            f"fields {', '.join(fields)} (not placed on any remaining form or shown by a task)"
        )
    parts = [f"Left unused (not removed): {'; '.join(notes)}"] if unused else []
    if kpis := ", ".join(k["key"] for _, k in _kpis_going(doc, a.flow)):
        parts.append(f"Removed KPIs on its stages: {kpis}")
    return ". " + ". ".join(parts) if parts else ""


async def _renumber_note(ctx: ClientContext, a: Renumber) -> str:
    """People and open tasks stay on the old numbers (nothing migrates them): name them."""
    moved = sorted(m.from_n for m in a.mapping if m.from_n != m.to_n)
    if not moved:
        return ""
    async with ctx.db.connect() as conn:
        found = await conn.execute(
            text("select level from app.memberships where department = :d"), {"d": a.department}
        )
        levels = [r[0] for r in found]
    people = [(n, levels.count(n)) for n in moved if n in levels]
    tasks = []
    for n in moved:
        found = await ctx.operaton.all_tasks({"candidateGroups": [f"{a.department}__L{n}"]})
        if found:
            tasks.append((n, len(found)))
    notes = []
    if people:
        at = ", ".join(f"L{n}" for n, _ in people)
        notes.append(
            f"{sum(c for _, c in people)} people at {at} (re-assign them on People after"
            " publishing)"
        )
    if tasks:
        notes.append(
            f"{sum(c for _, c in tasks)} open tasks at " + ", ".join(f"L{n}" for n, _ in tasks)
        )
    return f" Not moved: {'; '.join(notes)}" if notes else ""


# --- the registry --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    description: str
    args: type[BaseModel]
    edit: Callable[[Doc, Any], Patch] | None = None
    """Builds the patch from the locked draft."""
    summary: Callable[[Any], str] = lambda _: ""
    """The change chip."""
    read: Callable[[ClientContext, Any], Awaitable[Result]] | None = None
    strict: bool = True
    """False for an edit taking a block's props, or for one past the API's cap of 20 strict tools:
    both are validated in `_call` (and the draft's validation checks a block's props against its
    manifest)."""
    explain: Callable[[Doc, Any], str] | None = None
    """Reads the draft the summary is about: what the change touches there. Appended to the
    summary (`<summary> (<explain>)`) when it says anything."""
    act: Callable[[ClientContext, UUID, Any], Awaitable[Result]] | None = None
    """An action that isn't a patch (undo)."""
    check: Callable[[ClientContext, Any], Awaitable[str]] | None = None
    """Before an edit, once its arguments are valid: raises an ApiError to refuse; else returns a
    note appended to the result's summary ("" = none). A read ignores it."""


TOOLS: dict[str, Tool] = {
    # read
    "get_overview": Tool(
        "The draft at a glance: the pages (layout, department, flow; get_page has their blocks),"
        " the menu, the KPIs, departments and levels, each flow's stages (department, `after`)"
        " with their tasks, every field's type and label, and the form keys.",
        NoArgs,
        read=get_overview,
    ),
    "get_task": Tool(
        "One task (or a rule or start-case step) as the draft holds it.", TaskRef, read=get_task
    ),
    "get_rule_table": Tool(
        "One rule table as the draft holds it, every row: read it before set_rule_table, which"
        " replaces the whole table.",
        RuleTableRef,
        read=get_rule_table,
    ),
    "get_flow": Tool(
        "One flow as the draft holds it: every stage and every task in full (performer, form,"
        " show, outcomes, approval, rules and route).",
        FlowName,
        read=get_flow,
    ),
    "list_changes": Tool(
        "The draft's last changes, newest first: id, at, tool, summary, author_owner_id and"
        " undoes.",
        ChangeCount,
        read=list_changes,
    ),
    "get_form": Tool(
        "One form: its sections, rows and cells, and the definitions of the fields on it.",
        FormRef,
        read=get_form,
    ),
    "list_field_types": Tool(
        "The field types a field can have (the §09 catalogue; no other type exists), each with"
        " whether the app can fill it yet.",
        NoArgs,
        read=list_field_types,
    ),
    "list_connectors": Tool(
        "What a step without a person can do (add_step `integration`): send data to a system of"
        " the client and save its answer, send an e-mail, write a PDF letter. Each with its inputs"
        " and outputs, and the connections (the client's endpoints) the draft names and whether"
        " the owner has set each up in the console. Only the owner sets a URL or a secret: never"
        " ask for one or write one.",
        NoArgs,
        read=list_connectors,
    ),
    "list_templates": Tool(
        "The starter templates load_template takes.", NoArgs, read=list_templates
    ),
    "load_template": Tool(
        "Replace the draft with a starter template. Only while the draft is still an unchanged"
        " template.",
        TemplateRef,
        edit=load_template,
        summary=lambda a: f"Loaded template: {a.template}",
    ),
    # org
    "add_department": Tool(
        "Add a department with its level ladder.",
        NewDepartment,
        edit=add_department,
        summary=lambda a: f"Added department: {a.name}",
    ),
    "update_department": Tool(
        "Rename a department (its key stays).",
        RenameDepartment,
        edit=update_department,
        summary=lambda a: f"Renamed department {a.department}: {a.name}",
    ),
    "remove_department": Tool(
        "Remove a department. Refused while anything uses it (performers, approval chains, stages,"
        " audiences, pages, menu items); the refusal lists every use.",
        DepartmentRef,
        edit=remove_department,
        summary=lambda a: f"Removed department: {a.key}",
        strict=False,
    ),
    "add_role": Tool(
        "Add a role: a named position (e.g. CFO) a task can be given to. People are assigned to"
        " roles on People by the client admin, never here.",
        NewRole,
        edit=add_role,
        summary=lambda a: f"Added role: {a.name}",
        strict=False,
    ),
    "update_role": Tool(
        "Set a role's name and department, both of them (its key stays); a null department"
        " clears it.",
        RoleChanges,
        edit=update_role,
        summary=lambda a: f"Updated role: {a.role}",
        strict=False,
    ),
    "remove_role": Tool(
        "Remove a role no task or flow start uses.",
        RoleRef,
        edit=remove_role,
        summary=lambda a: f"Removed role: {a.role}",
        strict=False,
    ),
    "set_regions": Tool(
        "Set the client's regions (opt-in, issue 256), e.g. West and East: only for region-wise"
        " groups, when several people per region per level approve. Approval steps then take"
        " `{department, level, region_from: <select field>}`, the field's option ids being the"
        " region keys. Most clients need none: a region select field with a rule table or a"
        " conditional step picking a role does region routing without them. [] turns them off."
        " People are placed in regions on People, never here.",
        Regions,
        edit=set_regions,
        summary=lambda a: "Set regions: " + (", ".join(r.name for r in a.regions) or "none"),
        explain=explain_regions,
        strict=False,
    ),
    "set_calendar": Tool(
        "Set the client's working week (issue 257): its timezone, the weekly days off and, with"
        " regions, the field giving a case's region. An SLA with `count: working` counts its"
        " days on working days only, skipping these days and the holidays the client admin keeps"
        " on the Holidays page; dates people see are in this timezone.",
        CalendarIn,
        edit=set_calendar,
        summary=lambda a: (
            f"Set the calendar: {a.timezone}, off {', '.join(a.weekly_off) or 'none'}"
        ),
        strict=False,
    ),
    "add_date_rule": Tool(
        "Add a date rule: when a case's date field plus an offset comes due, the platform starts"
        " a case of another flow by itself, once per date, copying the fields you name. A due"
        " date more than 30 days past is skipped. The new flow can't give a step to its"
        " initiator: nobody signs in as the system.",
        NewDateRule,
        edit=add_date_rule,
        summary=lambda a: f"Added date rule: {a.key}",
        strict=False,
    ),
    "update_date_rule": Tool(
        "Set every value of a date rule (its key stays).",
        DateRuleChanges,
        edit=update_date_rule,
        summary=lambda a: f"Updated date rule: {a.key}",
        strict=False,
    ),
    "remove_date_rule": Tool(
        "Remove a date rule; cases it already started stay.",
        DateRuleRef,
        edit=remove_date_rule,
        summary=lambda a: f"Removed date rule: {a.key}",
        strict=False,
    ),
    "set_rule_table": Tool(
        "Set or remove (table null) a rule table: a matrix such as region × category × amount →"
        " approver level, that would otherwise take many branches. A rule step"
        " ({id, name, rule: <key>}, add_step) looks a case up in it; then a condition"
        " {rule, output, is} reads an output, and an approval step can go to"
        " {rule, output} (a group output). Its inputs must be filled before the rule step. Removing"
        " a table a step, condition or approver uses is refused.",
        RuleTableIn,
        edit=set_rule_table,
        summary=lambda a: (
            f"Set rule table: {a.key}" if a.table is not None else f"Removed rule table: {a.key}"
        ),
        explain=explain_rule_table,
        strict=False,  # the table is free-form; the draft's validation checks it
    ),
    "add_kpi": Tool(
        "Add a KPI: a number the client app shows (a `kpi` tile of a kpi_strip, by its key)."
        " Pick its type and stage milestones; it is computed from the client's stage history,"
        " never by a query you write. E.g. sites launched per month: count, to the launch stage,"
        " per month; LOI to launch: duration, from the LOI stage to the launch stage.",
        NewKpi,
        edit=add_kpi,
        summary=lambda a: f"Added KPI: {a.label}",
        strict=False,
    ),
    "update_kpi": Tool(
        "Set every value of a KPI (its key stays), starting from get_overview's `kpis`.",
        KpiChanges,
        edit=update_kpi,
        summary=lambda a: f"Updated KPI: {a.key}",
        strict=False,
    ),
    "remove_kpi": Tool(
        "Remove a KPI. Refused while a block shows it (a kpi_strip or welcome_hero tile, a"
        " trend_chart); the refusal names the blocks and pages.",
        KpiRef,
        edit=remove_kpi,
        summary=lambda a: f"Removed KPI: {a.key}",
        strict=False,
    ),
    "set_kpi_scope": Tool(
        "Set whose cases the client's KPIs count: viewer (the default: the cases each person may"
        " see), client (every case, for everyone) or switchable (each person picks Mine,"
        " Department or All on the tiles). A KPI's own `scope` pins it.",
        KpiScopeIn,
        edit=set_kpi_scope,
        summary=lambda a: f"KPI scope: {a.scope or 'viewer'}",
        strict=False,
    ),
    "set_schedule": Tool(
        "Make a flow start a case by itself every period (a recurring case), or with `for_each`"
        " one per case of another flow (e.g. a quarterly audit of each completed store); null"
        " removes the schedule. Only the current period runs, nothing is made up for missed"
        " ones.",
        FlowSchedule,
        edit=set_schedule,
        summary=lambda a: (
            f"Removed the schedule of {a.flow}" if a.schedule is None else f"Scheduled {a.flow}"
        ),
        strict=False,
    ),
    "set_levels": Tool(
        "Replace a department's level ladder: each level's name and which cases it sees.",
        Levels,
        edit=set_levels,
        summary=lambda a: f"Levels of {a.department}: {', '.join(lv.name for lv in a.levels)}",
        explain=explain_levels,
    ),
    "renumber_levels": Tool(
        "Renumber a department's levels (a permutation of 1..N): rewrites the ladder and every"
        " performer, approval step and audience that names them. People and open tasks are not"
        " moved: the result lists them, to re-assign on People after publishing. Refused when the"
        " levels change order while a threshold (level n or above) names the department."
        " Confirm with the owner first.",
        Renumber,
        edit=renumber_levels,
        summary=lambda a: f"Renumbered levels of {a.department}",
        explain=explain_renumber,
        check=_renumber_note,
        strict=False,
    ),
    # flow
    "add_stage": Tool(
        "Add a stage to a flow, with its first tasks.",
        NewStage,
        edit=add_stage,
        summary=lambda a: f"Added stage: {a.name}",
    ),
    "update_stage": Tool(
        "Change a stage's name, department, SLA days or run_if (the rule it runs only when); null"
        " keeps a value. Its tasks keep their performers (the summary lists any that name another"
        " department).",
        StageChanges,
        edit=update_stage,
        summary=lambda a: f"Updated stage: {a.stage}",
        explain=explain_stage,
        strict=False,
    ),
    "add_watch": Tool(
        "Add a watch rule (issue 249): when a value changes mid-stage and the rule starts to hold,"
        " open a step at once (a stage's watch) or notify people. Once per case unless repeat.",
        NewWatch,
        edit=add_watch,
        summary=lambda a: f"Added watch: {a.key}",
        strict=False,
    ),
    "update_watch": Tool(
        "Change a watch rule's rule, what it does, or repeat; null keeps a value.",
        WatchChanges,
        edit=update_watch,
        summary=lambda a: f"Updated watch: {a.key}",
        strict=False,
    ),
    "remove_watch": Tool(
        "Remove a watch rule (and the step it adds).",
        WatchRef,
        edit=remove_watch,
        summary=lambda a: f"Removed watch: {a.key}",
        strict=False,
    ),
    "set_cleanup": Tool(
        "Set the steps that clean up after a stage (issue 247) if the case closes or is"
        " withdrawn after the stage finished, e.g. refund the deposit; empty steps removes them."
        " A stage still running at the close gets none. Each step can't close the case.",
        CleanupIn,
        edit=set_cleanup,
        summary=lambda a: f"Set cleanup: {a.stage}" if a.steps else f"Removed cleanup: {a.stage}",
        strict=False,
    ),
    "remove_stage": Tool(
        "Remove a stage and its tasks. Refused while another stage runs after it or a task"
        " elsewhere shows a field only its tasks collect; the refusal names each.",
        StageRef,
        edit=remove_stage,
        summary=lambda a: f"Removed stage: {a.stage}",
        strict=False,
    ),
    "add_flow": Tool(
        "Add a flow (its own kind of case, case code and starters) with its first stage; add more"
        " with add_stage.",
        NewFlow,
        edit=add_flow,
        summary=lambda a: (
            f'Added flow: {a.name}. Add its case page: set_page with layout "case"'
            f' and flow "{a.key}"'
        ),
        strict=False,
    ),
    "update_flow": Tool(
        "Set a flow's name, case label and case code, all of them (start from get_overview).",
        FlowChanges,
        edit=update_flow,
        summary=lambda a: (
            f"Updated flow: {a.flow} (a new case code applies to cases started after the next"
            " publish)"
        ),
        strict=False,
    ),
    "set_flow_start": Tool(
        "Set who starts a flow's cases (levels of a department) and the form they fill.",
        FlowStart,
        edit=set_flow_start,
        summary=lambda a: (
            f"{a.flow} is started by: "
            + ", ".join(
                f"{p.department} L{p.level}{'+' if p.or_above else ''}" for p in a.performers
            )
            + f" with form {a.form}"
        ),
        strict=False,
    ),
    "remove_flow": Tool(
        "Remove a flow, its stages, tasks, every page bound to the flow (case or standard) and"
        " their menu items, and the KPIs measuring its stages; refused while it has open cases."
        " Confirm with the owner first.",
        FlowRef,
        edit=remove_flow,
        summary=lambda a: f"Removed flow: {a.flow}",
        check=_no_open_cases,
        strict=False,
    ),
    "add_subflow": Tool(
        "Add a shared sub-flow: stages (with tasks) that several flows use, kept in one place."
        " Then use it in a flow with use_subflow. Its stages' `after` name stages of the"
        " sub-flow only.",
        NewSubflow,
        edit=add_subflow,
        summary=lambda a: f"Added sub-flow: {a.name}",
        strict=False,
    ),
    "update_subflow": Tool(
        "Change a sub-flow's name and/or replace all its stages (null keeps a value). Every flow"
        " using it gets the change at the next publish; this is how a step is added to it.",
        SubflowChanges,
        edit=update_subflow,
        summary=lambda a: f"Updated sub-flow: {a.key}",
        strict=False,
    ),
    "remove_subflow": Tool(
        "Remove a sub-flow no flow uses; the refusal names the flows that do.",
        SubflowRef,
        edit=remove_subflow,
        summary=lambda a: f"Removed sub-flow: {a.key}",
        strict=False,
    ),
    "use_subflow": Tool(
        "Make a flow run a shared sub-flow as one of its stages. `key` is what other stages put"
        " in `after` to follow it; `after` names the flow's stages it follows.",
        SubflowUseIn,
        edit=use_subflow,
        summary=lambda a: f"{a.flow} uses sub-flow {a.subflow} as {a.key}",
        strict=False,
    ),
    "remove_subflow_use": Tool(
        "Stop a flow running a sub-flow: remove the use (the sub-flow itself stays). Refused"
        " while another stage of the flow runs after it, or if it is the flow's only stage.",
        SubflowUseRef,
        edit=remove_subflow_use,
        summary=lambda a: f"{a.flow} no longer uses sub-flow stage {a.key}",
        strict=False,
    ),
    "set_after": Tool(
        "Set which stages must finish before a stage starts.",
        StageAfter,
        edit=set_after,
        summary=lambda a: f"{a.stage} starts after: {', '.join(a.after) or 'the start'}",
    ),
    "add_task": Tool(
        "Add a task to a stage.",
        TaskIn,
        edit=add_task,
        summary=lambda a: f"Added task: {a.task.name}",
    ),
    "add_step": Tool(
        "Add a step that is not a task to a stage: one that opens a case of another flow"
        " (`start_case`: flow, map, wait), or one that looks the case up in a rule table"
        " ({id, name, rule: <key>}, set_rule_table), or one a connector runs (`integration`: see"
        " list_connectors). With wait the stage waits until that case ends.",
        StepIn,
        edit=add_step,
        summary=lambda a: f"Added step: {a.step.get('name', a.step.get('id', ''))}",
        strict=False,
    ),
    "update_task": Tool(
        "Set a task's name, performer, form and shown fields, all of them (start from get_task):"
        " a null form or empty show clears it. The id never changes.",
        TaskChanges,
        edit=update_task,
        summary=lambda a: f"Updated task: {a.task_id}",
    ),
    "set_show": Tool(
        "Set the fields a task shows read-only, replacing them; empty clears. Nothing else"
        " changes.",
        ShowIn,
        edit=set_show,
        summary=lambda a: f"Shown on {a.task_id}: {', '.join(a.show) or 'none'}",
        strict=False,
    ),
    "set_skip_if": Tool(
        "Skip a task when a rule holds as the case reaches it; null = never. Nothing else changes."
        " To choose between several steps use add_decision. Try the rule with test_condition.",
        SkipIn,
        edit=set_skip_if,
        summary=lambda a: (
            f"{a.task_id}: " + ("skipped by a rule" if a.skip_if else "never skipped")
        ),
        strict=False,  # the rule is free-form
    ),
    "set_routes": Tool(
        "Where the case goes after a task by rule, not by button: the first that holds, else the"
        " next step. Refused on a task with outcomes: those lead by their own `to`.",
        RoutesIn,
        edit=set_routes,
        summary=lambda a: (
            f"Routes of {a.task_id}: " + (", ".join(r.label for r in a.routes) or "none")
        ),
        strict=False,  # the rules are free-form
    ),
    "set_flow_policy": Tool(
        "Set who may repair a flow's cases (repair_by), reassign or delegate its steps"
        " (reassign), correct submitted values (correct_by) and receive a step escalated by hand"
        " (escalate_to). Give only the keys to change; a key given as null is removed (its"
        " default applies).",
        FlowPolicy,
        edit=set_flow_policy,
        summary=lambda a: (
            "Set flow "
            f"{a.flow}'s policy: {', '.join(sorted(a.model_fields_set - {'flow', 'draft_sha256'}))}"
        ),
        strict=False,
    ),
    # #226: explain_flow isn't on this base; when it lands it should list a flow's statuses,
    # `sets_status` and notify rules next to its stages.
    "set_flow_controls": Tool(
        "Set who may withdraw a flow's running cases (they end as withdrawn, every open task"
        " goes; optionally with a required reason) and who may put one on hold and resume it"
        " (its tasks can't be done and its timers wait). Both replace what the flow has; null ="
        " nobody.",
        FlowControlsIn,
        edit=set_flow_controls,
        summary=lambda a: (
            f"Case controls of {a.flow}: "
            + (", ".join(k for k in ("withdraw", "hold") if getattr(a, k) is not None) or "none")
        ),
        strict=False,
    ),
    "set_broadcasts": Tool(
        "Set the steps the console or a client admin may send to many running cases at once"
        ' (a broadcast, e.g. "Re-check FSSAI" on every open Legal stage, optionally only the'
        " cases of a city): each opens its step in the listed stages of the cases it is sent"
        " to. Replaces the flow's broadcasts; empty removes them.",
        BroadcastsIn,
        edit=set_broadcasts,
        summary=lambda a: (
            f"Broadcasts of {a.flow}: " + (", ".join(b.key for b in a.broadcasts) or "none")
        ),
        strict=False,
    ),
    "add_wait": Tool(
        "Add a wait to a stage: the stage pauses until a date field's date (`until`, a date"
        " filled earlier, e.g. the contract start), for a while (`after`, e.g. P7D), or for an"
        " event from outside (`event`; with `timeout` and `on_timeout`, whichever comes first),"
        " then goes on with the next step.",
        WaitIn,
        edit=add_wait,
        summary=lambda a: f"Added wait: {a.name}",
        strict=False,
    ),
    "add_event": Tool(
        "Add an event from outside: another system (e-sign, bank, vendor portal) posts it to the"
        " event's webhook with the case code, filling the fields you map; a wait step can wait"
        " for it (`add_wait` with `event`). The owner sets the webhook's secret in the console:"
        " you never see or ask for it.",
        NewEvent,
        edit=add_event,
        summary=lambda a: f"Added event: {a.key}",
        strict=False,
    ),
    "update_event": Tool(
        "Set every value of an event from outside (its key stays).",
        EventChanges,
        edit=update_event,
        summary=lambda a: f"Updated event: {a.key}",
        strict=False,
    ),
    "remove_event": Tool(
        "Remove an event from outside; refused while a wait step waits for it.",
        EventRef,
        edit=remove_event,
        summary=lambda a: f"Removed event: {a.key}",
        strict=False,
    ),
    "set_statuses": Tool(
        "Set a flow's business statuses (key and label, e.g. Vendor requested changes), replacing"
        " any it has. The case header and table show the latest one a step or stage set.",
        Statuses,
        edit=set_statuses,
        summary=lambda a: f"Statuses of {a.flow}: {', '.join(s.key for s in a.statuses) or 'none'}",
        strict=False,
    ),
    "set_sets_status": Tool(
        "Make a task, an outcome, an approval result or a stage's start or end set a status of"
        " the flow (null clears it). target: {flow, task} | {flow, task, outcome} |"
        " {flow, task, result: approved|rejected|sent_back} | {flow, stage, at: start|end}; the"
        " other target keys null. An approval sets `approved` on its last step only.",
        SetsStatus,
        edit=set_sets_status,
        summary=lambda a: f"Status set by {a.target.task or a.target.stage}: {a.key or 'none'}",
        strict=False,
    ),
    "set_notifications": Tool(
        "Set who a flow notifies: rules {on, to, channel}. on: task_assigned, approved, rejected,"
        " sent_back, stage_completed, case_completed, case_withdrawn, due_soon, escalated or"
        " status_changed:<key>. to: performer, initiator, {department, level}, {role} or"
        " {from_field}. channel: email or in_app. null = the defaults; empty = nobody.",
        Notifications,
        edit=set_notifications,
        summary=lambda a: (
            f"Notifications of {a.flow}: "
            + ("defaults" if a.rules is None else f"{len(a.rules)} rules")
        ),
        strict=False,
    ),
    "set_delegable": Tool(
        "Allow or forbid asking a colleague to help with one task (allowed by default).",
        Delegable,
        edit=set_delegable,
        summary=lambda a: f"Task {a.task} {'can' if a.delegable else 'cannot'} be delegated",
        strict=False,
    ),
    "set_performer": Tool(
        "Set who does a task, replacing its performer. Nothing else changes.",
        PerformerIn,
        edit=set_performer,
        summary=lambda a: f"Performer of {a.task_id} set",
        strict=False,
    ),
    "move_task": Tool(
        "Move a task within its stage or to another one, or into a lane or branch of a block"
        " (into).",
        TaskMove,
        edit=move_task,
        summary=lambda a: f"Moved {a.task_id} to {a.stage}",
        strict=False,  # `into` (#215) is past the strict tools' cap on nullable parameters
    ),
    "remove_task": Tool(
        "Remove a task, or a start-case or rule step, from its stage.",
        TaskToRemove,
        edit=remove_task,
        summary=lambda a: f"Removed task: {a.task_id}",
    ),
    "add_decision": Tool(
        "Add a decision block to a stage: branches, each a rule and its new tasks, and what"
        " runs when none holds. mode first: the first branch that holds (an approval only above"
        " a threshold, say); mode all: every branch that holds, at once (IT if a laptop is"
        " needed, Facilities if a desk is). Rules read only fields filled earlier. A task in a"
        " branch may send back only to an earlier task of its branch or of a sequence around it.",
        DecisionIn,
        edit=add_decision,
        summary=lambda a: f"Added decision: {a.name}",
        strict=False,
    ),
    "update_decision": Tool(
        "Set a decision's name, mode and branches (labels and rules), all of them, from"
        " get_overview. Existing branches keep their tasks (steps null); new ones come last with"
        " their tasks. Move tasks in or out with move_task.",
        DecisionChanges,
        edit=update_decision,
        summary=lambda a: f"Updated decision: {a.key}",
        strict=False,
    ),
    "add_parallel": Tool(
        "Add a parallel block to a stage: two or more lanes of new tasks that run at once; the"
        " stage goes on once every lane is done. A lane's tasks may branch, approve and send back"
        " within the lane, never into another lane.",
        ParallelIn,
        edit=add_parallel,
        summary=lambda a: f"Added {len(a.lanes)} parallel lanes: {a.key}",
        strict=False,
    ),
    "add_for_each": Tool(
        "Add a for-each block to a stage: new tasks that run once per item of a list field"
        " (a multi_select's picked options, a checklist's ticked items, a line_items field's"
        " rows) filled before it, every item at once or (order sequential) one at a time; each"
        " task shows its item, and the stage goes on once every item is done, or (sequential)"
        " once `until` holds. Its tasks can't jump out of the block or end the stage, and an"
        " approval inside has one approver per step.",
        ForEachIn,
        edit=add_for_each,
        summary=lambda a: f"Added a for-each over {a.field}: {a.key}",
        strict=False,
    ),
    "add_lane": Tool(
        "Add a lane of new tasks to a parallel block.",
        LaneIn,
        edit=add_lane,
        summary=lambda a: f"Added a lane to {a.block}",
        strict=False,
    ),
    "remove_lane": Tool(
        "Remove a lane from a parallel block, its tasks too (a lane always holds at least one"
        " step, so ask the owner first and send confirmed: true). A block left with one lane"
        " becomes that lane's tasks.",
        LaneRef,
        edit=remove_lane,
        summary=lambda a: f"Removed lane {a.lane} of {a.block}",
        strict=False,
    ),
    "remove_step_block": Tool(
        "Remove a decision, parallel or for-each block from a stage (ask the owner first):"
        " keep_steps leaves its tasks in its place, one after the other; else they go too.",
        StepBlockRef,
        edit=remove_step_block,
        summary=lambda a: f"Removed block {a.block}" + (", kept its tasks" if a.keep_steps else ""),
        strict=False,
    ),
    "set_outcomes": Tool(
        "Set a task's decision buttons and where each one leads.",
        Outcomes,
        edit=set_outcomes,
        summary=lambda a: (
            f"Outcomes of {a.task_id}: " + (", ".join(o.label for o in a.outcomes) or "submit")
        ),
    ),
    "set_approval_chain": Tool(
        "Set the levels that approve a task, in order; each can approve, reject or send back."
        " The approval steps run right after the task, so don't add a separate review task for"
        " the same levels: it would be approved twice. Whoever submitted the task can't"
        " approve it. on_reject says whether a reject closes the case, ends only this stage, or"
        " sends it back to a task. A step's mode asks several people of the level: all of `of`"
        " must approve, or at_least `k` of `of`; each is a different person.",
        ApprovalChain,
        edit=set_approval_chain,
        summary=lambda a: (
            f"Approval of {a.task_id}: " + (" → ".join(_chain_words(c) for c in a.chain) or "none")
        ),
    ),
    "set_sla": Tool(
        "Set or clear (sla null) a task's SLA: a due date, due-soon reminders, escalation to"
        " another level, role or person, and what happens on breach. `on` picks the performer's"
        " step or the task's approval steps.",
        SlaIn,
        edit=set_sla,
        summary=lambda a: (
            f"SLA set on {a.task_id}" if a.sla is not None else f"SLA cleared on {a.task_id}"
        ),
        strict=False,
    ),
    "add_document_slot": Tool(
        "Ask for a file at a task: a new document field with its rule, added as a row at the end"
        " of one section of the task's form (null section = its `Documents` section, made if"
        " missing, with no audience). required_if makes it required only when a rule holds;"
        " min_files and max_files let it take several files.",
        DocumentSlot,
        edit=add_document_slot,
        summary=lambda a: f"Added: {a.label}",
        explain=explain_document_slot,
        strict=False,  # a free-form rule: checked by the draft's validation
    ),
    "update_document_slot": Tool(
        "Change a document slot's label, accepted types, size, versions or required; null keeps a"
        " value. Only for a document field.",
        DocumentSlotChanges,
        edit=update_document_slot,
        summary=lambda a: f"Updated slot: {a.key}",
        strict=False,
    ),
    # forms
    "add_field": Tool(
        "Define a new field, with its checks (validate) and when it shows (visible_if) or is"
        " required (required_if); place it on a form with arrange_form.",
        NewField,
        edit=add_field,
        summary=lambda a: f"Added: {a.label}",
        strict=False,  # free-form rules: checked by the draft's validation
    ),
    "add_list": Tool(
        "Add a data list (master data such as cost centres, cities or projects): its columns."
        " The client admin keeps its rows on the Lists page, so a new row needs no publish. A"
        " lookup field picks one of its rows (and fills fields from it); a select or"
        " multi_select takes its options from it with options_from.",
        NewList,
        edit=add_list,
        summary=lambda a: f"Added list: {a.label}",
    ),
    "update_list": Tool(
        "Set a data list's label and columns, all of them (start from get_overview). Its rows"
        " are the client admin's: you never read or change them.",
        NewList,
        edit=update_list,
        summary=lambda a: f"Changed list: {a.label}",
    ),
    "update_field": Tool(
        "Set a field's label, options, whether it is required, its checks (validate) and when it"
        " shows (visible_if) or is required (required_if), all of them (start from get_form):"
        " empty options or a null rule clears it. Its key and type never change.",
        FieldChanges,
        edit=update_field,
        summary=lambda a: f"Updated field: {a.key}",
        strict=False,  # free-form rules: checked by the draft's validation
    ),
    "remove_field": Tool(
        "Hides the field from new forms; the key and every stored value stay, so it's safe for"
        " fields running cases have filled.",
        FieldRef,
        edit=remove_field,
        summary=lambda a: f"Hid field: {a.key}",
    ),
    "remove_form": Tool(
        "Remove a form. Refused while a task or a flow's start uses it; the refusal lists them.",
        FormToRemove,
        edit=remove_form,
        summary=lambda a: f"Removed form: {a.form}",
        strict=False,
    ),
    "arrange_form": Tool(
        "Lay out a form on the 12-column grid: its sections, rows and cells, replacing the old"
        " layout.",
        FormLayout,
        edit=arrange_form,
        summary=lambda a: f"Arranged form: {a.form}",
    ),
    # pages, blocks and the menu, from the layout and block manifests
    "list_brand_assets": Tool(
        "The client's brand images (key and alt text) a block's `image` prop can name, and"
        " whether a logo and mark were uploaded. Only the owner uploads them, in the console.",
        NoArgs,
        read=list_brand_assets,
    ),
    "list_layouts": Tool(
        "The page layouts: their regions, the blocks each region takes (and at most how many),"
        " and what a page of the layout needs (`requires`).",
        NoArgs,
        read=list_layouts,
    ),
    "list_blocks": Tool(
        "The blocks a page can show: what each is and where it goes (`goes_in`: each layout's"
        " regions that take it); get_block_manifest gives its props.",
        NoArgs,
        read=list_blocks,
    ),
    "get_block_manifest": Tool(
        "One block's manifest: what it shows, where it goes (`goes_in`, as list_blocks) and the"
        " JSON Schema of its props.",
        BlockName,
        read=get_block_manifest,
    ),
    "get_page": Tool(
        "One page as the draft holds it: its layout, department and flow, and each region's"
        " blocks in order (0 first) with their props.",
        PageRef,
        read=get_page,
    ),
    "set_page": Tool(
        "Add a page, or set a page's layout, department and flow, all of them (start from"
        " get_overview): a null one clears it. Its blocks stay.",
        PageIn,
        edit=set_page,
        summary=lambda a: f"Page {a.key}: {a.layout}",
    ),
    "place_block": Tool(
        "Put a block, with its props, in a region of a page.",
        NewBlock,
        edit=place_block,
        summary=lambda a: f"Placed {a.block} on {a.page}",
        strict=False,
    ),
    "update_block": Tool(
        "Set a placed block's props, all of them (start from get_page).",
        BlockProps,
        edit=update_block,
        summary=lambda a: f"Updated a block on {a.page}",
        strict=False,
    ),
    "remove_block": Tool(
        "Take a block off a page.",
        BlockAt,
        edit=remove_block,
        summary=lambda a: f"Removed a block from {a.page}",
    ),
    "remove_page": Tool(
        "Remove a page. Refused while a menu item opens it.",
        PageToRemove,
        edit=remove_page,
        summary=lambda a: f"Removed page: {a.page}",
        strict=False,
    ),
    "set_nav": Tool(
        "Set the app's menu, replacing it: the pages it opens, in order, and who sees each.",
        Nav,
        edit=set_nav,
        summary=lambda a: "Menu: " + (", ".join(i.label for i in a.items) or "empty"),
    ),
    "add_nav_item": Tool(
        "Add one item to the menu, keeping the rest; null index = at the end, null visible_to ="
        " everyone.",
        NavItemAt,
        edit=add_nav_item,
        summary=lambda a: f"Menu item added: {a.label}",
        strict=False,
    ),
    "remove_nav_item": Tool(
        "Remove a page's item from the menu, keeping the rest.",
        NavRef,
        edit=remove_nav_item,
        summary=lambda a: f"Menu item removed: {a.page}",
        strict=False,
    ),
    "apply_batch": Tool(
        "Run up to 200 edits as one change: all or nothing, validated once, one undo. ops:"
        " [{tool, args}] with each tool's own arguments, no draft_sha256. Removals can't be"
        " batched. An error names the op's 0-based index.",
        Batch,
        edit=apply_batch,
        explain=explain_batch,
        summary=lambda a: a.label,
        strict=False,
    ),
    "undo_change": Tool(
        "Undo your last change to the draft (as the console's Undo); refused when the last change"
        " is someone else's.",
        NoArgs,
        act=undo_change,
    ),
    "reset_draft": Tool(
        "Replace the whole draft with a template or another client's published release"
        " (owner-confirmed; logged; undo_change restores it).",
        ResetDraft,
        act=reset_draft,
        strict=False,
    ),
    "import_fragment": Tool(
        "Copy a flow or one stage, with the fields, forms, departments and sub-flows it needs,"
        " from this draft, a template or another client's published release. Colliding ids get"
        " your prefix.",
        ImportFragment,
        act=import_fragment,
        strict=False,
    ),
    # checks
    "validate_draft": Tool(
        "Every problem in the draft, each with its path; ok when there is none.",
        NoArgs,
        read=validate_draft,
    ),
    "check_publish": Tool(
        "Deploys the draft to the sandbox engine and deletes it again: what the process engine"
        " would say at Publish, each message naming the elements it means. Nothing reaches the"
        " client's own engine.",
        NoArgs,
        read=check_publish,
    ),
    "simulate_case": Tool(
        "Walks one made-up case of a flow on the sandbox engine by a script: the start form's"
        " values, then each step completes an open task with its values and button, runs every"
        " open task on its first button (`auto`), or lets time pass (`advance`, e.g. P2D) so"
        " timers fire. A connector's step is completed the same way, as the other system: values"
        " for its outputs, or the outcome `refused`. Answers who each task went to, the path"
        " taken (branches, lanes), timers, what is still open and the stages' state. Holds no"
        " real data; deleted afterwards.",
        CaseScript,
        read=simulate_case,
        strict=False,  # the form values are free-form
    ),
    "test_condition": Tool(
        "Try a rule on made-up values before you use it: whether it holds, and why in words. It"
        " answers as the process engine would. Changes nothing.",
        ConditionTry,
        read=test_condition,
        strict=False,  # the rule and the values are free-form
    ),
    "test_rule_table": Tool(
        "Deploys the draft to the sandbox engine, evaluates one rule table there on the values"
        " you give (its inputs by field key) and answers the row that matched (from 1, null for"
        " none) and its outputs. Nothing reaches the client's own engine.",
        RuleTableTry,
        read=test_rule_table,
        strict=False,  # the values are free-form
    ),
    "explain_flow": Tool(
        "The flow in plain words: who starts it, each stage and what it waits for, each step and"
        " who does it, every condition, approval chain, SLA and exit.",
        FlowToRead,
        read=explain_flow,
    ),
    "diff_vs_live": Tool(
        "What publishing the draft would change against the live release.",
        NoArgs,
        read=diff_vs_live,
    ),
}


def definitions() -> list[Doc]:
    """The tools as the Messages API takes them. Only the edits are strict (but those taking a
    block's props): Anthropic caps strict tools and their union and optional parameters per
    request (test_tools checks the totals), and every call is validated here anyway."""
    return [
        {
            "name": name,
            "description": t.description,
            "input_schema": t.args.model_json_schema(),
            "strict": t.edit is not None and t.strict,
        }
        for name, t in TOOLS.items()
    ]


MAX_DATA = 40_000
"""Characters of JSON a result's `data` keeps (about 10k tokens; Matrix Retail's overview is a
quarter of it); past it, `data` is that much of its JSON text."""
MAX_ERRORS = 50


def _fit(result: Result) -> Result:
    """`result` cut to MAX_DATA and MAX_ERRORS, with `truncated` when it was."""
    if len(result.get("errors", [])) > MAX_ERRORS:
        result = {**result, "errors": result["errors"][:MAX_ERRORS], "truncated": True}
    if "data" in result and len(found := json.dumps(result["data"])) > MAX_DATA:
        # no sha for a read the agent couldn't see whole: an edit needs one of a full read
        result = {k: v for k, v in result.items() if k != "draft_sha256"}
        result = {**result, "data": found[:MAX_DATA], "truncated": True}
        cut = "(cut: read the parts with get_task, get_form or get_page)"
        result["summary"] = f"{result.get('summary', '')} {cut}".strip()
    return result


async def call(
    ctx: ClientContext,
    author: UUID,
    name: str,
    args: Any,
    conversation_id: UUID | None = None,
    change_request_id: UUID | None = None,
    via: str | None = None,
) -> Result:
    """Run one tool call for `ctx`'s client; every refusal comes back as `ok: false`. A read of
    the draft and a done edit answer the draft's `draft_sha256`, which the next edit names. An
    edit is logged with the conversation and, when it applies one, the change request (#46);
    `via` (e.g. `mcp`, #179) logs it as `<via>:<tool>`."""
    return _fit(await _call(ctx, author, name, args, conversation_id, change_request_id, via))


async def _call(
    ctx: ClientContext,
    author: UUID,
    name: str,
    args: Any,
    conversation_id: UUID | None,
    change_request_id: UUID | None = None,
    via: str | None = None,
) -> Result:
    tool = TOOLS.get(name)
    if tool is None:
        return {"ok": False, "summary": f"No tool '{name}'"}
    try:
        a = tool.args.model_validate(args)
        if tool.act is not None:
            return await tool.act(ctx, author, a)
        if tool.read is not None:
            return await tool.read(ctx, a)
        summary = tool.summary(a)
        if tool.explain is not None:
            # the draft as it is now; apply_change refuses it if another is there by then
            doc, _ = await _draft(ctx)
            if found := tool.explain(doc, a):
                summary = f"{summary} ({found})"
        note = await tool.check(ctx, a) if tool.check else ""
        change = await drafts.apply_change(
            ctx,
            author,
            f"{via}:{name}" if via else name,
            lambda doc: tool.edit(doc, a),
            summary,
            conversation_id,
            change_request_id,
            draft_sha256=a.draft_sha256,
        )
    except ValidationError as e:
        errors = [{"path": loc_to_path(x["loc"]), "message": x["msg"]} for x in e.errors()]
        return {"ok": False, "summary": "The arguments don't fit the tool", "errors": errors}
    except ApiError as e:
        found = {"errors": [x.model_dump() for x in e.errors]} if e.errors else {}
        return {"ok": False, "summary": e.detail or "Refused", **found}
    if change is None:  # the draft is still the one the agent read
        return {"ok": True, "summary": "Nothing changed", "draft_sha256": a.draft_sha256}
    return {
        "ok": True,
        "summary": summary + note,
        "draft_sha256": change.after_sha256,
        "change_id": change.id,
    }
