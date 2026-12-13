"""Cross-reference rules of `workflow.json` v1 that JSON Schema can't express (#16).

`semantic_errors` collects every problem (it doesn't stop at the first), each with a path such as
`flows[0].stages[2].tasks[0].outcomes[1].to`, so the agent and the owner console can point at it.
"""

import calendar
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from jsonschema import Draft202012Validator

from zm_schema import audience, catalogue, formula
from zm_schema import rules as rule_tables
from zm_schema.blocks import FOR_EACH_TYPES, count_var
from zm_schema.conditions import (
    LIST,
    MAX_DEPTH,
    MAX_LEAVES,
    NUMBER,
    OPS,
    TEXT,
    UNREADABLE,
    depth_and_leaves,
    leaves,
    value_problem,
)
from zm_schema.connectors import CONNECTORS, placeholders
from zm_schema.errors import Error, join
from zm_schema.forms import pattern_problem
from zm_schema.groups import group_id
from zm_schema.models import (
    AllOf,
    AnyOf,
    Approval,
    ApprovalStep,
    Condition,
    Decision,
    DeptLevel,
    DueField,
    FieldApprover,
    FieldCondition,
    FieldDef,
    FieldPerformer,
    FieldRef,
    FieldValidate,
    Flow,
    ForEachBlock,
    InitiatorAtLeastRule,
    InitiatorInRule,
    InitiatorPerformer,
    Integration,
    IntegrationStep,
    LegacyRule,
    LevelPerformer,
    ListSource,
    ManagerApprover,
    NotOf,
    OutcomeRule,
    Parallel,
    PeopleFromFieldPerformer,
    PriorityRule,
    RegionApprover,
    RejectTo,
    RelativeApprover,
    RolePerformer,
    RuleApprover,
    RuleOutputRule,
    RuleStep,
    Section,
    Sla,
    Stage,
    StageRule,
    StartCaseStep,
    Subflow,
    SubflowUse,
    Task,
    TimeoutTo,
    WaitStep,
    Watch,
    WorkflowV1,
)
from zm_schema.subflows import flat_stage_models

EVENT_TYPES = {
    "text",
    "textarea",
    "number",
    "currency",
    "percent",
    "date",
    "select",
    "yes_no",
    "rating",
}
"""Field types an event (issue 244) or a connector (#245) may fill: one plain value each."""

FIELD_KEY = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
NUMBER_TYPES = {"number", "currency", "percent", "computed"}
"""What a computed field's formula may read as a number (#53)."""
# Operaton group ids, widened by our image (S1-02, platform/infra/operaton/default.yml).
GROUP_ID = re.compile(r"^[a-zA-Z0-9_-]+$")
TERMINALS = {"@close", "@end"}
CASE_RESULTS = ("completed", "rejected", "withdrawn")
"""How a case a waiting start-case step opened can end: what a rule may read of the step."""
EXPRESSION = ("${", "#{")
"""Operaton evaluates a user task's name (and the approval task names built from department
names) as an expression, with no sandbox: authors' text must never contain one (#213)."""


# Exactly the ids `group_id` makes for a valid org: a department key Operaton accepts (1-40 chars)
# and a level from 1. `zm_api.users.mirror` manages only these, never other groups a user holds.
LEVEL_GROUP = re.compile(r"^[a-zA-Z0-9_-]{1,40}__L[1-9][0-9]*$")


# issue 256: `<dept>__L<n>__r_<region>`, a region key being lowercase letters and digits.
REGION_GROUP = re.compile(r"^[a-zA-Z0-9_-]{1,40}__L[1-9][0-9]*__r_[a-z][a-z0-9]{0,29}$")


# `role__<key>`: the key is lowercase, so a role group never matches LEVEL_GROUP (`__L<n>`).
ROLE_GROUP = re.compile(r"^role__[a-z][a-z0-9_]{0,39}$")


def role_group(key: str) -> str:
    """Operaton candidate group for a role, e.g. `role__cfo`."""
    return f"role__{key}"


@dataclass(frozen=True)
class Place:
    """Where a task sits in its stage's blocks (#215): the sequences from the stage's own down
    to the task's (by path), and the index among them of the innermost one that runs beside
    others (a lane, or a branch of a `mode: all` decision); 0 when none."""

    seqs: tuple[str, ...]
    lane: int = 0

    def reaches(self, other: "Place") -> bool:
        """True when a jump from here may go to a task at `other`: in this task's sequence or
        one around it, without leaving its lane (a token would leave a join waiting)."""
        return other.seqs[-1] in self.seqs[self.lane :]


RESERVED_BLOCK_KEYS = {"start", "done"}
RESERVED_KEY_ENDS = ("_gw", "_skip", "_wait")
ESCALATE_MESSAGE = "zm_escalate"
"""Issue 248: the message the API correlates to a stage's instance to escalate one of its steps by
hand; caught by a non-interrupting event subprocess of each stage of a flow with `escalate_to`."""
ESCALATE_NODE = "zm_escalate"
ESCALATION_TASK = "zm_escalate__task"
"""The escalation's user task (and form) id in every stage process of such a flow."""
BROADCAST_PREFIX = "zm_bc__"
"""Issue 248: the start of a broadcast's event subprocess ids, reserved in step ids."""
RESERVED_EVENTS = ("escalate",)
"""Event keys (issue 244) whose message (`zm_<key>`) the escalation uses."""


def broadcast_message(flow_key: str, key: str, stage_key: str) -> str:
    """Issue 248: the message that opens broadcast `key`'s step in one stage of a flow; one name
    per stage, so a broadcast filtered to a stage reaches only that stage's instance."""
    return f"zm_broadcast__{flow_key}__{key}__{stage_key}"


WATCH_PREFIX = "watch__"
"""The start of a watch's BPMN node ids (issue 249), reserved in step ids and block keys."""
RESERVED_KEY_PARTS = ("__appr_", "__split", "__join", "__lane", "__b", "__fe_", WATCH_PREFIX)


def clashes_with_node_ids(key: str, task_ids: Iterable[str]) -> bool:
    """True when a block key could equal a BPMN node id the compiler makes (#215): the start and
    end events, a task's gateway (`<task>_gw`) or skip gateway (`<task>_skip`), a start-case
    step's wait (`<step>_wait`, #223), a connector's refusal (`<step>__refused`, #245), the
    `__appr_`, `__split`, `__join`, `__lane`, `__b` and `__fe_` ids of approvals and blocks, and a
    watch's `watch__<key>` (issue 249)."""
    return (
        key in RESERVED_BLOCK_KEYS
        or key.endswith(RESERVED_KEY_ENDS)
        or any(part in key for part in RESERVED_KEY_PARTS)
        or any(key in (f"{t}_gw", f"{t}_skip", f"{t}_wait", f"{t}__refused") for t in task_ids)
    )


def stage_items(
    items: Iterable[object], base: str, place: Place
) -> Iterator[tuple[object, str, Place]]:
    """(item, path, place) for every item of a sequence and of the blocks in it, in order."""
    for i, item in enumerate(items):
        ip = join(base, i)
        yield item, ip, place
        if isinstance(item, Parallel):
            for li, lane in enumerate(item.lanes):
                lp = join(ip, "lanes", li)
                inner = Place((*place.seqs, lp), len(place.seqs))
                yield from stage_items(lane, lp, inner)
        elif isinstance(item, Decision):
            seqs = [
                (b.steps, join(ip, "branches", bi, "steps")) for bi, b in enumerate(item.branches)
            ]
            for steps, sp in [*seqs, (item.otherwise, join(ip, "otherwise"))]:
                lane = len(place.seqs) if item.mode == "all" else place.lane
                yield from stage_items(steps, sp, Place((*place.seqs, sp), lane))
        elif isinstance(item, ForEachBlock):  # issue 218: its items run at once, as lanes
            sp = join(ip, "steps")
            yield from stage_items(item.steps, sp, Place((*place.seqs, sp), len(place.seqs)))


PERIOD = re.compile(r"^(-?)P([0-9]{1,4})([YMWD])$")


def calendar_period(s: str) -> tuple[int, int, int, int]:
    """`[-]P<n>Y|P<n>M|P<n>W|P<n>D` (one unit) as (sign, years, months, days); ValueError else.
    Calendar units, unlike the engine's durations (`duration_seconds`): a month is a month."""
    m = PERIOD.fullmatch(s)
    if m is None:
        raise ValueError(f"'{s}' is not a period: use P<n>Y, P<n>M, P<n>W or P<n>D, e.g. P3M")
    n, unit = int(m.group(2)), m.group(3)
    years, months, days = {"Y": (n, 0, 0), "M": (0, n, 0), "W": (0, 0, 7 * n), "D": (0, 0, n)}[unit]
    return (-1 if m.group(1) else 1), years, months, days


def add_period(day: date, period: tuple[int, int, int, int]) -> date:
    """`day` plus a `calendar_period`; a month or year that lacks the day clamps to month end
    (Jan 31 + P1M = Feb 28 or 29)."""
    sign, years, months, days = period
    total = day.year * 12 + (day.month - 1) + sign * (years * 12 + months)
    year, month = divmod(total, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last)) + timedelta(days=sign * days)


_DURATION = re.compile(r"^P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def many_files(f: FieldDef) -> bool:
    """A document field whose value is a list of files: one with a file count other than 1."""
    d = f.document
    return d is not None and (d.min_files or d.max_files) is not None and d.max_files != 1


def duration_seconds(s: str) -> int:
    """Seconds in an SLA duration (`models.Duration`: weeks to seconds, a fixed length)."""
    m = _DURATION.fullmatch(s)
    if m is None:
        raise ValueError(f"'{s}' is not a duration like P2D or PT4H")
    w, d, h, mi, sec = (int(x or 0) for x in m.groups())
    return ((w * 7 + d) * 24 + h) * 3600 + mi * 60 + sec


def stage_tasks(stage: Stage, base: str) -> Iterator[tuple[Task, str, Place]]:
    """(task, path, place) for every task of a stage, in order, those in blocks included, then
    the steps its watches add (issue 249), then its cleanup steps (issue 247)."""
    root = join(base, "tasks")
    for item, path, place in stage_items(stage.tasks, root, Place((root,))):
        if isinstance(item, Task):
            yield item, path, place
    yield from watch_steps(stage, base)
    yield from cleanup_steps(stage, base)


def cleanup_steps(stage: Stage, base: str) -> Iterator[tuple[Task, str, Place]]:
    """A stage's cleanup steps (issue 247): one sequence of their own, in their own process."""
    root = join(base, "cleanup")
    for i, t in enumerate(stage.cleanup):
        yield t, join(root, i), Place((root,))


def is_cleanup(path: str) -> bool:
    """True for the path of a cleanup step (issue 247)."""
    return ".cleanup[" in path


def watch_steps(stage: Stage, base: str) -> Iterator[tuple[Task, str, Place]]:
    """The steps a stage's watches add (issue 249), each in a sequence of its own: a jump to or
    from one would cross its event subprocess."""
    for wi, w in enumerate(stage.watch):
        if w.then.add_step is not None:
            path = join(base, "watch", wi, "then.add_step")
            yield w.then.add_step, path, Place((path,))


def watch_node(key: str) -> str:
    """The BPMN id of a watch's event subprocess (issue 249)."""
    return f"{WATCH_PREFIX}{key}"


WATCH_SEP = "-"
"""Between a watch's key and the suffix of its start and end ids: a key can't hold it (`Id`), so
watch `a` never makes the id of watch `a_start` (a BPMN id may hold it: an NCName)."""


def watch_start(key: str) -> str:
    """The BPMN id of a watch's conditional start event (issue 249)."""
    return f"{watch_node(key)}{WATCH_SEP}start"


def watch_end(key: str) -> str:
    """The BPMN id of a watch's end event (issue 249)."""
    return f"{watch_node(key)}{WATCH_SEP}end"


def watch_of_start(activity_id: str) -> str | None:
    """The watch key of a start event's id (`watch_start`), or None for another node."""
    key = activity_id.removeprefix(WATCH_PREFIX)
    if key == activity_id or not key.endswith(f"{WATCH_SEP}start"):
        return None
    return key.removesuffix(f"{WATCH_SEP}start")


def watch_flag(key: str) -> str:
    """The variable a once-per-case watch sets when it fires (issue 249)."""
    return f"zm_watch_{key}_fired"


def ancestors(graph: dict[str, set[str]], key: str) -> set[str]:
    """Every stage that must finish before `key` (transitively through `after`)."""
    seen: set[str] = set()
    todo = list(graph.get(key, set()))
    while todo:
        a = todo.pop()
        if a not in seen:
            seen.add(a)
            todo.extend(graph.get(a, set()))
    return seen


def _case_block_stages(
    block: str, props: dict[str, Any], flow_stages: dict[str, list[str]]
) -> Iterator[tuple[str, str]]:
    """(path under `props`, message) for each stage a kpi_strip tile or a case_table (its `stages`
    and, from v2, its `tabs`, S3-36) names that isn't a stage of the block's flow: the shell would
    show an empty tile, tab or table without telling why (#94); likewise welcome_hero's tiles and
    trend_chart's `measure.stage_done` (S3-40). The flow is the shell's
    (cases.tsx `flowOf`): `flow`, else the first; a
    `flow` that names none is an error, not the first (a removed flow's blocks must not quietly
    show another flow's cases)."""
    if block not in ("kpi_strip", "welcome_hero", "trend_chart", "case_table") or not flow_stages:
        return
    flow = props.get("flow")
    if flow is None:
        flow = next(iter(flow_stages))
    elif flow not in flow_stages:
        yield "flow", f"'{flow}' is not a flow"
        return
    if block in ("kpi_strip", "welcome_hero"):
        tiles = props.get("tiles", [])
        named = [(join("tiles", i, "stage"), t.get("stage")) for i, t in enumerate(tiles)]
    elif block == "trend_chart":
        named = [(join("measure", "stage_done"), props["measure"].get("stage_done"))]
    else:
        named = [(join("stages", i), k) for i, k in enumerate(props.get("stages", []))]
        named += [
            (join("tabs", i, "stage"), t.get("stage")) for i, t in enumerate(props.get("tabs", []))
        ]
    for at, stage in named:
        if stage is not None and stage not in flow_stages[flow]:
            yield at, f"'{stage}' is not a stage of flow '{flow}'"


def _kpi_tiles(
    block: str, props: dict[str, Any], kpis: Mapping[str, Any]
) -> Iterator[tuple[str, str]]:
    """(path under `props`, message) for each `kpi` tile of a kpi_strip or welcome_hero, and a
    trend_chart's `measure.kpi`, naming no KPI of the document (S3-41, S3-40). `kpis`: the
    document's KPIs by key. A trend charts a monthly count: adding up a series of snapshots
    (`open`, `overdue`) or medians (`duration`, `stage_duration`) means nothing, and a KPI
    without `per: month` has no monthly points."""
    if block == "trend_chart" and "kpi" in props["measure"]:
        key = props["measure"]["kpi"]
        kpi = kpis.get(key)
        if kpi is None:
            yield join("measure", "kpi"), f"'{key}' is not a KPI"
        elif kpi.type != "count" or kpi.per != "month":
            yield join("measure", "kpi"), f"'{key}' is not a count per month: a trend adds it up"
        return
    if block not in ("kpi_strip", "welcome_hero"):
        return
    for i, t in enumerate(props.get("tiles", [])):
        if t.get("kind") == "kpi" and t.get("kpi") not in kpis:
            yield join("tiles", i, "kpi"), f"'{t.get('kpi')}' is not a KPI"


def _brand_image(props: dict[str, Any], images: set[str]) -> Iterator[tuple[str, str]]:
    """A block's `image` names one of the brand's images (S3-39): the shell draws the look's
    pattern for one that is missing, so a removed image is caught here, not on the page."""
    key = props.get("image")
    if isinstance(key, str) and key not in images:
        yield "image", f"no brand image '{key}'"


def _case_table_twin_tabs(block: str, props: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """(path under `props`, message) for each case_table tab (S3-36) with the same kind and stage
    as an earlier one: both would be the same `?tab=`, so picking one would pick both."""
    if block != "case_table":
        return
    seen: dict[tuple[str, str | None], int] = {}
    for i, t in enumerate(props.get("tabs", [])):
        twin = seen.setdefault((t.get("kind"), t.get("stage")), i)
        if twin != i:
            what = f"kind '{t.get('kind')}'" + (
                f" and stage '{t['stage']}'" if t.get("stage") else ""
            )
            yield join("tabs", i), f"tab {i} has the same {what} as tab {twin}"


def roles_used(wf: WorkflowV1) -> dict[str, list[str]]:
    """Role key -> where flows use it: `start of <flow>` or `task <id>`."""
    out: dict[str, list[str]] = {}
    stages: list[Stage] = [st for sub in wf.subflows.values() for st in sub.stages]
    for flow in wf.flows:
        for p in flow.start.performers:
            if isinstance(p, RolePerformer):
                out.setdefault(p.role, []).append(f"start of {flow.key}")
        stages += [st for st in flow.stages if isinstance(st, Stage)]
    for stage in stages:
        for t, _, _ in stage_tasks(stage, ""):
            if isinstance(t.performer, RolePerformer):
                out.setdefault(t.performer.role, []).append(f"task {t.id}")
    return out


UNREADABLE_WHY = "is an EL word or a name the engine sets"


def semantic_errors(doc: WorkflowV1, *, rules: bool = True) -> list[Error]:
    errs: list[Error] = []
    err = lambda path, msg: errs.append(Error(path, msg))  # noqa: E731
    event_keys = {e.key for e in doc.events}
    event_sets = {e.key: {x.field for x in e.sets} for e in doc.events}

    def check_validate(ftype: str, v: FieldValidate, path: str) -> None:
        """A field's checks suit its type (#221); bounds in order; a pattern RE2-safe."""
        allowed = {
            "min": NUMBER_TYPES - {"computed"},
            "max": NUMBER_TYPES - {"computed"},
            "min_length": {"text", "textarea"},
            "max_length": {"text", "textarea"},
            "pattern": {"text", "textarea"},
            "message": {"text", "textarea"},
            "min_date": {"date"},
            "max_date": {"date"},
        }
        for name in sorted(v.model_fields_set):
            if getattr(v, name) is not None and ftype not in allowed[name]:
                err(join(path, name), f"a {ftype} field takes no {name}")
        for lo, hi in (("min", "max"), ("min_length", "max_length")):
            a, b = getattr(v, lo), getattr(v, hi)
            if a is not None and b is not None and a > b:
                err(join(path, lo), f"{lo} is more than {hi}")
        if v.pattern is not None and (problem := pattern_problem(v.pattern)):
            err(join(path, "pattern"), problem)
        if v.message is not None and v.pattern is None:
            err(join(path, "message"), "a message is for a pattern")

    def check_text(text: str, path: str) -> None:
        if any(e in text for e in EXPRESSION):
            err(path, "must not contain ${ or #{: the engine would run it as an expression")

    # ── org ──
    levels: dict[str, set[int]] = {}
    for i, d in enumerate(doc.org.departments):
        p = join("org.departments", i)
        check_text(d.name, join(p, "name"))
        for li, lv in enumerate(d.levels):
            check_text(lv.name, join(p, "levels", li, "name"))
        if d.key in levels:
            err(join(p, "key"), f"duplicate department key '{d.key}'")
            continue
        ns = [lv.n for lv in d.levels]
        if sorted(ns) != list(range(1, len(ns) + 1)):
            err(join(p, "levels"), f"levels must be numbered 1..{len(ns)} without gaps, got {ns}")
        bad = [g for g in (group_id(d.key, n) for n in ns) if not GROUP_ID.fullmatch(g)]
        if bad:
            err(join(p, "key"), f"group id '{bad[0]}' is not allowed by Operaton ([a-zA-Z0-9_-]+)")
        levels[d.key] = set(ns)

    role_keys: set[str] = set()
    for i, r in enumerate(doc.org.roles):
        p = join("org.roles", i)
        check_text(r.name, join(p, "name"))
        if r.key in role_keys:
            err(join(p, "key"), f"duplicate role key '{r.key}'")
        role_keys.add(r.key)
        if r.department is not None and r.department not in levels:
            err(join(p, "department"), f"unknown department '{r.department}'")

    region_keys: list[str] = []  # issue 256: opt-in region groups
    for i, rg in enumerate(doc.org.regions):
        p = join("org.regions", i)
        check_text(rg.name, join(p, "name"))
        if rg.key in region_keys:
            err(join(p, "key"), f"duplicate region key '{rg.key}'")
        region_keys.append(rg.key)

    def check_dept_level(dl: DeptLevel | LevelPerformer, path: str) -> None:
        if dl.department not in levels:
            err(join(path, "department"), f"unknown department '{dl.department}'")
        elif dl.level not in levels[dl.department]:
            err(join(path, "level"), f"department '{dl.department}' has no level {dl.level}")

    def check_relative(a: RelativeApprover, path: str, flow: Flow) -> None:
        """#217: the initiator's level is read in the flow's one starting department."""
        found = {p.department for p in flow.start.performers if isinstance(p, LevelPerformer)}
        if len(found) != 1:
            err(
                path,
                "a relative approver needs the flow's starters in one department's levels",
            )
            return
        d = found.pop()
        n = len(levels.get(d, ()))
        if a.up >= n:
            err(
                join(path, "up"),
                f"department '{d}' has {n} levels: none is {a.up} above a starter",
            )

    def check_approver(a: object, path: str, unit: object) -> None:
        if isinstance(a, DeptLevel):
            check_dept_level(a, path)
        elif isinstance(a, FieldApprover):
            f = doc.fields.get(a.from_field)
            if f is None or f.type != "user":
                err(join(path, "from_field"), f"'{a.from_field}' is not a user-type field")
            elif rules and a.from_field in unreadable:  # the assignee is `${<from_field>}`
                msg = f"'{a.from_field}' {UNREADABLE_WHY}: rename the field to assign from it"
                err(join(path, "from_field"), msg)
        elif isinstance(a, RelativeApprover) and isinstance(unit, Flow):
            check_relative(a, path, unit)
        elif isinstance(a, ManagerApprover):  # issue 256
            if a.manager_of != "initiator":
                f = doc.fields.get(a.manager_of)
                if f is None or f.type != "user" or f.multiple:
                    msg = f"'{a.manager_of}' is not \"initiator\" or a one-person user field"
                    err(join(path, "manager_of"), msg)
            if a.fallback is not None:
                check_dept_level(a.fallback, join(path, "fallback"))
        elif isinstance(a, RegionApprover):  # issue 256
            check_dept_level(a, path)
            for problem in region_field_problems(a.region_from):
                err(join(path, "region_from"), problem)
        elif isinstance(a, RuleApprover):
            table = doc.rules.get(a.rule)
            out = next((o for o in table.outputs if o.key == a.output), None) if table else None
            if table is None:
                err(join(path, "rule"), f"unknown rule table '{a.rule}'")
            elif out is None or out.type != "group":
                err(join(path, "output"), f"'{a.output}' is not a group output of '{a.rule}'")
            elif rule_tables.default_row(table) is None:
                # the engine's candidate groups can't be empty: no match, a skipped step or a
                # migrated case falls back to the default row's group
                msg = f"'{a.rule}' picks an approver: give it a default row, every cell 'any'"
                err(join(path, "rule"), msg)

    def region_field_problems(key: str) -> list[str]:
        """Issue 256: a `region_from` field is a `select` whose option ids are the region keys."""
        if not region_keys:
            return ["Set regions first: org.regions is empty (set_regions)"]
        f = doc.fields.get(key)
        if f is None or f.type != "select" or f.multiple or f.options_from is not None:
            return [f"'{key}' is not a select field with its own options"]
        if rules and key in unreadable:
            return [f"'{key}' {UNREADABLE_WHY}: rename the field to route by it"]
        ids = [o.id for o in f.options or []]
        missing = [k for k in region_keys if k not in ids]
        extra = [o for o in ids if o not in region_keys]
        out = []
        if missing:
            out.append(f"'{key}' lacks the region option(s) {', '.join(missing)}")
        if extra:
            out.append(f"'{key}' has option(s) {', '.join(extra)} that are not regions")
        return out

    def check_mode(step: ApprovalStep, path: str) -> None:
        """Issue 218: `of` and `k` fit the step's mode, and several people can be asked."""
        if step.mode == "one":
            for name in ("of", "k"):
                if getattr(step, name) is not None:
                    err(join(path, name), f"'{name}' is only for mode all or at_least")
            return
        if step.of is None:
            err(join(path, "of"), f"mode {step.mode} needs 'of': how many people decide")
        if step.mode == "all" and step.k is not None:
            err(join(path, "k"), "mode all takes no 'k': each of 'of' people must approve")
        if step.mode == "at_least":
            if step.k is None:
                err(join(path, "k"), "mode at_least needs 'k': how many approvals are enough")
            elif step.of is not None and step.k > step.of:
                err(join(path, "k"), f"k ({step.k}) is more than of ({step.of})")
        if isinstance(step.approver, FieldApprover):
            err(join(path, "mode"), "a field names one person: only mode one fits it")
        if isinstance(step.approver, ManagerApprover):  # issue 256
            err(join(path, "mode"), "a manager is one person: only mode one fits it")

    def check_for_each(b: ForEachBlock, path: str, before: set[str]) -> None:
        """Issue 218: a list field filled before the block; inside, nothing the engine would share
        between the items at once (a case opened, an N-of-M count, a chain's rounds, the case's
        approved status) or that ends the stage."""
        at = join(path, "for_each")
        f = doc.fields.get(b.for_each)
        if f is None or f.type not in FOR_EACH_TYPES:
            err(at, f"'{b.for_each}' is not a multi_select, checklist or line_items field")
        elif b.for_each not in before:
            err(at, f"field '{b.for_each}' is not filled by an earlier step")
        if count_var(b.for_each) in doc.fields:
            err(at, f"'{count_var(b.for_each)}' is a field: the block counts its items under it")
        for inner, ip, _ in stage_items(b.steps, join(path, "steps"), Place(())):
            if isinstance(inner, ForEachBlock):
                err(ip, "a for-each can't hold another for-each")
            elif isinstance(inner, StartCaseStep):
                err(ip, "a step inside a for-each can't open a case")
            elif isinstance(inner, IntegrationStep):  # every item would fill the same fields
                err(ip, "a step inside a for-each can't run a connector")
            elif isinstance(inner, Task) and inner.approval is not None:
                if inner.approval.on_reject == "end_stage":
                    err(
                        join(ip, "approval.on_reject"),
                        "inside a for-each a reject can't end the stage: close the case, or send "
                        "it back to a step of the block",
                    )
                if len(inner.approval.chain) > 1:  # rounds are per task id, not per item
                    err(
                        join(ip, "approval.chain"),
                        "inside a for-each an approval has one step: chain the steps after it",
                    )
                if inner.approval.sets_status and inner.approval.sets_status.approved:
                    err(
                        join(ip, "approval.sets_status.approved"),
                        "one item's approval doesn't approve the case: set the status after the "
                        "block",
                    )
                for ci, step in enumerate(inner.approval.chain):
                    if step.mode != "one":
                        err(
                            join(ip, "approval.chain", ci, "mode"),
                            "inside a for-each an approval step has one approver",
                        )

    def check_audience(visible_to: list[str] | None, path: str) -> None:
        """`visible_to` entries (#56): `"*"`, `"<dept>"` or `"<dept>:<n>"` of a real level."""
        for vi, v in enumerate(visible_to or []):
            try:
                rule = audience.parse(v)
            except ValueError as e:
                err(join(path, vi), str(e))
                continue
            if rule is None:
                continue
            department, level = rule
            if department not in levels:
                err(join(path, vi), f"unknown department '{department}'")
            elif ":" in v and level not in levels[department]:
                err(join(path, vi), f"department '{department}' has no level {level}")

    # ── fields and forms ──
    for key, f in doc.fields.items():
        p = join("fields", key)
        if not FIELD_KEY.fullmatch(key):
            err(p, f"field key '{key}' must match {FIELD_KEY.pattern}")
        elif key == "sum":  # a formula's own word: no formula could read a field named so
            err(p, "'sum' is reserved: formulas use it")
        if (
            f.type in {"select", "multi_select", "checklist"}
            and not f.options
            and (f.options_from is None or f.type == "checklist")
        ):
            err(join(p, "options"), f"a {f.type} field needs options")
        ids = [o.id for o in f.options or []]
        dupes = sorted({x for x in ids if ids.count(x) > 1})
        if dupes:
            err(join(p, "options"), f"duplicate option id '{dupes[0]}'")
        if f.multiple and f.type != "user":
            err(join(p, "multiple"), "multiple is only for a user field")
        if f.type == "document" and f.document is None:
            err(join(p, "document"), "a document field needs a document rule (accept, max_mb)")
        d = f.document
        if d and d.min_files and d.max_files and d.min_files > d.max_files:
            err(join(p, "document.min_files"), "min_files is more than max_files")
        if f.validate_ is not None:
            check_validate(f.type, f.validate_, join(p, "validate"))
        if f.pick_from is not None:
            if f.type != "user":
                err(join(p, "pick_from"), "only a user field has pick_from")
            check_dept_level(f.pick_from, join(p, "pick_from"))  # type: ignore[arg-type]
        # #53: line items' starting rows, computed formulas
        if (f.template_rows or f.seed_from) and f.type != "line_items":
            err(p, "template_rows and seed_from are for line_items fields")
        if f.seed_from is not None:
            src = doc.fields.get(f.seed_from)
            if src is None or src.type != "line_items" or f.seed_from == key:
                err(join(p, "seed_from"), f"'{f.seed_from}' is not another line_items field")
        # a computed field without a formula (as before #53) shows no value
        if f.formula is not None and f.type != "computed":
            err(join(p, "formula"), "only a computed field has a formula")
        elif f.formula is not None:
            try:
                reads, sums = formula.references(formula.parse(f.formula))
            except formula.FormulaError as e:
                err(join(p, "formula"), str(e))
            else:
                for name in sorted(reads):
                    t = doc.fields[name].type if name in doc.fields else None
                    if t not in NUMBER_TYPES:
                        err(join(p, "formula"), f"'{name}' is not a number field")
                for name in sorted(sums):
                    if name not in doc.fields or doc.fields[name].type != "line_items":
                        err(
                            join(p, "formula"),
                            f"sum() and count() take a line_items field, not '{name}'",
                        )

    # computed fields that read each other in a loop could never be computed
    reads_of: dict[str, set[str]] = {}
    for key, f in doc.fields.items():
        if f.type == "computed" and f.formula:
            try:
                reads_of[key] = formula.references(formula.parse(f.formula))[0] & {
                    k for k, x in doc.fields.items() if x.type == "computed"
                }
            except formula.FormulaError:
                pass
    for start in sorted(reads_of):
        seen, todo = set(), list(reads_of[start])
        while todo:
            k = todo.pop()
            if k == start:
                err(
                    join("fields", start, "formula"),
                    "the formula reads itself, through computed fields",
                )
                break
            if k not in seen:
                seen.add(k)
                todo.extend(reads_of.get(k, ()))

    form_fields: dict[str, set[str]] = {}
    for fid, form in doc.forms.items():
        used: set[str] = set()
        sections_of: dict[str, list[Section]] = {}
        for si, s in enumerate(form.sections):
            sp = join("forms", fid, "sections", si)
            if s.hidden_below_level:
                check_dept_level(s.hidden_below_level, join(sp, "hidden_below_level"))
            check_audience(s.visible_to, join(sp, "visible_to"))
            for ri, row in enumerate(s.rows):
                for ci, cell in enumerate(row):
                    if cell.field not in doc.fields:
                        err(join(sp, "rows", ri, ci, "field"), f"unknown field '{cell.field}'")
                    used.add(cell.field)
                    sections_of.setdefault(cell.field, []).append(s)
                if sum(c.span for c in row) > 12:
                    err(join(sp, "rows", ri), "a row spans more than 12 columns")
        form_fields[fid] = used
        # a computed field is computed from the form it is placed on: what it reads is there too
        for name in sorted(used):
            fd = doc.fields.get(name)
            if fd is None or fd.type != "computed" or not fd.formula:
                continue
            try:
                reads, sums = formula.references(formula.parse(fd.formula))
            except formula.FormulaError:
                continue  # reported on the field
            for missing in sorted((reads | sums) - used):
                err(
                    join("forms", fid),
                    f"computed '{name}' reads '{missing}', which this form doesn't place",
                )
            # its value mustn't show a field to someone that field's section hides (#56): each
            # section placing it is seen by no one an input's section here hides it from
            for read in sorted((reads | sums) & used):
                for placed in sections_of[name]:
                    if not any(_no_wider(placed, there) for there in sections_of[read]):
                        err(
                            join("forms", fid),
                            f"computed '{name}' in section '{placed.key}' reads '{read}', which"
                            f" is hidden from some who see that section: place it with '{read}',"
                            " or hide its section the same way",
                        )

    def check_form(form: str | None, path: str) -> set[str]:
        if form is None:
            return set()
        if form not in doc.forms:
            err(path, f"unknown form '{form}'")
            return set()
        return form_fields[form]

    def check_performer(perf: object, path: str) -> None:
        if isinstance(perf, LevelPerformer):
            check_dept_level(perf, path)
        elif isinstance(perf, FieldPerformer):
            f = doc.fields.get(perf.from_field)
            if f is None or f.type != "user":
                err(join(path, "from_field"), f"'{perf.from_field}' is not a user-type field")
            elif f.multiple:
                err(
                    join(path, "from_field"),
                    f"'{perf.from_field}' holds several people: use people_from_field",
                )
            elif rules and perf.from_field in unreadable:  # the assignee is `${<from_field>}`
                msg = f"'{perf.from_field}' {UNREADABLE_WHY}: rename the field to assign from it"
                err(join(path, "from_field"), msg)
        elif isinstance(perf, PeopleFromFieldPerformer):
            f = doc.fields.get(perf.people_from_field)
            if f is None or f.type != "user" or not f.multiple:
                err(
                    join(path, "people_from_field"),
                    "people_from_field needs a user field with multiple: true",
                )
        elif isinstance(perf, RolePerformer) and perf.role not in role_keys:
            err(path, f"role '{perf.role}' is not in org.roles")

    def check_wait_until(key: str, path: str, before: set[str]) -> None:
        """A wait's date (issue 220): the timer reads it when the stage reaches the wait."""
        f = doc.fields.get(key)
        if f is None or f.type != "date":
            err(path, f"'{key}' is not a date field")
        elif rules and key in unreadable:
            err(path, f"'{key}' {UNREADABLE_WHY}: rename the field to wait on it")
        elif rules and key not in before:
            err(path, f"'{key}' is not filled before this wait: collect it in an earlier step")

    def check_sla(
        sla: Sla, path: str, task: Task, approval: Approval | None, before: set[str]
    ) -> None:
        """#219: `approval` set: the SLA of the chain's steps; else the task's own."""
        if sla.remind and sla.due is None:
            err(join(path, "remind"), "reminders need a due")
        if sla.count == "working":  # issue 257: a week of working days isn't a fixed length
            durations = [
                *((("due", sla.due),) if isinstance(sla.due, str) else ()),
                *((join("remind", i), w) for i, w in enumerate(sla.remind)),
                *((join("escalate", i, "after"), e.after) for i, e in enumerate(sla.escalate)),
                *((("on_breach.after", sla.on_breach.after),) if sla.on_breach else ()),
            ]
            for where, d in durations:
                if "W" in d:
                    err(join(path, where), "a working-day SLA counts days: use P5D, not P1W")
        if isinstance(sla.due, DueField):
            f = doc.fields.get(sla.due.field)
            if f is None or f.type != "date":
                err(join(path, "due.field"), f"'{sla.due.field}' is not a date field")
            elif rules and sla.due.field not in before:
                # the timers are set when the user task is created, so the date must exist by then
                err(
                    join(path, "due.field"),
                    f"'{sla.due.field}' is not filled before task '{task.id}' starts: collect it "
                    "on the start form or an earlier task",
                )
        for ei, e in enumerate(sla.escalate):
            to, ep = e.to, join(path, "escalate", ei, "to")
            if (
                e.action == "reassign"
                and approval is None
                and isinstance(task.performer, PeopleFromFieldPerformer)
            ):
                # its candidates come from a field at run time: a reassign can't name them to remove
                err(
                    join(path, "escalate", ei, "action"),
                    "a task done by people_from_field can't be reassigned: use add",
                )
            if to == "holders_manager":  # issue 256: the worker adds them, it never takes it away
                if e.action != "add":
                    err(join(path, "escalate", ei, "action"), "holders_manager takes add only")
                continue
            if to == "next_level":
                links = (
                    # only a fixed-level step has a level above it (not a relative or by-field one)
                    [st.approver for st in approval.chain if isinstance(st.approver, DeptLevel)]
                    if approval
                    else [task.performer]
                    if isinstance(task.performer, LevelPerformer)
                    else []
                )
                if not links:
                    err(ep, "next_level needs a task done by a department level")
                for link in links:
                    if link.level + 1 not in levels.get(link.department, set()):
                        err(ep, f"department '{link.department}' has no level {link.level + 1}")
            elif isinstance(to, DeptLevel):
                check_dept_level(to, ep)
            else:
                check_performer(to, ep)
        b = sla.on_breach
        if b is None:
            return
        bp = join(path, "on_breach", "do")
        if approval is None:
            if b.do != "close_case":
                err(bp, "a task's breach may only close the case")
        elif b.do == "reject" and not approval.allow_reject:
            err(bp, "reject needs allow_reject")
        elif b.do == "send_back" and isinstance(approval.send_back_to, list):
            if len(approval.send_back_to) != 1:
                err(bp, "send_back needs a single send-back target")

    units_stages = [s for u in [*doc.flows, *doc.subflows.values()] for s in u.stages]
    real_stages = [s for s in units_stages if isinstance(s, Stage)]  # sub-flow uses have no tasks
    outcomes_of = {
        t.id: {o.id for o in t.outcomes} for s in real_stages for t, _, _ in stage_tasks(s, "")
    }
    # a start-case step's "outcome" is how the case it opened ended (#223); only a waiting step has
    waits = {
        i.id: i.start_case.wait
        for s in real_stages
        for i, _, _ in stage_items(s.tasks, "", Place(()))
        if isinstance(i, StartCaseStep)
    }
    outcomes_of |= {k: set(CASE_RESULTS) for k in waits}  # a set each: none is shared
    # what a field so named would read instead of its value: EL words, the engine's own objects,
    # and the variables the compiler sets (`m_<stage>`, `<task>_outcome`, `<task>_comment`)
    unreadable = UNREADABLE | {f"m_{s.key}" for s in units_stages}
    # issue 218: the fields filled inside the for-each being walked. Every item writes them to
    # the one case at once, so nothing inside may read them back (rules, show, assignees, SLAs)
    each_filled: set[str] = set()
    EACH_WHY = "is filled inside the for-each, and every item overwrites it"
    unreadable |= {f"{t}_{x}" for t in outcomes_of for x in ("outcome", "comment")}
    unreadable |= {f"{s.key}_result" for s in units_stages}  # #216
    all_stage_keys = {s.key for s in units_stages}
    unreadable |= {f"{t}_{x}" for t in waits for x in ("child", "result")}
    unreadable |= {rule_tables.var(k, o.key) for k, tb in doc.rules.items() for o in tb.outputs}
    if (cal := doc.org.calendar) is not None:  # issue 257
        if len(set(cal.weekly_off)) != len(cal.weekly_off):
            err("org.calendar.weekly_off", "each weekly off day once")
        if cal.region_field is not None:
            for problem in region_field_problems(cal.region_field):
                err("org.calendar.region_field", problem)

    # ── rule tables (#228) ──
    org_groups = {group_id(d, n) for d, ns in levels.items() for n in ns}
    org_groups |= {role_group(k) for k in role_keys}
    for rk, table in doc.rules.items():
        rp = join("rules", rk)
        check_text(table.name, join(rp, "name"))
        for problem in rule_tables.table_problems(table, doc.fields, org_groups):
            if not problem.warning:
                err(join(rp, problem.path), problem.message)
        for ii, key in enumerate(table.inputs):
            if rules and key in unreadable:
                err(join(rp, "inputs", ii), f"'{key}' {UNREADABLE_WHY}: rename the field")
        for oi, o in enumerate(table.outputs):
            if (name := rule_tables.var(rk, o.key)) in doc.fields:
                err(join(rp, "outputs", oi, "key"), f"'{name}' is a field key too: rename one")

    def check_rule_output(c: RuleOutputRule, path: str, decided: set[str]) -> None:
        table = doc.rules.get(c.rule)
        out = next((o for o in table.outputs if o.key == c.output), None) if table else None
        if table is None:
            err(join(path, "rule"), f"unknown rule table '{c.rule}'")
        elif out is None:
            err(join(path, "output"), f"'{c.output}' is not an output of rule table '{c.rule}'")
        elif bad := rule_tables.output_problem(
            out.type, [x.id for x in out.options or []], org_groups, c.is_
        ):
            err(join(path, "is"), bad)
        elif rules and f"rule:{c.rule}" not in decided:
            err(join(path, "rule"), f"no step looks up rule table '{c.rule}' before this point")

    def check_rule(
        cond: Condition,
        path: str,
        before: set[str],
        decided: set[str],
        stages: frozenset[str] = frozenset(),
    ) -> None:
        """A rule (#214): every field it reads exists, takes its op and value, and is filled
        before the rule runs (`before`); every outcome it reads is of a task decided by then.
        Without `rules` (a live release's deploy gate) only what the compiler needs is checked:
        a migrated v1 rule ran before, and a field filled later reads null, as it always did.
        `stages`: the stages whose result it may read (a stage's `run_if`: those before it)."""
        depth, count = depth_and_leaves(cond)
        if rules and depth > MAX_DEPTH:
            err(path, f"nests {depth} levels deep: {MAX_DEPTH} at most")
        if rules and count > MAX_LEAVES:
            err(path, f"has {count} conditions: {MAX_LEAVES} at most")
        check_condition(cond, path, before, decided, stages)

    def check_condition(
        c: Condition, path: str, before: set[str], decided: set[str], stages: frozenset[str]
    ) -> None:
        if isinstance(c, AllOf | AnyOf):
            key = "all" if isinstance(c, AllOf) else "any"
            for i, x in enumerate(c.all if isinstance(c, AllOf) else c.any):
                check_condition(x, join(path, key, i), before, decided, stages)
        elif isinstance(c, NotOf):
            check_condition(c.not_, join(path, "not"), before, decided, stages)
        elif isinstance(c, StageRule):
            # its `<stage>_result` is set when that stage ends or is skipped: only a stage after
            # it can read it, at its gateway (#216)
            if "run_if" not in path:
                err(path, "a stage's result is read only by a later stage's run_if")
            elif c.stage not in stages:
                err(join(path, "stage"), f"'{c.stage}' is not a stage this one runs after")
        elif isinstance(c, InitiatorAtLeastRule):
            check_dept_level(c.initiator_at_least, join(path, "initiator_at_least"))
        elif isinstance(c, InitiatorInRule):
            if c.initiator_in not in levels:
                err(join(path, "initiator_in"), f"unknown department '{c.initiator_in}'")
        elif isinstance(c, OutcomeRule):
            task, outcome = c.outcome.task, c.outcome.is_
            if task not in outcomes_of:
                err(join(path, "outcome.task"), f"unknown task '{task}'")
            elif waits.get(task) is False:
                err(join(path, "outcome.task"), f"Step '{task}' doesn't wait, so it has no result")
            elif rules and task not in decided:
                err(join(path, "outcome.task"), f"task '{task}' is not decided before this point")
            elif outcome not in outcomes_of[task]:
                err(join(path, "outcome.is"), f"'{outcome}' is not an outcome of task '{task}'")
        elif isinstance(c, RuleOutputRule):
            check_rule_output(c, path, decided)
        elif isinstance(c, LegacyRule):
            if rules:
                err(path, "a schema v1 rule the migration couldn't type: rewrite it as a condition")
        else:
            check_field_condition(c, path, before)

    def check_field_condition(c: FieldCondition, path: str, before: set[str]) -> None:
        f = doc.fields.get(c.field)
        if f is None:
            err(join(path, "field"), f"unknown field '{c.field}'")
            return
        ops = OPS.get(f.type, ())
        if not ops:
            err(join(path, "field"), f"a rule can't test a {f.type} field")
            return
        if c.op not in ops:
            err(join(path, "op"), f"'{c.op}' doesn't suit a {f.type} field: use {', '.join(ops)}")
            return
        options = [o.id for o in f.options or []]
        # a field a rule reads reaches the engine as a variable (so does a performer's from_field,
        # checked there); a field no rule reads never does, so these don't concern it. Draft and
        # Publish only: a live rule on one ran so before (and the migration never types one)
        if rules and c.field in unreadable:
            err(join(path, "field"), f"'{c.field}' {UNREADABLE_WHY}: rename the field to test it")
        # a list reaches the engine as `,a,b,` (D5): an id with a comma would read as two
        comma = next((x for x in options if "," in x), None) if f.type in LIST else None
        if rules and comma:
            msg = f"option '{comma}' of '{c.field}' has a comma: a rule can't test this field"
            err(join(path, "field"), msg)
        # a list-backed select's options are the list's rows, data: any text may be one
        listed = None if f.options_from is not None else options
        if problem := value_problem(c, f.type, listed):
            err(join(path, "value"), problem)
        elif isinstance(c.value, FieldRef):
            other = doc.fields.get(c.value.field)
            group = next((g for g in (NUMBER, TEXT, {"date"}) if f.type in g), {f.type})
            if other is None:
                err(join(path, "value.field"), f"unknown field '{c.value.field}'")
            elif rules and c.value.field in unreadable:
                msg = f"'{c.value.field}' {UNREADABLE_WHY}: rename the field"
                err(join(path, "value.field"), msg)
            elif other.type not in group:
                err(join(path, "value.field"), f"'{c.value.field}' is a {other.type} field")
            elif rules and c.value.field not in before:
                err(join(path, "value.field"), f"'{c.value.field}' is filled after this point")
        if rules and c.field not in before:
            err(join(path, "field"), f"'{c.field}' is filled after this point")
        for key, read in (("field", c.field), ("value.field", getattr(c.value, "field", None))):
            if rules and read in each_filled:
                err(join(path, key), f"'{read}' {EACH_WHY}: a rule inside it can't read it")

    # ── form rules (#221): a field's or a section's visible_if and required_if read only the
    # fields of each form that places it (the form shows and hides them as it is filled), and a
    # date bound's {field} is a date field there too
    def check_form_rule(cond: Condition, path: str, allowed: set[str], where: str) -> None:
        for leaf in leaves(cond):
            if not isinstance(leaf, FieldCondition):
                err(path, "a form rule reads only fields: no outcome, initiator or stage")
                return
            for name in [leaf.field] + (
                [leaf.value.field] if isinstance(leaf.value, FieldRef) else []
            ):
                if name in doc.fields and name not in allowed:
                    err(path, f"'{name}' is not on {where}: a form rule reads its own form")
                    return
        check_rule(cond, path, allowed, set())

    # a field that assigns a step (a performer's or an approver's from_field) is required
    # wherever it shows: one a visible_if hides could never be filled, and the form never sent
    assigners = (
        {
            who.from_field
            for st in real_stages
            for t, _, _ in stage_tasks(st, "")
            for who in [
                t.performer,
                *(x.approver for x in (t.approval.chain if t.approval else [])),
            ]
            if isinstance(who, FieldPerformer | FieldApprover)
        }
        | {  # issue 256: a manager's person and a region pick a step's people too
            who.manager_of if isinstance(who, ManagerApprover) else who.region_from
            for st in real_stages
            for t, _, _ in stage_tasks(st, "")
            for who in (x.approver for x in (t.approval.chain if t.approval else []))
            if isinstance(who, ManagerApprover | RegionApprover)
        }
        | {  # people_from_field (#250) assigns a step too
            t.performer.people_from_field
            for st in real_stages
            for t, _, _ in stage_tasks(st, "")
            if isinstance(t.performer, PeopleFromFieldPerformer)
        }
    )
    for key in sorted(assigners & doc.fields.keys()):
        if doc.fields[key].visible_if is not None:
            msg = f"'{key}' assigns a step, so it always shows: it takes no visible_if"
            err(join("fields", key, "visible_if"), msg)
    for fid, form in doc.forms.items():
        used = form_fields[fid]
        for si, section in enumerate(form.sections):
            sp = join("forms", fid, "sections", si)
            own = {c.field for row in section.rows for c in row}
            if section.visible_if is not None and (found := sorted(own & assigners)):
                msg = f"'{found[0]}' assigns a step, so it always shows: no visible_if here"
                err(join(sp, "visible_if"), msg)
            for name in ("visible_if", "required_if"):
                cond = getattr(section, name)
                if cond is not None:  # its own fields would hide or need the section itself
                    check_form_rule(cond, join(sp, name), used - own, f"form '{fid}' outside it")
        for key in sorted(used & doc.fields.keys()):
            f = doc.fields[key]
            for name in ("visible_if", "required_if"):
                cond = getattr(f, name)
                if cond is not None:
                    path = join("fields", key, name)
                    check_form_rule(cond, path, used - {key}, f"form '{fid}' (or is the field)")
            for bound in ("min_date", "max_date"):
                ref = getattr(f.validate_, bound, None) if f.validate_ else None
                if isinstance(ref, FieldRef):
                    other = doc.fields.get(ref.field)
                    if other is None or other.type != "date" or ref.field not in used - {key}:
                        msg = f"'{ref.field}' is not another date field of form '{fid}'"
                        err(join("fields", key, "validate", bound, "field"), msg)

    def _uses(flow: Flow, sub: str) -> Iterator[bool]:
        return (True for st in flow.stages if isinstance(st, SubflowUse) and st.use == sub)

    NOTIFY_ON = {
        "task_assigned",
        "approved",
        "rejected",
        "sent_back",
        "stage_completed",
        "case_completed",
        "case_withdrawn",
        "due_soon",
        "escalated",
    }

    def check_recipient(to: object, path: str) -> None:
        if isinstance(to, DeptLevel):
            check_dept_level(to, path)
        elif isinstance(to, RolePerformer):
            if to.role not in role_keys:
                err(path, f"role '{to.role}' is not in org.roles")
        elif isinstance(to, FieldPerformer):
            f = doc.fields.get(to.from_field)
            if f is None or f.type != "user":
                err(join(path, "from_field"), f"'{to.from_field}' is not a user field")

    watch_keys: dict[str, str] = {}

    def check_watch(w: Watch, path: str) -> set[str]:
        """Issue 249: a key unique in the document (its flag is a case variable); a rule over
        fields only, any of them (it fires when one is written, whenever that is); `repeat` over
        one field (a rule over several runs on every write, its own steps' too); recipients that
        exist. Returns the fields it reads."""
        if w.key in watch_keys:
            err(join(path, "key"), f"watch key '{w.key}' already used at {watch_keys[w.key]}")
        watch_keys.setdefault(w.key, join(path, "key"))
        for ni, n in enumerate(w.then.notify or []):
            at = join(path, "then.notify", ni, "to")
            if n.to == "performer":
                err(
                    at, "a watch has no performer: notify the initiator, a level, a role or a field"
                )
            check_recipient(n.to, at)
        if any(not isinstance(x, FieldCondition) for x in leaves(w.when)):
            err(join(path, "when"), "a watch reads only fields: no outcome, initiator or stage")
            return set()
        check_rule(w.when, join(path, "when"), set(doc.fields), set())
        read = watched_fields(w)
        if w.repeat and len(read) != 1:
            err(join(path, "repeat"), "repeat needs a rule that reads one field")
        return read

    def check_statuses_and_notify(flow: Flow, fp: str) -> set[str]:
        """#231: unique status keys; every notify rule names a real event and recipient."""
        keys: set[str] = set()
        for i, st in enumerate(flow.statuses):
            check_text(st.label, join(fp, "statuses", i, "label"))
            if st.key in keys:
                err(join(fp, "statuses", i, "key"), f"duplicate status key '{st.key}'")
            keys.add(st.key)
        for i, rule in enumerate(flow.notify or []):
            rp = join(fp, "notify", i)
            if rule.on.startswith("status_changed:"):
                if rule.on.removeprefix("status_changed:") not in keys:
                    err(join(rp, "on"), f"'{rule.on}' does not name a status of this flow")
            elif rule.on not in NOTIFY_ON:
                err(join(rp, "on"), f"unknown event '{rule.on}'")
            to = rule.to
            check_recipient(to, join(rp, "to"))
            if rule.on == "due_soon" and to == "performer" and rule.channel == "email":
                err(rp, "Reminders already email the performer")
        return keys

    def check_status(key: str | None, keys: set[str] | None, path: str) -> None:
        if key is not None and keys is not None and key not in keys:
            err(path, f"'{key}' is not a status of this flow")

    # (error path, source field, fields filled before the step inside the sub-flow), per sub-flow
    sub_steps: dict[str, list[tuple[str, str, set[str]]]] = {}

    def check_integration(
        it: Integration, path: str, here: Flow | Subflow, before: set[str], here_key: str = ""
    ) -> None:
        """A connector's step (#245): its connector's own inputs and outputs, each input read from
        a field filled before the step, each output a field its result can fill."""
        manifest = CONNECTORS[it.connector]
        if manifest.connection and it.connection is None:
            err(path, f"{it.connector} needs a `connection`: a name for the client's endpoint")
        if not manifest.connection and it.connection is not None:
            err(join(path, "connection"), f"{it.connector} takes no connection")
        if not manifest.free:
            for what, given, known in (
                ("inputs", it.inputs, manifest.inputs),
                ("outputs", it.outputs, manifest.outputs),
            ):
                for key in sorted(set(given) - set(known)):
                    err(join(path, what, key), f"{it.connector} has no '{key}'")
                for key in sorted(set(known) - set(given)):
                    err(join(path, what), f"{it.connector} needs '{key}'")
        for key, value in it.inputs.items():
            at = join(path, "inputs", key)
            ref = isinstance(value, FieldRef)
            for name in [value.field] if ref else placeholders(str(value)):
                if name not in doc.fields:
                    err(at, f"unknown field '{name}'")
                elif doc.fields[name].type in ("document", "info"):
                    err(at, f"a connector can't send '{name}': it is a {doc.fields[name].type}")
                elif isinstance(here, Flow):
                    if name not in before:
                        err(at, f"field '{name}' is not filled before this step")
                else:  # as a start-case step's: checked for each flow that uses the sub-flow
                    sub_steps.setdefault(here_key, []).append((at, name, before))
        filled: set[str] = set()
        for key, name in it.outputs.items():
            at = join(path, "outputs", key)
            target = doc.fields.get(name)
            want = manifest.outputs.get(key)
            if target is None:
                err(at, f"unknown field '{name}'")
            elif want is not None and target.type != want:
                err(at, f"'{name}' is not a {want} field")
            elif want == "document" and target.document and "pdf" not in target.document.accept:
                err(at, f"'{name}' doesn't accept a pdf")
            elif want == "document" and many_files(target):
                err(at, f"'{name}' holds several files; a connector fills one")
            elif want is None and target.type not in EVENT_TYPES:
                err(at, f"a connector can't fill '{name}': it is a {target.type} field")
            elif name in filled:
                err(at, f"'{name}' is filled twice")
            filled.add(name)

    def check_start_case(
        step: StartCaseStep, path: str, here: Flow | Subflow, before: set[str], here_key: str = ""
    ) -> None:
        """A step that opens a case of another flow (#223): the flow exists and isn't this one,
        every map key is a field of its start form, every value is filled before the step, and
        every required start field is mapped."""
        sc = step.start_case
        child = next((f for f in doc.flows if f.key == sc.flow), None)
        if child is None:
            err(join(path, "flow"), f"unknown flow '{sc.flow}'")
            return
        if child is here:
            err(join(path, "flow"), "a step can't open a case of its own flow")
            return
        form = doc.forms.get(child.start.form)
        accepted = (
            {c.field for s in form.sections for row in s.rows for c in row} if form else set()
        )
        for key, value in sc.map.items():
            if key not in accepted:
                err(join(path, "map", key), f"'{key}' is not a field of '{sc.flow}' start form")
            if value not in doc.fields:
                err(join(path, "map", key), f"unknown field '{value}'")
                continue
            # a start only takes unclaimed uploads, so a document can't be handed across
            target = doc.fields.get(key)
            if doc.fields[value].type == "document" or (target and target.type == "document"):
                err(join(path, "map", key), "A document can't be copied into another case")
            elif isinstance(here, Flow):
                if value not in before:
                    err(join(path, "map", key), f"field '{value}' is not filled before this step")
            else:  # a sub-flow can't know its user's fields: checked for each flow that uses it
                sub_steps.setdefault(here_key, []).append((join(path, "map", key), value, before))
        missing = sorted(
            k
            for k in accepted
            if (f := doc.fields.get(k)) is not None
            and f.required
            and not f.hidden
            and f.type not in {"info", "computed"}
            and k not in sc.map
        )
        if missing:
            err(join(path, "map"), f"map the required start fields of '{sc.flow}': {missing}")

    def check_broadcasts(flow: Flow, fp: str, own: set[str], start_fields: set[str]) -> None:
        """Issue 248: a broadcast's step opens at any moment its stage runs, in a sequence of its
        own: it reads only the start form's fields, and it can't jump, route, skip or need an
        approval."""
        keys: set[str] = set()
        for bi, b in enumerate(flow.broadcasts):
            bp = join(fp, "broadcasts", bi)
            check_text(b.label, join(bp, "label"))
            if b.key in keys:
                err(join(bp, "key"), f"broadcast key '{b.key}' already used in this flow")
            keys.add(b.key)
            for si, st in enumerate(b.stages):
                if st not in own:
                    err(join(bp, "stages", si), f"'{st}' is not one of the flow's own stages")
                elif st in b.stages[:si]:
                    err(join(bp, "stages", si), "listed twice")
            t, tp = b.step, join(bp, "step")
            check_text(t.name, join(tp, "name"))
            if not isinstance(t.performer, LevelPerformer | RolePerformer):
                err(
                    join(tp, "performer"),
                    "a broadcast step is done by a department level or a role",
                )
            else:
                check_performer(t.performer, join(tp, "performer"))
            check_form(t.form, join(tp, "form"))
            for name in ("approval", "skip_if", "sla", "sets_status"):
                if getattr(t, name) is not None:
                    err(join(tp, name), f"a broadcast step takes no {name}")
            if t.route:
                err(join(tp, "route"), "a broadcast step takes no route")
            for oi, o in enumerate(t.outcomes):
                if o.to is not None or o.sets_status is not None:
                    err(
                        join(tp, "outcomes", oi),
                        "a broadcast step's outcome can't jump or set a status",
                    )
            for shi, key in enumerate(t.show):
                if key not in start_fields:
                    err(join(tp, "show", shi), f"field '{key}' is not on the start form")
            if t.id.startswith(BROADCAST_PREFIX) or t.id.startswith(ESCALATE_NODE):
                err(join(tp, "id"), "'zm_bc__' and 'zm_escalate' are reserved")
            if t.id in task_seen:
                err(join(tp, "id"), f"task id '{t.id}' already used at {task_seen[t.id]}")
            else:
                task_seen[t.id] = join(tp, "id")

    # ── flows ──
    flow_keys: set[str] = set()
    task_seen: dict[str, str] = {}
    stage_keys_all: set[str] = set()
    sub_filled: dict[str, set[str]] = {}
    sub_tasks: dict[str, set[str]] = {}  # a sub-flow's task ids: decided once its use is done
    units: list[tuple[str, str | int, Flow | Subflow]] = [
        ("subflows", k, sub) for k, sub in doc.subflows.items()
    ] + [("flows", fi, flow) for fi, flow in enumerate(doc.flows)]
    for unit, ref, flow in units:
        fp = join(unit, ref)
        if isinstance(flow, Flow):
            label = f"flow '{flow.key}'"
            if flow.key in flow_keys:
                err(join(fp, "key"), f"duplicate flow key '{flow.key}'")
            flow_keys.add(flow.key)
            if flow.key == "sub" or flow.key.startswith("sub__"):
                err(
                    join(fp, "key"),
                    "'sub' and keys starting 'sub__' are reserved for sub-flow processes",
                )
            for pi, perf in enumerate(flow.start.performers):
                check_performer(perf, join(fp, "start.performers", pi))
            for kind, control in (
                ("withdraw", flow.controls.withdraw if flow.controls else None),
                ("hold", flow.controls.hold if flow.controls else None),
            ):
                for wi, perf in enumerate(control.who if control else []):
                    check_performer(perf, join(fp, "controls", kind, "who", wi))
            for ei, to in enumerate(flow.escalate_to or []):  # issue 248
                if isinstance(to, DeptLevel):
                    check_dept_level(to, join(fp, "escalate_to", ei))
                elif isinstance(to, RolePerformer):
                    check_performer(to, join(fp, "escalate_to", ei))
                if to in (flow.escalate_to or [])[:ei]:
                    err(join(fp, "escalate_to", ei), "listed twice")
            start_fields = check_form(flow.start.form, join(fp, "start.form"))
            status_keys = check_statuses_and_notify(flow, fp)
        else:
            label = f"sub-flow '{ref}'"
            start_fields = set()
            # a shared sub-flow may only set what every flow using it defines (#231); one no flow
            # uses yet is not checked (removing the last flow that used it can't leave an error)
            users = [f.statuses for f in doc.flows if any(_uses(f, ref))]
            status_keys = set.intersection(*({s.key for s in x} for x in users)) if users else None

        own = [(si, st) for si, st in enumerate(flow.stages) if isinstance(st, Stage)]
        real_keys = {st.key for _, st in own}
        uses = [(si, u) for si, u in enumerate(flow.stages) if isinstance(u, SubflowUse)]
        # keys the flow's stages may name in `after`: its stages and its sub-flow uses
        keys = [st.key for _, st in own] + [u.key for _, u in uses]
        stage_keys_all.update(keys)
        # after expansion every key is one process name part (`call_<k>`, `m_<k>`): unique
        seen_keys: set[str] = set()
        for si, st in own:
            if st.key in seen_keys:
                err(
                    join(fp, "stages", si, "key"),
                    f"duplicate stage key '{st.key}' in {label}",
                )
            seen_keys.add(st.key)
        used_subflows: set[str] = set()
        for si, u in uses:
            sp = join(fp, "stages", si)
            if u.key in seen_keys:
                err(join(sp, "key"), f"duplicate stage key '{u.key}' in {label}")
            seen_keys.add(u.key)
            sub = doc.subflows.get(u.use)
            if sub is None:
                err(join(sp, "use"), f"unknown sub-flow '{u.use}'")
            elif u.use in used_subflows:
                err(join(sp, "use"), f"sub-flow '{u.use}' is used twice in {label}")
            else:
                used_subflows.add(u.use)
                if isinstance(flow, Flow):  # a sub-flow's relative approvers read this flow's start
                    for inner_stage in sub.stages:
                        for t, _, _ in stage_tasks(inner_stage, ""):
                            for step in t.approval.chain if t.approval else []:
                                if isinstance(step.approver, RelativeApprover):
                                    check_relative(step.approver, join(sp, "use"), flow)
                for inner in sub.stages:
                    stage_keys_all.add(inner.key)
                    if inner.key in seen_keys:
                        err(
                            join(sp, "use"),
                            f"stage '{inner.key}' of sub-flow '{u.use}' clashes with a stage "
                            f"key in {label}",
                        )
                    seen_keys.add(inner.key)
            for ai, a in enumerate(u.after):
                if a not in keys:
                    err(join(sp, "after", ai), f"unknown stage '{a}' in {label}")
        filled_by_stage: dict[str, set[str]] = {
            u.key: sub_filled.get(u.use, set()) for _, u in uses
        }
        tasks_by_stage: dict[str, set[str]] = {u.key: sub_tasks.get(u.use, set()) for _, u in uses}
        for si, stage in own:
            sp = join(fp, "stages", si)
            if stage.department not in levels:
                err(join(sp, "department"), f"unknown department '{stage.department}'")
            for ai, a in enumerate(stage.after):
                if a not in keys:
                    err(join(sp, "after", ai), f"unknown stage '{a}' in {label}")

            if stage.sets_status is not None:
                check_status(stage.sets_status.start, status_keys, join(sp, "sets_status.start"))
                check_status(stage.sets_status.end, status_keys, join(sp, "sets_status.end"))
            starts: set[str] = set()
            # ids of tasks and steps share one namespace (a step's `<id>_result` is a variable too)
            for item, ip, _ in stage_items(stage.tasks, join(sp, "tasks"), Place(())):
                if isinstance(item, StartCaseStep):
                    check_text(item.name, join(ip, "name"))
                    tasks_by_stage.setdefault(stage.key, set()).add(item.id)
                    starts.add(item.id)
                    if item.id in all_stage_keys:  # #216: a stage sets `<stage>_result` too
                        err(
                            join(ip, "id"),
                            f"'{item.id}' is a stage key too: both would set {item.id}_result",
                        )
                if isinstance(item, RuleStep):
                    check_text(item.name, join(ip, "name"))
                    starts.add(item.id)
                    tasks_by_stage.setdefault(stage.key, set()).add(f"rule:{item.rule}")
                    if item.rule not in doc.rules:
                        err(join(ip, "rule"), f"unknown rule table '{item.rule}'")
                if isinstance(item, WaitStep):  # issue 220: its id names its timer event
                    check_text(item.name, join(ip, "name"))
                    starts.add(item.id)
                    if item.wait.event is not None and item.wait.event not in event_keys:
                        err(join(ip, "wait.event"), f"unknown event '{item.wait.event}'")
                if isinstance(item, IntegrationStep):
                    check_text(item.name, join(ip, "name"))
                    starts.add(item.id)
                if isinstance(item, Task | StartCaseStep | RuleStep | WaitStep | IntegrationStep):
                    if WATCH_PREFIX in item.id:  # a watch's node ids are `watch__<key>…`
                        err(join(ip, "id"), f"'{WATCH_PREFIX}' is reserved for watch rules")
                    if item.id in task_seen:
                        err(
                            join(ip, "id"),
                            f"task id '{item.id}' already used at {task_seen[item.id]}",
                        )
                    else:
                        task_seen[item.id] = join(ip, "id")
            if stage.cleanup and not isinstance(flow, Flow):
                err(
                    join(sp, "cleanup"),
                    "a sub-flow's stage can't have cleanup: the engine can't undo work through "
                    "the sub-flow's call. Add it to the flow's own stages",
                )
            for t, tp, _ in [*watch_steps(stage, sp), *cleanup_steps(stage, sp)]:
                if WATCH_PREFIX in t.id:
                    err(join(tp, "id"), f"'{WATCH_PREFIX}' is reserved for watch rules")
                if t.id in task_seen:
                    err(join(tp, "id"), f"task id '{t.id}' already used at {task_seen[t.id]}")
                else:
                    task_seen[t.id] = join(tp, "id")
            tasks = list(stage_tasks(stage, sp))
            in_stage = {t.id: place for t, _, place in tasks}
            step_ids = set(in_stage) | starts
            block_keys: dict[str, str] = {}
            for item, ip, _ in stage_items(stage.tasks, join(sp, "tasks"), Place(())):
                if isinstance(item, Parallel | Decision | ForEachBlock):
                    # a block's key names its gateways in the stage's process, beside the tasks
                    if item.key in block_keys or item.key in step_ids:
                        err(join(ip, "key"), f"'{item.key}' is already a step or block here")
                    elif clashes_with_node_ids(item.key, step_ids):
                        err(
                            join(ip, "key"),
                            f"'{item.key}' is reserved: the compiler uses that name for its own "
                            "nodes. Pick another key",
                        )
                    block_keys.setdefault(item.key, ip)
            root = join(sp, "tasks")
            for item, ip, place in stage_items(stage.tasks, root, Place((root,))):
                on, at = None, join(ip, "wait.on_timeout.to")
                if isinstance(item, WaitStep):
                    on = item.wait.on_timeout
                elif isinstance(item, IntegrationStep):  # #245
                    on, at = item.integration.on_error, join(ip, "integration.on_error.to")
                if isinstance(on, TimeoutTo):  # issue 244: as a route's `to`
                    if on.to not in in_stage:
                        err(at, f"'{on.to}' is not a task in stage '{stage.key}'")
                    elif not place.reaches(in_stage[on.to]):
                        err(at, f"'{on.to}' is in another lane or branch: it can't be reached here")
            for t, tp, place in tasks:
                check_text(t.name, join(tp, "name"))
                check_status(t.sets_status, status_keys, join(tp, "sets_status"))
                for oi, o in enumerate(t.outcomes):
                    check_status(
                        o.sets_status, status_keys, join(tp, "outcomes", oi, "sets_status")
                    )
                if t.approval and t.approval.sets_status is not None:
                    for name in ("approved", "rejected", "sent_back"):
                        at = join(tp, "approval.sets_status", name)
                        check_status(getattr(t.approval.sets_status, name), status_keys, at)
                check_performer(t.performer, join(tp, "performer"))
                filled = check_form(t.form, join(tp, "form"))
                # a watch's step may never run (issue 249), nor a cleanup step (issue 247)
                if not tp.endswith("then.add_step") and not is_cleanup(tp):
                    filled_by_stage.setdefault(stage.key, set()).update(filled)
                    tasks_by_stage.setdefault(stage.key, set()).add(t.id)

                # an id is the outcome's XOR condition: a repeat could never be taken
                outcome_ids: set[str] = set()
                for oi, o in enumerate(t.outcomes):
                    if o.id in outcome_ids:
                        err(join(tp, "outcomes", oi, "id"), f"duplicate outcome id '{o.id}'")
                    outcome_ids.add(o.id)

                targets = [
                    (o.to, join(tp, "outcomes", oi, "to")) for oi, o in enumerate(t.outcomes)
                ]
                targets += [(r.to, join(tp, "route", ri, "to")) for ri, r in enumerate(t.route)]
                if t.approval and t.approval.send_back_to is not None:
                    back = t.approval.send_back_to
                    if isinstance(back, str):
                        targets.append((back, join(tp, "approval.send_back_to")))
                    else:  # several targets, the approver's choice (#52)
                        if not back:
                            err(join(tp, "approval.send_back_to"), "list at least one task")
                        for bi, b in enumerate(back):
                            at_b = join(tp, "approval.send_back_to", bi)
                            if back.index(b) != bi:
                                err(at_b, f"'{b}' is listed twice")
                            # each becomes the outcome id `send_back__<task>`, an Id (64 at most)
                            if len(b) > 64 - len("send_back__"):
                                err(
                                    at_b,
                                    f"'{b}' is too long to send back to: 53 characters at most",
                                )
                            targets.append((b, at_b))
                on_reject = t.approval.on_reject if t.approval else "close_case"
                if on_reject != "close_case" and t.approval and not t.approval.allow_reject:
                    err(join(tp, "approval.on_reject"), "on_reject needs allow_reject")
                if isinstance(on_reject, RejectTo):  # a rework loop, as a send-back (#216)
                    targets.append((on_reject.to, join(tp, "approval.on_reject.to")))
                if t.approval and t.approval.reject_reasons:
                    reasons = t.approval.reject_reasons
                    if not t.approval.allow_reject:
                        err(join(tp, "approval.reject_reasons"), "reasons need allow_reject")
                    for ri, r in enumerate(reasons):
                        if [x.id for x in reasons].index(r.id) != ri:
                            err(
                                join(tp, "approval.reject_reasons", ri, "id"),
                                f"duplicate reason id '{r.id}'",
                            )
                if tp.endswith("then.add_step"):
                    if any(to == "@end" for to, _ in targets) or on_reject == "end_stage":
                        err(tp, "A watch's step can't end the stage: it runs beside it")
                breach = [t.sla.on_breach if t.sla else None]
                breach.append(t.approval.sla.on_breach if t.approval and t.approval.sla else None)
                if is_cleanup(tp) and (
                    any(to in TERMINALS for to, _ in targets)
                    or (t.approval is not None and t.approval.allow_reject)
                    or any(b is not None and b.do == "close_case" for b in breach)
                ):
                    err(
                        tp,
                        "A cleanup step can't close the case or end a stage: it runs as the "
                        "case closes",
                    )
                for to, path in targets:
                    if to == "@end" and "outcomes" in path and place.lane > 0:
                        err(
                            path,
                            "A step inside parallel lanes or a for-each can't end the stage: "
                            "its other lanes or items would wait forever",
                        )
                    if to is None or (to in TERMINALS and "outcomes" in path):
                        continue
                    if to not in in_stage:
                        err(path, f"'{to}' is not a task in stage '{stage.key}'")
                    elif not place.reaches(in_stage[to]):
                        # #215: into a block, or out of a lane, a token would be lost or left
                        # waiting
                        err(path, f"'{to}' is in another lane or branch: it can't be reached here")
                if t.approval:
                    for ci, step in enumerate(t.approval.chain):
                        at = join(tp, "approval.chain", ci, "approver")
                        check_approver(step.approver, at, flow)
                        check_mode(step, join(tp, "approval.chain", ci))

        # stage order: no cycles
        graph = {s.key: set(s.after) & set(keys) for s in flow.stages if isinstance(s, Stage)}
        graph |= {u.key: set(u.after) & set(keys) for _, u in uses}
        pending = {k: set(v) for k, v in graph.items()}
        while pending:
            ready = [k for k, deps in pending.items() if not deps]
            if not ready:
                err(join(fp, "stages"), f"stage order has a cycle among {sorted(pending)}")
                break
            for k in ready:
                del pending[k]
            for deps in pending.values():
                deps.difference_update(ready)

        # a start-case step in a used sub-flow reads a field filled before the step in the
        # sub-flow, or before the use in the calling flow
        for _, u in uses:
            outer = set(start_fields)
            for a in ancestors(graph, u.key):
                outer |= filled_by_stage.get(a, set())
            for path, value, inside in sub_steps.get(u.use, []):
                if isinstance(flow, Flow):
                    if value not in inside and value not in outer:
                        msg = f"field '{value}' is not filled before this step (used by {label})"
                        err(path, msg)
                else:  # a sub-flow inside a sub-flow: its own callers decide
                    sub_steps.setdefault(str(ref), []).append((path, value, inside | outer))

        # `show` and rules: only fields filled earlier (start form, ancestor stages, earlier tasks
        # here; a route runs after its task, so its own form too) and outcomes decided earlier
        def check_task(t: Task, tp: str, before: set[str], decided: set[str]) -> set[str]:
            """Checks one task's `show` and rules; returns the fields its form fills."""
            for shi, key in enumerate(t.show):
                if key not in doc.fields:
                    err(join(tp, "show", shi), f"unknown field '{key}'")
                elif key not in before:
                    err(join(tp, "show", shi), f"field '{key}' is not filled by an earlier step")
                elif key in each_filled:
                    err(join(tp, "show", shi), f"'{key}' {EACH_WHY}: show it after the block")
            assignees = [(join(tp, "performer"), t.performer)] + [
                (join(tp, "approval.chain", ci, "approver"), step.approver)
                for ci, step in enumerate(t.approval.chain if t.approval else [])
            ]
            for at, who in assignees:
                for attr in ("from_field", "people_from_field"):
                    read = getattr(who, attr, None)
                    if rules and read in each_filled:
                        err(join(at, attr), f"'{read}' {EACH_WHY}: it can't assign a step")
            due = getattr(t.sla.due if t.sla else None, "field", None)
            if rules and due in each_filled:
                err(join(tp, "sla.due.field"), f"'{due}' {EACH_WHY}: it can't set a due date")
            mine = form_fields.get(t.form, set()) if t.form else set()
            if t.sla is not None:
                check_sla(t.sla, join(tp, "sla"), t, None, before)
            if t.approval and t.approval.sla is not None:
                check_sla(t.approval.sla, join(tp, "approval.sla"), t, t.approval, before)
            if t.skip_if is not None:
                check_rule(t.skip_if, join(tp, "skip_if"), before, decided)
            for ri, r in enumerate(t.route):
                check_rule(r.when, join(tp, "route", ri, "when"), before | mine, decided)
            for ci, step in enumerate(t.approval.chain if t.approval else []):
                # an approval step runs after its task: it reads what the task filled
                at = join(tp, "approval.chain", ci)
                if step.when is not None:
                    check_rule(step.when, join(at, "when"), before | mine, decided | {t.id})
                a = step.approver
                if rules and isinstance(a, RuleApprover) and f"rule:{a.rule}" not in decided:
                    err(
                        join(at, "approver.rule"),
                        f"no step looks up rule table '{a.rule}' before this approval",
                    )
                if (
                    rules
                    and isinstance(a, FieldApprover)
                    and a.from_field in doc.fields
                    and a.from_field not in before | mine
                ):
                    err(
                        join(at, "approver.from_field"),
                        f"field '{a.from_field}' is not filled by this or an earlier step",
                    )
                # issue 256: the manager is looked up, and the region read, by then
                read, attr = (
                    (a.manager_of, "manager_of")
                    if isinstance(a, ManagerApprover)
                    else (a.region_from, "region_from")
                    if isinstance(a, RegionApprover)
                    else (None, "")
                )
                if rules and read in doc.fields and read not in before | mine:
                    err(
                        join(at, "approver", attr),
                        f"field '{read}' is not filled by this or an earlier step",
                    )
                if rules and read in each_filled:
                    err(join(at, "approver", attr), f"'{read}' {EACH_WHY}: it can't pick a step")
            if isinstance(t.priority, PriorityRule):  # read when the task is created
                check_rule(t.priority.when, join(tp, "priority.when"), before, decided)
            return mine

        def check_until(b: ForEachBlock, path: str, after_item: tuple[set[str], set[str]]) -> None:
            """Issue 262: an early stop only one item at a time (at once it would close the other
            items' open tasks), reading what the block fills or decides: else it never changes
            between items."""
            assert b.until is not None
            check_rule(b.until, path, *after_item)
            if b.order != "sequential":
                err(path, "only a sequential for-each stops early: set order to sequential")
            inside = [t for t, _, _ in stage_items(b.steps, path, Place(()))]
            mine = {t.id for t in inside if isinstance(t, Task | StartCaseStep)}
            mine |= {f for t in inside if isinstance(t, Task) for f in form_fields.get(t.form, ())}
            reads = [
                x
                for leaf in leaves(b.until)
                if isinstance(leaf, FieldCondition | OutcomeRule)
                for x in (
                    [leaf.outcome.task]
                    if isinstance(leaf, OutcomeRule)
                    else [leaf.field, getattr(leaf.value, "field", None)]
                )
            ]
            if rules and not any(x in mine for x in reads):
                msg = "it reads nothing the block's steps fill or decide, so it never changes"
                err(path, msg)

        def walk(
            items: Iterable[object],
            base: str,
            before: set[str],
            decided: set[str],
            here: Flow | Subflow = flow,
            here_key: str = str(ref),
        ) -> tuple[set[str], set[str]]:
            """Checks a sequence in order (#215); returns what is filled and decided after it.
            A lane sees only what came before its block; after the block, every lane's work is
            done. After a decision, only what every way through it did."""
            before, decided = set(before), set(decided)
            for i, item in enumerate(items):
                ip = join(base, i)
                if isinstance(item, Parallel):
                    ends = [
                        walk(lane, join(ip, "lanes", li), before, decided)
                        for li, lane in enumerate(item.lanes)
                    ]
                    before = before.union(*(f for f, _ in ends))
                    decided = decided.union(*(d for _, d in ends))
                elif isinstance(item, Decision):
                    ends = []
                    for bi, b in enumerate(item.branches):
                        bp = join(ip, "branches", bi)
                        check_rule(b.when, join(bp, "when"), before, decided)
                        ends.append(walk(b.steps, join(bp, "steps"), before, decided))
                    ends.append(walk(item.otherwise, join(ip, "otherwise"), before, decided))
                    # mode all: a branch may not run, so only what all of them did is sure
                    before = set.intersection(*(f for f, _ in ends))
                    decided = set.intersection(*(d for _, d in ends))
                elif isinstance(item, ForEachBlock):  # none of it is sure to run: no items
                    check_for_each(item, ip, before)
                    each_filled.update(
                        f
                        for t, _, _ in stage_items(item.steps, ip, Place(()))
                        if isinstance(t, Task) and t.form
                        for f in form_fields.get(t.form, set())
                    )
                    after_item = walk(item.steps, join(ip, "steps"), before, decided)
                    each_filled.clear()  # a for-each holds no for-each
                    if item.until is not None:  # issue 262: read once an item is done
                        check_until(item, join(ip, "until"), after_item)
                elif isinstance(item, StartCaseStep):
                    check_start_case(item, join(ip, "start_case"), here, before, here_key)
                    decided.add(item.id)
                elif isinstance(item, RuleStep):
                    table = doc.rules.get(item.rule)
                    for key in table.inputs if table and rules else []:
                        if key in doc.fields and key not in before:
                            msg = f"input '{key}' of '{item.rule}' is filled after this step"
                            err(join(ip, "rule"), msg)
                    decided.add(f"rule:{item.rule}")
                elif isinstance(item, IntegrationStep):
                    check_integration(
                        item.integration, join(ip, "integration"), here, before, here_key
                    )
                    before |= set(item.integration.outputs.values())
                elif isinstance(item, WaitStep) and item.wait.until is not None:
                    check_wait_until(item.wait.until, join(ip, "wait.until"), before)
                elif isinstance(item, WaitStep) and item.wait.event in event_sets:
                    before |= event_sets[item.wait.event]  # issue 244: the event filled them
                elif isinstance(item, Task):
                    before |= check_task(item, ip, before, decided)
                    decided.add(item.id)
            return before, decided

        for si, stage in own:
            sp = join(fp, "stages", si)
            before = set(start_fields)
            decided: set[str] = set()
            for a in ancestors(graph, stage.key):
                before |= filled_by_stage.get(a, set())
                decided |= tasks_by_stage.get(a, set())
            if stage.run_if is not None:  # #216: at the gateway before the stage's call
                runs_after = frozenset(ancestors(graph, stage.key)) & real_keys
                check_rule(stage.run_if, join(sp, "run_if"), before, decided, runs_after)
            done_f, done_d = walk(stage.tasks, join(sp, "tasks"), before, decided)
            # issue 247: cleanup runs once the stage finished: it sees what the stage did
            walk(stage.cleanup, join(sp, "cleanup"), done_f, done_d)
            for wi, w in enumerate(stage.watch):
                wp = join(sp, "watch", wi)
                read = check_watch(w, wp)
                step = w.then.add_step
                if step is not None:  # opens mid-stage, once what it reads is written
                    check_task(step, join(wp, "then.add_step"), before | read, decided)
                    # a write of the same value fires a repeat again: its own submit would
                    if w.repeat and read & form_fields.get(step.form or "", set()):
                        msg = "its own step fills a field it reads: each submit would reopen it"
                        err(join(wp, "repeat"), msg)
        for wi, w in enumerate(flow.watch if isinstance(flow, Flow) else []):
            wp = join(fp, "watch", wi)
            check_watch(w, wp)
            if w.then.add_step is not None:
                err(
                    join(wp, "then.add_step"),
                    "a flow's watch only notifies: add a step from a stage's watch",
                )
        if isinstance(flow, Flow):
            check_broadcasts(flow, fp, real_keys, start_fields)
        if not isinstance(flow, Flow):
            sub_filled[str(ref)] = set().union(*filled_by_stage.values())
            sub_tasks[str(ref)] = set().union(*tasks_by_stage.values())

    # ── whoever fills a form sees its required fields (#56) ──
    # A section hidden from the person doing the step drops out of their form, required fields
    # and all, so the step would complete without them.
    def hides(section: Any, lv: dict[str, int]) -> str | None:
        """The key hiding `section` from someone at `lv`, or None."""
        rule = section.hidden_below_level
        if rule and lv.get(rule.department, 0) < rule.level:
            return "hidden_below_level"
        return None if audience.admits(section.visible_to, lv) else "visible_to"

    def fillers(perf: object, picker: dict[str, str], starters: list[dict[str, int]]) -> list:
        """Each level that can do a step: the performer's (and above with `or_above`), every
        level of a picked person's department, or the starters for the initiator."""
        if isinstance(perf, LevelPerformer):
            ns = sorted(levels.get(perf.department, set()))
            return [
                {perf.department: n}
                for n in ns
                if n == perf.level or (perf.or_above and n > perf.level)
            ]
        if isinstance(perf, FieldPerformer):
            d = picker.get(perf.from_field)
            return [{d: n} for n in sorted(levels.get(d, set()))] if d else []
        if isinstance(perf, PeopleFromFieldPerformer):
            d = picker.get(perf.people_from_field)
            return [{d: n} for n in sorted(levels.get(d, set()))] if d else []
        if isinstance(perf, RolePerformer):
            return []
        return starters  # the initiator

    reported: set[str] = set()

    def check_comment(task: Task, tp: str, who: list[dict[str, int]]) -> None:
        """An outcome that needs a comment compiles to a required `<task id>_comment` (the
        form's `then.required`): a field of that name placed only in sections hidden from a
        performer leaves them unable to submit the outcome."""
        form = doc.forms.get(task.form or "")
        comment = f"{task.id}_comment"
        if form is None or comment not in doc.fields:
            return
        for oi, o in enumerate(task.outcomes):
            path = join(tp, "outcomes", oi, "comment_required")
            if not o.comment_required or path in reported:
                continue
            for lv in who:
                placing = [
                    s for s in form.sections for row in s.rows for c in row if c.field == comment
                ]
                if placing and all(hides(s, lv) for s in placing):
                    reported.add(path)
                    [(d, n)] = lv.items()
                    err(
                        path,
                        f"outcome '{o.id}' requires '{comment}', but {d} L{n} fills this form "
                        "and can't see the section holding it",
                    )
                    break

    def check_fillers(
        form_id: str | None, who: list[dict[str, int]], *, role: bool = False
    ) -> None:
        """`role`: a role holder's levels are unknown, so they count as the most restricted
        viewer (no levels at all)."""
        form = doc.forms.get(form_id or "")
        if form is None:
            return
        for lv in [{}] if role else who:
            shown = {
                c.field
                for s in form.sections
                if hides(s, lv) is None
                for row in s.rows
                for c in row
            }
            for si, s in enumerate(form.sections):
                if (key := hides(s, lv)) is None:
                    continue
                needed = [
                    c.field
                    for row in s.rows
                    for c in row
                    if (f := doc.fields.get(c.field)) is not None
                    and f.required
                    and not f.hidden
                    and f.type not in {"info", "computed"}
                    and c.field not in shown
                ]
                path = join("forms", form_id, "sections", si, key)
                if needed and path not in reported:
                    reported.add(path)
                    if role:
                        err(
                            path,
                            f"a role holder may not see required field '{needed[0]}'"
                            f" (section '{s.key}')",
                        )
                        continue
                    [(d, n)] = lv.items()
                    err(
                        path,
                        f"'{needed[0]}' is required, but {d} L{n} fills this form and can't see it",
                    )

    for unit, ref, flow in units:
        steps = [
            (st, t, tp)
            for si, st in enumerate(flow.stages)
            if isinstance(st, Stage)
            for t, tp, _ in stage_tasks(st, join(unit, ref, "stages", si))
        ]
        if not isinstance(flow, Flow):  # who starts a case is the using flow's business
            for _, t, tp in steps:
                who = fillers(t.performer, {}, [])
                check_fillers(t.form, who)
                check_comment(t, tp, who)
                if isinstance(t.performer, RolePerformer):
                    check_fillers(t.form, [], role=True)
            continue
        picker: dict[str, str] = {}
        for st, t, _ in steps:
            if isinstance(t.performer, FieldPerformer):
                picker.setdefault(t.performer.from_field, st.department)
            elif isinstance(t.performer, PeopleFromFieldPerformer):
                picker.setdefault(t.performer.people_from_field, st.department)
        starters = [lv for p in flow.start.performers for lv in fillers(p, picker, [])]
        check_fillers(flow.start.form, starters)
        if any(isinstance(p, RolePerformer) for p in flow.start.performers):
            check_fillers(flow.start.form, [], role=True)
        for _, t, tp in steps:
            who = fillers(t.performer, picker, starters)
            check_fillers(t.form, who)
            check_comment(t, tp, who)
            if isinstance(t.performer, RolePerformer):
                check_fillers(t.form, [], role=True)

    # ── date rules and schedules (issue 246) ──
    flows_by_key = {f.key: f for f in doc.flows}

    def flow_fields(flow: Flow) -> set[str]:
        """Every field a flow's forms place: its start form's and each step's."""
        used = set(form_fields.get(flow.start.form, set()))
        for st in flat_stage_models(doc, flow):
            for t, _, _ in stage_tasks(st, ""):
                used |= form_fields.get(t.form or "", set())
        return used

    def check_period(value: str, path: str) -> None:
        try:
            calendar_period(value)
        except ValueError as e:
            err(path, str(e))

    def check_copy(src: Flow | None, dst: Flow, copy: list[str], path: str) -> None:
        """Copied fields are on the source flow and the destination's start form and aren't
        computed; the child's required start fields are all copied (nobody fills it in)."""
        theirs = form_fields.get(dst.start.form, set())
        mine = flow_fields(src) if src is not None else set()
        for i, name in enumerate(copy):
            f = doc.fields.get(name)
            if src is None or name not in mine:
                err(join(path, i), f"'{name}' is not a field of both flows")
            elif name not in theirs:
                err(join(path, i), f"'{name}' isn't on {dst.key}'s start form")
            elif f is not None and f.type == "computed":
                err(join(path, i), f"'{name}' is computed: it is never copied")
        form = doc.forms.get(dst.start.form)
        accepted = (
            {c.field for s in form.sections for row in s.rows for c in row} if form else set()
        )
        missing = sorted(
            k
            for k in accepted
            if (f := doc.fields.get(k)) is not None
            and f.required
            and not f.hidden
            and f.type not in {"info", "computed"}
            and k not in copy
        )
        if missing:
            err(path, f"copy the required start fields of '{dst.key}': {missing}")

    def check_automatic(target: Flow, path: str) -> None:
        for st in flat_stage_models(doc, target):
            if any(isinstance(t.performer, InitiatorPerformer) for t, _, _ in stage_tasks(st, "")):
                err(path, "A flow started automatically can't give a step to its initiator")
                return

    for i, rule in enumerate(doc.date_rules):
        rp = join("date_rules", i)
        if any(r.key == rule.key for r in doc.date_rules[:i]):
            err(join(rp, "key"), f"duplicate date rule key '{rule.key}'")
        check_period(rule.offset, join(rp, "offset"))
        src, dst = flows_by_key.get(rule.flow), flows_by_key.get(rule.start_flow)
        if src is None:
            err(join(rp, "flow"), f"unknown flow '{rule.flow}'")
        else:
            f = doc.fields.get(rule.field)
            if f is None or f.type != "date" or rule.field not in flow_fields(src):
                err(join(rp, "field"), f"'{rule.field}' is not a date field filled in '{src.key}'")
        if dst is None:
            err(join(rp, "start_flow"), f"unknown flow '{rule.start_flow}'")
            continue
        check_copy(src, dst, rule.copy_fields, join(rp, "copy_fields"))
        check_automatic(dst, join(rp, "start_flow"))

    # ── events from outside (issue 244) ──
    for i, ev in enumerate(doc.events):
        ep = join("events", i)
        if any(e.key == ev.key for e in doc.events[:i]):
            err(join(ep, "key"), f"duplicate event key '{ev.key}'")
        if "__" in ev.key:  # its message is `zm_<key>`; `__` is the compiler's separator
            err(join(ep, "key"), "an event key can't contain '__'")
        if ev.key in RESERVED_EVENTS and any(f.escalate_to for f in doc.flows):
            # issue 248: its message would be the escalation's
            err(join(ep, "key"), f"'{ev.key}' is reserved while a flow sets escalate_to")
        for si, s in enumerate(ev.sets):
            f = doc.fields.get(s.field)
            if f is None or f.type not in EVENT_TYPES:
                err(join(ep, "sets", si, "field"), f"'{s.field}' is not a field an event can fill")
            elif [x.field for x in ev.sets].index(s.field) != si:
                err(join(ep, "sets", si, "field"), f"'{s.field}' is filled twice")

    for i, flow in enumerate(doc.flows):
        sched = flow.schedule
        if sched is None:
            continue
        sp = join("flows", i, "schedule")
        check_period(sched.every, join(sp, "every"))
        try:
            if calendar_period(sched.every)[0] < 0 or not any(calendar_period(sched.every)[1:]):
                err(join(sp, "every"), "a schedule's period must be positive")
        except ValueError:
            pass  # said above
        each = None
        if sched.for_each is not None:
            each = flows_by_key.get(sched.for_each.flow)
            if each is None:
                err(join(sp, "for_each", "flow"), f"unknown flow '{sched.for_each.flow}'")
        elif sched.copy_fields:
            err(
                join(sp, "copy_fields"), "copy_fields needs for_each: there is no case to copy from"
            )
        if sched.for_each is None or each is not None:
            check_copy(each, flow, sched.copy_fields, join(sp, "copy_fields"))
        check_automatic(flow, sp)

    # ── apps: the look and each page against the UI packages (catalogue.json, #37) ──
    flow_stages: dict[str, list[str]] = {}
    for f in doc.flows:
        flow_stages.setdefault(f.key, [s.key for s in flat_stage_models(doc, f)])
    ui = catalogue.load()
    if doc.apps.theme not in ui["presets"]:
        err("apps.theme", f"unknown theme preset '{doc.apps.theme}'")
    if doc.apps.accent is not None and doc.apps.accent not in ui["accents"]:
        err("apps.accent", f"unknown accent '{doc.apps.accent}'")
    image_keys: set[str] = set()
    for ii, image in enumerate(doc.apps.brand.images):
        if image.key in image_keys:
            err(join("apps.brand.images", ii, "key"), f"duplicate brand image key '{image.key}'")
        image_keys.add(image.key)
    # The shell (apps/web Shell.tsx) opens `/app` on the menu's first page, routes a menu item
    # only to a non-case page, and draws a case on the first case page of its flow.
    page_keys: set[str] = set()
    case_pages: dict[str, str] = {}  # flow -> its case page
    for pi, page in enumerate(doc.apps.pages):
        pp = join("apps.pages", pi)
        if page.key in page_keys:
            err(join(pp, "key"), f"duplicate page key '{page.key}'")
        page_keys.add(page.key)
        if page.department is not None and page.department not in levels:
            err(join(pp, "department"), f"unknown department '{page.department}'")
        check_audience(page.visible_to, join(pp, "visible_to"))
        if page.visible_to is not None and page.layout == "case":
            # the shell opens any case on a default page anyway: a rule here would hide nothing
            # (who sees a case is its scope, #56)
            err(join(pp, "visible_to"), "a case page can't have visible_to: cases follow scope")
        if page.flow is not None and page.flow not in flow_keys:
            err(join(pp, "flow"), f"unknown flow '{page.flow}'")
        on = f"page '{page.key}'"
        if page.layout == "case" and page.flow is not None:
            first = case_pages.setdefault(page.flow, page.key)
            if first != page.key:
                err(join(pp, "flow"), f"{on}: flow '{page.flow}' already has case page '{first}'")
        layout = ui["layouts"].get(page.layout)
        if layout is None:
            err(join(pp, "layout"), f"{on}: unknown layout '{page.layout}'")
            continue
        for need in layout.get("requires", []):
            if getattr(page, need, None) is None:
                err(join(pp, need), f"{on}: layout '{page.layout}' needs {need}")
        regions = {r["key"]: r for r in layout["regions"]}
        for key, placed in page.regions.items():
            rp = join(pp, "regions", key)
            region = regions.get(key)
            if region is None:
                err(rp, f"{on}: layout '{page.layout}' has no region '{key}'")
                continue
            if "max" in region and len(placed) > region["max"]:
                err(rp, f"{on}: region '{key}' holds at most {region['max']}")
            for bi, ref in enumerate(placed):
                bp, versions = join(rp, bi), ui["blocks"].get(ref.block)
                if not versions:
                    err(join(bp, "block"), f"{on}: unknown block '{ref.block}'")
                    continue
                if ref.block not in region["allowed_blocks"]:
                    err(
                        join(bp, "block"),
                        f"{on}: region '{key}' of layout '{page.layout}'"
                        f" doesn't take block '{ref.block}'",
                    )
                    continue
                # A page names no block version: props any version takes pass (the shell draws the
                # newest that takes them, PageRenderer's Slot); otherwise the newest one's errors.
                if any(
                    Draft202012Validator(m["props"]).is_valid(ref.props) for m in versions.values()
                ):
                    for at, msg in [
                        *_case_block_stages(ref.block, ref.props, flow_stages),
                        *_case_table_twin_tabs(ref.block, ref.props),
                    ]:
                        err(
                            join(bp, "props", at),
                            f"{on}, region '{key}': block '{ref.block}': {msg}",
                        )
                    for at, msg in [
                        *_kpi_tiles(ref.block, ref.props, {k.key: k for k in doc.kpis}),
                        *_brand_image(ref.props, image_keys),
                    ]:
                        err(
                            join(bp, "props", at),
                            f"{on}, region '{key}': block '{ref.block}': {msg}",
                        )
                    continue
                newest = max(versions.values(), key=lambda m: m["version"])
                for e in Draft202012Validator(newest["props"]).iter_errors(ref.props):
                    at = join(bp, "props", *e.absolute_path)
                    err(at, f"{on}, region '{key}': block '{ref.block}': {e.message}")
    if doc.apps.pages and not doc.apps.nav:
        err("apps.nav", "the app opens on the menu's first page, so pages need a menu")
    for ni, nav in enumerate(doc.apps.nav):
        np_ = join("apps.nav", ni)
        if nav.page not in page_keys:
            err(join(np_, "page"), f"unknown page '{nav.page}'")
        elif any(p.key == nav.page and p.layout == "case" for p in doc.apps.pages):
            err(
                join(np_, "page"),
                f"page '{nav.page}' is a case page: it opens on a case, not from the menu",
            )
        check_audience(nav.visible_to, join(np_, "visible_to"))

    # ── kpis ──
    kpi_keys: set[str] = set()
    for ki, k in enumerate(doc.kpis):
        kp = join("kpis", ki)
        if k.key in kpi_keys:
            err(join(kp, "key"), f"duplicate kpi key '{k.key}'")
        kpi_keys.add(k.key)
        of_flow = next((f for f in doc.flows if f.key == k.flow), None)
        if k.flow is not None and of_flow is None:
            err(join(kp, "flow"), f"unknown flow '{k.flow}'")
        in_flow = (
            None
            if of_flow is None
            else {
                *(s.key for s in flat_stage_models(doc, of_flow)),
                *(s.key for s in of_flow.stages),
            }
        )
        # count and duration's milestones are checked by the agent's KPI tools, not here: releases
        # published before S3-41 hold KPIs (a count with only `from`) the live gate must pass.
        # The types S3-41 added take none, and no release before it has them.
        for name, value in (("from", k.from_), ("to", k.to)):
            if value is None:
                continue
            if k.type not in ("count", "duration"):
                err(join(kp, name), f"a {k.type} KPI takes no '{name}'")
            elif value not in stage_keys_all:
                err(join(kp, name), f"unknown stage '{value}'")
            elif in_flow is not None and value not in in_flow:
                err(join(kp, name), f"'{value}' is not a stage of flow '{k.flow}'")
        check_audience(k.visible_to, join(kp, "visible_to"))

    # ── data lists and lookups (S3-56) ──
    lists_by_key: dict[str, Any] = {}
    for li, dl in enumerate(doc.lists):
        lp = join("lists", li)
        if dl.key in lists_by_key:
            err(join(lp, "key"), f"duplicate list key '{dl.key}'")
        lists_by_key[dl.key] = dl
        cols = [c.key for c in dl.columns]
        if dupe := next((c for c in cols if cols.count(c) > 1), None):
            err(join(lp, "columns"), f"duplicate column key '{dupe}'")
    for key, f in doc.fields.items():
        p = join("fields", key)
        lookup_only = {"source": f.source, "show": f.show, "fills": f.fills}
        if f.type != "lookup":
            for name, value in lookup_only.items():
                if value:
                    err(join(p, name), f"only a lookup field has {name}")
            if f.allow_self:
                err(join(p, "allow_self"), "only a lookup field has allow_self")
        if f.options_from is not None:
            if f.type not in {"select", "multi_select"}:
                err(join(p, "options_from"), "only a select or multi_select has options_from")
            elif f.options:
                err(join(p, "options"), "options_from replaces options: give one of them")
            src_list = lists_by_key.get(f.options_from.list)
            if src_list is None:
                err(join(p, "options_from.list"), f"unknown list '{f.options_from.list}'")
            elif f.options_from.label not in {c.key for c in src_list.columns}:
                err(
                    join(p, "options_from.label"),
                    f"list '{src_list.key}' has no column '{f.options_from.label}'",
                )
        if f.type != "lookup":
            continue
        if f.source is None:
            err(join(p, "source"), "a lookup field needs a source: a list or a flow")
            continue
        types: dict[str, str] | None = None  # the source's columns → their field type
        if isinstance(f.source, ListSource):
            src_list = lists_by_key.get(f.source.list)
            if src_list is None:
                err(join(p, "source.list"), f"unknown list '{f.source.list}'")
            else:
                types = {c.key: c.type for c in src_list.columns}
        else:
            src_flow = flows_by_key.get(f.source.flow)
            if src_flow is None:
                err(join(p, "source.flow"), f"unknown flow '{f.source.flow}'")
            else:
                types = {k: doc.fields[k].type for k in flow_fields(src_flow) if k in doc.fields}
                types["code"] = "text"
                if f.source.where is not None:
                    for name in sorted(_condition_fields(f.source.where) - set(types)):
                        err(join(p, "source.where"), f"flow '{src_flow.key}' has no field '{name}'")
                users = [
                    fl.key for fl in doc.flows if key in flow_fields(fl) and fl.key == src_flow.key
                ]
                if users and not f.allow_self:
                    err(
                        join(p, "source.flow"),
                        "a lookup to its own flow needs allow_self: true",
                    )
        if not f.show:
            err(join(p, "show"), "a lookup shows at least one column")
        if types is None:
            continue
        for si, col in enumerate(f.show):
            if col not in types:
                err(join(p, "show", si), f"the source has no column or field '{col}'")
        forms_with = [fid for fid, used in form_fields.items() if key in used]
        for fi, fill in enumerate(f.fills):
            fp = join(p, "fills", fi)
            if fill.from_ not in types:
                err(join(fp, "from"), f"the source has no column or field '{fill.from_}'")
                continue
            target = doc.fields.get(fill.to)
            if target is None or fill.to == key:
                err(join(fp, "to"), f"'{fill.to}' is not another field")
                continue
            for fid in forms_with:
                if fill.to not in form_fields[fid]:
                    err(join(fp, "to"), f"form '{fid}' places '{key}' but not '{fill.to}'")
            if not fill_fits(types[fill.from_], target.type):
                err(
                    join(fp, "to"),
                    f"a {types[fill.from_]} value can't fill the {target.type} field '{fill.to}'",
                )

    return errs


FILL_TARGETS: dict[str, set[str]] = {
    "text": {"text", "textarea"},
    "textarea": {"textarea"},
    "number": {"number", "currency", "percent"},
    "currency": {"currency", "number"},
    "percent": {"percent", "number"},
    "date": {"date", "text"},
    "select": {"select", "text"},
    "yes_no": {"yes_no"},
    "user": {"user"},
}
"""What a lookup's source value (a list column's type or a flow field's) may fill (S3-56)."""


def _condition_fields(cond: Condition) -> set[str]:
    """The fields a condition reads: its leaves' and those they compare with."""
    out: set[str] = set()
    for leaf in leaves(cond):
        if isinstance(leaf, FieldCondition):
            out.add(leaf.field)
            if isinstance(leaf.value, FieldRef):
                out.add(leaf.value.field)
    return out


def fill_fits(source: str, target: str) -> bool:
    """Whether a value of type `source` may fill a field of type `target`: the same type, a
    number type into another, or a plain value into text."""
    return target == source or target in FILL_TARGETS.get(source, set())


def _restriction(section: Section) -> tuple[object, frozenset[str] | None]:
    """Who a section hides its fields from (#56): its level floor and its audience (None: all)."""
    audience_ = section.visible_to
    seen = None if audience_ is None or "*" in audience_ else frozenset(audience_)
    floor = section.hidden_below_level
    return (None if floor is None else (floor.department, floor.level)), seen


def _no_wider(placed: Section, there: Section) -> bool:
    """Whether `placed` is seen by no one `there` hides its fields from: `there` hides nothing,
    or both hide the same way."""
    shown = _restriction(there)
    return shown == (None, None) or _restriction(placed) == shown


def watched_fields(w: Watch) -> set[str]:
    """The fields a watch's rule reads (issue 249)."""
    out: set[str] = set()
    for x in leaves(w.when):
        if isinstance(x, FieldCondition):
            out.add(x.field)
            if isinstance(x.value, FieldRef):
                out.add(x.value.field)
    return out


def stage_fills(doc: WorkflowV1, stage: Stage) -> set[str]:
    """The fields the forms of a stage's steps hold (a watch's step's too), and its connectors'
    outputs (#245)."""
    out: set[str] = set()
    for item, _, _ in stage_items(stage.tasks, "", Place(())):
        if isinstance(item, IntegrationStep):
            out |= set(item.integration.outputs.values())
    for t, _, _ in stage_tasks(stage, ""):
        form = doc.forms.get(t.form) if t.form else None
        for section in form.sections if form else []:
            out |= {c.field for row in section.rows for c in row}
    return out


def watch_warnings(doc: WorkflowV1) -> list[Error]:
    """Watches that can't see a field they read change (issue 249); advice, not an error. A
    flow's watch runs in the flow's own stages that fill a field it reads: on none, it never
    fires. A stage's watch sees only its own stage's writes (and a correction): a field only
    other stages fill, it sees only as the stage starts."""
    out: list[Error] = []
    units: list[tuple[str, Flow | Subflow]] = [
        (join("flows", fi), f) for fi, f in enumerate(doc.flows)
    ] + [(join("subflows", k), sub) for k, sub in doc.subflows.items()]
    for fp, unit in units:
        own = [st for st in unit.stages if isinstance(st, Stage)]
        filled = set().union(*(stage_fills(doc, st) for st in own))
        for wi, w in enumerate(unit.watch if isinstance(unit, Flow) else []):
            for key in sorted(watched_fields(w) - filled):
                msg = f"no stage of this flow fills '{key}': this watch never sees it change"
                out.append(Error(join(fp, "watch", wi, "when"), msg))
        for si, st in enumerate(unit.stages):
            for wi, w in enumerate(st.watch if isinstance(st, Stage) else []):
                for key in sorted(watched_fields(w) - stage_fills(doc, st)):
                    msg = f"this stage doesn't fill '{key}': the watch sees it only as it starts"
                    out.append(Error(join(fp, "stages", si, "watch", wi, "when"), msg))
    return out


STAGE_SHORT = 12
"""The longest `Stage.short`: a longer name with no short one crowds a case card's stage strip."""


def page_warnings(doc: WorkflowV1) -> list[Error]:
    """Pages that don't look finished (S3-43); advice, not an error. A page that is one table
    with nothing above it reads as a spreadsheet: a hero or metric block, or cards instead, fix
    it. A flow a cards list shows (case_table `view: cards`; no `flow`: the first) draws each
    stage's short name in the card's strip, else its full name: one longer than a short name
    may be crowds the strip."""
    out: list[Error] = []
    first = doc.flows[0].key if doc.flows else None
    carded: set[str | None] = set()
    for pi, page in enumerate(doc.apps.pages):
        placed = [ref for refs in page.regions.values() for ref in refs]
        tables = [ref for ref in placed if ref.block == "case_table"]
        carded |= {r.props.get("flow", first) for r in tables if r.props.get("view") == "cards"}
        if len(placed) == 1 and tables and tables[0].props.get("view") != "cards":
            out.append(
                Error(
                    join("apps.pages", pi),
                    f"page '{page.key}' is a single table with no hero:"
                    " add a hero or metric block, or show the cases as cards",
                )
            )
    for fi, flow in enumerate(doc.flows):
        if flow.key not in carded:
            continue
        for si, st in enumerate(flow.stages):
            if isinstance(st, Stage) and st.short is None and len(st.name) > STAGE_SHORT:
                out.append(
                    Error(
                        join("flows", fi, "stages", si, "short"),
                        f"stage '{st.key}' has no short name:"
                        f" its strip will show the full name '{st.name}'",
                    )
                )
    return out
