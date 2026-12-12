"""Due-soon reminders (#219): email whoever a task is waiting on before it is due.

A window `w` of a task's SLA (`remind`) fires once, when `due - w <= now < due`. The pass claims
(Operaton task id, `remind:<w>`) in `app.sla_notices` before sending, so the next pass skips it;
a failed send deletes the claim, so the next pass retries. Escalation notices ("escalated to
you") aren't sent here: `zm_worker.notify` reads the same identity-link history (#231), which
also gives a claimed reminder an in-app `due_soon` event.
"""

import logging
import os
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import text

from zm_api import notifications, releases
from zm_api.context import ClientContext
from zm_api.errors import NotFound
from zm_compiler.compile import _Compiler
from zm_schema import WorkflowV1
from zm_schema.semantics import (
    LEVEL_GROUP,
    REGION_GROUP,
    ROLE_GROUP,
    duration_seconds,
    stage_tasks,
)
from zm_schema.subflows import flat_stage_models
from zm_schema.versioning import upgrade
from zm_worker import invites, working_days

log = logging.getLogger("zm_worker.reminders")


def windows(wf: WorkflowV1) -> dict[str, list[int]]:
    """Task definition key -> reminder windows in seconds, for tasks whose SLA has a due."""
    out: dict[str, list[int]] = {}
    for flow in wf.flows:
        for stage in flat_stage_models(wf, flow):  # a shared sub-flow's stages too (#252)
            for t, _, _ in stage_tasks(stage, ""):
                if t.sla and t.sla.due is not None and t.sla.remind:
                    out[t.id] = [duration_seconds(w) for w in t.sla.remind]
                sla = t.approval.sla if t.approval else None
                if sla and sla.due is not None and sla.remind:
                    for aid in _Compiler.approval_ids(t):
                        out[aid] = [duration_seconds(w) for w in sla.remind]
    return out


def _operaton_time(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000+0000")


_ACTIVE = "select u.id::text, u.email from app.users u {} and u.status = 'active'"


async def recipients_for(ctx: ClientContext, target: Mapping[str, Any]) -> list[tuple[str, str]]:
    """(user id, email) of the active people a target names: `{user: id}`, `{department, level}`
    (that level's members, `app.memberships`) or `{role: key}` (`app.role_holders`). The one
    resolution reminders (#219) and notifications (#231) share."""
    if "user" in target:
        where, params = "where u.id::text = :a", {"a": target["user"]}
    elif "department" in target:
        join = "join app.memberships m on m.user_id = u.id where m.department = :a"
        where, params = (
            f"{join} and m.level = :b",
            {"a": target["department"], "b": target["level"]},
        )
        if target.get("region"):  # issue 256: the level's members in one region
            where, params = f"{where} and m.region = :c", params | {"c": target["region"]}
    elif "role" in target:
        join = "join app.role_holders h on h.user_id = u.id where h.role = :a"
        where, params = join, {"a": target["role"]}
    else:
        return []
    async with ctx.db.connect() as conn:
        rows = (await conn.execute(text(_ACTIVE.format(where)), params)).all()
    return [(str(uid), str(email)) for uid, email in rows]


def group_target(group: str) -> dict[str, Any] | None:
    """The target an Operaton candidate group stands for (`<dept>__L<n>`, `role__<key>`,
    `<dept>__L<n>__r_<region>`)."""
    if REGION_GROUP.fullmatch(group):  # issue 256
        level, _, region = group.partition("__r_")
        dept, _, n = level.rpartition("__L")
        return {"department": dept, "level": int(n), "region": region}
    if LEVEL_GROUP.fullmatch(group):
        dept, _, level = group.rpartition("__L")
        return {"department": dept, "level": int(level)}
    if ROLE_GROUP.fullmatch(group):
        return {"role": group.removeprefix("role__")}
    return None


async def people(ctx: ClientContext, task: dict[str, Any]) -> list[tuple[str, str]]:
    """The assignee, else the candidate users and the members of the candidate groups."""
    targets: list[Mapping[str, Any]] = []
    if task.get("assignee"):
        targets.append({"user": task["assignee"]})
    else:
        for link in await ctx.operaton.identity_links(task["id"]):
            if link.get("userId"):
                targets.append({"user": link["userId"]})
            elif found := group_target(link.get("groupId") or ""):
                targets.append(found)
    out: dict[str, str] = {}
    for target in targets:
        for uid, email in await recipients_for(ctx, target):
            out.setdefault(email, uid)
    return [(uid, email) for email, uid in out.items()]


async def recipients(ctx: ClientContext, task: dict[str, Any]) -> list[str]:
    """Emails of the assignee, else of the candidate users and the members of the candidate
    groups (`<dept>__L<n>` from `app.memberships`, `role__<key>` from `app.role_holders`)."""
    return [email for _, email in await people(ctx, task)]


async def send(
    ctx: ClientContext, mail: httpx.AsyncClient | None, now: datetime | None = None
) -> Counter[str]:
    """Remind for every due task inside a window: counts `reminded`, `remind_failed`. The
    `due_soon` event (the bell, #231) is emitted every pass, mail or not; the email claim and send
    run only with a mail client, so a reminder missed without one goes out once there is one."""
    now = now or datetime.now(UTC)
    out: Counter[str] = Counter()
    # A task is reminded by the windows of its own release (its process definition's deployment),
    # not the active one's: a case on an older release keeps that release's SLA. Cached per
    # release within the pass; a task with no release or no windows is left alone.
    wins_of: dict[int, tuple[dict[str, list[int]], working_days.Plan]] = {}
    release_of: dict[str, int | None] = {}
    cals: working_days.Calendars | None = None  # issue 257: read once a working SLA reminds

    async def release_for(
        task: dict[str, Any],
    ) -> tuple[dict[str, list[int]], working_days.Plan] | None:
        definition = task.get("processDefinitionId") or ""
        if definition not in release_of:
            try:
                release = await releases.release_for_task(ctx, definition)
            except NotFound:
                release_of[definition] = None
            else:
                release_of[definition] = release.version
                if release.version not in wins_of:
                    doc = WorkflowV1.model_validate(
                        upgrade(dict(release.workflow)), context={"structural_only": True}
                    )
                    wins_of[release.version] = (windows(doc), working_days.plan(doc))
        version = release_of[definition]
        return None if version is None else wins_of[version]

    async def starts(task: dict[str, Any], due: datetime) -> list[tuple[int, datetime]]:
        """(window in seconds, when it opens) of each reminder of the task: `due - w`, or for a
        working-day SLA (issue 257) `w` before due on working days."""
        nonlocal cals
        found = await release_for(task)
        if found is None:
            return []
        wins, wplan = found
        key = task["taskDefinitionKey"]
        if key not in wplan.remind:
            return [(w, due - timedelta(seconds=w)) for w in wins.get(key, [])]
        if cals is None:
            cals = working_days.Calendars(ctx, await working_days.holidays(ctx))
        cal = await cals.of(wplan, task.get("processInstanceId") or "")
        return [
            (duration_seconds(w), working_days.subtract(due, w, cal)) for w in wplan.remind[key]
        ]

    async def _local(task: dict[str, Any], due: datetime) -> str:
        """The due date in the client's timezone (issue 257), e.g. `15 Dec 2026 17:00 IST`."""
        found = await release_for(task)
        calendar = found[1].calendar if found else None
        tz = ZoneInfo(calendar.timezone if calendar else "Asia/Kolkata")
        return f"{due.astimezone(tz):%d %b %Y %H:%M %Z}"

    # every task with a due still ahead: which windows apply depends on its release
    # not a held case's (issue 220): its tasks are suspended and can't be submitted
    found = await ctx.operaton.all_tasks({"dueAfter": _operaton_time(now), "active": "true"})
    base = os.environ.get("CLIENT_APP_BASE_URL", "").rstrip("/")
    cases: dict[str, Any] | None = None  # task id -> case: read once, when a reminder is claimed
    for task in found:
        if not task.get("due"):
            continue
        due = datetime.fromisoformat(task["due"])
        for w, opens in await starts(task, due):
            if not opens <= now < due:
                continue
            kind = f"remind:{w}"
            who = await people(ctx, task)
            if cases is None:
                cases = await _cases_of(ctx, found)
            if (case := cases.get(task["id"])) is not None:  # #231: the bell hears of it too
                async with ctx.db.begin() as conn:
                    await notifications.emit(
                        conn,
                        "due_soon",
                        case.id,
                        f"due_soon:{task['id']}:{w}",
                        task_id=task["id"],
                        task_key=task["taskDefinitionKey"],
                        payload={"users": [uid for uid, _ in who], "name": task["name"]},
                    )
            if mail is None:
                continue  # nothing claimed: the email goes out once mail is configured
            async with ctx.db.begin() as conn:
                claimed = (
                    await conn.execute(
                        text(
                            "insert into app.sla_notices (operaton_task_id, kind)"
                            " values (:t, :k) on conflict do nothing returning 1"
                        ),
                        {"t": task["id"], "k": kind},
                    )
                ).first()
            if claimed is None:
                continue
            try:
                for _, to in who:
                    await invites.email(
                        mail,
                        to,
                        f"Due soon: {task['name']}",
                        f"{task['name']} is due {await _local(task, due)}. Open it: {base}\n",
                        f"{task['id']}:{kind}:{to}",
                    )
            except httpx.HTTPError as e:
                status = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else None
                log.warning(
                    "reminder not sent (%s)",
                    status or type(e).__name__,
                    extra={"client": ctx.client.slug},
                )
                async with ctx.db.begin() as conn:
                    await conn.execute(
                        text(
                            "delete from app.sla_notices where operaton_task_id = :t and kind = :k"
                        ),
                        {"t": task["id"], "k": kind},
                    )
                out["remind_failed"] += 1
                continue
            out["reminded"] += 1
    return out


def manager_escalations(wf: WorkflowV1) -> dict[str, list[tuple[int, int]]]:
    """Issue 256: task definition key -> (index in its SLA's `escalate`, seconds after creation)
    of each `to: holders_manager` escalation (an approval's for each of its steps)."""
    out: dict[str, list[tuple[int, int]]] = {}

    def found(sla: Any) -> list[tuple[int, int]]:
        return [
            (i, duration_seconds(e.after))
            for i, e in enumerate(sla.escalate if sla else [])
            if e.to == "holders_manager"
        ]

    for flow in wf.flows:
        for stage in flat_stage_models(wf, flow):
            for t, _, _ in stage_tasks(stage, ""):
                if mine := found(t.sla):
                    out[t.id] = mine
                if t.approval and (mine := found(t.approval.sla)):
                    for aid in _Compiler.approval_ids(t):
                        out[aid] = mine
    return out


def _time(value: str) -> datetime:
    """An Operaton time (`2026-12-05T10:00:00.000+0000`) as an aware datetime."""
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%f%z")


async def escalate_to_managers(ctx: ClientContext, now: datetime | None = None) -> Counter[str]:
    """Issue 256: when a `holders_manager` escalation of a held task comes due, its holder's
    reporting manager may do it too (`POST /task/{id}/identity-links`, candidate) and hears of it
    (an `escalated` event). Once per (task, escalation), claimed in `app.sla_notices` like a
    reminder; a failed call drops the claim for the next pass. An unheld task waits until someone
    holds it; a holder with no (active) manager is claimed and counted, nothing more. Counts
    `escalated_to_manager`, `no_manager`, `escalate_failed`."""
    now = now or datetime.now(UTC)
    out: Counter[str] = Counter()
    of_release: dict[int, dict[str, list[tuple[int, int]]]] = {}
    release_of: dict[str, int | None] = {}

    async def due_for(task: dict[str, Any]) -> list[tuple[int, int]]:
        definition = task.get("processDefinitionId") or ""
        if definition not in release_of:
            try:
                release = await releases.release_for_task(ctx, definition)
            except NotFound:
                release_of[definition] = None
            else:
                release_of[definition] = release.version
                if release.version not in of_release:
                    doc = WorkflowV1.model_validate(
                        upgrade(dict(release.workflow)), context={"structural_only": True}
                    )
                    of_release[release.version] = manager_escalations(doc)
        version = release_of[definition]
        return [] if version is None else of_release[version].get(task["taskDefinitionKey"], [])

    found = await ctx.operaton.all_tasks({"assigned": "true", "active": "true"})
    cases: dict[str, Any] | None = None
    for task in found:
        if not task.get("created") or not task.get("assignee"):
            continue
        for i, after in await due_for(task):
            if _time(task["created"]) + timedelta(seconds=after) > now:
                continue
            kind = f"escalate_manager:{i}"
            async with ctx.db.begin() as conn:
                claimed = (
                    await conn.execute(
                        text(
                            "insert into app.sla_notices (operaton_task_id, kind)"
                            " values (:t, :k) on conflict do nothing returning 1"
                        ),
                        {"t": task["id"], "k": kind},
                    )
                ).first()
                if claimed is None:
                    continue
                manager = (
                    await conn.execute(
                        text(
                            "select m.id::text from app.users u join app.users m"
                            " on m.id = u.reports_to and m.status = 'active'"
                            " where u.id::text = :a"
                        ),
                        {"a": task["assignee"]},
                    )
                ).scalar_one_or_none()
            if manager is None:
                out["no_manager"] += 1
                continue
            try:
                await ctx.operaton.add_candidate_user(task["id"], manager)
            except Exception:  # engine down: the next pass tries again
                log.warning("manager escalation not added", extra={"client": ctx.client.slug})
                async with ctx.db.begin() as conn:
                    await conn.execute(
                        text(
                            "delete from app.sla_notices where operaton_task_id = :t and kind = :k"
                        ),
                        {"t": task["id"], "k": kind},
                    )
                out["escalate_failed"] += 1
                continue
            if cases is None:
                cases = await _cases_of(ctx, found)
            if (case := cases.get(task["id"])) is not None:
                async with ctx.db.begin() as conn:
                    await notifications.emit(
                        conn,
                        "escalated",
                        case.id,
                        f"escalated:{task['id']}:{kind}",
                        task_id=task["id"],
                        task_key=task["taskDefinitionKey"],
                        payload={"user": manager, "name": task["name"]},
                    )
            out["escalated_to_manager"] += 1
    return out


async def _cases_of(ctx: ClientContext, found: list[dict[str, Any]]) -> dict[str, Any]:
    """Task id -> its case: a task of a stage process finds it through its instance's business
    key; a task of no case of ours is left out."""
    from zm_api import tasks

    instances = await ctx.operaton.process_instances(
        sorted({t["processInstanceId"] for t in found if t.get("processInstanceId")})
    )
    business = {i["id"]: i.get("businessKey") for i in instances}
    async with ctx.db.connect() as conn:
        by_code = await tasks._cases_by_code(conn, [k for k in business.values() if k])
    return {
        t["id"]: by_code[key]
        for t in found
        if (key := business.get(t.get("processInstanceId"))) in by_code
    }
