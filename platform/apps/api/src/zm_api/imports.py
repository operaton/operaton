"""Imports from a sheet (S3-59): a client's work in progress on day one. The client admin uploads an
`.xlsx` or `.csv` (`zm_api.sheets`) and imports one of:

- **sites** (`cases`): each row a case of a flow, placed at its real stage. Its ID column goes to
  `cases.imported_ref` (unique per flow: the same sheet again imports nothing new), its status
  maps to the stage(s) it is in, or to completed or closed, and stage date columns say when
  earlier stages finished;
- **people**: each row an invite, with its department, level, manager and region;
- **a data list's rows** (S3-56).

The import is a wizard: upload (the parsed rows are kept on `app.imports`), map columns and
statuses, a dry run that writes nothing and says per row what will happen, then the import, run
in batches (`POST .../run` until `done`) so a long sheet never runs in one request. A sites import
can be undone while none of its cases has had a step submitted since.

Placing a case at its stage: the main process starts before each current stage's call activity
(`startInstructions`), with `m_<stage>` = done for every finished stage and one token on each
join downstream per finished predecessor, so a join waits for only the branches still running
(`stage_tokens`). A completed or closed case starts at its end event and ends at once.
"""

import base64
import binascii
import logging
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from zm_api import lists, people, releases, sheets, tasks
from zm_api.auth import Membership
from zm_api.context import ClientContext, ClientCtx, UserId, client_context
from zm_api.errors import ApiError, Conflict, FormInvalid, NotFound, UnprocessableContent
from zm_api.releases import ReleaseRow

_log = logging.getLogger(__name__)

BATCH = 20
"""Rows a `run` call imports."""
MAX_ERRORS = 200
"""Failed rows' messages an import keeps."""
FIELD_TYPES = {"text", "textarea", "number", "currency", "percent", "date", "select", "yes_no"}
"""The field types a sheet column can fill; others (people, documents, lists) are left out."""
PEOPLE_FIELDS = {
    "name": "Name",
    "email": "Email",
    "department": "Department",
    "level": "Level",
    "manager_email": "Manager email",
    "region": "Region",
}

Kind = Literal["cases", "people", "list"]
Outcome = Literal["open", "completed", "closed"]


# --- models --------------------------------------------------------------------------------------


class SheetIn(BaseModel):
    kind: Kind
    target: str | None = None
    """The flow's key (`cases`) or the list's (`list`); none for people."""
    file_name: str = Field(min_length=1, max_length=200)
    content: str = Field(max_length=(sheets.MAX_BYTES * 4) // 3 + 4)
    """The file, base64."""


class ImportField(BaseModel):
    key: str
    label: str
    type: str
    required: bool = False


class ImportStage(BaseModel):
    key: str
    name: str


class StatusMap(BaseModel):
    outcome: Outcome = "open"
    stages: list[str] = []
    """`open`: the stage(s) the case is in (several for parallel work); `closed`: the one stage
    it was closed in; `completed`: none."""


class StageDates(BaseModel):
    started: str | None = None
    """The column with the date the stage started, if the sheet has one."""
    ended: str | None = None
    """The column with the date it finished: "LOI date" for BD."""


class ImportMapping(BaseModel):
    columns: dict[str, str] = {}
    """Sheet header → field key (people: name, email, ...; a list: its column keys)."""
    id_column: str | None = None
    """Sites: the column with each row's ID in the sheet."""
    status_column: str | None = None
    statuses: dict[str, StatusMap] = {}
    """Sites: each status value as the sheet writes it → where the case is."""
    dates: dict[str, StageDates] = {}
    """Sites: stage key → its date columns."""


class ImportOut(BaseModel):
    id: UUID
    kind: Kind
    target: str | None
    file_name: str
    status: str
    total: int
    imported: int
    skipped: int
    failed: int
    headers: list[str]
    sample: list[dict[str, str]]
    """The first rows as text, for the mapping step."""
    values: dict[str, list[str]]
    """Each column's distinct values (up to 50), for mapping statuses."""
    fields: list[ImportField]
    stages: list[ImportStage]
    mapping: ImportMapping
    """The saved mapping of this kind and target, or one suggested from the headers."""
    created_at: datetime


class ImportSummary(BaseModel):
    id: UUID
    kind: Kind
    target: str | None
    file_name: str
    status: str
    total: int
    imported: int
    skipped: int
    failed: int
    created_at: datetime


class RowPlan(BaseModel):
    row: int
    """The row's number in the sheet (the header is row 1)."""
    ref: str | None = None
    """Its ID (sites) or email (people)."""
    action: Literal["import", "skip", "refuse"]
    outcome: Outcome | None = None
    stages: list[str] = []
    errors: list[str] = []


class DryRunOut(BaseModel):
    rows: list[RowPlan]
    ready: int
    skipped: int
    refused: int
    warnings: list[str]


class ProgressOut(BaseModel):
    status: str
    total: int
    position: int
    imported: int
    skipped: int
    failed: int
    errors: list[str]
    done: bool


# --- planning (pure) -----------------------------------------------------------------------------


@dataclass
class Planned:
    plan: RowPlan
    values: dict[str, Any] = field(default_factory=dict)
    done: list[str] = field(default_factory=list)
    """Sites: the stages finished before the case came in."""
    before: list[str] = field(default_factory=list)
    """Sites: the activities the instance starts before."""
    dates: dict[str, tuple[date | None, date | None]] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


def _after(stages: list[Mapping[str, Any]], key: str) -> set[str]:
    found: set[str] = set()
    todo = [key]
    while todo:
        k = todo.pop()
        for s in stages:
            if k in s.get("after", []) and s["key"] not in found:
                found.add(s["key"])
                todo.append(s["key"])
    return found


def stage_tokens(
    stages: list[Mapping[str, Any]], current: Iterable[str]
) -> tuple[list[str], list[str]]:
    """Where a case in `current` starts: the activities to start before, and the stages done.

    Done = every stage that isn't current and isn't downstream of a current one. Each current
    stage starts before its call activity. A join (`join_<k>`, or `join_end` over several last
    stages) downstream of a current stage waits for a token per incoming flow: it gets one now
    for each done predecessor, so a site in Legal whose Finance is done reaches Design when Legal
    ends (ParallelGatewayActivityBehavior.java:77-85). Shared with S3-49's "move to stage"."""
    now = list(dict.fromkeys(current))
    later: set[str] = set()
    for k in now:
        later |= _after(stages, k)
    done = [s["key"] for s in stages if s["key"] not in now and s["key"] not in later]
    before = [f"call_{k}" for k in now]
    for s in stages:
        preds = list(s.get("after", []))
        if len(preds) > 1 and s["key"] in later:
            before += [f"join_{s['key']}" for p in preds if p in done]
    sinks = [s["key"] for s in stages if not any(s["key"] in o.get("after", []) for o in stages)]
    if len(sinks) > 1 and any(k in now or k in later for k in sinks):
        before += ["join_end" for k in sinks if k in done]
    return before, done


def case_fields(workflow: Mapping[str, Any]) -> list[ImportField]:
    return [
        ImportField(key=k, label=f.get("label", k), type=f["type"], required=False)
        for k, f in workflow.get("fields", {}).items()
        if f.get("type") in FIELD_TYPES
    ]


def flow_stages(workflow: Mapping[str, Any], flow_key: str) -> list[dict[str, Any]]:
    """The flow's own stages (a sub-flow use as one stage), as its main process runs them."""
    flow = next((f for f in workflow.get("flows", []) if f["key"] == flow_key), None)
    if flow is None:
        raise NotFound("No such flow")
    return [
        {"key": s["key"], "name": s.get("name", s["key"]), "after": s.get("after", [])}
        for s in flow["stages"]
    ]


def _guess(headers: list[str], names: Iterable[str]) -> str | None:
    best = max(
        ((max(sheets.similarity(h, n, n) for n in names), h) for h in headers),
        default=(0.0, None),
        key=lambda p: p[0],
    )
    return best[1] if best[0] >= 0.75 else None


def suggest_cases(workflow: Mapping[str, Any], headers: list[str]) -> ImportMapping:
    """A first mapping of a sites sheet: columns by header similarity, the ID and status
    columns by name. Also the agent's `propose_import_mapping`; it never imports."""
    id_column = _guess(headers, ["id", "site id", "code", "ref", "reference"])
    status_column = _guess(headers, ["status", "stage", "state"])
    rest = [h for h in headers if h not in (id_column, status_column)]
    fields = {f.key: f.label for f in case_fields(workflow)}
    return ImportMapping(
        columns=sheets.suggest(rest, fields), id_column=id_column, status_column=status_column
    )


def _option(f: Mapping[str, Any], v: str) -> str | None:
    options = f.get("options")
    if not options:
        return v
    for o in options:
        oid = o["id"] if isinstance(o, dict) else str(o)
        label = o.get("label", oid) if isinstance(o, dict) else oid
        if v.strip().lower() in (oid.lower(), str(label).lower()):
            return oid
    return None


def _value(f: Mapping[str, Any], cell: sheets.Cell) -> tuple[Any, str | None]:
    kind = f["type"]
    if kind == "select":
        found = _option(f, sheets.as_text(cell)) if cell is not None else None
        if cell is not None and found is None:
            return None, f"{sheets.as_text(cell)!r} isn't an option of {f.get('label')}"
        return found, None
    return sheets.convert("number" if kind == "percent" else kind, cell)


def _mapping_errors(mapping: ImportMapping, headers: list[str], stages: list[str]) -> list[str]:
    errors = [f"No column {h!r} in the sheet" for h in mapping.columns if h not in headers]
    if mapping.id_column is None:
        errors.append("Pick the column with each site's ID")
    if mapping.status_column is None:
        errors.append("Pick the column with each site's status")
    for col in (mapping.id_column, mapping.status_column):
        if col is not None and col not in headers:
            errors.append(f"No column {col!r} in the sheet")
    for value, m in mapping.statuses.items():
        unknown = [k for k in m.stages if k not in stages]
        if unknown:
            errors.append(f"Status {value!r}: no stage {', '.join(unknown)} in this flow")
        elif m.outcome == "open" and not m.stages:
            errors.append(f"Status {value!r}: pick the stage(s) it is in")
        elif m.outcome == "closed" and len(m.stages) != 1:
            errors.append(f"Status {value!r}: pick the one stage it was closed in")
    for k, d in mapping.dates.items():
        if k not in stages:
            errors.append(f"Dates: no stage {k} in this flow")
        for col in (d.started, d.ended):
            if col is not None and col not in headers:
                errors.append(f"No column {col!r} in the sheet")
    return errors


def _closed_done(stages: list[Mapping[str, Any]], closed_in: str) -> list[str]:
    later = _after(stages, closed_in)
    return [s["key"] for s in stages if s["key"] != closed_in and s["key"] not in later]


def plan_cases(
    workflow: Mapping[str, Any],
    flow_key: str,
    mapping: ImportMapping,
    headers: list[str],
    rows: list[Mapping[str, sheets.Cell]],
    existing: set[str],
) -> list[Planned]:
    """What each row becomes; nothing is written. `existing`: the flow's imported refs."""
    stages = flow_stages(workflow, flow_key)
    keys = [s["key"] for s in stages]
    if errors := _mapping_errors(mapping, headers, keys):
        raise UnprocessableContent(errors[0])
    defs = workflow.get("fields", {})
    seen: dict[str, int] = {}
    out = []
    for i, row in enumerate(rows):
        n = i + 2
        ref = sheets.as_text(row.get(mapping.id_column or "")) or None
        p = Planned(RowPlan(row=n, ref=ref, action="import"))
        out.append(p)
        if ref is None:
            p.plan.errors.append("No ID")
        elif ref in seen:
            p.plan.errors.append(f"The ID {ref} is also on row {seen[ref]}")
        else:
            seen[ref] = n
        for header, key in mapping.columns.items():
            if key not in defs:
                p.plan.errors.append(f"{header}: no field {key}")
                continue
            value, problem = _value(defs[key], row.get(header))
            if problem:
                p.plan.errors.append(f"{header}: {problem}")
            elif value is not None:
                p.values[key] = value
        status = sheets.as_text(row.get(mapping.status_column or ""))
        where = mapping.statuses.get(status)
        if not status:
            p.plan.errors.append("No status")
        elif where is None:
            p.plan.errors.append(f"The status {status!r} isn't mapped to a stage")
        else:
            p.plan.outcome = where.outcome
            if where.outcome == "open":
                p.plan.stages = list(where.stages)
                p.before, p.done = stage_tokens(stages, where.stages)
            elif where.outcome == "closed":
                p.plan.stages = list(where.stages)
                p.done = _closed_done(stages, where.stages[0])
                p.before = [f"closed_{where.stages[0]}_end"]
            else:
                p.done = list(keys)
                p.before = ["completed_end"]
        for k, d in mapping.dates.items():
            got: list[date | None] = []
            for col in (d.started, d.ended):
                cell = row.get(col) if col else None
                found = sheets.as_date(cell)
                if cell is not None and found is None:
                    p.plan.errors.append(f"{col}: {sheets.as_text(cell)!r} isn't a date")
                got.append(found)
            if k in p.done and any(got):
                p.dates[k] = (got[0], got[1])
        if p.plan.errors:
            p.plan.action = "refuse"
        elif ref in existing:
            p.plan.action = "skip"
            p.plan.errors.append("Imported before")
    return out


def rule_warnings(
    planned: list[Planned], rule_fields: Iterable[str], labels: Mapping[str, str]
) -> list[str]:
    """ "12 rows lack Monthly rent, which a rule uses": a rule over a blank value won't hold."""
    ready = [p for p in planned if p.plan.action == "import"]
    out = []
    for f in sorted(set(rule_fields)):
        lacking = sum(1 for p in ready if f not in p.values)
        if lacking:
            rows = "1 row lacks" if lacking == 1 else f"{lacking} rows lack"
            out.append(f"{rows} {labels.get(f, f)}, which a rule uses")
    return out


def _level(dept: Any, cell: sheets.Cell) -> Any:
    n = sheets.number(cell)
    for lv in dept.levels:
        if lv.n == n or sheets.as_text(cell).strip().lower() == lv.name.lower():
            return lv
    return None


def plan_people(
    departments: list[Any],
    regions: list[Any],
    mapping: ImportMapping,
    rows: list[Mapping[str, sheets.Cell]],
    existing: Mapping[str, UUID],
) -> list[Planned]:
    """Each row an invite. `existing`: everyone's id by lower-cased email. A region column is
    read only when the client has regions (issue 256); otherwise it is ignored."""
    col = {v: k for k, v in mapping.columns.items()}
    by_dept = {d.key.lower(): d for d in departments} | {d.name.lower(): d for d in departments}
    by_region = {r.key.lower(): r for r in regions} | {r.name.lower(): r for r in regions}
    emails = {
        sheets.as_text(r.get(col.get("email", ""))).lower(): i + 2 for i, r in enumerate(rows)
    }
    seen: dict[str, int] = {}
    out = []
    for i, row in enumerate(rows):
        n = i + 2

        def cell(k: str, row: Mapping[str, sheets.Cell] = row) -> sheets.Cell:
            return row.get(col[k]) if k in col else None

        email = sheets.as_text(cell("email")).strip().lower()
        name = sheets.as_text(cell("name")).strip()
        p = Planned(RowPlan(row=n, ref=email or None, action="import"))
        out.append(p)
        errors = p.plan.errors
        if "@" not in email:
            errors.append("No email" if not email else f"{email!r} isn't an email")
        elif email in seen:
            errors.append(f"{email} is also on row {seen[email]}")
        else:
            seen[email] = n
        if not name:
            errors.append("No name")
        dept_cell = cell("department")
        if dept_cell is not None:
            dept = by_dept.get(sheets.as_text(dept_cell).strip().lower())
            level = _level(dept, cell("level")) if dept else None
            if dept is None:
                errors.append(f"No department {sheets.as_text(dept_cell)!r}")
            elif level is None:
                errors.append(f"{dept.name} has no level {sheets.as_text(cell('level'))!r}")
            else:
                region = None
                if regions and (rc := cell("region")) is not None:
                    found = by_region.get(sheets.as_text(rc).strip().lower())
                    if found is None:
                        errors.append(f"No region {sheets.as_text(rc)!r}")
                    else:
                        region = found.key
                p.values["membership"] = Membership(
                    department=dept.key, level=level.n, scope=level.scope, region=region
                )
        manager = sheets.as_text(cell("manager_email")).strip().lower()
        if manager:
            if manager == email:
                errors.append(people.NOT_OWN_MANAGER)
            elif manager not in existing and manager not in emails:
                errors.append(f"No one with the email {manager}")
            else:
                p.values["manager"] = manager
        p.values |= {"email": email, "name": name}
        if errors:
            p.plan.action = "refuse"
        elif email in existing:
            p.plan.action = "skip"
            errors.append("Already here")
    return out


def plan_list(
    columns: list[Mapping[str, Any]],
    mapping: ImportMapping,
    rows: list[Mapping[str, sheets.Cell]],
    existing: set[str],
) -> list[Planned]:
    """Each row a list row. A row whose values an active row already has is skipped."""
    by_key = {c["key"]: c for c in columns}
    seen: dict[str, int] = {}
    out = []
    for i, row in enumerate(rows):
        n = i + 2
        p = Planned(RowPlan(row=n, action="import"))
        out.append(p)
        raw: dict[str, Any] = {}
        for header, key in mapping.columns.items():
            c = by_key.get(key)
            if c is None:
                p.plan.errors.append(f"{header}: no column {key} in this list")
                continue
            kind = c.get("type", "text")
            value, problem = sheets.convert(kind if kind != "user" else "text", row.get(header))
            if problem:
                p.plan.errors.append(f"{header}: {problem}")
            raw[key] = value
        if not p.plan.errors:
            try:
                p.values, label = lists.checked(columns, raw)
            except FormInvalid as e:
                p.plan.errors += [x.message for x in e.errors or []]
            else:
                p.plan.ref = label
                if label in seen:
                    p.plan.errors.append(f"The same as row {seen[label]}")
                seen.setdefault(label, n)
        if p.plan.errors:
            p.plan.action = "refuse"
        elif p.plan.ref in existing:
            p.plan.action = "skip"
            p.plan.errors.append("Already in the list")
    return out


def summary(planned: list[Planned], warnings: list[str]) -> DryRunOut:
    counts = Counter(p.plan.action for p in planned)
    return DryRunOut(
        rows=[p.plan for p in planned],
        ready=counts["import"],
        skipped=counts["skip"],
        refused=counts["refuse"],
        warnings=warnings,
    )


# --- reads ---------------------------------------------------------------------------------------


@dataclass
class Batch:
    id: UUID
    kind: Kind
    target: str | None
    file_name: str
    headers: list[str]
    rows: list[dict[str, Any]]
    mapping: dict[str, Any] | None
    status: str
    total: int
    position: int
    imported: int
    skipped: int
    failed: int
    errors: list[str]
    created_at: datetime


_BATCH_COLUMNS = (
    "id, kind, target, file_name, headers, sheet_rows as rows, mapping, status, total, position,"
    " imported, skipped, failed, errors, created_at"
)


async def _batch(conn: AsyncConnection, import_id: UUID) -> Batch:
    row = (
        (
            await conn.execute(
                text(f"select {_BATCH_COLUMNS} from app.imports where id = :id"), {"id": import_id}
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise NotFound("No such import")
    return Batch(**row)


async def _release(conn: AsyncConnection) -> ReleaseRow:
    release = await releases.active_release(conn)
    if release is None:
        raise Conflict("Nothing has been published for this workspace yet")
    return release


async def _existing(conn: AsyncConnection, kind: Kind, target: str | None) -> Any:
    if kind == "cases":
        found = await conn.execute(
            text("select imported_ref from app.cases where flow_key = :f and imported_ref <> ''"),
            {"f": target},
        )
        return set(found.scalars())
    if kind == "people":
        found = await conn.execute(text("select lower(email), id from app.users"))
        return dict(found.tuples().all())
    found = await conn.execute(
        text("select label from app.list_rows where list_key = :k and active"), {"k": target}
    )
    return set(found.scalars())


def _targets(release: ReleaseRow, kind: Kind, target: str | None) -> list[ImportField]:
    wf = release.workflow
    if kind == "cases":
        if not any(f["key"] == target for f in wf.get("flows", [])):
            raise NotFound("No such flow")
        return case_fields(wf)
    if kind == "people":
        return [
            ImportField(key=k, label=v, type="text", required=k in {"name", "email"})
            for k, v in PEOPLE_FIELDS.items()
            if k != "region" or wf["org"].get("regions")
        ]
    found = next((x for x in wf.get("lists", []) if x["key"] == target), None)
    if found is None:
        raise NotFound("No such list")
    return [
        ImportField(key=c["key"], label=c["label"], type=c.get("type", "text"))
        for c in found["columns"]
    ]


async def plan(
    conn: AsyncConnection, batch: Batch, mapping: ImportMapping
) -> tuple[list[Planned], list[str], ReleaseRow]:
    """The batch's rows planned with `mapping`, the dry run's warnings, and the release."""
    release = await _release(conn)
    existing = await _existing(conn, batch.kind, batch.target)
    wf = release.workflow
    warnings: list[str] = []
    if batch.kind == "cases":
        planned = plan_cases(wf, str(batch.target), mapping, batch.headers, batch.rows, existing)
        rule = {n for names in release.routing_vars.values() for n in names if n in wf["fields"]}
        labels = {k: f.get("label", k) for k, f in wf["fields"].items()}
        warnings = rule_warnings(planned, rule, labels)
    elif batch.kind == "people":
        planned = plan_people(
            await people.departments(conn),
            await people.regions_of_release(conn),
            mapping,
            batch.rows,
            existing,
        )
    else:
        columns = next(x for x in wf.get("lists", []) if x["key"] == batch.target)["columns"]
        planned = plan_list(columns, mapping, batch.rows, existing)
    return planned, warnings, release


# --- writes --------------------------------------------------------------------------------------


def _at(d: date | None) -> datetime | None:
    return None if d is None else datetime(d.year, d.month, d.day, tzinfo=UTC)


async def start_imported(
    ctx: ClientContext,
    release: ReleaseRow,
    flow_key: str,
    importer: tasks.Person,
    p: Planned,
    import_id: UUID,
) -> str:
    """Start the row's case at its stage, record it; its new code."""
    flow = tasks._flow(release.workflow, flow_key)
    assert flow is not None  # planned against this release
    names = tasks.flow_routing_names(release.routing_vars, flow)
    stage_names = {
        s["key"]: s.get("name", s["key"]) for s in flow_stages(release.workflow, flow_key)
    }
    engine_values: dict[str, Any] = {
        **dict.fromkeys(names),
        **tasks.routing_values(
            names,
            p.values,
            encode=tasks.encodes_lists(release.workflow),
            counts=tasks.count_names(release.workflow),
        ),
        **{f"m_{k}": "done" for k in p.done},
        "initiator": str(importer.id),
        "initiator_groups": tasks.initiator_groups(importer.groups),
    }
    if p.plan.outcome == "open":
        engine_values["case_status"] = "open"
        engine_values["stage"] = ", ".join(stage_names[k] for k in p.plan.stages)
    pattern = flow["case_code"]["pattern"]
    code = tasks.case_code(pattern, await tasks._next_seq(ctx, tasks.counter_key(pattern)))
    definition = await ctx.operaton.definition_in(
        release.deployment_id, release.process_keys[flow_key]
    )
    instance = await ctx.operaton.start(
        definition["id"], business_key=code, values=engine_values, before=p.before
    )
    try:
        async with ctx.db.begin() as conn:
            case_id = (
                await conn.execute(
                    text(
                        "insert into app.cases (flow_key, code, release_version,"
                        " process_instance_id, created_by, imported_ref, import_id)"
                        " values (:f, :c, :r, :p, :u, :ref, :i) returning id"
                    ),
                    {
                        "f": flow_key,
                        "c": code,
                        "r": release.version,
                        "p": instance["id"],
                        "u": importer.id,
                        "ref": p.plan.ref,
                        "i": import_id,
                    },
                )
            ).scalar_one()
            if p.values:
                await conn.execute(
                    text(
                        "insert into app.case_values (case_id, field, value, release_version,"
                        " import_id) values (:c, :f, :v, :r, :i)"
                    ).bindparams(bindparam("v", type_=JSONB)),
                    [
                        {"c": case_id, "f": k, "v": v, "r": release.version, "i": import_id}
                        for k, v in p.values.items()
                    ],
                )
            if p.done:
                await conn.execute(
                    text(
                        "insert into app.case_stage_imports (case_id, stage, started_at, ended_at)"
                        " values (:c, :s, :a, :b)"
                    ),
                    [
                        {
                            "c": case_id,
                            "s": k,
                            "a": _at(p.dates.get(k, (None, None))[0]),
                            "b": _at(p.dates.get(k, (None, None))[1]),
                        }
                        for k in p.done
                    ],
                )
    except Exception:
        await _remove_instance(ctx, instance["id"])
        raise
    return code


async def _remove_instance(ctx: ClientContext, instance_id: str) -> None:
    """The instance gone: running or ended, and its history."""
    try:
        await ctx.operaton.delete_process_instance(instance_id)
    except NotFound:
        pass  # ended already: only its history is left
    try:
        await ctx.operaton.delete_history_instance(instance_id)
    except NotFound:
        pass


async def _invite(ctx: ClientContext, p: Planned) -> UUID:
    m: Membership | None = p.values.get("membership")
    out = await people.invite(
        ctx,
        people.UserIn(email=p.values["email"], name=p.values["name"], memberships=[m] if m else []),
    )
    return out.id


async def _managers(ctx: ClientContext, done: list[Planned]) -> list[str]:
    """Set the managers of the people just invited, once everyone in the batch exists."""
    errors = []
    async with ctx.db.connect() as conn:
        ids = await _existing(conn, "people", None)
    for p in done:
        manager = p.values.get("manager")
        if manager is None:
            continue
        try:
            async with ctx.db.begin() as conn:
                await people._set_manager(conn, ids[p.values["email"]], ids.get(manager))
        except ApiError as e:
            errors.append(f"Row {p.plan.row}: manager: {e.detail}")
    return errors


async def run_batch(ctx: ClientContext, uid: UUID, batch: Batch) -> ProgressOut:
    """Import the next BATCH rows."""
    if batch.mapping is None:
        raise Conflict("Run a dry run first")
    async with ctx.db.connect() as conn:
        planned, _, release = await plan(conn, batch, ImportMapping(**batch.mapping))
        importer = await tasks.person(conn, uid)
    upto = min(batch.position + BATCH, batch.total)
    imported = skipped = failed = 0
    errors: list[str] = []
    for p in planned[batch.position : upto]:
        if p.plan.action != "import":
            if p.plan.action == "skip":
                skipped += 1
            else:
                failed += 1
                errors.append(f"Row {p.plan.row}: {'; '.join(p.plan.errors)}")
            continue
        try:
            if batch.kind == "cases":
                await start_imported(ctx, release, str(batch.target), importer, p, batch.id)
            elif batch.kind == "people":
                await _invite(ctx, p)
            else:
                async with ctx.db.begin() as conn:
                    await conn.execute(
                        text(
                            'insert into app.list_rows (list_key, "values", label, updated_by,'
                            " import_id) values (:k, :v, :l, :u, :i)"
                        ).bindparams(bindparam("v", type_=JSONB)),
                        {
                            "k": batch.target,
                            "v": p.values,
                            "l": p.plan.ref,
                            "u": uid,
                            "i": batch.id,
                        },
                    )
            imported += 1
        except IntegrityError:  # imported meanwhile (two runs at once)
            skipped += 1
        except ApiError as e:
            failed += 1
            errors.append(f"Row {p.plan.row}: {e.detail}")
    if batch.kind == "people" and upto == batch.total:
        # managers once every row is in, so a manager later in the sheet exists
        errors += await _managers(ctx, [p for p in planned if p.plan.action != "refuse"])
    done = upto >= batch.total
    async with ctx.db.begin() as conn:
        row = (
            await conn.execute(
                text(
                    "update app.imports set position = :pos, imported = imported + :i,"
                    " skipped = skipped + :s, failed = failed + :f,"
                    " errors = (errors || cast(:e as jsonb)),"
                    " status = :st, finished_at = case when :d then now() end"
                    " where id = :id returning imported, skipped, failed, errors"
                ).bindparams(bindparam("e", type_=JSONB)),
                {
                    "pos": upto,
                    "i": imported,
                    "s": skipped,
                    "f": failed,
                    "e": errors,
                    "st": "done" if done else "running",
                    "d": done,
                    "id": batch.id,
                },
            )
        ).one()
    return ProgressOut(
        status="done" if done else "running",
        total=batch.total,
        position=upto,
        imported=row.imported,
        skipped=row.skipped,
        failed=row.failed,
        errors=list(row.errors)[-MAX_ERRORS:],
        done=done,
    )


async def undo(ctx: ClientContext, batch: Batch) -> int:
    """Remove a sites import's cases, their values, files and process instances; a list import's
    rows are deactivated (a case may have picked one). 409 once a case has had work."""
    if batch.kind == "people":
        raise Conflict("People can't be un-invited in a batch: deactivate them on the People page")
    if batch.status == "undone":
        return 0
    if batch.kind == "list":
        async with ctx.db.begin() as conn:
            gone = await conn.execute(
                text(
                    "update app.list_rows set active = false, updated_at = now()"
                    " where import_id = :i and active"
                ),
                {"i": batch.id},
            )
            await _undone(conn, batch.id)
        return gone.rowcount
    async with ctx.db.connect() as conn:
        cases = (
            await conn.execute(
                text("select id, process_instance_id from app.cases where import_id = :i"),
                {"i": batch.id},
            )
        ).all()
        worked = (
            await conn.execute(
                text("select count(distinct case_id) from app.submissions where case_id = any(:c)"),
                {"c": [c.id for c in cases]},
            )
        ).scalar_one()
    if worked:
        raise Conflict(f"{worked} of its cases have had steps done since: it can't be undone")
    for c in cases:
        await _remove_instance(ctx, c.process_instance_id)
    async with ctx.db.begin() as conn:
        await conn.execute(text("delete from app.cases where import_id = :i"), {"i": batch.id})
        await _undone(conn, batch.id)
    return len(cases)


async def _undone(conn: AsyncConnection, import_id: UUID) -> None:
    await conn.execute(
        text("update app.imports set status = 'undone', finished_at = now() where id = :i"),
        {"i": import_id},
    )


# --- routes --------------------------------------------------------------------------------------

routes = APIRouter(
    prefix="/app/admin/imports",
    tags=["app"],
    dependencies=[Depends(client_context), Depends(people.client_admin)],
)


def _out(batch: Batch, release: ReleaseRow, mapping: ImportMapping) -> ImportOut:
    stages = (
        [
            ImportStage(key=s["key"], name=s["name"])
            for s in flow_stages(release.workflow, str(batch.target))
        ]
        if batch.kind == "cases"
        else []
    )
    return ImportOut(
        **{k: getattr(batch, k) for k in ImportSummary.model_fields},
        headers=batch.headers,
        sample=[{h: sheets.as_text(r.get(h)) for h in batch.headers} for r in batch.rows[:5]],
        values={h: sheets.distinct(batch.rows, h) for h in batch.headers},
        fields=_targets(release, batch.kind, batch.target),
        stages=stages,
        mapping=mapping,
    )


def _suggested(
    release: ReleaseRow, kind: Kind, headers: list[str], targets: list[ImportField]
) -> ImportMapping:
    if kind == "cases":
        return suggest_cases(release.workflow, headers)
    return ImportMapping(columns=sheets.suggest(headers, {f.key: f.label for f in targets}))


def _kept(saved: Mapping[str, Any], headers: list[str]) -> ImportMapping:
    """A saved mapping, without the columns this sheet lacks."""
    m = ImportMapping(**saved)
    m.columns = {h: k for h, k in m.columns.items() if h in headers}
    if m.id_column not in headers:
        m.id_column = None
    if m.status_column not in headers:
        m.status_column = None
    return m


@routes.get("")
async def list_imports(ctx: ClientCtx) -> list[ImportSummary]:
    """The 50 latest imports."""
    async with ctx.db.connect() as conn:
        rows = await conn.execute(
            text(
                "select id, kind, target, file_name, status, total, imported, skipped, failed,"
                " created_at from app.imports order by created_at desc limit 50"
            )
        )
        return [ImportSummary(**r) for r in rows.mappings()]


@routes.post("", status_code=201)
async def upload(body: SheetIn, ctx: ClientCtx, uid: UserId) -> ImportOut:
    """Read the sheet and keep its rows for the dry run; nothing is imported yet. The mapping
    is the one saved for this kind and target, or one suggested from the headers."""
    try:
        data = base64.b64decode(body.content, validate=True)
        sheet = sheets.read(body.file_name, data)
    except (binascii.Error, sheets.SheetError) as e:
        message = str(e) if isinstance(e, sheets.SheetError) else "The file didn't arrive whole"
        raise UnprocessableContent(message) from e
    if not sheet.rows:
        raise UnprocessableContent("The sheet has a header row but no rows")
    target = None if body.kind == "people" else body.target
    async with ctx.db.begin() as conn:
        release = await _release(conn)
        targets = _targets(release, body.kind, target)
        saved = (
            await conn.execute(
                text("select mapping from app.import_mappings where kind = :k and target = :t"),
                {"k": body.kind, "t": target or ""},
            )
        ).scalar_one_or_none()
        mapping = (
            _kept(saved, sheet.headers)
            if saved
            else _suggested(release, body.kind, sheet.headers, targets)
        )
        import_id = (
            await conn.execute(
                text(
                    "insert into app.imports (kind, target, file_name, headers, sheet_rows, total,"
                    " created_by) values (:k, :t, :n, :h, :r, :total, :u) returning id"
                ).bindparams(bindparam("h", type_=JSONB), bindparam("r", type_=JSONB)),
                {
                    "k": body.kind,
                    "t": target,
                    "n": body.file_name,
                    "h": sheet.headers,
                    "r": [sheets.jsonable(r) for r in sheet.rows],
                    "total": len(sheet.rows),
                    "u": uid,
                },
            )
        ).scalar_one()
        batch = await _batch(conn, import_id)
    return _out(batch, release, mapping)


@routes.get("/{import_id}")
async def get_import(import_id: UUID, ctx: ClientCtx) -> ImportOut:
    async with ctx.db.connect() as conn:
        batch = await _batch(conn, import_id)
        release = await _release(conn)
    mapping = (
        ImportMapping(**batch.mapping)
        if batch.mapping
        else _suggested(
            release, batch.kind, batch.headers, _targets(release, batch.kind, batch.target)
        )
    )
    return _out(batch, release, mapping)


@routes.post("/{import_id}/dry-run")
async def dry_run(import_id: UUID, body: ImportMapping, ctx: ClientCtx, uid: UserId) -> DryRunOut:
    """What each row will become with this mapping, and its errors and warnings; nothing is
    written but the mapping, kept for the import and for the next sheet like it."""
    async with ctx.db.begin() as conn:
        batch = await _batch(conn, import_id)
        if batch.status not in ("ready", "running"):
            raise Conflict("This import has run")
        planned, warnings, _ = await plan(conn, batch, body)
        m = body.model_dump()
        await conn.execute(
            text("update app.imports set mapping = :m where id = :id").bindparams(
                bindparam("m", type_=JSONB)
            ),
            {"m": m, "id": import_id},
        )
        await conn.execute(
            text(
                "insert into app.import_mappings (kind, target, mapping, updated_by)"
                " values (:k, :t, :m, :u) on conflict (kind, target) do update"
                " set mapping = excluded.mapping, updated_by = :u, updated_at = now()"
            ).bindparams(bindparam("m", type_=JSONB)),
            {"k": batch.kind, "t": batch.target or "", "m": m, "u": uid},
        )
    return summary(planned, warnings)


@routes.post("/{import_id}/run")
async def run(import_id: UUID, ctx: ClientCtx, uid: UserId) -> ProgressOut:
    """Import the next rows (20) with the last dry run's mapping; call again until `done`. A row
    imported before is skipped, a refused one counted as failed with its reason."""
    async with ctx.db.begin() as lock:
        free = (
            await lock.execute(
                text("select pg_try_advisory_xact_lock(hashtext(:k))"),
                {"k": f"zm_import:{import_id}"},
            )
        ).scalar_one()
        if not free:
            raise Conflict("This import is running in another tab")
        batch = await _batch(lock, import_id)
        if batch.status in ("done", "undone"):
            raise Conflict("This import has run")
        return await run_batch(ctx, uid, batch)


@routes.post("/{import_id}/undo")
async def undo_import(import_id: UUID, ctx: ClientCtx) -> lists.Count:
    """Remove what the import made, while nothing has been done on it since."""
    async with ctx.db.connect() as conn:
        batch = await _batch(conn, import_id)
    return lists.Count(count=await undo(ctx, batch))
