"""Cases, read side (#91, S1-26): the Sites list and a Site's page (D19).

Where a case is comes from Operaton's history of its main process, where the compiler sets
`case_status` (`open`, `closing:<stage>` while a close's cleanup runs (issue 247), `closed:<stage>`,
`completed`) and one `m_<stage>` per stage (`in progress`
when the stage's call activity starts, `done` when it ends; compile.py). The list reads those
variables for every case in one request, and a stage's start from when its variable was first set
(S2-29: days in stage, overdue). Operaton's terminate end also cancels any stage still
running in parallel, and that fires its end listener too (`done`), so a closed case reads its call
activities' history as well (`canceled`), one request per closed case; the detail always does,
for the times.

Visibility v1: every user of the client sees every case's header, status, stages, decisions and
activity (S2-29, which carries no values); field values hide what the user's level can't see
(scope rules: #56).
"""

import asyncio
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from zm_api import approvals, hooks, reassign, releases, scope, tasks
from zm_api.context import ClientContext
from zm_api.errors import NotFound
from zm_api.operaton import Json, time_of, time_or_none
from zm_compiler import ESCALATION_TASK
from zm_schema import group_id
from zm_schema.blocks import stage_steps, steps_in, tasks_in

_log = logging.getLogger("zm_api.cases")
CLOSED_READS = 8  # closed cases' activity histories read at once (no batch query exists)
StageState = Literal["queued", "open", "done", "closed", "skipped", "rejected"]
CaseStatus = Literal["open", "closing", "completed", "closed", "withdrawn"]
"""`closing`: the case closed (or was withdrawn) and its finished stages' cleanup steps run;
it ends `closed` (`withdrawn`) once they are done (issue 247)."""
ON_HOLD = "case_on_hold"
"""The main instance's variable while the case is held (issue 220, `case_controls.ON_HOLD`)."""
STAGE_MARKS = (("m_", ""), ("", "_result"))
"""A stage's variables on the main process: `m_<stage>`, `<stage>_result` (issue 216)."""
MAX_CASES = 500  # shortcut: the newest 500 (after ?status=); paging comes with #92


@dataclass(frozen=True)
class Stage:
    key: str
    name: str
    department: str
    state: StageState
    started_at: datetime | None = None
    ended_at: datetime | None = None
    via: str | None = None
    """The sub-flow use that holds the stage (its key in the flow), or None (S3-54)."""
    via_name: str | None = None
    """That sub-flow's name, the group label over its stages."""


# --- derivation (pure) -----------------------------------------------------------------------


def case_status(variables: Mapping[str, Any]) -> CaseStatus:
    status = str(variables.get("case_status") or "open")
    if status in ("completed", "withdrawn"):  # withdrawn: issue 220
        return status  # type: ignore[return-value]
    if status.startswith("closing"):  # `closing:<stage>`, or `closing` for a withdraw
        return "closing"
    return "closed" if status.startswith("closed") else "open"


async def status_of(ctx: ClientContext, case: tasks.Case) -> CaseStatus:
    """The case's status now, read from the engine's history of its main instance."""
    found = await ctx.operaton.history_variables([case.process_instance_id], ["case_status"])
    return case_status(_by_instance(found).get(case.process_instance_id, {}))


def _held(variables: Mapping[str, Any]) -> bool:
    return case_status(variables) == "open" and bool(variables.get(ON_HOLD))


def _after(stages: list[Mapping[str, Any]], key: str) -> set[str]:
    """Every stage that runs after `key` (transitively through `after`)."""
    found: set[str] = set()
    todo = [key]
    while todo:
        k = todo.pop()
        for s in stages:
            if k in s.get("after", []) and s["key"] not in found:
                found.add(s["key"])
                todo.append(s["key"])
    return found


def stage_states(
    stages: list[Mapping[str, Any]],
    variables: Mapping[str, Any],
    activities: list[Json] | None = None,
    started: Mapping[str, Any] | None = None,
    repaired: Mapping[str, StageState] | None = None,
    imported: Mapping[str, tuple[datetime | None, datetime | None]] | None = None,
) -> list[Stage]:
    """Each stage's state from the main process's history.

    From `m_<stage>`: none → queued, `in progress` → open, `done` → done, `skipped` (its
    `run_if` didn't hold, issue 216) → skipped; done with `<stage>_result = rejected` (an approval
    that ends the stage) → rejected. `case_status =
    closed:<k>` makes `k` closed and the stages after it queued; `withdrawn` closes every stage
    not yet reached. With the call activities'
    history (`activities`), cancelled ones are closed (a parallel stage the close ended) and the
    times are filled in. Without it, a stage started when its `m_<stage>` was first set: `started`
    holds each variable's history `createTime`, which updates don't change (S2-29).

    `activities` are every main instance's call activities, the case's earlier instances first
    (a reopen restarts the process, #243), so the last run of a stage wins and a stage done before
    a restart stays done. A cancelled run whose activity instance id is in `repaired` reads that
    state instead of `closed`: `skipped` for a skip, `queued` for a move or reopen.

    `imported` (S3-59): the stages a site imported from a sheet had finished before it came in,
    with the sheet's start and end dates: done, though the engine never ran them."""
    status = str(variables.get("case_status") or "")
    # issue 247: while its cleanup runs, a closing case's stages read as once it closed
    closing = status.split(":", 1)[1] if status.startswith(("closed:", "closing:")) else None
    later = _after(stages, closing) if closing else set()
    holder = next((s.get("via") for s in stages if s["key"] == closing), None)
    if holder:  # a close inside a sub-flow: what follows the use follows the stage
        later |= _after(stages, holder)
    calls: dict[str, Json] = {}
    for a in activities or []:  # sorted by start: the last run of a stage wins
        calls[str(a.get("activityId", "")).removeprefix("call_")] = a
    out = []
    for s in stages:
        k = s["key"]
        a = calls.get(k)
        if activities is not None:
            if a is None:
                state: StageState = "queued"
            elif a.get("canceled"):
                state = (repaired or {}).get(str(a.get("id")), "closed")
            else:
                state = "done" if a.get("endTime") else "open"
        else:
            m = variables.get(f"m_{k}")
            state = "queued" if m is None else "open" if m == "in progress" else "done"
        if state in ("queued", "done") and variables.get(f"m_{k}") == "skipped":
            state = "skipped"  # never called: no activity, the gateway's marker
        elif state == "done" and variables.get(f"{k}_result") == "rejected":
            state = "rejected"
        mine = (imported or {}).get(k) if a is None else None
        if mine is not None and state == "queued":
            state = "done"
        if k == closing:
            state = "closed"
        elif k in later:
            state = "queued"
        if status in ("withdrawn", "closing") and state == "queued":  # issue 220: it won't run now
            state = "closed"
        since = None if state == "queued" else (started or {}).get(f"m_{k}")
        out.append(
            Stage(
                key=k,
                name=s["name"],
                department=s["department"],
                state=state,
                started_at=mine[0] if mine else time_or_none(a.get("startTime") if a else since),
                ended_at=mine[1] if mine else time_or_none(a.get("endTime") if a else None),
                via=s.get("via"),
                via_name=s.get("via_name"),
            )
        )
    return out


def start_fields(workflow: Mapping[str, Any], flow: Mapping[str, Any]) -> list[str]:
    """The start form's fields, in layout order."""
    form = workflow.get("forms", {}).get(flow["start"]["form"], {})
    out: list[str] = []
    for section in form.get("sections", []):
        for row in section["rows"]:
            out += [c["field"] for c in row if c["field"] not in out]
    return out


def title(workflow: Mapping[str, Any], flow: Mapping[str, Any], values: Mapping[str, Any]) -> str:
    """The case's title: its first text start field (e.g. `site_name`), else its code."""
    defs = workflow.get("fields", {})
    for name in start_fields(workflow, flow):
        if defs.get(name, {}).get("type") == "text" and values.get(name):
            return str(values[name])
    return ""


def hidden_start_fields(
    start_form: Mapping[str, Any] | None, levels: Mapping[str, int]
) -> set[str]:
    """Start-form fields the user may not see: those `tasks.visible_form` leaves out of the form as
    it shows it to them, even where a task form places them in a visible section."""
    if start_form is None:
        return set()
    props = set(start_form["schema"].get("properties", {}))
    return props - set(tasks.visible_form(start_form, levels)["schema"].get("properties", {}))


def masked_start_values(
    start_form: Mapping[str, Any] | None, values: Mapping[str, Any], levels: Mapping[str, int]
) -> dict[str, Any]:
    """Start values the user may see: exactly the fields of the start form as `visible_form`
    shows it to them, so `fields` and `sections` always agree."""
    if start_form is None:
        return {}
    hidden = hidden_start_fields(start_form, levels)
    props = start_form["schema"].get("properties", {})
    return {k: v for k, v in values.items() if k in props and k not in hidden}


def task_name(workflow: Mapping[str, Any], task_def_key: str) -> str:
    """A task's display name; approval steps are named as the compiler names them."""
    step = approvals.step_of(workflow, task_def_key)
    if step is not None:
        link = step.approval["chain"][step.ids.index(task_def_key)]
        names = {d["key"]: d["name"] for d in workflow["org"]["departments"]}
        fields = tasks.field_labels(workflow, workflow.get("fields", {}))
        who = approvals.approver_name(link, names, fields, step.rules)
        return f"{step.task['name']}: {who} approval"
    for flow in tasks.flat_flows(workflow):
        for t in tasks._flow_tasks(flow):
            if t["id"] == task_def_key:
                return t["name"]
        for b in flow.get("broadcasts") or []:  # issue 248
            if b["step"]["id"] == task_def_key:
                return str(b["step"]["name"])
        for stage in flow["stages"]:
            for i in steps_in(stage["tasks"]):  # #245: a connector's step
                if i.get("id") == task_def_key:
                    return str(i["name"])
    for e in workflow.get("events") or []:  # issue 244
        if task_def_key == f"event:{e['key']}":
            return str(e["label"])
    return "Escalation" if task_def_key == ESCALATION_TASK else task_def_key


# --- reads -----------------------------------------------------------------------------------

_COLUMNS = tasks._CASE_COLUMNS


@dataclass
class CaseRow:
    code: str
    flow: str
    title: str
    status: CaseStatus
    stages: list[Stage]
    fields: dict[str, Any]
    open_tasks: int
    my_tasks: int
    created_at: datetime
    release_version: int
    status_key: str | None = None
    status_label: str | None = None
    """The business status (#231): what the flow's `sets_status` last set."""
    on_hold: bool = False
    """Held (issue 220): set while an open case's main instance has `case_on_hold`."""


async def _start_values(conn: AsyncConnection, case_ids: Iterable[UUID]) -> dict[UUID, dict]:
    rows = await conn.execute(
        text(
            "select case_id, field, value from app.case_values"
            " where case_id = any(:ids) and submission_id is null order by id"
        ),
        {"ids": list(case_ids)},
    )
    out: dict[UUID, dict[str, Any]] = {}
    for r in rows:
        out.setdefault(r.case_id, {})[r.field] = r.value
    return out


async def stage_imports(
    conn: AsyncConnection, case_ids: Iterable[UUID]
) -> dict[UUID, dict[str, tuple[datetime | None, datetime | None]]]:
    """S3-59: each imported case's stages done before it came in, with the sheet's dates."""
    rows = await conn.execute(
        text(
            "select case_id, stage, started_at, ended_at from app.case_stage_imports"
            " where case_id = any(:ids)"
        ),
        {"ids": list(case_ids)},
    )
    out: dict[UUID, dict[str, tuple[datetime | None, datetime | None]]] = {}
    for r in rows:
        out.setdefault(r.case_id, {})[r.stage] = (r.started_at, r.ended_at)
    return out


HISTORY_CHUNK = MAX_CASES + 1  # instances per history request: a listing's 500 + 1 in one call


async def history_variables(ctx: ClientContext, ids: list[str], names: list[str]) -> list[Json]:
    """The variables of many process instances: one request per HISTORY_CHUNK instances (a
    single one for any listing without `?status=`, which reads at most 500 + 1 cases; more only
    for `?status=` over every case). More
    rows than the chunk can hold would mean a cut-off answer, so that is an error."""
    out: list[Json] = []
    for i in range(0, len(ids), HISTORY_CHUNK):
        chunk = ids[i : i + HISTORY_CHUNK]
        limit = len(chunk) * len(names)  # each variable has one history row per instance
        # one row more than the chunk can hold: getting it means the answer isn't what we asked
        found = await ctx.operaton.history_variables(chunk, names, max_results=limit + 1)
        if len(found) > limit:
            raise RuntimeError(f"history request for {len(chunk)} cases passed {limit} rows")
        out += found
    return out


def _by_instance(found: list[Json], key: str = "value") -> dict[str, dict[str, Any]]:
    """Instance → variable name → the history row's `key`."""
    out: dict[str, dict[str, Any]] = {}
    for v in found:
        out.setdefault(v["processInstanceId"], {})[v["name"]] = v.get(key)
    return out


async def _task_counts(ctx: ClientContext, codes: list[str]) -> dict[str, int]:
    """Open tasks per case code: one task query for every case, mapped to cases through their
    process instances (TaskDto has no business key)."""
    if not codes:
        return {}
    found = await ctx.operaton.list_tasks({"processInstanceBusinessKeyIn": codes}, max_results=5000)
    counts: dict[str, int] = {}
    for item, _, _ in await tasks._items(ctx, found, None):
        counts[item.case_code] = counts.get(item.case_code, 0) + 1
    return counts


async def list_cases(
    ctx: ClientContext,
    user_id: UUID,
    flow: str | None = None,
    status: CaseStatus | None = None,
    status_key: str | None = None,
) -> tuple[list[CaseRow], bool]:
    """Cases, newest first: stages, start values (masked by level) and task counts, and whether
    more matched than the 500-row cap. `?status=` and the user's scope (#56) are applied before
    the cap, from the same history requests."""
    inbox = await tasks.list_tasks(ctx, user_id, "mine")
    async with ctx.db.connect() as conn:
        me = await tasks.person(conn, user_id)
    # without `?status=` the list shows the newest MAX_CASES + 1: no more are looked up
    who = await viewer(
        ctx, user_id, me.levels, inbox, limit=None if status else MAX_CASES + 1, flow=flow
    )
    async with ctx.db.connect() as conn:
        rows = (
            (
                await conn.execute(
                    text(
                        f"select {_COLUMNS} from app.cases where (cast(:f as text) is null"
                        " or flow_key = :f) and (cast(:sk as text) is null or status_key = :sk)"
                        # a restricted scope is a list of codes: filtered here, under the cap
                        + ("" if who.scope == "all" else " and code = any(:seen)")
                        + " order by created_at desc, code desc"
                        + ("" if status else " limit :n")
                    ),
                    # one more tells a cut-off list
                    {"f": flow, "sk": status_key, "n": MAX_CASES + 1, "seen": sorted(who.seen)},
                )
            )
            .mappings()
            .all()
        )
        cases = [tasks.Case(**r) for r in rows]
        versions = {c.release_version for c in cases}
        workflows = await tasks._workflows(conn, versions)
        start_forms = await _start_forms(conn, versions)
        newly = await tasks.hidden_now(conn, None, me.levels)  # the active release's rules too
    if not cases:
        return [], False
    names = {"case_status", ON_HOLD} | {
        f"{prefix}{s['key']}{suffix}"
        for wf in workflows.values()
        for fl in tasks.flat_flows(wf)
        for s in fl["stages"]
        for prefix, suffix in STAGE_MARKS
    }
    found = await history_variables(ctx, [c.process_instance_id for c in cases], sorted(names))
    history, created = _by_instance(found), _by_instance(found, "createTime")
    picked = []
    for c in cases:
        variables = history.get(c.process_instance_id, {})
        if "case_status" not in variables:  # the engine lost it, or never started it
            _log.warning(
                "case %s has no history in Operaton", c.code, extra={"client": ctx.client.slug}
            )
        if status is not None and case_status(variables) != status:
            continue
        picked.append(c)
    truncated = len(picked) > MAX_CASES
    picked = picked[:MAX_CASES]
    async with ctx.db.connect() as conn:
        values = await _start_values(conn, [c.id for c in picked])
        imported = await stage_imports(conn, [c.id for c in picked])
        ids = [
            tasks.person_ids(workflows[c.release_version].get("fields", {}), values.get(c.id, {}))
            for c in picked
        ]
        names = await tasks.names_of(conn, set().union(*ids))
    closed = [c for c in picked if case_status(history.get(c.process_instance_id, {})) == "closed"]
    # shortcut (#243): the list reads the current instance only; a reopened case is open, so its
    # stages come from `m_<stage>`, which the restart carries over. Only the detail merges every
    # instance's activities.
    activities = await _closed_activities(ctx, closed)
    limit = asyncio.Semaphore(CLOSED_READS)

    async def expand(c: tasks.Case, flow_def: Mapping[str, Any]) -> None:
        """A case in a sub-flow shows its inner stages: a use that is running (or was cut short)
        from its called instance, a finished one as done from the root's row alone."""
        own = activities.get(c.process_instance_id)
        if own is None:
            async with limit:
                own = await ctx.operaton.history_activities(c.process_instance_id)
        activities[c.process_instance_id] = await list_activities(ctx, own, flow_def, limit)

    await asyncio.gather(
        *(
            expand(c, flow_def)
            for c in picked
            if (flow_def := tasks._flow(workflows[c.release_version], c.flow)) is not None
            and uses_of(flow_def)
        )
    )
    open_counts = await _task_counts(ctx, [c.code for c in picked])
    mine: dict[str, int] = {}
    for t in inbox:
        mine[t.case_code] = mine.get(t.case_code, 0) + 1

    out = []
    for c in picked:
        workflow = workflows[c.release_version]
        flow_def = tasks._flow(workflow, c.flow)
        if flow_def is None:
            continue
        variables = history.get(c.process_instance_id, {})
        shown = tasks.named(
            workflow.get("fields", {}),
            {
                k: v
                for k, v in masked_start_values(
                    start_forms.get((c.release_version, c.flow)), values.get(c.id, {}), me.levels
                ).items()
                if k not in newly
            },
            names,
        )
        out.append(
            CaseRow(
                code=c.code,
                flow=c.flow,
                title=title(workflow, flow_def, shown) or c.code,
                status=case_status(variables),
                stages=stage_states(
                    flow_def["stages"],
                    variables,
                    activities.get(c.process_instance_id),
                    created.get(c.process_instance_id),
                    imported=imported.get(c.id),
                ),
                fields=shown,
                open_tasks=open_counts.get(c.code, 0),
                my_tasks=mine.get(c.code, 0),
                created_at=c.created_at,
                release_version=c.release_version,
                status_key=c.status_key,
                status_label=c.status_label,
                on_hold=_held(variables),
            )
        )
    return out, truncated


async def viewer(
    ctx: ClientContext,
    user_id: UUID,
    levels: Mapping[str, int],
    inbox: Iterable[tasks.TaskItem],
    only: tasks.Case | None = None,
    limit: int | None = None,
    flow: str | None = None,
) -> scope.Viewer:
    """The user's scope (#56) with the codes it admits: their own (`inbox`: their open tasks)
    and, for `department`, the cases that reached one of their departments (`_reached`), every
    case's or `only`'s. One rule for the case list, the case page, files and tasks. `limit`: for
    a list that shows the newest `limit` cases, only that many of the reached ones are looked up
    (the newest of them, which is all the list can show); `flow` narrows them first."""
    async with ctx.db.connect() as conn:
        who = await scope.viewer(conn, user_id, levels, {t.case_code for t in inbox})
        if who.scope != "department":
            return who
        found = await _reached(ctx, conn, who.departments, only, limit, flow)
        return replace(who, reached=frozenset(found))


async def _reached(
    ctx: ClientContext,
    conn: AsyncConnection,
    departments: frozenset[str],
    only: tasks.Case | None,
    limit: int | None = None,
    flow: str | None = None,
) -> set[str]:
    """Codes of the cases (all, or `only`) that reached a stage of `departments`: the stage has
    started (its `m_<stage>`, read from history for just those stages) or a step there was
    committed, which a stage a close forced back to `queued` still counts.
    For every case, only those that could have are looked at: a case with a committed submission
    of a step in a stage of `departments`, in a stage downstream of it or in a stage parallel to
    it (a close from a sibling stage ends the department's open one), or an open task of such a
    stage (or one offered to a level group of `departments`): the open tasks are paged through
    `all_tasks`, so no case is skipped for being late in the queue. Those candidates, newest
    first, go to history one HISTORY_CHUNK at a time until `limit` of them are found to have
    reached (the later ones can't be among a list's newest `limit`) or they run out.
    shortcut: keep the reached stages in the vault (set on commit) if lists get slow."""
    if not departments:
        return set()
    if only is not None:
        rows = await conn.execute(
            text(f"select {_COLUMNS} from app.cases where id = :only"), {"only": only.id}
        )
    else:
        every = await tasks._workflows(
            conn, (await conn.execute(text("select version from app.releases"))).scalars()
        )
        # the steps of the departments' stages, of every stage downstream of them or parallel to
        # them (any stage that isn't strictly before one), in any release
        keys: set[str] = set()
        past: set[str] = set()  # the stages at and after theirs, for the stage imports
        groups: set[str] = set()
        for wf in every.values():
            for fl in tasks.flat_flows(wf):
                mine = {st["key"] for st in fl["stages"] if st["department"] in departments}
                for k in list(mine):
                    mine |= _after(fl["stages"], k)
                past |= mine
                dept = {st["key"] for st in fl["stages"] if st["department"] in departments}
                for st in fl["stages"]:
                    before = st["key"] not in dept and _after(fl["stages"], st["key"]) & dept
                    if not before:
                        for t in tasks_in(stage_steps(st)):
                            # with its approval steps: one by a field has no group (#217)
                            keys |= {t["id"], *approvals.step_ids(t)}
            for d in wf["org"]["departments"]:
                if d["key"] in departments:
                    groups |= {group_id(d["key"], lv["n"]) for lv in d["levels"]}
        open_codes: set[str] = set()
        queries = [
            q
            for q in (
                {"taskDefinitionKeyIn": sorted(keys)} if keys else None,
                # an approval step: its key is `<task>__appr_<dept>_L<n>`, matched by group
                {"candidateGroups": sorted(groups), "includeAssignedTasks": True}
                if groups
                else None,
            )
            if q
        ]
        for q in queries:
            open_now = await ctx.operaton.all_tasks(q)
            open_codes |= {item.case_code for item, _, _ in await tasks._items(ctx, open_now, None)}
        # a site imported at a stage (#258, `app.case_stage_imports`) is past it too; the table
        # may not exist yet
        imports = ""
        if (
            await conn.execute(text("select to_regclass('app.case_stage_imports') is not null"))
        ).scalar():
            imports = (
                " or exists (select 1 from app.case_stage_imports i"
                " where i.case_id = app.cases.id and i.stage = any(:past))"
            )
        # a submission counts by its step's stage in the release, not by who sent it
        rows = await conn.execute(
            text(
                f"select {_COLUMNS} from app.cases where (cast(:f as text) is null"
                " or flow_key = :f) and (code = any(:open) or exists (select 1"
                " from app.submissions s where s.case_id = app.cases.id"
                " and s.status = 'committed'"
                " and split_part(s.task_def_key, '__appr_', 1) = any(:keys))"
                + imports
                + ") order by created_at desc, code desc"
            ),
            {
                "open": sorted(open_codes),
                "keys": sorted(keys),
                "f": flow,
                **({"past": sorted(past)} if imports else {}),
            },
        )
    candidates = [tasks.Case(**r) for r in rows.mappings()]
    out: set[str] = set()
    for i in range(0, len(candidates), HISTORY_CHUNK):
        out |= await _reach_of(ctx, conn, departments, candidates[i : i + HISTORY_CHUNK])
        if limit is not None and len(out) >= limit:
            break
    return out


async def _reach_of(
    ctx: ClientContext,
    conn: AsyncConnection,
    departments: frozenset[str],
    found: list[tasks.Case],
) -> set[str]:
    """Which of `found` reached a stage of `departments` (the rule `_reached` describes)."""
    workflows = await tasks._workflows(conn, {c.release_version for c in found})

    def ours(c: tasks.Case) -> set[str]:  # the case's stages in `departments`
        flow = tasks._flow(workflows[c.release_version], c.flow)
        return {s["key"] for s in (flow or {}).get("stages", []) if s["department"] in departments}

    stages = {c.process_instance_id: (c, ours(c)) for c in found}
    out: set[str] = set()
    submitted = await conn.execute(
        text(
            "select distinct c.code, c.release_version, s.task_def_key from app.submissions s"
            " join app.cases c on c.id = s.case_id where s.status = 'committed'"
            " and c.id = any(:ids)"
        ),
        {"ids": [c.id for c in found]},
    )
    for r in submitted:
        stage = tasks.stage_of(workflows.get(r.release_version) or {"flows": []}, r.task_def_key)
        if stage is not None and stage["department"] in departments:
            out.add(r.code)
    names = sorted({f"m_{k}" for _, keys in stages.values() for k in keys})
    ids = [pid for pid, (c, keys) in stages.items() if keys and c.code not in out]
    for v in await history_variables(ctx, ids, names):
        c, keys = stages[v["processInstanceId"]]
        if v["name"].removeprefix("m_") in keys and v.get("value") != "skipped":
            out.add(c.code)  # a skipped stage never reached the department
    # a stage inside a running sub-flow has no marker on the root until the sub-flow returns: its
    # `call_<stage>` activity in the called instance says it was reached (S3-54)
    limit = asyncio.Semaphore(CLOSED_READS)

    async def inner(c: tasks.Case, keys: set[str]) -> None:
        flow = tasks._flow(workflows[c.release_version], c.flow) or {"stages": []}
        mine = {s["key"] for s in flow["stages"] if s.get("via") and s["key"] in keys}
        async with limit:
            own = await ctx.operaton.history_activities(c.process_instance_id)
        rows = await list_activities(ctx, own, flow, limit)
        if any(str(a.get("activityId", "")).removeprefix("call_") in mine for a in rows):
            out.add(c.code)

    await asyncio.gather(
        *(
            inner(c, keys)
            for c, keys in stages.values()
            if c.code not in out
            and keys
            and any(
                s.get("via") and s["key"] in keys
                for s in (tasks._flow(workflows[c.release_version], c.flow) or {"stages": []})[
                    "stages"
                ]
            )
        )
    )
    return out


async def _start_forms(
    conn: AsyncConnection, versions: Iterable[int]
) -> dict[tuple[int, str], dict[str, Any]]:
    """(release version, flow) → that release's start form `{schema, layout}`."""
    rows = await conn.execute(
        text("select version, forms from app.releases where version = any(:v)"),
        {"v": sorted(set(versions))},
    )
    return {
        (r.version, key.removeprefix("start:")): form
        for r in rows
        for key, form in r.forms.items()
        if key.startswith("start:")
    }


def uses_of(flow_def: Mapping[str, Any]) -> set[str]:
    """The sub-flow uses of a flattened flow: the keys its stages are `via`."""
    return {s["via"] for s in flow_def["stages"] if s.get("via")}


async def with_inner_activities(
    ctx: ClientContext, activities: list[Json], uses: set[str]
) -> list[Json]:
    """`activities` (a case's call activities) followed by those of each sub-flow use's called
    instance, whose `call_<stage>` rows are the sub-flow's stages (S3-54)."""
    inner: list[Json] = []
    for a in activities:
        called = a.get("calledProcessInstanceId")
        if called and str(a.get("activityId", "")).removeprefix("call_") in uses:
            inner += await ctx.operaton.history_activities(str(called))
    return [*activities, *inner]


async def breach_events(
    ctx: ClientContext,
    workflow: Mapping[str, Any],
    flow_def: Mapping[str, Any],
    activities: list[Json],
) -> "list[Event]":
    """The SLA breaches of a case (#219): each stage run's fired `<x>_breach` timer boundary,
    read only for flows with an `on_breach`. `do` comes from the release's workflow."""
    do: dict[str, tuple[str | None, str | None]] = {}
    for t in tasks._flow_tasks(flow_def):
        mine = ((t.get("sla") or {}).get("on_breach") or {}).get("do")
        appr = (((t.get("approval") or {}).get("sla") or {}).get("on_breach") or {}).get("do")
        if mine or appr:
            do[t["id"]] = (mine, appr)
    if not do:
        return []
    uses = uses_of(flow_def)
    found: list[Event] = []
    for a in activities:
        run, stage = a.get("calledProcessInstanceId"), str(a.get("activityId", ""))
        if not run or not stage.startswith("call_") or stage.removeprefix("call_") in uses:
            continue
        for b in await ctx.operaton.history_activities(str(run), "boundaryTimer"):
            owner = str(b.get("activityId", "")).removesuffix("_breach")
            task_id = owner.split("__appr_", 1)[0]
            if not str(b.get("activityId", "")).endswith("_breach") or task_id not in do:
                continue
            outcome = do[task_id][1 if "__appr_" in owner else 0]
            if b.get("endTime") and outcome:
                found.append(
                    Event(
                        "sla_breach",
                        time_of(b["endTime"]),
                        stage=stage.removeprefix("call_"),
                        task=owner,
                        task_name=task_name(workflow, owner),
                        outcome=outcome,
                    )
                )
    return found


async def list_activities(
    ctx: ClientContext,
    own: list[Json],
    flow_def: Mapping[str, Any],
    limit: asyncio.Semaphore,
) -> list[Json]:
    """`own` (a case's root call activities) for a list row: each sub-flow use that is running or
    was cut short adds its called instance's rows (one read, bounded by `limit`); a use that
    finished adds a done row per inner stage without any read (S3-54)."""
    inside: dict[str, list[str]] = {}
    for s in flow_def["stages"]:
        if s.get("via"):
            inside.setdefault(s["via"], []).append(s["key"])

    async def read(called: str) -> list[Json]:
        async with limit:
            return await ctx.operaton.history_activities(called)

    reads, done = [], []
    for a in own:
        use = str(a.get("activityId", "")).removeprefix("call_")
        if use not in inside:
            continue
        if a.get("endTime") and not a.get("canceled"):
            done += [
                {
                    "activityId": f"call_{k}",
                    "startTime": a.get("startTime"),
                    "endTime": a["endTime"],
                }
                for k in inside[use]
            ]
        elif a.get("calledProcessInstanceId"):
            reads.append(read(str(a["calledProcessInstanceId"])))
    found = await asyncio.gather(*reads)
    return [*own, *done, *(row for rows in found for row in rows)]


async def _closed_activities(ctx: ClientContext, closed: list[tasks.Case]) -> dict[str, list[Json]]:
    """Call-activity history of each closed case, a few at a time. Operaton's activity query
    takes one process instance (HistoricActivityInstanceQueryDto has no `processInstanceIdIn`),
    so this is one request per closed case; open and completed cases need none."""
    limit = asyncio.Semaphore(CLOSED_READS)

    async def read(c: tasks.Case) -> tuple[str, list[Json]]:
        async with limit:
            return c.process_instance_id, await ctx.operaton.history_activities(
                c.process_instance_id
            )

    return dict(await asyncio.gather(*(read(c) for c in closed)))


@dataclass(frozen=True)
class CaseFile:
    """One confirmed version of a document field (#51); its key stays with the API."""

    id: UUID
    field: str
    version: int
    name: str
    size_bytes: int
    content_type: str | None
    uploaded_by: UUID
    uploaded_by_name: str | None
    uploaded_at: datetime


def kept_versions(defs: Mapping[str, Any], files: list[CaseFile]) -> list[CaseFile]:
    """`files` (newest version first per field) without the older versions of a field whose
    rule doesn't keep them (S3-D1: hidden, never deleted). A slot that takes a list of files
    (issue 221) lists them all: a rework can keep an earlier file next to new ones, so its newest
    version alone isn't the slot's files."""
    seen: set[str] = set()
    out = []
    for f in files:
        rule = defs.get(f.field, {}).get("document", {})
        many = (rule.get("min_files") or rule.get("max_files")) is not None
        if (
            f.field in seen
            and not rule.get("keep_versions")
            and not (many and rule.get("max_files") != 1)
        ):
            continue
        seen.add(f.field)
        out.append(f)
    return out


async def visible(
    ctx: ClientContext, user_id: UUID, case: tasks.Case, levels: Mapping[str, int]
) -> bool:
    """Whether one case is in the user's scope (#56), for routes that name it without reading it
    whole (its files, a task). Only a restricted scope costs anything: `all` is told from the
    user and the release alone, with no submissions or task queries."""
    async with ctx.db.connect() as conn:
        if (await scope.user_scope(conn, user_id, levels))[0] == "all":
            return True
    mine = await tasks.list_tasks(ctx, user_id, "mine", case=case.code)
    return (await viewer(ctx, user_id, levels, mine, case)).admits(case.code)


async def case_files(
    ctx: ClientContext, user_id: UUID, code: str, field: str | None = None
) -> list[CaseFile]:
    """A case's committed files (a submission or the start holds them) by field, newest version
    first, by its own release's rules. Fields hidden from the user's level are left out; asking
    for one is 404, like an unknown case."""
    async with ctx.db.connect() as conn:
        me = await tasks.person(conn, user_id)
        case = (await tasks._cases_by_code(conn, [code])).get(code)
        if case is None:
            raise NotFound("No such case")
    if not await visible(ctx, user_id, case, me.levels):
        raise NotFound("No such case")
    async with ctx.db.connect() as conn:
        workflow = (await tasks._workflows(conn, [case.release_version]))[case.release_version]
        hidden = await tasks.hidden_now(conn, workflow, me.levels)
        if field in hidden:
            raise NotFound("No such field")
        rows = await conn.execute(
            text(
                "select f.id, f.field, f.version, f.name, f.size_bytes, f.content_type,"
                " f.uploaded_by, u.name as uploaded_by_name, f.confirmed_at as uploaded_at"
                " from app.files f left join app.users u on u.id = f.uploaded_by"
                " where f.case_id = :c and f.status = 'confirmed' and f.version is not null"
                " and (cast(:f as text) is null or f.field = :f) order by f.field, f.version desc"
            ),
            {"c": case.id, "f": field},
        )
        found = [CaseFile(**r) for r in rows.mappings() if r["field"] not in hidden]
    return kept_versions(workflow.get("fields", {}), found)


@dataclass
class Section:
    key: str
    title: str
    fields: list[dict[str, Any]]
    """`{key, label, type, value, since, property}` per field, in layout order."""


@dataclass
class OpenTask:
    id: str
    name: str
    stage: str | None
    assignee: str | None
    can_act: bool
    can_reassign: bool = False
    item: str | None = None
    """Inside a for-each block, the item it is for (issue 218)."""
    can_escalate: bool = False
    """The flow lets its steps be escalated by hand and the case is open (issue 248)."""


@dataclass
class Decision:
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
    """A rejection's reason id, and its label (#52)."""
    reason_label: str | None = None


EventKind = Literal[
    "created",
    "stage_started",
    "stage_done",
    "stage_closed",
    "cleanup_started",
    "cleanup_done",
    "submitted",
    "reassigned",
    "repaired",
    "corrected",
    "sla_breach",
    "withdrawn",
    "held",
    "resumed",
    "escalated",
    "broadcast",
]


@dataclass
class Event:
    """One line of the case's activity (S2-29): what, when and who, never a form value."""

    kind: EventKind
    at: datetime
    stage: str | None = None
    task: str | None = None
    task_name: str | None = None
    by: UUID | None = None
    by_name: str | None = None
    from_name: str | None = None
    """`reassigned`: who held the step before (null if nobody did)."""
    to_name: str | None = None
    """`reassigned`: who holds it now."""
    action: str | None = None
    """`repaired` (#243): `move`, `skip` or `reopen`; `stage` is its target."""
    reason: str | None = None
    """`repaired`, `corrected`: why, as the person wrote it."""
    field: str | None = None
    """`corrected` (#260): the field's key and label; `old` and `new` are null when the field is
    hidden from the viewer."""
    label: str | None = None
    old: Any = None
    new: Any = None
    outcome: str | None = None
    """`sla_breach` (#219): what the breach did: `approve`, `reject`, `send_back`, `close_case`."""
    connector: str | None = None
    """`submitted` by a connector's step (#245): `done`, `refused` (the history's comment says
    why) or `by_hand`."""
    # issue 248: `escalated` names its target in `to_name`, its step in `task`, and its reason;
    # `broadcast` names the broadcast in `label` and the stage it opened in


def events(
    created: Event,
    activities: list[Json],
    submitted: Iterable[Event],
    repaired: Mapping[str, Any] | None = None,
) -> list[Event]:
    """`created`, then each stage run's start and end (its call activity's history; a cancelled
    run, closed or cut short by a close, ends `stage_closed`, unless a repair cancelled it, which
    has its own event: its id is in `repaired`), each stage's cleanup run (issue 247: its
    compensation handler, `cleanup-<stage>`) and each submission, oldest first.
    `created` leads: the case row is written once Operaton has started the case, so its time
    trails the first stage's start."""
    found = list(submitted)  # a submission completes its task before the stage it ends
    for a in activities:
        activity = str(a.get("activityId", ""))
        if activity.startswith("cleanup-"):
            stage = activity.removeprefix("cleanup-")
            found.append(Event("cleanup_started", time_of(a["startTime"]), stage=stage))
            if a.get("endTime") and not a.get("canceled"):
                found.append(Event("cleanup_done", time_of(a["endTime"]), stage=stage))
            continue
        stage = activity.removeprefix("call_")
        found.append(Event("stage_started", time_of(a["startTime"]), stage=stage))
        if a.get("endTime") and str(a.get("id")) not in (repaired or {}):
            kind: EventKind = "stage_closed" if a.get("canceled") else "stage_done"
            found.append(Event(kind, time_of(a["endTime"]), stage=stage))
    return [created, *sorted(found, key=lambda e: e.at)]


@dataclass(frozen=True)
class Starting:
    """A stage the case is moving to (#261): its start is a job the engine runs seconds after the
    step before it committed. `stuck`: the job failed every retry (an incident); the owner sees
    the engine's message, this says only that it is waiting on them."""

    stage: str
    name: str
    stuck: bool = False
    step: str | None = None
    """Set (261b) when the stage has started and a step inside it waits for its job (a rule
    step): the step's name. The stage is continuing, not moving."""


@dataclass(frozen=True)
class LinkedCase:
    """A case on the other end of a link (#223): the parent (`started_from`) or a child."""

    id: UUID
    code: str
    step: str
    """The parent's step that opened the child."""
    result: str | None
    """The child's end: completed, rejected or withdrawn; None while it runs."""


async def case_links(
    conn: AsyncConnection, case_id: UUID
) -> tuple[LinkedCase | None, list[LinkedCase]]:
    """(the case that opened this one, the cases this one opened), oldest link first."""
    rows = (
        (
            await conn.execute(
                text(
                    "select l.parent_case_id, l.child_case_id, l.step, l.result,"
                    " p.code as parent_code, c.code as child_code from app.case_links l"
                    " join app.cases p on p.id = l.parent_case_id"
                    " join app.cases c on c.id = l.child_case_id"
                    " where l.parent_case_id = :c or l.child_case_id = :c order by l.id"
                ),
                {"c": case_id},
            )
        )
        .mappings()
        .all()
    )
    from_ = next(
        (
            LinkedCase(r["parent_case_id"], r["parent_code"], r["step"], r["result"])
            for r in rows
            if r["child_case_id"] == case_id
        ),
        None,
    )
    mine = [
        LinkedCase(r["child_case_id"], r["child_code"], r["step"], r["result"])
        for r in rows
        if r["parent_case_id"] == case_id
    ]
    return from_, mine


@dataclass(frozen=True)
class AutoStart:
    """How a case started by itself (issue 246): a date rule or a schedule, not a person."""

    kind: str
    """`date_rule` or `schedule`."""
    key: str
    """The rule's key, or the scheduled flow's."""
    label: str
    """What the case header says: the rule key, or "Every <every>"."""


async def auto_links(
    conn: AsyncConnection, case_id: UUID, workflow: Mapping[str, Any]
) -> tuple[AutoStart | None, LinkedCase | None, list[LinkedCase]]:
    """(how this case started by itself, the case it started from, the cases it started by
    itself), oldest first. A date rule with `link` false doesn't show its source; `workflow` is
    the case's release, for that flag and the schedule's period."""
    rows = (
        (
            await conn.execute(
                text(
                    "select 'date_rule' as kind, r.rule as key, r.source_case_id,"
                    " r.started_case_id, s.code as source_code, c.code as started_code, r.at"
                    " from app.date_rule_runs r join app.cases s on s.id = r.source_case_id"
                    " join app.cases c on c.id = r.started_case_id"
                    " where r.source_case_id = :c or r.started_case_id = :c"
                    " union all"
                    " select 'schedule', r.flow, r.source_case_id, r.started_case_id,"
                    " s.code, c.code, r.at from app.schedule_runs r"
                    " left join app.cases s on s.id = r.source_case_id"
                    " join app.cases c on c.id = r.started_case_id"
                    " where r.source_case_id = :c or r.started_case_id = :c"
                    " order by at"
                ),
                {"c": case_id},
            )
        )
        .mappings()
        .all()
    )
    rules = {r.get("key"): r for r in workflow.get("date_rules") or []}
    flows = {f.get("key"): f for f in workflow.get("flows") or []}
    auto: AutoStart | None = None
    from_: LinkedCase | None = None
    mine: list[LinkedCase] = []
    for r in rows:
        step = f"{r['kind']}:{r['key']}"
        if r["started_case_id"] == case_id:
            every = ((flows.get(r["key"]) or {}).get("schedule") or {}).get("every")
            label = r["key"] if r["kind"] == "date_rule" else f"Every {every or 'period'}"
            auto = AutoStart(r["kind"], r["key"], label)
            shown = r["kind"] == "schedule" or (rules.get(r["key"]) or {}).get("link", True)
            if shown and r["source_case_id"] is not None:
                from_ = LinkedCase(r["source_case_id"], r["source_code"], step, None)
        if r["source_case_id"] == case_id:
            mine.append(LinkedCase(r["started_case_id"], r["started_code"], step, None))
    return auto, from_, mine


@dataclass
class CaseDetail:
    row: CaseRow
    sections: list[Section] = field(default_factory=list)
    open_tasks: list[OpenTask] = field(default_factory=list)
    history: list[Decision] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    starting: list[Starting] = field(default_factory=list)
    can_repair: bool = False
    """The user may move the case to a stage, skip one or reopen it (#243): `repair.may_repair`."""
    started_from: LinkedCase | None = None
    linked: list[LinkedCase] = field(default_factory=list)
    started_automatically: AutoStart | None = None
    can_correct: bool = False
    """The user may correct a submitted value (#260): `corrections.may_correct`, whatever the
    field."""
    can_withdraw: bool = False
    """The user may withdraw the open case (issue 220): `case_controls.may`."""
    withdraw_reason_required: bool = False
    can_hold: bool = False
    """The user may hold the open case, or resume it while held."""
    receivable: list[dict[str, Any]] = field(default_factory=list)
    """Events the user may mark received on the open case (issue 244): `hooks.receivable`."""


async def starting(
    ctx: ClientContext, instance_id: str, stages: list[Mapping[str, Any]]
) -> list[Starting]:
    """What a running case waits on the job executor for: the stages it is moving to (transition
    instances before `call_<stage>`) and, inside a running stage, a step whose job hasn't run yet
    (261b: a rule step); each stuck once an incident holds it."""
    names = {s["key"]: s["name"] for s in stages}
    try:
        tree = await ctx.operaton.activity_instances(instance_id)
        return await _waiting_jobs(ctx, instance_id, tree, names, None)
    except NotFound:  # ended (or was deleted) between reading its status and now
        return []


def _transitions(node: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    out = list(node.get("childTransitionInstances") or [])
    for child in node.get("childActivityInstances") or []:
        out += _transitions(child)
    return out


async def _waiting_jobs(
    ctx: ClientContext,
    instance_id: str,
    tree: Mapping[str, Any],
    names: Mapping[str, str],
    stage: str | None,
) -> list[Starting]:
    """One process instance and its activity tree: the main one or a sub-flow's (`stage` None,
    whose `call_<stage>` continuations are stage starts), or a stage's (any continuation is a
    step waiting for its job)."""
    waiting = {
        a: str(t.get("activityName") or a)  # a for-each's items wait at one step: one line
        for t in _transitions(tree)
        if (a := str(t.get("activityId", ""))) and (stage or a[5:] in names and a[:5] == "call_")
    }
    failed = (
        {i.get("activityId") for i in await ctx.operaton.incidents(instance_id)}
        if waiting
        else set()
    )
    if stage:
        return [Starting(stage, names[stage], a in failed, step) for a, step in waiting.items()]
    out = [Starting(a[5:], names[a[5:]], a in failed) for a in waiting]
    if not any(
        str(c.get("activityId", "")).startswith("call_")
        for c in tree.get("childActivityInstances") or []
    ):
        return out  # the usual case for a waiting stage start: nothing running to look inside
    for child in await ctx.operaton.find_instances({"superProcessInstance": instance_id}):
        inner = await ctx.operaton.activity_instances(child["id"])
        # a stage's process key ends in `__<stage>`, a sub-flow's names no stage (its own stages are
        # one level down). Not from the definition id: past 64 characters it has no key in it
        key = str(child.get("definitionKey") or "").rsplit("__", 1)[-1]
        out += await _waiting_jobs(ctx, child["id"], inner, names, key if key in names else None)
    return out


async def instances(conn: AsyncConnection, case: tasks.Case) -> list[str]:
    """The case's main process instances: earlier ones (a reopen starts a new one, #243), oldest
    first, then the current."""
    rows = await conn.execute(
        text("select instance_id from app.case_instances where case_id = :c order by id"),
        {"c": case.id},
    )
    return [*[r.instance_id for r in rows], case.process_instance_id]


def release_properties(forms: Mapping[str, Any]) -> dict[str, Any]:
    """Every field's schema property across a release's forms, a start form's first."""
    out: dict[str, Any] = {}
    for key in sorted(forms, key=lambda k: not k.startswith("start:")):
        for name, prop in forms[key]["schema"].get("properties", {}).items():
            out.setdefault(name, prop)
    return out


def _property(properties: Mapping[str, Any] | None, field: str) -> dict[str, Any] | None:
    prop = (properties or {}).get(field)
    if prop is None or prop.get("x-zm-type") in {"document", "computed"}:
        return None
    return dict(prop)


def sections(
    form: Mapping[str, Any],
    values: Mapping[str, Any],
    defs: Mapping[str, Any],
    known: Mapping[str, Any],
    properties: Mapping[str, Any] | None = None,
) -> list[Section]:
    """A form as the user sees it (`tasks.visible_form`), filled with the case's values and
    labelled from `defs`, its release's fields (S2-25): a renamed field shows its new label, and
    a field hidden since (removed) still shows a value the case has. A field missing from
    `known`, the case's own release's fields, has `since`: the release that added it. A value
    whose field the form no longer places is listed last, in an `_other` section (section keys
    are ids, so it can't clash with one). `properties`: the case's own release's JSON-schema
    property of each field, from any of its forms (`release_properties`); each cell carries its
    own as `property` (none for a document or computed field, or one that release lacks)."""
    props = form["schema"].get("properties", {})

    def cell(f: str) -> dict[str, Any]:
        d = defs.get(f, {})  # every published field, unless deleted before S2-25's rules
        return {
            "key": f,
            "label": d.get("label", f),
            "type": d.get("type"),
            "value": values.get(f),
            "since": None if f in known else d.get("since"),
            "property": _property(properties, f),
        }

    out = []
    for s in form["layout"]:
        cells = [
            c["field"]
            for row in s["rows"]
            for c in row
            if c["field"] in props or c["field"] in values
        ]
        out.append(Section(key=s["key"], title=s["title"], fields=[cell(f) for f in cells]))
    placed = {f["key"] for s in out for f in s.fields}
    if rest := [f for f in values if f not in placed]:
        out.append(Section(key="_other", title="Other details", fields=[cell(f) for f in rest]))
    return out


def _assigned_from(flow_def: Mapping[str, Any], t: tasks.TaskItem) -> str | None:
    """The `user` field the open task is assigned from; form keys are `zm:<task id>`."""
    return reassign.assigned_from(flow_def, (t.form_key or "").removeprefix("zm:"))


def _assignee_shown(
    flow_def: Mapping[str, Any], t: tasks.TaskItem, hidden: Iterable[str]
) -> str | None:
    """Who holds the open task, unless it is assigned from a field the viewer can't see: the
    holder is that field's value (the same test as `can_reassign`)."""
    return None if _assigned_from(flow_def, t) in set(hidden) else t.assignee


async def get_case(ctx: ClientContext, user_id: UUID, code: str) -> CaseDetail:
    """One case: values by start-form section, stages with times, the open tasks the user can
    see, its decisions and its activity. Another client's code doesn't exist here: 404, like an
    unknown one.
    The sections follow the start form of the newer of the active release and the case's own
    (S2-25): today's labels and fields, with the values the case recorded on its own release.
    A case outside the user's scope (#56) is 404 too."""
    # repair imports this module; the other way round is a call-time import
    from zm_api import case_controls, corrections, repair

    mine = await tasks.list_tasks(ctx, user_id, "mine", case=code)
    async with ctx.db.connect() as conn:
        me = await tasks.person(conn, user_id)
        case = (await tasks._cases_by_code(conn, [code])).get(code)
        if case is None:
            raise NotFound("No such case")
    if not (await viewer(ctx, user_id, me.levels, mine, case)).admits(case.code):
        raise NotFound("No such case")
    async with ctx.db.connect() as conn:
        release = (
            await conn.execute(
                text("select workflow, forms, active from app.releases where version = :v"),
                {"v": case.release_version},
            )
        ).one()
        newer = (
            await conn.execute(
                text("select workflow, forms from app.releases where active and version > :v"),
                {"v": case.release_version},
            )
        ).one_or_none()
        values = (await _start_values(conn, [case.id])).get(case.id, {})
        imported = (await stage_imports(conn, [case.id])).get(case.id)
        # the active release's rules too, from the rows already read: the case's own release when
        # it is the active one, `newer` when one is, else (a rollback) the one fetch
        active: Any
        if release.active:
            active = release
        elif newer is not None:
            active = newer
        else:
            active = await releases.active_release(conn)
        newly = tasks.hidden_fields(active.workflow, me.levels) if active is not None else set()
        defs = release.workflow.get("fields", {})  # the case's release recorded the values
        names = await tasks.names_of(conn, tasks.person_ids(defs, values))
        decisions = (
            await conn.execute(
                text(
                    "select s.task_def_key, s.submitted_by, u.name, s.outcome, s.comment, s.reason,"
                    " s.form_key, s.created_at, s.updated_at from app.submissions s"
                    " left join app.users u on u.id = s.submitted_by"
                    " where s.case_id = :c and s.status = 'committed' order by s.created_at, s.id"
                ),
                {"c": case.id},
            )
        ).all()
        moves = (
            await conn.execute(
                text(
                    "select r.task_def_key, r.field, r.at, r.by_user, r.reason, b.name as by_name,"
                    " f.name as from_name, t.name as to_name from app.task_reassignments r"
                    " left join app.users b on b.id = r.by_user"
                    " left join app.users f on f.id = r.from_user"
                    " left join app.users t on t.id = r.to_user"
                    " where r.case_id = :c order by r.at, r.id"
                ),
                {"c": case.id},
            )
        ).all()
        creator = (
            await conn.execute(
                text(
                    "select c.created_by, u.name from app.cases c"
                    " left join app.users u on u.id = c.created_by where c.id = :c"
                ),
                {"c": case.id},
            )
        ).one()
        ids = await instances(conn, case)
        started_from, linked = await case_links(conn, case.id)
        auto, auto_from, auto_linked = await auto_links(conn, case.id, release.workflow)
        started_from, linked = started_from or auto_from, [*linked, *auto_linked]
        admin = (
            await conn.execute(
                text("select is_client_admin from app.users where id = :u"), {"u": user_id}
            )
        ).scalar_one_or_none()
        fixes = (
            await conn.execute(
                text(
                    "select r.field, r.old, r.new, r.reason, r.by_user, r.by_kind, r.at,"
                    " b.name as by_name from app.value_corrections r"
                    " left join app.users b on b.id = r.by_user"
                    " where r.case_id = :c order by r.at, r.id"
                ),
                {"c": case.id},
            )
        ).all()
        controls = (
            await conn.execute(
                text(
                    "select r.action, r.reason, r.by_user, r.at, b.name as by_name"
                    " from app.case_controls r left join app.users b on b.id = r.by_user"
                    " where r.case_id = :c order by r.at, r.id"
                ),
                {"c": case.id},
            )
        ).all()
        escalations = (
            await conn.execute(
                text(
                    "select e.stage, e.task_def_key, e.target_label, e.reason, e.by_user, e.at,"
                    " b.name as by_name from app.case_escalations e"
                    " left join app.users b on b.id = e.by_user"
                    " where e.case_id = :c order by e.at, e.id"
                ),
                {"c": case.id},
            )
        ).all()
        broadcasts = (
            await conn.execute(
                text(
                    "select r.label, r.stage, r.by_user, r.by_kind, r.at, b.name as by_name"
                    " from app.case_broadcasts r left join app.users b on b.id = r.by_user"
                    " where r.case_id = :c order by r.at, r.id"
                ),
                {"c": case.id},
            )
        ).all()
        repairs = (
            await conn.execute(
                text(
                    "select r.action, r.stage, r.reason, r.by_user, r.cancelled, r.at,"
                    " r.by_kind, b.name as by_name from app.case_repairs r"
                    " left join app.users b on b.id = r.by_user"
                    " where r.case_id = :c order by r.at, r.id"
                ),
                {"c": case.id},
            )
        ).all()
    workflow, forms = release.workflow, release.forms
    hidden = tasks.hidden_fields(workflow, me.levels) | newly  # the active release's rules too
    flow_def = tasks._flow(workflow, case.flow)
    if flow_def is None:
        raise NotFound("No such case")
    marks = [f"{p}{s['key']}{x}" for s in flow_def["stages"] for p, x in STAGE_MARKS]
    variables = _by_instance(
        await ctx.operaton.history_variables(
            [case.process_instance_id], ["case_status", ON_HOLD, *marks]
        )
    ).get(case.process_instance_id, {})
    activities = [a for i in ids for a in await ctx.operaton.history_activities(i)]
    if uses := uses_of(flow_def):
        activities = await with_inner_activities(ctx, activities, uses)
    breaches = await breach_events(ctx, workflow, flow_def, activities)
    key = f"start:{case.flow}"
    start = forms.get(key)
    shown = tasks.named(
        defs,
        {k: v for k, v in masked_start_values(start, values, me.levels).items() if k not in newly},
        names,
    )
    # the active release's start form when it is newer than the case's own (an older one, after
    # a rollback, lacks fields the case has) and still has the flow; else the case's own
    now = newer if newer is not None and key in newer.forms else release
    repaired = repair.repaired_states(repairs)
    row = CaseRow(
        code=case.code,
        flow=case.flow,
        title=title(workflow, flow_def, shown) or case.code,
        status=case_status(variables),
        stages=stage_states(
            flow_def["stages"], variables, activities, repaired=repaired, imported=imported
        ),
        fields=shown,
        open_tasks=0,
        my_tasks=0,
        created_at=case.created_at,
        release_version=case.release_version,
        status_key=case.status_key,
        status_label=case.status_label,
        on_hold=_held(variables),
    )

    def controlled(kind: case_controls.Control) -> bool:
        return case_controls.may(
            workflow,
            case.flow,
            kind,
            user_id=user_id,
            initiator=creator.created_by,
            memberships=me.levels,
            roles=me.roles,
        )

    seen = {t.id: t for t in mine}
    if any(n >= 2 for n in me.levels.values()):
        for t in await tasks.list_tasks(ctx, user_id, "team", case=code):
            seen.setdefault(t.id, t)
        # a step assigned to one person (from a field, #171) has no candidate group, so the team
        # list misses it: its stage's level 2 still sees it here, and may reassign it (#186)
        lead = {d for d, n in me.levels.items() if n >= 2}
        assigned = tasks.assignee_fields(flow_def)  # none: the team list has every step
        found = (
            await ctx.operaton.all_tasks({"processInstanceBusinessKey": code}) if assigned else []
        )
        for item, _, stage in await tasks._items(ctx, found, None):
            if stage is not None and stage["department"] in lead:
                seen.setdefault(item.id, item)
    mine_ids = {t.id for t in mine}
    open_tasks = [
        OpenTask(
            t.id,
            t.name,
            t.stage,
            _assignee_shown(flow_def, t, hidden),
            t.id in mine_ids,
            # form keys are `zm:<task id>` (the compiler's)
            reassign.may_reassign(
                workflow, flow_def, (t.form_key or "").removeprefix("zm:"), me.levels, me.roles
            )
            and _assigned_from(flow_def, t) not in hidden,
            t.item,
            row.status == "open"
            and not row.on_hold
            and bool(flow_def.get("escalate_to"))
            and (t.form_key or "") != f"zm:{ESCALATION_TASK}",
        )
        for t in seen.values()
    ]
    row.open_tasks = (await _task_counts(ctx, [code])).get(code, 0)  # as in the list: all of them
    row.my_tasks = len(mine_ids)

    return CaseDetail(
        row=row,
        can_repair=repair.may_repair(workflow, case.flow, me.levels),
        started_from=started_from,
        linked=linked,
        started_automatically=auto,
        can_correct=corrections.may_correct(workflow, case.flow, me.levels, me.roles, bool(admin)),
        can_withdraw=row.status == "open" and controlled("withdraw"),
        withdraw_reason_required=bool(
            (case_controls.control_of(workflow, case.flow, "withdraw") or {}).get("reason_required")
        ),
        can_hold=row.status == "open" and controlled("hold"),
        receivable=hooks.receivable(workflow, case.flow, me.levels, bool(admin))
        if row.status == "open"
        else [],
        sections=sections(
            # `newly` also when `now` is the case's own release: a field the active release hides is
            # dropped from the layout, not drawn blank
            tasks.visible_form(now.forms[key], me.levels, newly),
            shown,
            now.workflow.get("fields", {}),
            workflow.get("fields", {}),
            release_properties(forms),
        )
        if start
        else [],
        open_tasks=open_tasks,
        history=[
            Decision(
                task=d.task_def_key,
                task_name=task_name(workflow, d.task_def_key),
                by=d.submitted_by,
                by_name=d.name,
                outcome=d.outcome,
                comment=d.comment,
                at=d.updated_at,
                outcome_label=approvals.outcome_label(workflow, d.task_def_key, d.outcome),
                reason=d.reason,
                reason_label=approvals.reason_label(workflow, d.task_def_key, d.reason),
            )
            for d in decisions
        ],
        events=events(
            Event("created", case.created_at, by=creator.created_by, by_name=creator.name),
            activities,
            [
                Event(
                    "submitted",
                    d.created_at,  # when the user sent it; Operaton took it right after
                    stage=(tasks.stage_of(workflow, d.task_def_key) or {}).get("key"),
                    task=d.task_def_key,
                    task_name=task_name(workflow, d.task_def_key),
                    by=d.submitted_by,
                    by_name=d.name,
                    connector=d.outcome if d.form_key.startswith("integration:") else None,
                )
                for d in decisions
            ]
            + breaches
            + [
                # who held the step and who holds it is the person field's value: only for a
                # user who may see that field (the timeline carries no hidden value)
                Event(
                    "reassigned",
                    m.at,
                    stage=(tasks.stage_of(workflow, m.task_def_key) or {}).get("key"),
                    task=m.task_def_key,
                    task_name=task_name(workflow, m.task_def_key),
                    by=m.by_user,
                    by_name=m.by_name,
                    reason=m.reason,
                    from_name=None if m.field in hidden else m.from_name,
                    to_name=None if m.field in hidden else m.to_name,
                )
                for m in moves
            ]
            + [
                Event(
                    {"withdraw": "withdrawn", "hold": "held", "resume": "resumed"}[c.action],
                    c.at,
                    by=c.by_user,
                    by_name=c.by_name,
                    reason=c.reason,
                )
                for c in controls
            ]
            + [
                Event(
                    "escalated",
                    e.at,
                    stage=e.stage,
                    task=e.task_def_key,
                    task_name=task_name(workflow, e.task_def_key),
                    by=e.by_user,
                    by_name=e.by_name,
                    reason=e.reason,
                    to_name=e.target_label,
                )
                for e in escalations
            ]
            + [
                Event(
                    "broadcast",
                    b.at,
                    stage=b.stage,
                    by=b.by_user,
                    by_name=b.by_name or ("Owner" if b.by_kind == "owner" else None),
                    label=b.label,
                )
                for b in broadcasts
            ]
            + [
                Event(
                    "repaired",
                    r.at,
                    stage=r.stage,
                    by=r.by_user,
                    by_name=r.by_name or ("Owner" if r.by_kind == "owner" else None),
                    action=r.action,
                    reason=r.reason,
                )
                for r in repairs
            ]
            + [
                # the old and new value only for a user who may see the field
                Event(
                    "corrected",
                    c.at,
                    by=c.by_user,
                    by_name=c.by_name or ("Owner" if c.by_kind == "owner" else None),
                    reason=c.reason,
                    field=c.field,
                    label=tasks.field_labels(workflow, [c.field])[c.field],
                    old=None if c.field in hidden else c.old,
                    new=None if c.field in hidden else c.new,
                )
                for c in fixes
            ],
            repaired,
        ),
        starting=(
            await starting(ctx, case.process_instance_id, flow_def["stages"])
            if row.status == "open"
            else []
        ),
    )
