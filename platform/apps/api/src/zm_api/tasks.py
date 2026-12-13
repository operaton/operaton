"""Cases and tasks (#26, S1-10): start a case of any flow, list and open tasks, submit them.

Who may do what comes from the user's memberships, read on every call, mapped to the level groups
the compiler put on the tasks (`<dept>__L<n>`). Only routing variables reach Operaton (D5); every
value a person enters is stored in the client's database, so a long text never meets Operaton's
4000-character `TEXT_` column.

A submission is recorded `pending` before Operaton is called, `completed` once Operaton took it and
`committed` once its values are written. `failed` means Operaton refused it (the task is still
open, nothing changed there). If the process dies between completing and committing, the worker's
reconciler (`reconcile`) finishes the submission from Operaton's history, without completing the
task a second time.
"""

import asyncio
import hashlib
import json
import logging
import re
from collections import Counter
from collections.abc import Collection, Container, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from dataclasses import field as dc_field
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection

from zm_api import approvals, lookups, releases
from zm_api.context import ClientContext
from zm_api.errors import (
    ApiError,
    Conflict,
    FieldError,
    Forbidden,
    FormInvalid,
    NotFound,
    ServiceUnavailable,
    Unauthorized,
    UnprocessableContent,
)
from zm_api.operaton import Json, OperatonError, time_of, time_or_none
from zm_api.releases import ReleaseRow
from zm_compiler import level_groups
from zm_schema import approvals as policy
from zm_schema import audience, flat_stages, formula, group_id, role_group, submission_errors
from zm_schema import forms as form_rules
from zm_schema.blocks import (
    blocks_in,
    count_var,
    for_each_count,
    for_each_items,
    stage_steps,
    steps_in,
    tasks_in,
)
from zm_schema.conditions import engine_value
from zm_schema.groups import region_group

_log = logging.getLogger("zm_api.tasks")

# Operaton keeps a String variable in TEXT_ varchar(4000) (activiti.postgres.create.engine.sql:222)
MAX_ENGINE_TEXT = 4000
_SEQ = re.compile(r"\{seq:([1-9])\}")
UNFINISHED = ("pending", "completed")


# --- who is asking -------------------------------------------------------------------------


@dataclass(frozen=True)
class Person:
    id: UUID
    levels: dict[str, int]
    """Department → the user's level in it."""
    roles: frozenset[str] = frozenset()
    """The `org.roles` keys the user holds."""
    regions: Mapping[str, str] = dc_field(default_factory=dict)
    """Department → the membership's region (issue 256, opt-in): empty unless regions are set."""

    @property
    def groups(self) -> set[str]:
        return (
            {group_id(d, n) for d, n in self.levels.items()}
            | {
                region_group(d, self.levels[d], r)
                for d, r in self.regions.items()
                if d in self.levels
            }
            | {role_group(r) for r in self.roles}
        )


async def person(conn: AsyncConnection, user_id: UUID) -> Person:
    """The signed-in user's levels and roles; 401 once they're deactivated or gone."""
    rows = (
        await conn.execute(
            text(
                "select u.status, m.department, m.level, m.region from app.users u"
                " left join app.memberships m on m.user_id = u.id where u.id = :id"
            ),
            {"id": user_id},
        )
    ).all()
    if not rows or rows[0].status != "active":
        raise Unauthorized()
    # the roles of everyone they cover today are theirs too (an out-of-office window, #232): read
    # here, so a role step reaches the cover with no role_holders row
    held = (
        await conn.execute(
            text(
                "select role from app.role_holders where user_id = :id or user_id in"
                " (select user_id from app.away where cover = :id"
                " and current_date between starts_on and ends_on)"
            ),
            {"id": user_id},
        )
    ).scalars()
    return Person(
        user_id,
        {r.department: r.level for r in rows if r.department is not None},
        frozenset(held.all()),
        {r.department: r.region for r in rows if r.department is not None and r.region},
    )


def initiator_up(
    workflow: Mapping[str, Any], flow: Mapping[str, Any], groups: Iterable[str]
) -> dict[str, str]:
    """`initiator_up_<n>`: the group n levels above the initiator, for each relative approver of
    the flow (#217). 422 when there's no such level for a step that will certainly run (see
    `policy.relative_ups`): the case would wait for nobody. One that may be skipped goes to the
    department's top level instead, and `barred_approvers` keeps the initiator, who may be in it,
    from approving their own case."""
    ups = policy.relative_ups(workflow, flow)
    if not ups:
        return {}
    sure = set(policy.relative_ups(workflow, flow, sure=True))
    key = policy.start_department(flow)
    found = [d for d in workflow["org"]["departments"] if d["key"] == key]
    out: dict[str, str] = {}
    for up in ups:
        try:
            if not found:
                raise ValueError("this flow's starters aren't in one department")
            out |= policy.initiator_ups(found[0], groups, [up])
        except ValueError as e:
            if up in sure or not found:
                raise UnprocessableContent(f"This case needs an approver above you: {e}") from None
            out[policy.up_var(up)] = policy.top_group(found[0])  # the initiator is barred (#217)
    return out


def manager_steps(flow: Mapping[str, Any]) -> dict[str, dict[int, bool]]:
    """Issue 256: whose managers the flow's `manager_of` approvers name (`initiator` or a user
    field), each `up` → whether a fallback covers a missing one (every such step has one)."""
    out: dict[str, dict[int, bool]] = {}
    for t in _flow_tasks(flow):
        for link in (t.get("approval") or {}).get("chain", []):
            a = policy.approver(link)
            if "manager_of" in a:
                ups = out.setdefault(str(a["manager_of"]), {})
                up = int(a.get("up") or 1)
                ups[up] = ups.get(up, True) and a.get("fallback") is not None
    return out


NO_MANAGER = "{name} has no manager set; ask your client admin"


async def managers(
    ctx: ClientContext, flow: Mapping[str, Any], who: str, person_id: UUID | str | None
) -> dict[str, str]:
    """Issue 256: `<who>_manager_<n>` → the user id of `person_id`'s manager n levels up, for
    each `up` the flow's `manager_of: who` steps name; `''` when there's none and a fallback
    takes the step; 422 "<name> has no manager set" when none does. Empty when the flow names
    no such step, so a flow without them starts and submits as before. A deactivated manager is
    no manager. Resolved now: a later change on People doesn't move the case's open tasks."""
    ups = manager_steps(flow).get(who)
    if not ups:
        return {}
    chain: list[tuple[str, str | None]] = []  # (name, their manager's id) going up
    async with ctx.db.connect() as conn:
        at = str(person_id) if person_id else None
        for _ in range(max(ups)):
            row = (
                (
                    await conn.execute(
                        text(
                            "select u.name, m.id::text as manager from app.users u left join"
                            " app.users m on m.id = u.reports_to and m.status = 'active'"
                            " where u.id::text = :id"
                        ),
                        {"id": at},
                    )
                )
                .mappings()
                .one_or_none()
                if at
                else None
            )
            if row is None:
                break
            chain.append((row["name"], row["manager"]))
            at = row["manager"]
            if at is None:
                break
    out: dict[str, str] = {}
    for up, covered in sorted(ups.items()):
        found = chain[up - 1][1] if len(chain) >= up else None
        if found is None and not covered:
            lacking = chain[-1][0] if chain else "This person"
            message = NO_MANAGER.format(name=lacking)
            path = "" if who == "initiator" else f"/{who}"
            raise UnprocessableContent(
                message, errors=[FieldError(path=path, message=message)] if path else None
            )
        out[policy.manager_var(who, up)] = found or ""
    return out


async def field_managers(
    ctx: ClientContext, flow: Mapping[str, Any], values: Mapping[str, Any]
) -> dict[str, str]:
    """Issue 256: the manager variables of every `manager_of` user field in `values`."""
    out: dict[str, str] = {}
    for who in manager_steps(flow):
        if who != "initiator" and values.get(who):
            out |= await managers(ctx, flow, who, values[who])
    return out


def initiator_groups(groups: Iterable[str]) -> str:
    """`,g1,g2,`: the compiled `initiator_at_least` rules test `contains(',<group>,')`."""
    return "," + ",".join(sorted(groups)) + ","


# --- the release's workflow (as published, plain JSON) -----------------------------------------


def _org_levels(workflow: Mapping[str, Any]) -> dict[str, list[int]]:
    return {d["key"]: sorted(lv["n"] for lv in d["levels"]) for d in workflow["org"]["departments"]}


def starter_groups(workflow: Mapping[str, Any], flow: Mapping[str, Any]) -> set[str]:
    """The groups that may start `flow`: the compiler's own `candidateStarterGroups` rule."""
    levels = _org_levels(workflow)
    out: set[str] = set()
    for p in flow["start"]["performers"]:
        if "department" in p:
            out |= set(level_groups(levels, p["department"], p["level"], p.get("or_above", False)))
        elif "role" in p:
            out.add(role_group(p["role"]))
    return out


def flat_flow(workflow: Mapping[str, Any], flow: Mapping[str, Any]) -> dict[str, Any]:
    """The flow with its stages flattened: each sub-flow use replaced by the sub-flow's stages,
    every stage carrying `via` and `via_name` (S3-54). The one view every reader walks."""
    return {**flow, "stages": flat_stages(workflow, flow)}


def flat_flows(workflow: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [flat_flow(workflow, f) for f in workflow.get("flows", [])]


def _flow(workflow: Mapping[str, Any], flow_key: str) -> dict[str, Any] | None:
    """The flow (stages flattened, see `flat_flow`), or None."""
    flow = next((f for f in workflow["flows"] if f["key"] == flow_key), None)
    return None if flow is None else flat_flow(workflow, flow)


def startable_flow(
    release: ReleaseRow, flow_key: str, groups: set[str], *, check_starter: bool = True
) -> dict[str, Any]:
    """The flow a user in `groups` may start on `release`: 404 when the release has no such flow
    or never deployed it, 403 when the groups aren't among its starter groups. `GET /app/ui`
    offers a start form by the same rule (#170). `check_starter=False`: a linked start (#223)."""
    flow = _flow(release.workflow, flow_key)
    if flow is None or flow_key not in release.process_keys:
        raise NotFound("No such flow")
    if check_starter and not starter_groups(release.workflow, flow) & groups:
        raise Forbidden("You can't start this flow")
    return flow


def _flow_tasks(flow: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
    """Every task of the flow; a start-case step (#223) has no performer and isn't one."""
    for stage in flow["stages"]:
        yield from tasks_in(stage_steps(stage))


def flow_routing_names(routing_vars: Mapping[str, list[str]], flow: Mapping[str, Any]) -> set[str]:
    """Every routing variable a step of `flow` passes to Operaton. A case starts with each of
    them set to null, so a rule reading one that no form has filled yet sees null instead of
    failing, and a later form that leaves it out doesn't overwrite it."""
    ids = {t["id"] for t in _flow_tasks(flow)}
    ids |= {
        i["id"]
        for st in flow["stages"]
        for i in steps_in(st["tasks"])
        if "start_case" in i or "integration" in i  # #245: a connector fills fields
    }
    # issue 244: a wait's event fills fields as a form would
    ids |= {
        f"event:{e}"
        for st in flow["stages"]
        for i in steps_in(st["tasks"])
        if (e := (i.get("wait") or {}).get("event"))
    }
    names: set[str] = set()
    for key, found in routing_vars.items():
        if key.split("__appr_", 1)[0] in ids:
            names |= set(found)
    return names


def assignee_fields(flow: Mapping[str, Any]) -> set[str]:
    """`user` fields that assign a later step (`performer: {from_field}`): a form that shows one
    must fill it, or that step would have nobody."""
    performers = {
        t["performer"][key]
        for t in _flow_tasks(flow)
        for key in ("from_field", "people_from_field")
        if key in t["performer"]
    }
    # and the approvers named by a field (#217), and issue 256's manager and region fields
    return (
        performers
        | {
            a[key]
            for t in _flow_tasks(flow)
            for link in (t.get("approval") or {}).get("chain", [])
            for key in ("from_field", "region_from")
            if key in (a := policy.approver(link))
        }
        | {who for who in manager_steps(flow) if who != "initiator"}
    )


SELF_APPROVER = "You can't approve your own task: pick someone else"


def refuse_naming_self(
    workflow: Mapping[str, Any], task_def_key: str, values: Mapping[str, Any], user_id: UUID
) -> None:
    """422 when a submission names its own sender as the approver of the task (#217): that step
    would wait on someone its separation of duties refuses.
    shortcut: only the values sent now; a field filled at an earlier task isn't looked up."""
    for t, _ in approvals._tasks(workflow):
        if t["id"] != task_def_key or not t.get("approval"):
            continue
        if policy.allows_self(t["approval"], workflow.get("schema_version")):
            return
        for link in t["approval"]["chain"]:
            a = policy.approver(link)
            if "from_field" in a and str(values.get(a["from_field"])) == str(user_id):
                raise FormInvalid([FieldError(path=f"/{a['from_field']}", message=SELF_APPROVER)])
        return


def pickable_department(flow: Mapping[str, Any], field: str) -> str | None:
    """Whose members a `user` field may pick: the department of the earliest stage, in the
    flow's order, holding a step it assigns (`performer: {from_field}` or `{people_from_field}`).
    `project_exec` is Project's, though `fc_actuals` (also its) sits in the later Management
    stage. None when it assigns no step: anyone active."""
    # ponytail: one department per field, from its first stage; add a per-field constraint if a
    # client needs another list
    for stage in flow["stages"]:
        if any(
            field in (t["performer"].get("from_field"), t["performer"].get("people_from_field"))
            for t in tasks_in(stage_steps(stage))
        ):
            return stage["department"]
    return None


def user_fields(form: Mapping[str, Any]) -> list[str]:
    """The `user` fields of a form (`{schema, layout}`), in schema order."""
    props = form["schema"].get("properties", {})
    return [k for k, s in props.items() if s.get("x-zm-type") == "user"]


@dataclass(frozen=True)
class Candidate:
    """Someone a `user` field may pick."""

    id: str
    name: str
    email: str
    """Tells two people of the same name apart."""


def pickable(
    flow: Mapping[str, Any],
    fields: Iterable[str],
    people: Iterable[tuple[UUID, str, str, Iterable[str]]],
    pick_from: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, dict[str, Candidate]]:
    """Each of `fields` → who may be picked for it, by id: those its `pick_from` names (a
    department's level, or above: issue 221), else the members of its `pickable_department`,
    else everyone. `people` are the active ones as `(id, name, email, memberships)`, each
    membership `<department>:<level>` (or a bare department), by name; each list keeps their
    order."""
    found = [(Candidate(str(i), n, e), [m.split(":") for m in ms]) for i, n, e, ms in people]

    def fits(memberships: list[list[str]], rule: Mapping[str, Any]) -> bool:
        level, above = rule.get("level", 1), rule.get("or_above", True)
        return any(
            m[0] == rule["department"]
            and len(m) > 1
            and (int(m[1]) == level or (above and int(m[1]) >= level))
            for m in memberships
        )

    out: dict[str, dict[str, Candidate]] = {}
    for field in fields:
        if rule := (pick_from or {}).get(field):
            out[field] = {c.id: c for c, ms in found if fits(ms, rule)}
            continue
        department = pickable_department(flow, field)
        out[field] = {
            c.id: c for c, ms in found if department is None or department in {m[0] for m in ms}
        }
    return out


async def people_for(
    ctx: ClientContext, flow: Mapping[str, Any], form: Mapping[str, Any]
) -> dict[str, dict[str, Candidate]]:
    """`pickable` for the `user` fields of `form`, from one query; a form without one asks
    nothing."""
    fields = user_fields(form)
    if not fields:
        return {}
    async with ctx.db.connect() as conn:
        rows = await conn.execute(
            text(
                "select u.id, u.name, u.email,"
                " array_remove(array_agg(m.department || ':' || m.level), null) as departments"
                " from app.users u left join app.memberships m on m.user_id = u.id"
                " where u.status = 'active' and not u.is_system"
                " group by u.id order by u.name, u.email"
            )
        )
        people = [(r.id, r.name, str(r.email), r.departments) for r in rows]
    props = form["schema"].get("properties", {})
    rules = {k: props[k]["x-zm-pick-from"] for k in fields if "x-zm-pick-from" in props[k]}
    return pickable(flow, fields, people, rules)


def stage_of(workflow: Mapping[str, Any], task_def_key: str) -> dict[str, Any] | None:
    """The stage holding a task (or one of its approval steps, `<task>__appr_<dept>_L<n>`)."""
    task_id = task_def_key.split("__appr_", 1)[0]
    wait = task_def_key.removesuffix("__remind")  # issue 244: a wait's follow-up task
    for flow in flat_flows(workflow):
        for stage in flow["stages"]:
            if any(t["id"] == task_id for t in tasks_in(stage_steps(stage))):
                return stage
            if any(i.get("id") == task_id and "integration" in i for i in steps_in(stage["tasks"])):
                return stage  # #245: a connector's submission
            if wait != task_def_key and any(i.get("id") == wait for i in steps_in(stage["tasks"])):
                return stage
        for b in flow.get("broadcasts") or []:  # issue 248: its step, in the first listed stage
            if b["step"]["id"] == task_id:
                return next((s for s in flow["stages"] if s["key"] in b["stages"]), None)
    return None


def _for_each_block(workflow: Mapping[str, Any], task_def_key: str) -> dict[str, Any] | None:
    """The for-each block holding the task (or its approval step), issue 218; None outside one."""
    task_id = task_def_key.split("__appr_", 1)[0]
    for flow in flat_flows(workflow):
        for stage in flow["stages"]:
            for block in blocks_in(stage.get("tasks", [])):
                if "for_each" in block and any(
                    t["id"] == task_id for t in steps_in(block["steps"])
                ):
                    return dict(block)
    return None


def for_each_field(workflow: Mapping[str, Any], task_def_key: str) -> str | None:
    """The field a for-each block holding the task (or its approval step) runs over (issue 218);
    None outside one."""
    block = _for_each_block(workflow, task_def_key)
    return None if block is None else str(block["for_each"])


def each_filled(workflow: Mapping[str, Any], task_def_key: str) -> set[str]:
    """Issue 218: the fields the forms of the for-each holding the task (or its approval step)
    fill; empty outside one. Every item writes them to the one case, so the case's latest value
    of one may be another item's: a panel inside the block must not show it."""
    block = _for_each_block(workflow, task_def_key)
    forms = workflow.get("forms", {})
    return {
        cell["field"]
        for t in tasks_in(block["steps"] if block else [])
        for section in forms.get(t.get("form"), {}).get("sections", [])
        for row in section["rows"]
        for cell in row
    }


def counter_key(pattern: str) -> str:
    """`MX-{seq:4}` → `MX-{seq}`: widening a pattern keeps its sequence, so codes stay unique."""
    return _SEQ.sub("{seq}", pattern)


def case_code(pattern: str, seq: int) -> str:
    """`MX-{seq:4}` and 1 → `MX-0001`."""
    return _SEQ.sub(lambda m: str(seq).zfill(int(m.group(1))), pattern)


def visible_form(
    form: Mapping[str, Any], levels: Mapping[str, int], also_hidden: Iterable[str] = ()
) -> dict[str, Any]:
    """The form without the sections hidden below the user's level in their department, removed
    from both the layout and the schema; a value for a removed field is then "Not a field of this
    form" (422). A field also placed in a visible section stays. `also_hidden`: fields to drop as
    well, e.g. those a newer release hides from the user (`hidden_now`)."""
    layout = form["layout"]
    extra = set(also_hidden) & set(form["schema"].get("properties", {}))

    def hidden(section: Mapping[str, Any]) -> bool:
        return _hidden(section, levels)

    shown = [s for s in layout if not hidden(s)]
    if len(shown) == len(layout) and not extra:
        return {"schema": form["schema"], "layout": layout}

    def fields(sections: list[Mapping[str, Any]]) -> set[str]:
        return {cell["field"] for s in sections for row in s["rows"] for cell in row}

    drop = fields([s for s in layout if hidden(s)]) - fields(shown) | extra
    schema = dict(form["schema"])
    schema["properties"] = {k: v for k, v in schema["properties"].items() if k not in drop}
    schema["required"] = [k for k in schema.get("required", []) if k not in drop]
    schema["x-zm-layout"] = shown
    return {"schema": schema, "layout": shown}


async def hidden_now(
    conn: AsyncConnection, workflow: Mapping[str, Any] | None, levels: Mapping[str, int]
) -> set[str]:
    """Fields hidden from the user by a case's own release or by the active one (#56): a rule a
    newer release adds protects the cases already running on older ones too."""
    out = hidden_fields(workflow, levels) if workflow else set()
    active = await releases.active_release(conn)
    if active is not None:
        out |= hidden_fields(active.workflow, levels)
    return out


def _hidden(section: Mapping[str, Any], levels: Mapping[str, int]) -> bool:
    """Hidden below a level (`hidden_below_level`), or not for this user (`visible_to`, #56)."""
    rule = section.get("hidden_below_level")
    if rule and levels.get(rule["department"], 0) < rule["level"]:
        return True
    return not audience.admits(section.get("visible_to"), levels)


def hidden_fields(workflow: Mapping[str, Any], levels: Mapping[str, int]) -> set[str]:
    """Fields the user never sees in any form (every section placing them is hidden from their
    level): kept out of a task's `show` too."""
    placed: set[str] = set()
    shown: set[str] = set()
    for form in workflow.get("forms", {}).values():
        for section in form["sections"]:
            fields = {cell["field"] for row in section["rows"] for cell in row}
            placed |= fields
            if not _hidden(section, levels):
                shown |= fields
    return placed - shown


def field_labels(workflow: Mapping[str, Any], fields: Iterable[str]) -> dict[str, str]:
    """Each field's label in the release (a task's `show` panel, #92); its key when it has none."""
    known = workflow.get("fields", {})
    return {f: known.get(f, {}).get("label") or f for f in fields}


def without_computed(form: Mapping[str, Any], values: Mapping[str, Any]) -> dict[str, Any]:
    """`values` without any value sent for a computed field (read-only, #53): validation never
    sees one, and `with_computed` adds the API's own after it."""
    props = form["schema"].get("properties", {})
    return {k: v for k, v in values.items() if props.get(k, {}).get("x-zm-type") != "computed"}


def with_computed(
    form: Mapping[str, Any], values: Mapping[str, Any], shown: Iterable[str] | None = None
) -> dict[str, Any]:
    """`values` with each computed field of `form` computed from its formula (#53), whatever was
    sent for it. `shown`: the fields the sender's form shows (all of `form`'s when None). A
    computed field is the sender's to compute only when they could send everything it reads; one
    that reads a field hidden from them keeps its stored value. One that is theirs but can't be
    computed (an input blank or unknown) is null, so a rework that blanks an input doesn't leave
    an older value standing as the latest. Computed fields that read others are computed after
    them (validation refuses loops)."""
    props = form["schema"].get("properties", {})
    computed = {k: p["x-zm-formula"] for k, p in props.items() if p.get("x-zm-formula")}
    # read-only: a value sent for any computed field is never taken, formula or not
    read_only = {k for k, p in props.items() if p.get("x-zm-type") == "computed"}
    out = {k: v for k, v in values.items() if k not in read_only}
    sendable = set(props if shown is None else shown) - read_only
    reads = {k: set().union(*formula.references(formula.parse(e))) for k, e in computed.items()}
    theirs: set[str] = set()
    for _ in range(len(computed)):  # a computed field reading another follows it
        theirs |= {k for k in computed if reads[k] <= sendable | theirs}
    for _ in range(len(computed)):  # enough passes for any chain of computed fields
        for k in sorted(theirs):
            out[k] = formula.compute(computed[k], out)
    return out


def _validate(
    form: Mapping[str, Any],
    values: Mapping[str, Any],
    assignees: Iterable[str] = (),
    *,
    documents: Mapping[str, list[dict[str, Any]]] | None = None,
    people: Mapping[str, Container[str]] | None = None,
) -> None:
    """422 for what the schema refuses, an empty field that assigns a later step, a `user` field
    naming someone outside `people` (field → the ids it may hold, `people_for`), and a document
    value that isn't in `documents`: each document field's confirmed uploads for this slot (#51),
    as form values `{key, sha256, name}`, so a key of another case, task or field, or one never
    confirmed, is refused."""
    errors = submission_errors(form["schema"], dict(values))
    paths = {e["path"] for e in errors}
    for field in sorted(assignees):
        empty = values.get(field) in (None, "", [])
        if field in form["schema"].get("properties", {}) and empty and f"/{field}" not in paths:
            errors.append({"path": f"/{field}", "message": "Required: it assigns a later step"})
    for field in document_fields(form):
        value = values.get(field)
        failed = any(p == f"/{field}" or p.startswith(f"/{field}/") for p in paths)
        mine = (documents or {}).get(field, [])
        if not failed and any(f not in mine for f in _files(value)):
            errors.append({"path": f"/{field}", "message": "Not a file uploaded to this field"})
    for field, allowed in (people or {}).items():
        value = values.get(field)  # a string or a list of strings, or the schema has said so
        if f"/{field}" in paths or value in (None, "", []):
            continue
        # a `multiple` field holds a list: each id is checked as a single one is (#250)
        for i, one in enumerate(value if isinstance(value, list) else [value]):
            if one not in allowed:
                where = f"/{field}/{i}" if isinstance(value, list) else f"/{field}"
                errors.append({"path": where, "message": "Pick someone from the list"})
    if errors:
        errors.sort(key=lambda e: e["path"])
        raise FormInvalid([FieldError(**e) for e in errors])


def _shown(form: Mapping[str, Any], values: Mapping[str, Any]) -> dict[str, Any]:
    """`values` without the fields the form's visible_if rules hide (issue 221)."""
    return form_rules.visible_values(form["schema"], values)


async def filled(
    ctx: ClientContext,
    workflow: Mapping[str, Any],
    form: Mapping[str, Any],
    values: Mapping[str, Any],
    case_id: UUID | None = None,
) -> dict[str, Any]:
    """`values` with each lookup's pick checked and its fills copied (`lookups.apply`, S3-56),
    before the form's visible_if rules run over them (S3-56 review). A pick that a rule then
    hides fills nothing: it is dropped and the rest filled again."""
    props = form["schema"].get("properties", {})
    out = await lookups.apply(ctx, workflow, props, values, case_id)
    shown = _shown(form, out)
    dropped = {k for k in values if k in out and k not in shown and lookups.source_of(workflow, k)}
    if dropped:
        rest = {k: v for k, v in values.items() if k not in dropped}
        out = await lookups.apply(ctx, workflow, props, rest, case_id)
    return out


def _files(value: Any) -> list[Any]:
    """A document field's value as its files: a list (a slot with file counts), or one."""
    return value if isinstance(value, list) else [] if value is None else [value]


def document_fields(form: Mapping[str, Any]) -> list[str]:
    """The form's `document` fields (#51)."""
    props = form["schema"].get("properties", {})
    return [f for f, p in props.items() if p.get("x-zm-type") == "document"]


def _document_keys(form: Mapping[str, Any], values: Mapping[str, Any]) -> list[str]:
    """The storage keys the document values in `values` name."""
    out = []
    for field in document_fields(form):
        for value in _files(values.get(field)):
            if isinstance(value, dict) and isinstance(value.get("key"), str):
                out.append(value["key"])
    return out


async def _documents(
    ctx: ClientContext, keys: list[str], slot: str, params: Mapping[str, Any]
) -> dict[str, list[dict[str, Any]]]:
    """The confirmed uploads among `keys` that belong to the slot (`slot`: the fixed condition
    of `submit` or of `start_case`), by field, as form values."""
    if not keys:
        return {}
    async with ctx.db.connect() as conn:
        rows = await conn.execute(
            text(
                "select field, key, sha256, name from app.files"
                f" where status = 'confirmed' and key = any(:keys) and {slot}"
            ),
            {"keys": keys, **params},
        )
        out: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            out.setdefault(r.field, []).append({"key": r.key, "sha256": r.sha256, "name": r.name})
        return out


def _joined_ids(value: Any) -> str | None:
    """A non-empty list of user ids as `id,id` (within the text column); None for anything
    else."""
    if not isinstance(value, list) or not value:
        return None
    if not all(isinstance(v, str) and _person_uuid(v) is not None for v in value):
        return None
    joined = ",".join(value)
    return joined if len(joined) <= MAX_ENGINE_TEXT else None


def encodes_lists(workflow: Mapping[str, Any]) -> bool:
    """Whether a release's cases send lists, checklists and documents to the engine (#214):
    a release published at schema v2 or later. A v1 release's rules (legacy) were written for
    null there, and a published release never changes what it does."""
    version = workflow.get("schema_version", 1)
    return isinstance(version, int) and version >= 2


def count_names(workflow: Mapping[str, Any]) -> set[str]:
    """Issue 218: the routing names that are a for-each's item count (`<field>_count`), sent
    from the list field's value; never a field of that name (semantics refuses one)."""
    return {
        count_var(str(block["for_each"]))
        for flow in flat_flows(workflow)
        for stage in flow["stages"]
        for block in blocks_in(stage.get("tasks", []))
        if "for_each" in block
    }


async def case_counts(
    conn: AsyncConnection, case_ids: list[UUID], workflow: Mapping[str, Any]
) -> dict[UUID, dict[str, int]]:
    """Issue 218: each case's item count of every for-each of `workflow`, from its field's latest
    value. A form sends it as it fills the field; a case that got the field before the for-each
    (a move to a newer release, a reopen) gets it from here instead."""
    names = sorted(count_names(workflow))
    out: dict[UUID, dict[str, int]] = {c: dict.fromkeys(names, 0) for c in case_ids}
    if not names or not case_ids:
        return out
    rows = await conn.execute(
        text(
            "select distinct on (case_id, field) case_id, field, value from app.case_values"
            " where case_id = any(:c) and field = any(:f) order by case_id, field, at desc, id desc"
        ),
        {"c": case_ids, "f": [n.removesuffix("_count") for n in names]},
    )
    for r in rows:
        out[r.case_id][count_var(r.field)] = for_each_count(r.value)
    return out


def routing_values(
    names: Iterable[str],
    values: Mapping[str, Any],
    *,
    encode: bool = True,
    counts: Collection[str] = (),
) -> dict[str, Any]:
    """The routing variables (D5) present in `values`; a name left out is not sent, so it keeps
    what an earlier form set (every one starts as null with the case). With `encode` (a v2
    release, `encodes_lists`), options and checklists go comma-wrapped and a document as its key
    (`engine_value`, #214); other objects and lists, and a string longer than Operaton's text
    column, go as null: the full value stays with us. A list of user ids (a `multiple` user
    field, #250) goes comma-joined, as `operaton:candidateUsers` reads it. A name in `counts`
    (`count_names`) goes as its list field's item count, a Long, when that field is present."""
    out: dict[str, Any] = {}
    for name in names:
        if name in counts:
            base = name.removesuffix("_count")
            if base in values:
                out[name] = for_each_count(values[base])
            continue
        if name not in values:
            continue
        value = values[name]
        if (ids := _joined_ids(value)) is not None:
            value = ids
        else:
            value = (
                engine_value(value) if encode else None if isinstance(value, dict | list) else value
            )
        if isinstance(value, str) and len(value) > MAX_ENGINE_TEXT:
            # shortcut: the engine reads such a value as unset; anything evaluating rules on our
            # side (`evaluate`, once something calls it) must drop it the same way
            value = None
        out[name] = value
    return out


# --- cases -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Case:
    id: UUID
    code: str
    flow: str
    release_version: int
    process_instance_id: str
    created_at: datetime
    started_version: int | None = None
    """The release the case started on (0018); `release_version` moves when it is migrated (#66).
    None where a caller built the case itself (preview)."""
    status_key: str | None = None
    status_label: str | None = None
    """The business status (#231, 0026): what `sets_status` last set, as the release labelled it."""


_CASE_COLUMNS = (
    "id, code, flow_key as flow, release_version, process_instance_id, created_at, started_version,"
    " status_key, status_label"
)


async def _next_seq(ctx: ClientContext, pattern: str) -> int:
    """Next number for a case-code pattern; per pattern, so flows sharing one never collide."""
    async with ctx.db.begin() as conn:
        return (
            await conn.execute(
                text(
                    "insert into app.case_counters (pattern, last) values (:p, 1)"
                    " on conflict (pattern) do update set last = app.case_counters.last + 1"
                    " returning last"
                ),
                {"p": pattern},
            )
        ).scalar_one()


async def _active(conn: AsyncConnection) -> ReleaseRow:
    release = await releases.active_release(conn)
    if release is None:
        raise Conflict("Nothing has been published for this workspace yet")
    return release


async def _insert_values(
    conn: AsyncConnection,
    case_id: UUID,
    values: Mapping[str, Any],
    release_version: int,
    submission_id: UUID | None,
) -> None:
    if not values:
        return
    await conn.execute(
        text(
            "insert into app.case_values (case_id, field, value, release_version, submission_id)"
            " values (:c, :f, :v, :r, :s) on conflict (submission_id, field) do nothing"
        ).bindparams(bindparam("v", type_=JSONB)),
        [
            {"c": case_id, "f": f, "v": v, "r": release_version, "s": submission_id}
            for f, v in values.items()
        ],
    )


async def save_step(
    conn: AsyncConnection,
    case: "Case",
    *,
    key: str,
    source: str,
    form_key: str,
    values: Mapping[str, Any],
    by: UUID,
    outcome: str | None = None,
    comment: str | None = None,
) -> UUID | None:
    """A committed submission no form made: an event's (issue 244) or a connector's (#245).
    `source` names the run; None when that run already left one."""
    saved = (
        await conn.execute(
            text(
                "insert into app.submissions (case_id, task_def_key, operaton_task_id, form_key,"
                ' release_version, "values", status, submitted_by, idempotency_key, outcome,'
                " comment) values (:c, :k, :src, :f, :rv, :vals, 'committed', :by, :src, :o, :m)"
                " on conflict do nothing returning id"
            ).bindparams(bindparam("vals", type_=JSONB)),
            {
                "c": case.id,
                "k": key,
                "src": source,
                "f": form_key,
                "rv": case.release_version,
                "vals": dict(values),
                "by": by,
                "o": outcome,
                "m": comment,
            },
        )
    ).scalar_one_or_none()
    if saved is not None:
        await _insert_values(conn, case.id, values, case.release_version, saved)
        await _version_files(conn, case.id, values)
    return saved


async def step_routing(
    conn: AsyncConnection, case: "Case", key: str, values: Mapping[str, Any]
) -> dict[str, Any]:
    """The values a rule of the case's release reads (D5) of what `key` fills (a connector step's
    id, or `event:<key>`): only those reach the engine."""
    row = (
        await conn.execute(
            text("select workflow, routing_vars from app.releases where version = :v"),
            {"v": case.release_version},
        )
    ).one()
    names = set(row.routing_vars.get(key, []))
    return routing_values(names, values, encode=encodes_lists(row.workflow))


FILES_LOCK = "zm_files_cleanup"
"""The advisory lock between submits and the storage cleanup (#178). A submit holds it shared
while it records the submission that holds its uploads. The cleanup holds it exclusively while it
deletes uncommitted uploads, so it never deletes one that a submission has just taken."""
FILE_GONE = "A file on this form is no longer available; upload it again"


class FileTaken(Exception):
    """An upload on the form went away first: a start upload another case claimed (the same start
    form sent twice at once), or an old one the storage cleanup (#178) removed."""


async def _hold(conn: AsyncConnection, keys: list[str]) -> None:
    """In the transaction that records a submission holding `keys`, before it does: wait for a
    running storage cleanup to finish, then check each upload is still there. Validation read
    them earlier, outside this transaction."""
    if not keys:
        return
    await conn.execute(text("select pg_advisory_xact_lock_shared(hashtext(:k))"), {"k": FILES_LOCK})
    found = (
        await conn.execute(
            text("select count(*) from app.files where key = any(:k) and status = 'confirmed'"),
            {"k": keys},
        )
    ).scalar_one()
    if found != len(set(keys)):
        raise FileTaken


async def _claim(conn: AsyncConnection, case_id: UUID, keys: list[str], user_id: UUID) -> None:
    """Give the user's start uploads to the new case, in its transaction (S3-D3), each as version
    1 of its field; keys never move."""
    if not keys:
        return
    claimed = await conn.execute(
        text(
            "update app.files set case_id = :c, version = 1 where key = any(:k)"
            " and case_id is null and uploaded_by = :u and status = 'confirmed'"
        ),
        {"c": case_id, "k": keys, "u": user_id},
    )
    if claimed.rowcount != len(set(keys)):
        raise FileTaken


def start_hash(flow_key: str, values: Mapping[str, Any]) -> str:
    """What a start request asked for, to tell a retry from a new request under an old key."""
    body = json.dumps({"flow": flow_key, "values": values}, sort_keys=True, default=str)
    return hashlib.sha256(body.encode()).hexdigest()


async def _started_with(
    conn: AsyncConnection, user_id: UUID, start_key: str
) -> tuple[Case, str | None] | None:
    row = await conn.execute(
        text(
            f"select {_CASE_COLUMNS}, start_hash from app.cases"
            " where created_by = :u and start_key = :k"
        ),
        {"u": user_id, "k": start_key},
    )
    found = row.mappings().one_or_none()
    if found is None:
        return None
    found = dict(found)
    return Case(**{k: v for k, v in found.items() if k != "start_hash"}), found["start_hash"]


def _same_start(first: tuple[Case, str | None], flow_key: str, values: Mapping[str, Any]) -> Case:
    """The first request's case, if this one is its retry: the same flow and values."""
    case, asked = first
    if case.flow != flow_key:
        raise Conflict("This Idempotency-Key started another flow's case; send a new key")
    if asked is not None and asked != start_hash(flow_key, values):
        raise Conflict(
            f"This Idempotency-Key already started {case.code} with other values; send a new key"
        )
    return case


async def start_case(
    ctx: ClientContext,
    user_id: UUID,
    flow_key: str,
    values: Mapping[str, Any],
    start_key: str | None = None,
    *,
    check_starter: bool = True,
) -> tuple[Case, bool]:
    """Start a case of `flow_key` on the active release, as its initiator. `check_starter=False`
    skips the starter-group check: a linked start (#223), where the parent flow's step is the
    permission. With `start_key` (the
    request's Idempotency-Key, #184), a repeat by the same user with the same values returns the
    case the first one started (other values: 409); the bool says whether this call started it.
    Requests with one key run one at a time: a retry sent while the first is still running (a
    server slower than the browser's wait) waits for it, so it never starts a second process."""
    if start_key is None:
        return await _start_case(ctx, user_id, flow_key, values, None, check_starter)
    async with ctx.db.begin() as conn:
        # held until the first request's case is committed (its own transaction, below)
        await conn.execute(
            text("select pg_advisory_xact_lock(hashtext(:k))"),
            {"k": f"zm_start:{user_id}:{start_key}"},
        )
        return await _start_case(ctx, user_id, flow_key, values, start_key, check_starter)


async def _start_case(
    ctx: ClientContext,
    user_id: UUID,
    flow_key: str,
    values: Mapping[str, Any],
    start_key: str | None,
    check_starter: bool = True,
) -> tuple[Case, bool]:
    async with ctx.db.connect() as conn:
        # before validation: the first request claimed the form's uploads, so a retry's values
        # would no longer pass
        if start_key is not None and (first := await _started_with(conn, user_id, start_key)):
            return _same_start(first, flow_key, values), False
        me = await person(conn, user_id)
        release = await _active(conn)
    flow = startable_flow(release, flow_key, me.groups, check_starter=check_starter)
    ups = initiator_up(release.workflow, flow, me.groups)
    key = f"start:{flow_key}"
    form = visible_form(release.forms[key], me.levels)
    values = without_computed(release.forms[key], values)
    # a lookup's pick is checked and its fills copied first, so the visible_if rules and the
    # validation see the filled values (S3-56 review); a field its rule hides is then cleared
    values = _shown(form, await filled(ctx, release.workflow, form, values))
    uploads = _document_keys(form, values)
    documents = await _documents(
        ctx,
        uploads,
        "case_id is null and flow_key = :f and task_def_key = 'start' and uploaded_by = :u",
        {"f": flow_key, "u": user_id},
    )
    _validate(
        form,
        values,
        assignee_fields(flow),
        documents=documents,
        people=await people_for(ctx, flow, form),
    )
    # computed after validation, over the release's whole form: a computed field in a section
    # hidden from this user is still the case's when its inputs are what they sent (#53)
    values = with_computed(release.forms[key], values, form["schema"].get("properties", {}))
    # issue 256: before the case number is taken, a missing manager refuses the start
    bosses = await managers(ctx, flow, "initiator", user_id)
    bosses |= await field_managers(ctx, flow, values)

    pattern = flow["case_code"]["pattern"]
    code = case_code(pattern, await _next_seq(ctx, counter_key(pattern)))
    engine_values = {
        **dict.fromkeys(flow_routing_names(release.routing_vars, flow)),
        **routing_values(
            release.routing_vars.get(key, []),
            values,
            encode=encodes_lists(release.workflow),
            counts=count_names(release.workflow),
        ),
        # set after Operaton's own `initiator` (the service account): ours wins (#26 plan)
        "initiator": str(user_id),
        "initiator_groups": initiator_groups(me.groups),
        **ups,
        **bosses,
    }
    # the active release's own definition, not the latest by key: a deploy whose release
    # wasn't recorded (a publish that failed halfway) must not get cases
    definition = await ctx.operaton.definition_in(
        release.deployment_id, release.process_keys[flow_key]
    )
    try:
        instance = await ctx.operaton.start(
            definition["id"], business_key=code, values=engine_values
        )
    except OperatonError as e:
        if refused(e):
            raise
        # no clear answer: the engine may have started it anyway; find it by its code
        found = await ctx.operaton.find_instances(
            {"businessKey": code, "processDefinitionId": definition["id"]}
        )
        if not found:
            raise ServiceUnavailable(
                "The process engine didn't answer; start the case again"
            ) from e
        instance = found[0]
    try:
        async with ctx.db.begin() as conn:
            row = (
                (
                    await conn.execute(
                        text(
                            "insert into app.cases (flow_key, code, release_version,"
                            " process_instance_id, created_by, start_key, start_hash)"
                            f" values (:f, :c, :r, :p, :u, :k, :h) returning {_CASE_COLUMNS}"
                        ),
                        {
                            "f": flow_key,
                            "c": code,
                            "r": release.version,
                            "p": instance["id"],
                            "u": user_id,
                            "k": start_key,
                            "h": start_hash(flow_key, values) if start_key else None,
                        },
                    )
                )
                .mappings()
                .one()
            )
            await _insert_values(conn, row["id"], values, release.version, None)
            await _claim(conn, row["id"], uploads, user_id)
    except (SQLAlchemyError, OSError, FileTaken) as e:
        try:  # don't leave a running case nobody can see
            await ctx.operaton.delete_process_instance(instance["id"])
        except ApiError:
            _log.exception(
                "orphan process instance %s for case %s",
                instance["id"],
                code,
                extra={"client": ctx.client.slug},
            )
        if start_key is not None and isinstance(e, IntegrityError):
            # the same key raced us in (cases_start_key): theirs is the case
            async with ctx.db.connect() as conn:
                first = await _started_with(conn, user_id, start_key)
            if first is not None:
                return _same_start(first, flow_key, values), False
        if isinstance(e, FileTaken):
            raise Conflict(FILE_GONE) from e
        raise ServiceUnavailable("Couldn't record the case; start it again") from e
    return Case(**row), True


async def _cases_by_code(conn: AsyncConnection, codes: Iterable[str]) -> dict[str, Case]:
    rows = await conn.execute(
        text(f"select {_CASE_COLUMNS} from app.cases where code = any(:codes)"),
        {"codes": sorted(set(codes))},
    )
    return {r["code"]: Case(**r) for r in rows.mappings()}


async def _workflows(conn: AsyncConnection, versions: Iterable[int]) -> dict[int, dict[str, Any]]:
    rows = await conn.execute(
        text("select version, workflow from app.releases where version = any(:v)"),
        {"v": sorted(set(versions))},
    )
    return {r.version: r.workflow for r in rows}


# --- tasks -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class TaskItem:
    id: str
    name: str
    flow: str
    case_code: str
    stage: str | None
    created: datetime
    assignee: str | None
    form_key: str | None
    due: datetime | None = None
    """When the task is due (its SLA, #219); None without one."""
    assignee_name: str | None = None
    """Who holds it, by name: "With <name>" for anyone else (#232)."""
    priority: int = 50
    """Operaton's task priority (#250): 25 low, 50 normal (the default), 75 high, 100 urgent."""
    follow_up: datetime | None = None
    """Until when the holder put it aside (#250); None: no follow-up."""
    item: str | None = None
    """The item it is for, inside a for-each block (issue 218): a store, a vendor; else None."""


def priority_label(priority: int) -> str:
    """The inbox's word for a priority (#250)."""
    if priority >= 100:
        return "Urgent"
    if priority >= 75:
        return "High"
    return "Low" if priority <= 25 else "Normal"


def _form_key(task: Mapping[str, Any]) -> str:
    """The release's form key: the compiler sets `zm:<task id>` on every user task."""
    return (task.get("formKey") or "").removeprefix("zm:") or task["taskDefinitionKey"]


async def _items(
    ctx: ClientContext, tasks: list[Json], flow: str | None
) -> list[tuple[TaskItem, Case, dict[str, Any] | None]]:
    """Tasks → (item, case, stage), in one Operaton call and two queries whatever the count.
    `TaskDto` has no business key, so it comes from the tasks' process instances (stage processes
    get it from their call activity). Tasks of no case of ours are left out. A task inside a
    for-each block costs one engine call each and one query (`_for_each_items`)."""
    instances = await ctx.operaton.process_instances(
        sorted({t["processInstanceId"] for t in tasks if t.get("processInstanceId")})
    )
    business = {i["id"]: i.get("businessKey") for i in instances}
    async with ctx.db.connect() as conn:
        cases = await _cases_by_code(conn, [k for k in business.values() if k])
        workflows = await _workflows(conn, [c.release_version for c in cases.values()])
        holders = await names_of(
            conn, {u for t in tasks if (u := _person_uuid(t.get("assignee"))) is not None}
        )
    out = []
    in_blocks: dict[str, str] = {}
    in_order: set[str] = set()
    for t in tasks:
        case = cases.get(business.get(t.get("processInstanceId")) or "")
        if case is None or (flow is not None and case.flow != flow):
            continue
        workflow = workflows.get(case.release_version)
        stage = stage_of(workflow, t["taskDefinitionKey"]) if workflow else None
        item = TaskItem(
            id=t["id"],
            name=t.get("name") or t["taskDefinitionKey"],
            flow=case.flow,
            case_code=case.code,
            stage=stage["key"] if stage else None,
            created=time_of(t["created"]),
            assignee=t.get("assignee"),
            form_key=t.get("formKey"),
            due=time_or_none(t.get("due")),
            assignee_name=holders.get(t["assignee"]) if t.get("assignee") else None,
            priority=t.get("priority", 50),
            follow_up=time_or_none(t.get("followUpDate") or t.get("followUp")),
        )
        out.append((item, case, stage))
        block = _for_each_block(workflow, t["taskDefinitionKey"]) if workflow else None
        if block is not None:
            in_blocks[t["id"]] = str(block["for_each"])
            if block.get("order") == "sequential":  # issue 262
                in_order.add(t["id"])
    return await _for_each_items(ctx, out, workflows, in_blocks, in_order) if in_blocks else out


LABEL_CALLS = 8
"""How many `loopCounter` reads one task list sends to the engine at once (issue 218)."""


async def _for_each_items(
    ctx: ClientContext,
    found: list[tuple[TaskItem, Case, dict[str, Any] | None]],
    workflows: Mapping[int, dict[str, Any]],
    keys: Mapping[str, str],
    in_order: Collection[str] = (),
) -> list[tuple[TaskItem, Case, dict[str, Any] | None]]:
    """Each task inside a for-each block (`keys`: task id → the block's field) named with its
    item (issue 218): the case's value of the field at the task's `loopCounter`, the engine's
    instance number; in a sequential block (`in_order`, issue 262) with its place too, "Item 2
    of 5: <item>". One engine call per such task, `LABEL_CALLS` at a time; a task whose call
    fails keeps no label rather than failing the list.
    shortcut: the label reads the field's latest value, so a correction of the list while the
    block runs shifts the labels; snapshot the items at the block's start if that happens."""
    gate = asyncio.Semaphore(LABEL_CALLS)

    async def counter(task_id: str) -> Any:
        async with gate:
            try:
                return await ctx.operaton.task_variable(task_id, "loopCounter")
            except ApiError:
                _log.warning("no item label for a for-each task: the engine call failed")
                return None

    counters = await asyncio.gather(*(counter(task_id) for task_id in keys))
    async with ctx.db.connect() as conn:
        rows = await conn.execute(
            text(
                "select distinct on (case_id, field) case_id, field, value from app.case_values"
                " where case_id = any(:c) and field = any(:f) order by case_id, field, at desc,"
                " id desc"
            ),
            {"c": sorted({c.id for _, c, _ in found}), "f": sorted(set(keys.values()))},
        )
        values = {(r.case_id, r.field): r.value for r in rows}
    at = dict(zip(keys, counters, strict=True))
    out = []
    for item, case, stage in found:
        n, field = at.get(item.id), keys.get(item.id)
        if isinstance(n, int) and field is not None:
            defs = workflows[case.release_version].get("fields", {})
            labels = for_each_items(defs.get(field) or {}, values.get((case.id, field)))
            if 0 <= n < len(labels):
                label = labels[n]
                if item.id in in_order:
                    label = f"Item {n + 1} of {len(labels)}: {label}"
                item = replace(item, item=label)
        out.append((item, case, stage))
    return out


def team_groups(workflow: Mapping[str, Any] | None, me: Person) -> set[str]:
    """Every level group of each department where the user is level 2 or above."""
    levels = _org_levels(workflow) if workflow else {}
    out: set[str] = set()
    for dept, level in me.levels.items():
        if level >= 2:
            found = level_groups(levels, dept, 1, or_above=True)
            out |= set(found) or {group_id(dept, n) for n in range(1, level + 1)}
    return out


async def team_members(conn: AsyncConnection, departments: Iterable[str]) -> list[UUID]:
    """The active people with a membership in one of `departments`, whose named-candidate steps
    (`candidateUser`) a lead sees under `team` (#250)."""
    found = sorted(set(departments))
    if not found:
        return []
    rows = await conn.execute(
        text(
            "select distinct m.user_id from app.memberships m join app.users u on u.id = m.user_id"
            " where u.status = 'active' and m.department = any(:d)"
        ),
        {"d": found},
    )
    return sorted(r.user_id for r in rows)


async def list_tasks(
    ctx: ClientContext,
    user_id: UUID,
    scope: Literal["mine", "team"] = "mine",
    flow: str | None = None,
    case: str | None = None,
) -> list[TaskItem]:
    """`mine`: assigned to the user, or unassigned and offered to one of their groups. `team`
    (level 2 and above): every task of their departments' groups, assigned or not."""
    members: list[UUID] = []
    async with ctx.db.connect() as conn:
        me = await person(conn, user_id)
        if scope == "team":
            if not any(n >= 2 for n in me.levels.values()):
                raise Forbidden("Team tasks are for level 2 and above")
            release = await releases.active_release(conn)
            members = await team_members(conn, {d for d, n in me.levels.items() if n >= 2})
    queries: list[dict[str, Any]] = []
    if scope == "team":
        groups = team_groups(release.workflow if release else None, me)
        queries.append({"candidateGroups": sorted(groups), "includeAssignedTasks": True})
        # named candidates (#250) belong to people, not groups: one query per team member
        queries += [{"candidateUser": str(m), "includeAssignedTasks": True} for m in members]
    else:
        queries.append({"assignee": str(user_id)})
        if me.groups:  # an empty candidateGroups list is an error in Operaton
            queries.append({"candidateGroups": sorted(me.groups), "unassigned": True})
        # named candidates (`people_from_field`, #250): offered to the person, not a group
        queries.append({"candidateUser": str(user_id), "unassigned": True})
    for q in queries:
        if case is not None:
            q["processInstanceBusinessKey"] = case
        q["sorting"] = [{"sortBy": "created", "sortOrder": "asc"}]
    found: dict[str, Json] = {}
    for result in await asyncio.gather(*(ctx.operaton.all_tasks(q) for q in queries)):
        for t in result:
            found.setdefault(t["id"], t)
    ordered = sorted(found.values(), key=lambda t: (t["created"], t["id"]))
    items = [item for item, _, _ in await _items(ctx, ordered, flow)]
    # most urgent first, then the earlier due date (none last), then the oldest (#250)
    never = datetime.max.replace(tzinfo=UTC)
    return sorted(items, key=lambda i: (-i.priority, i.due or never, i.created, i.id))


@dataclass(frozen=True)
class TaskView:
    item: TaskItem
    task: Json
    case: Case
    release: ReleaseRow
    me: Person
    editable: bool
    form_key: str
    form: dict[str, Any]
    """The form as this user sees it: `{schema, layout}`."""
    hidden: frozenset[str] = frozenset()
    """Fields hidden from this user by the task's release or the active one (`hidden_now`), read
    once with the task so a route needn't fetch the active release again."""
    assignee_name: str | None = None
    """Who holds the task, by name (#232)."""
    read_only_reason: str | None = None
    """Why a task the user is a candidate for is read-only to them: separation of duties (#217)."""


def may_open(
    me: Person,
    task: Mapping[str, Any],
    candidates: set[str],
    stage_department: str | None,
    candidate_users: Container[str] = (),
) -> bool:
    """True if the user can submit the task, False if they can only read it; NotFound (never
    403, so ids don't leak) if they may not see it at all."""
    assignee = task.get("assignee")
    if assignee == str(me.id):
        return True
    if task.get("owner") == str(me.id):  # asked a colleague: theirs again once it is resolved
        return task.get("delegationState") != "PENDING"
    if candidates & me.groups or str(me.id) in candidate_users:
        return assignee is None
    departments = {g.partition("__L")[0] for g in candidates}
    if stage_department:
        departments.add(stage_department)
    if any(me.levels.get(d, 0) >= 2 for d in departments):
        return False
    raise NotFound("No such task")


async def open_task(ctx: ClientContext, user_id: UUID, task_id: str) -> TaskView:
    task = await ctx.operaton.get_task(task_id)  # another client's id doesn't exist here: 404
    async with ctx.db.connect() as conn:
        me = await person(conn, user_id)
        active = await releases.active_release(conn)
    newly = hidden_fields(active.workflow, me.levels) if active is not None else set()
    found = await _items(ctx, [task], None)
    if not found:
        raise NotFound("No such task")
    item, case, stage = found[0]
    candidates: set[str] = set()
    candidate_users: set[str] = set()
    if task.get("assignee") != str(user_id):
        links = await ctx.operaton.identity_links(task_id)
        candidates = {link["groupId"] for link in links if link.get("groupId")}
        candidate_users = {link["userId"] for link in links if link.get("userId")}
    editable = may_open(
        me, task, candidates, stage["department"] if stage else None, candidate_users
    )
    if not editable and task.get("owner") != str(user_id):
        # one they may submit is theirs; one they may only read needs its case in their scope
        # (#56), here so that every route opening a task (read, files, reassign) checks it
        from zm_api import cases  # cases imports this module

        if not await cases.visible(ctx, user_id, case, me.levels):
            raise NotFound("No such task")
    release = await releases.release_for_task(ctx, task["processDefinitionId"])
    key = _form_key(task)
    if key not in release.forms:
        raise NotFound("This task has no form in its release")
    reason, tdk = None, task["taskDefinitionKey"]
    if editable and user_id in await _barred(ctx, release.workflow, tdk, case):
        editable, reason = False, SELF_APPROVAL  # they may read it, not claim or submit it
    elif editable and user_id in await _deciders(ctx, release.workflow, tdk, case):
        editable, reason = False, ALREADY_DECIDED  # issue 218: one instance of a step each
    # the active release's rules hide a field from readers; whoever must do the step still fills
    # what its own release asks of them, or it could be submitted without a required value
    form = visible_form(release.forms[key], me.levels, () if editable else newly)
    form = binding(form, release.workflow.get("fields", {}), case.started_version)
    hidden = frozenset(newly | hidden_fields(release.workflow, me.levels))  # as `hidden_now`
    return TaskView(
        item, task, case, release, me, editable, key, form, hidden, item.assignee_name, reason
    )


def binding(
    form: Mapping[str, Any], fields: Mapping[str, Any], started: int | None
) -> dict[str, Any]:
    """The form with only the requirements that bind a case started on release `started`: a field
    required from a later release (`required_from_version`, S2-25) is optional for it. A case only
    meets such a form once it is moved to a newer release (#66); the owner's "running sites too"
    leaves the field unstamped, so it binds every case."""
    schema = form["schema"]
    later = {
        k
        for k in schema.get("required", [])
        if started is not None and (fields.get(k) or {}).get("required_from_version", 0) > started
    }
    if not later:
        return dict(form)
    kept = [k for k in schema["required"] if k not in later]
    return {**form, "schema": {**schema, "required": kept}}


@dataclass(frozen=True)
class Pickable:
    department: str | None
    """The name of the department whose active members may be picked; None: anyone active."""
    people: list[Candidate]


def _listed(
    workflow: Mapping[str, Any],
    flow: Mapping[str, Any],
    field: str,
    found: Mapping[str, dict[str, Candidate]],
    form: Mapping[str, Any] | None = None,
) -> Pickable:
    """`field`'s list from `people_for`, with its department's name; 404 if the form hasn't it."""
    if field not in found:
        raise NotFound("No such field")
    key = pickable_department(flow, field)
    props = form["schema"].get("properties", {}) if form else {}
    if rule := props.get(field, {}).get("x-zm-pick-from"):
        key = rule["department"]
    names = {d["key"]: d["name"] for d in workflow["org"]["departments"]}
    return Pickable(names.get(key, key) if key else None, list(found[field].values()))


async def people_for_task(ctx: ClientContext, user_id: UUID, task_id: str, field: str) -> Pickable:
    """Who may be picked for `field` on an open task the user may submit, by the task's own
    release (a running v1 case keeps v1's rules); 404 for any other task or field."""
    view = await open_task(ctx, user_id, task_id)
    flow = _flow(view.release.workflow, view.case.flow)
    if not view.editable or flow is None:
        raise NotFound("No such field")
    found = await people_for(ctx, flow, view.form)
    return _listed(view.release.workflow, flow, field, found, view.form)


async def people_for_start(
    ctx: ClientContext, user_id: UUID, flow_key: str, field: str
) -> Pickable:
    """Who may be picked for `field` on the start form of `flow_key` as the user sees it, on the
    active release; 404 unless they may start the flow and the form has the field."""
    async with ctx.db.connect() as conn:
        me = await person(conn, user_id)
        release = await releases.active_release(conn)
    if release is None or flow_key not in release.process_keys:
        raise NotFound("No such field")
    flow = _flow(release.workflow, flow_key)
    if flow is None or not starter_groups(release.workflow, flow) & me.groups:
        raise NotFound("No such field")
    form = visible_form(release.forms[f"start:{flow_key}"], me.levels)
    return _listed(release.workflow, flow, field, await people_for(ctx, flow, form), form)


UNKNOWN_PERSON = "Unknown person"


def _person_id(defs: Mapping[str, Any], field: str, value: Any) -> UUID | None:
    """The id a `user` field's value holds; None for any other field, and for the free text
    such a field took before #171 (e.g. "Ravi Kumar")."""
    if defs.get(field, {}).get("type") != "user" or not isinstance(value, str):
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def person_ids(defs: Mapping[str, Any], values: Mapping[str, Any]) -> set[UUID]:
    """The ids the `user` fields of `values` hold (`defs`: the release's fields); a `multiple`
    field holds a list of them."""
    return {
        i
        for f, v in values.items()
        for one in (v if isinstance(v, list) else [v])
        if (i := _person_id(defs, f, one)) is not None
    }


def _person_uuid(value: Any) -> UUID | None:
    """A task's assignee as an id; None for nobody, or an assignee that isn't one of ours."""
    try:
        return UUID(str(value)) if value else None
    except ValueError:
        return None


async def names_of(conn: AsyncConnection, ids: Iterable[UUID]) -> dict[str, str]:
    """id → name of each of `ids` the client has, whatever their status: someone deactivated
    since is still the one who was picked."""
    found = sorted(set(ids))
    if not found:
        return {}
    rows = await conn.execute(
        text("select id, name from app.users where id = any(:ids)"), {"ids": found}
    )
    return {str(r.id): r.name for r in rows}


def named(
    defs: Mapping[str, Any], values: Mapping[str, Any], names: Mapping[str, str]
) -> dict[str, Any]:
    """`values` for a read-only response: each `user` field's id as `{id, name}` (`names`, from
    `names_of`); an id nobody has (any more) reads "Unknown person". Text that is no id stays
    as it is: it was the name."""
    out = dict(values)

    def one(f: str, v: Any) -> Any:
        if (i := _person_id(defs, f, v)) is not None:
            return {"id": v, "name": names.get(str(i), UNKNOWN_PERSON)}
        return v

    for f, v in values.items():
        out[f] = [one(f, x) for x in v] if isinstance(v, list) else one(f, v)
    return out


async def latest_values(conn: AsyncConnection, case_id: UUID, fields: list[str]) -> dict[str, Any]:
    """The latest value of each of `fields` recorded for the case."""
    rows = await conn.execute(
        text(
            "select distinct on (field) field, value from app.case_values"
            " where case_id = :c and field = any(:f) order by field, at desc, id desc"
        ),
        {"c": case_id, "f": fields},
    )
    return {r.field: r.value for r in rows}


async def shown_values(
    ctx: ClientContext, case_id: UUID, fields: list[str], defs: Mapping[str, Any]
) -> dict[str, Any]:
    """The latest value of each of `fields` recorded for the case (a task's read-only `show`),
    people by name (`named`; `defs` are the release's fields)."""
    if not fields:
        return {}
    async with ctx.db.connect() as conn:
        values = await latest_values(conn, case_id, fields)
        return named(defs, values, await names_of(conn, person_ids(defs, values)))


# --- submissions -----------------------------------------------------------------------------


Status = Literal["pending", "completed", "committed", "failed"]


@dataclass(frozen=True)
class Submission:
    id: UUID
    case_id: UUID
    operaton_task_id: str
    form_key: str
    release_version: int
    values: dict[str, Any]
    outcome: str | None
    comment: str | None
    status: Status
    attempts: int
    submitted_by: UUID
    idempotency_key: str

    def engine_values(
        self, names: Iterable[str], *, encode: bool = True, counts: Collection[str] = ()
    ) -> dict[str, Any]:
        merged = dict(self.values)
        if self.outcome is not None:
            merged[f"{self.form_key}_outcome"] = self.outcome
        if self.comment is not None:
            merged[f"{self.form_key}_comment"] = self.comment
        return routing_values(names, merged, encode=encode, counts=counts)


_SUB_COLUMNS = (
    "id, case_id, operaton_task_id, form_key, release_version, values, outcome, comment, status,"
    " attempts, submitted_by, idempotency_key"
)


async def latest_submitter(conn: AsyncConnection, case_id: UUID) -> UUID | None:
    """The person who submitted the case's latest step, or None when none has been (#223): an
    event's or a connector's values, saved by the system user, aren't a person's step."""
    return (
        await conn.execute(
            text(
                "select submitted_by from app.submissions where case_id = :c and submitted_by"
                " not in (select id from app.users where is_system)"
                " order by created_at desc, id desc limit 1"
            ),
            {"c": case_id},
        )
    ).scalar_one_or_none()


async def _submission(conn: AsyncConnection, where: str, value: Any) -> Submission | None:
    row = (
        (
            await conn.execute(
                text(f"select {_SUB_COLUMNS} from app.submissions where {where}"), {"v": value}
            )
        )
        .mappings()
        .one_or_none()
    )
    return None if row is None else Submission(**row)


async def _set_status(
    ctx: ClientContext, submission_id: UUID, status: Status, error: str | None = None
) -> None:
    async with ctx.db.begin() as conn:
        await conn.execute(
            text(
                "update app.submissions set status = :s, last_error = coalesce(:e, last_error),"
                " updated_at = now() where id = :id"
            ),
            {"s": status, "e": error, "id": submission_id},
        )


async def _version_files(conn: AsyncConnection, case_id: UUID, values: Mapping[str, Any]) -> None:
    """The uploads a committed submission holds become the next version of their (case, field)
    (#51); uploads nobody submitted get none and stay off the case's list. Under the case's row
    lock, so two submissions can't take the same number. A slot's list of files (issue 221)
    takes one number for all its new files: one statement, so each reads the field's newest
    version from before it."""
    keys = [
        v["key"]
        for value in values.values()
        for v in _files(value)
        if isinstance(v, dict) and isinstance(v.get("key"), str)
    ]
    if not keys:
        return
    await conn.execute(
        text("select 1 from app.cases where id = :c for no key update"), {"c": case_id}
    )
    await conn.execute(
        text(
            "update app.files set version = 1 + coalesce((select max(f.version)"
            " from app.files f where f.case_id = :c and f.field = app.files.field), 0)"
            " where key = any(:k) and case_id = :c and status = 'confirmed' and version is null"
        ),
        {"c": case_id, "k": keys},
    )


async def _decided(conn: AsyncConnection, sub: Submission) -> None:
    """#231: the status this decision sets and the events it emits, in the commit's transaction."""
    from zm_api import notifications  # it reads the workflow through this module

    row = (
        await conn.execute(
            text(
                "select c.flow_key, c.release_version, s.task_def_key, r.workflow"
                " from app.submissions s join app.cases c on c.id = s.case_id"
                " join app.releases r on r.version = :v where s.id = :id"
            ),
            {"id": sub.id, "v": sub.release_version},
        )
    ).one_or_none()
    if row is None:
        return
    await notifications.record_commit(
        conn,
        case_id=sub.case_id,
        flow_key=row.flow_key,
        workflow=row.workflow,
        submission_id=sub.id,
        task_id=sub.operaton_task_id,
        task_def_key=row.task_def_key,
        outcome=sub.outcome,
        actor=sub.submitted_by,
    )


async def commit(ctx: ClientContext, submission_id: UUID) -> Submission:
    """Write a completed submission's values to the case and mark it committed. Safe to repeat:
    values are unique per (submission, field)."""
    async with ctx.db.begin() as conn:
        sub = await _submission(conn, "id = :v for update", submission_id)
        assert sub is not None
        if sub.status != "committed":
            await _insert_values(conn, sub.case_id, sub.values, sub.release_version, sub.id)
            await _version_files(conn, sub.case_id, sub.values)
            await conn.execute(
                text(
                    "update app.submissions set status = 'committed', updated_at = now()"
                    " where id = :id"
                ),
                {"id": sub.id},
            )
            await _decided(conn, sub)
        return await _submission(conn, "id = :v", submission_id)  # type: ignore[return-value]


def _same_request(prior: Submission, user_id: UUID, task_id: str) -> Submission:
    if prior.submitted_by != user_id or prior.operaton_task_id != task_id:
        raise Conflict("This Idempotency-Key was used for another submission")
    if prior.status == "failed":
        raise Conflict("This submission failed; submit again with a new Idempotency-Key")
    return prior


async def decisions(ctx: ClientContext, case_id: UUID) -> list[dict[str, Any]]:
    """The case's submissions the engine took or may have taken, oldest first, as approval
    progress reads them (#52); a failed one never happened."""
    async with ctx.db.connect() as conn:
        return await decisions_in(conn, case_id)


async def decisions_in(conn: AsyncConnection, case_id: UUID) -> list[dict[str, Any]]:
    """`decisions` in the caller's transaction, each with its submission `id` and `status`."""
    rows = await conn.execute(
        text(
            "select s.id, s.task_def_key, s.outcome, s.submitted_by, u.name, s.created_at,"
            " s.status"
            " from app.submissions s left join app.users u on u.id = s.submitted_by"
            # a submission the engine took but not committed yet still starts a round, so a
            # resubmission awaiting the reconciler never shows the old round's decisions
            " where s.case_id = :c and s.status in ('pending', 'completed', 'committed')"
            " order by s.created_at, s.id"
        ),
        {"c": case_id},
    )
    return [dict(r) for r in rows.mappings()]


SELF_APPROVAL = "You submitted this or approved an earlier step; someone else must approve"


async def barred_approvers(ctx: ClientContext, view: "TaskView") -> set[UUID]:
    """Separation of duties (#217): who may not complete this approval step. The bar covers
    everyone who submitted the task it approves in this case (any round), and also anyone who
    decided another step of the same chain this round (so one person can't approve twice); and
    the initiator when a relative step fell back to the department's top level, as they may be
    in it. Empty for any other step, or when the approval allows it (every one before schema v3)."""
    return await _barred(ctx, view.release.workflow, view.task["taskDefinitionKey"], view.case)


async def _barred(
    ctx: ClientContext, workflow: Mapping[str, Any], key: str, case: "Case"
) -> set[UUID]:
    step = approvals.step_of(workflow, key)
    if step is None or policy.allows_self(step.approval, workflow.get("schema_version")):
        return set()
    seen = await decisions(ctx, case.id)
    starts = [i for i, d in enumerate(seen) if d["task_def_key"] == step.task["id"]]
    this_round = seen[starts[-1] + 1 :] if starts else seen
    barred = {seen[i]["submitted_by"] for i in starts} | {
        d["submitted_by"]
        for d in this_round
        if d["task_def_key"] in step.ids and d["task_def_key"] != key
    }
    initiator = await _fallen_back_to(ctx, workflow, step, key, case)
    return barred | ({initiator} if initiator else set())


ALREADY_DECIDED = "You already decided this step; someone else must decide the others"


async def _deciders(
    ctx: ClientContext, workflow: Mapping[str, Any], key: str, case: "Case"
) -> Counter[UUID]:
    """Issue 218: of an N-of-M approval step, how many of its instances each person decided this
    round (since its task was last submitted): one person may decide one. Empty for any other
    step."""
    step = approvals.step_of(workflow, key)
    if step is None or policy.mode(step.approval["chain"][step.ids.index(key)]) == "one":
        return Counter()
    this_round = approvals.this_round(step, await decisions(ctx, case.id))
    return Counter(d["submitted_by"] for d in this_round if d["task_def_key"] == key)


async def _fallen_back_to(
    ctx: ClientContext, workflow: Mapping[str, Any], step: Any, key: str, case: "Case"
) -> UUID | None:
    """The initiator, when this is a relative step with nobody above them (so it went to the
    department's top level at start); else None."""
    a = policy.approver(step.approval["chain"][step.ids.index(key)])
    if "relative" not in a:
        return None
    flow = _flow(workflow, case.flow)
    dept = policy.start_department(flow) if flow else None
    found = [d for d in workflow["org"]["departments"] if d["key"] == dept]
    if not found:
        return None
    async with ctx.db.connect() as conn:
        who = (
            await conn.execute(
                text("select created_by from app.cases where id = :c"), {"c": case.id}
            )
        ).scalar_one_or_none()
        if who is None:
            return None
        try:
            groups = (await person(conn, who)).groups
        except Unauthorized:
            return None
    try:
        policy.initiator_ups(found[0], groups, [int(a["up"])])
    except ValueError:
        return who
    return None


async def refuse_self_approval(ctx: ClientContext, view: "TaskView", user_id: UUID) -> None:
    """403 when `user_id` is barred from the step."""
    if user_id in await barred_approvers(ctx, view):
        raise Forbidden(SELF_APPROVAL)


async def submit(
    ctx: ClientContext,
    user_id: UUID,
    task_id: str,
    values: Mapping[str, Any],
    *,
    outcome: str | None = None,
    comment: str | None = None,
    reason: str | None = None,
    idempotency_key: str,
) -> Submission:
    """Validate, record `pending`, claim if unassigned, complete with the routing variables
    (`completed`), write the values (`committed`). The same key again returns the first result."""
    async with ctx.db.connect() as conn:
        prior = await _submission(conn, "idempotency_key = :v", idempotency_key)
    if prior is not None:
        return _same_request(prior, user_id, task_id)

    view = await open_task(ctx, user_id, task_id)
    refuse_if_with_another(view, user_id)
    if view.task.get("suspended"):  # the case is on hold (issue 220): the engine would refuse it
        raise Conflict("The case is on hold")
    if view.read_only_reason:  # separation of duties (#217): readable, not theirs to do
        raise Forbidden(view.read_only_reason)
    if not view.editable:
        raise NotFound("No such task")
    key = view.form_key
    merged, outcome, comment, uploads = await check(
        ctx, view, user_id, values, outcome, comment, reason
    )
    await refuse_self_approval(ctx, view, user_id)
    flow = _flow(view.release.workflow, view.case.flow)
    bosses = await field_managers(ctx, flow, merged) if flow else {}  # issue 256: 422 first

    try:
        async with ctx.db.begin() as conn:
            await _hold(conn, uploads)
            row = (
                (
                    await conn.execute(
                        text(
                            "insert into app.submissions (case_id, task_def_key, operaton_task_id,"
                            " form_key, release_version, values, outcome, comment, reason,"
                            " submitted_by, idempotency_key) values (:case, :tdk, :tid, :fk, :rv,"
                            f" :vals, :o, :c, :reason, :by, :key) returning {_SUB_COLUMNS}"
                        ).bindparams(bindparam("vals", type_=JSONB)),
                        {
                            "case": view.case.id,
                            "tdk": view.task["taskDefinitionKey"],
                            "tid": task_id,
                            "fk": key,
                            "rv": view.release.version,
                            "vals": merged,
                            "o": outcome,
                            "c": comment,
                            "reason": reason,
                            "by": user_id,
                            "key": idempotency_key,
                        },
                    )
                )
                .mappings()
                .one()
            )
    except IntegrityError:
        async with ctx.db.connect() as conn:
            prior = await _submission(conn, "idempotency_key = :v", idempotency_key)
        if prior is not None:  # the same key raced us in: theirs is the first result
            return _same_request(prior, user_id, task_id)
        # one live submission per task (submissions_one_per_task)
        raise Conflict("This task already has a submission being processed") from None
    except FileTaken:
        raise Conflict(FILE_GONE) from None
    sub = Submission(**row)
    tdk = view.task["taskDefinitionKey"]
    deciders = await _deciders(ctx, view.release.workflow, tdk, view.case)
    if deciders.get(user_id, 0) > 1:  # issue 218: two instances at once by one person
        await _set_status(ctx, sub.id, "failed", ALREADY_DECIDED)
        raise Forbidden(ALREADY_DECIDED)

    claimed = False
    try:
        if bosses:  # on the task's instance, before the step that reads them is created
            await ctx.operaton.set_variables(view.task["processInstanceId"], bosses)
        if view.task.get("assignee") is None:
            await ctx.operaton.claim(task_id, str(user_id))
            claimed = True
        if deciders:  # an N-of-M step: its decision, on the task itself for the audit
            await ctx.operaton.set_task_local(
                task_id, {"zm_decided_by": str(user_id), "zm_outcome": outcome}
            )
        await _complete(
            ctx,
            task_id,
            sub.engine_values(
                view.release.routing_vars.get(key, []),
                encode=encodes_lists(view.release.workflow),
                counts=count_names(view.release.workflow),
            ),
        )
    except ApiError as e:
        if claimed and refused(e):  # give the task back to its group, as it was
            try:
                await ctx.operaton.unclaim(task_id)
            except ApiError:
                # the submission's own id, not the task id from the URL (no log injection)
                _log.warning(
                    "couldn't unclaim the task of submission %s",
                    sub.id,
                    extra={"client": ctx.client.slug},
                )
        if not refused(e):
            # no clear answer (timeout, engine error): Operaton may have completed it, so the
            # submission stays pending and the reconciler settles it from the task's history
            await _set_status(ctx, sub.id, "pending", _reason(e))
            raise ServiceUnavailable(
                "The process engine didn't answer; your submission is saved and will finish shortly"
            ) from e
        await _set_status(ctx, sub.id, "failed", _reason(e))
        if _claimed(e):
            raise Conflict("Someone else has taken this task") from e
        raise
    await _set_status(ctx, sub.id, "completed")
    return await commit(ctx, sub.id)


LOCK_RETRIES = 3


async def _complete(ctx: ClientContext, task_id: str, values: Mapping[str, Any]) -> None:
    """Complete the task, again when it lost an optimistic lock: parallel instances of one
    step (issue 218) update the same counters, and the engine took none of the losing try."""
    for attempt in range(LOCK_RETRIES):
        try:
            await ctx.operaton.complete(task_id, values)
            return
        except OperatonError as e:
            if not e.locked or attempt == LOCK_RETRIES - 1:
                raise
            await asyncio.sleep(0.05 * (attempt + 1))


def refuse_if_with_another(view: TaskView, user_id: UUID) -> None:
    """409 "With <name>" when the task's assignee is another person (#232): taking it, or a
    delegate's help, comes first, and the submit's own claim would be refused anyway."""
    holder = view.task.get("assignee")
    if holder is not None and holder != str(user_id):
        raise Conflict(f"With {view.assignee_name or UNKNOWN_PERSON}")


async def set_follow_up(
    ctx: ClientContext, user_id: UUID, task_id: str, at: datetime | None
) -> TaskItem:
    """Put the task aside until `at` (or back with None): only for the one who holds it. 404
    for a task the user can't open, 409 "Take it first" for an unassigned one and "With <name>"
    for another person's, 422 for a time that is not in the future."""
    view = await open_task(ctx, user_id, task_id)
    if view.task.get("assignee") is None:
        raise Conflict("Take it first")
    refuse_if_with_another(view, user_id)
    if at is not None and at <= datetime.now(UTC):
        raise FormInvalid([FieldError(path="/at", message="Pick a time in the future")])
    await ctx.operaton.set_follow_up(task_id, at)
    # the holder hears when it returns: the worker emits `follow_up_due` (zm_worker.notify)
    return replace(view.item, follow_up=at)


async def check(
    ctx: ClientContext,
    view: TaskView,
    user_id: UUID,
    values: Mapping[str, Any],
    outcome: str | None,
    comment: str | None,
    reason: str | None,
) -> tuple[dict[str, Any], str | None, str | None, list[str]]:
    """Validate a submission of the open task, without recording it: `(values with the computed
    ones, outcome, comment, the document keys it uploads)`; 422 when it doesn't fit."""
    key = view.form_key
    merged = without_computed(view.release.forms[key], values)
    if outcome is not None:
        merged[f"{key}_outcome"] = outcome
    if comment is not None:
        merged[f"{key}_comment"] = comment
    flow = _flow(view.release.workflow, view.case.flow)
    # the fills first (S3-56 review): a rule over a filled field, and a filled field a rule
    # shows, read the filled value; a field its rule hides is then cleared (issue 221)
    merged = await filled(ctx, view.release.workflow, view.form, merged, view.case.id)
    hidden = form_rules.hidden_fields(view.form["schema"], merged)
    merged = _shown(view.form, merged)
    uploads = _document_keys(view.form, merged)
    documents = await _documents(
        ctx,
        uploads,
        # an upload no submission has committed yet (no version) is only its uploader's to submit
        "case_id = :c and task_def_key = :t and (version is not null or uploaded_by = :u)",
        {"c": view.case.id, "t": view.task["taskDefinitionKey"], "u": user_id},
    )
    _validate(
        view.form,
        merged,
        assignee_fields(flow) if flow else (),
        documents=documents,
        people=await people_for(ctx, flow, view.form) if flow else None,
    )
    outcome = merged.pop(f"{key}_outcome", None)
    comment = merged.pop(f"{key}_comment", None)
    # a rejection with reasons needs one of them (#52); nothing else takes one
    approvals.check_reason(
        approvals.step_of(view.release.workflow, view.task["taskDefinitionKey"]), outcome, reason
    )
    refuse_naming_self(view.release.workflow, view.task["taskDefinitionKey"], merged, user_id)
    # validated first, as on start; only what this sender could fill is theirs to compute
    merged = with_computed(
        view.release.forms[key], merged, view.form["schema"].get("properties", {})
    )
    # null, not left out: an earlier form's value of it must not drive a route
    merged |= dict.fromkeys(hidden & view.form["schema"].get("properties", {}).keys())
    return merged, outcome, comment, uploads


def _claimed(e: ApiError) -> bool:
    return isinstance(e, OperatonError) and e.upstream_type == "TaskAlreadyClaimedException"


def refused(e: ApiError) -> bool:
    """True when Operaton clearly didn't take the call: the task is gone, or Operaton answered
    with its own error, which it sends after rolling the command back (TaskResourceImpl.java:
    130-132): rejected values, a failing rule, someone else's claim. A timeout, an unreachable
    engine or a non-JSON answer (a proxy's 502) is no clear answer: it may have happened."""
    if isinstance(e, OperatonError):
        return e.upstream_type is not None or e.upstream_status == 400
    return True


def _reason(e: ApiError) -> str:
    kind = getattr(e, "upstream_type", None)
    return f"{type(e).__name__}{f' ({kind})' if kind else ''}: {e.detail}"


# --- reconciler (run by the worker) ----------------------------------------------------------


async def _engine_values(ctx: ClientContext, sub: Submission) -> dict[str, Any]:
    """`sub.engine_values` with its release's routing variables and list encoding."""
    async with ctx.db.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "select routing_vars -> :k as names, workflow from app.releases"
                    " where version = :v"
                ),
                {"k": sub.form_key, "v": sub.release_version},
            )
        ).one_or_none()
    names, workflow = (row.names, row.workflow) if row else (None, {})
    return sub.engine_values(
        list(names or []), encode=encodes_lists(workflow), counts=count_names(workflow)
    )


async def _bump_attempts(ctx: ClientContext, submission_id: UUID) -> None:
    async with ctx.db.begin() as conn:
        await conn.execute(
            text(
                "update app.submissions set attempts = attempts + 1, updated_at = now()"
                " where id = :id"
            ),
            {"id": submission_id},
        )


async def _fail(ctx: ClientContext, sub: Submission, reason: str) -> str:
    await _set_status(ctx, sub.id, "failed", reason)
    _log.error("submission %s failed: %s", sub.id, reason, extra={"client": ctx.client.slug})
    return "failed"


async def _reconcile_one(ctx: ClientContext, sub: Submission) -> str:
    """Settle one stuck submission. Only one live submission exists per task
    (submissions_one_per_task), so a completed task with this one still live was completed by
    it."""
    if sub.status == "completed":  # Operaton took it: only the values are missing
        await commit(ctx, sub.id)
        return "committed"
    try:
        task: Json | None = await ctx.operaton.get_task(sub.operaton_task_id)
    except NotFound:
        task = None
    if task is None:
        history = await ctx.operaton.history_task(sub.operaton_task_id)
        if history and history[0].get("endTime") and history[0].get("deleteReason") == "completed":
            await commit(ctx, sub.id)  # Operaton has it: write the values, don't complete again
            return "committed"
        return await _fail(ctx, sub, "the task ended without this submission")
    if sub.attempts >= 1:
        return await _fail(ctx, sub, "the task is still open after a retried completion")
    assignee = task.get("assignee")
    if assignee is not None and assignee != str(sub.submitted_by):
        return await _fail(ctx, sub, "someone else holds the task now")
    await _bump_attempts(ctx, sub.id)
    try:
        if assignee is None:
            await ctx.operaton.claim(sub.operaton_task_id, str(sub.submitted_by))
        await _complete(ctx, sub.operaton_task_id, await _engine_values(ctx, sub))
    except ApiError as e:
        if refused(e):
            return await _fail(ctx, sub, f"retry refused: {_reason(e)}")
        return "retried"  # no clear answer again: the next pass reads the task's history
    await _set_status(ctx, sub.id, "completed")
    await commit(ctx, sub.id)
    return "committed"


async def reconcile(
    ctx: ClientContext, older_than: float = 120.0, limit: int = 100
) -> Counter[str]:
    """Finish submissions stuck in `pending`/`completed` for more than `older_than` seconds.
    Each is handled under an advisory lock, so overlapping runs skip it."""
    counts: Counter[str] = Counter()
    async with ctx.db.connect() as conn:
        ids = (
            (
                await conn.execute(
                    text(
                        "select id from app.submissions where status in ('pending', 'completed')"
                        " and updated_at < now() - make_interval(secs => :age)"
                        " order by updated_at limit :n"
                    ),
                    {"age": older_than, "n": limit},
                )
            )
            .scalars()
            .all()
        )
    for submission_id in ids:
        async with ctx.db.connect() as lock:
            k = f"zm_reconcile:{submission_id}"
            got = (
                await lock.execute(text("select pg_try_advisory_lock(hashtext(:k))"), {"k": k})
            ).scalar_one()
            await lock.commit()
            if not got:
                counts["skipped"] += 1
                continue
            try:
                sub = await _submission(lock, "id = :v", submission_id)
                await lock.commit()
                if sub is None or sub.status not in UNFINISHED:
                    counts["skipped"] += 1
                else:
                    counts[await _reconcile_one(ctx, sub)] += 1
            except Exception:  # one bad row (or engine hiccup) mustn't stall the rest
                _log.exception(
                    "reconciling submission %s failed",
                    submission_id,
                    extra={"client": ctx.client.slug},
                )
                counts["error"] += 1
            finally:
                await lock.rollback()  # the advisory lock is per session: it survives this
                await lock.execute(text("select pg_advisory_unlock(hashtext(:k))"), {"k": k})
                await lock.commit()
    return counts
