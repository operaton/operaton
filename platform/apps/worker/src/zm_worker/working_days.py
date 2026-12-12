"""Working-day SLAs (issue 257): deadlines counted on the client's working days, in its timezone.

Operaton's business calendars count calendar time (`DueDateBusinessCalendar.resolveDuedate` adds
an ISO period to the start, v2.2.2), and a custom `BusinessCalendar` would need an engine plugin.
So the compiler gives each `count: working` SLA timer and task due a dormant `P3650D`
(`zm_compiler.compile.DORMANT`), and every pass this worker:

- finds the dormant timer jobs (`GET /job?timers=true&dueDates=gt_<now + 3000 days>`,
  JobQueryDto at v2.2.2) and tells which SLA each is from its job definition (`activityId`, and a
  task listener timer's `jobConfiguration` `<task>$taskListener~<listener id>`);
- counts the SLA's duration from the job's creation on working days (`add`) and sets it
  (`PUT /job/{id}/duedate`), and the task's `due` likewise (`PUT /task/{id}`);
- records each in `app.sla_adjusted`.

Nothing it hasn't adjusted fires: with the worker down the timers stay dormant, and when it is back
a deadline already past is set as it is and fires at the engine's next job acquisition.
"""

import logging
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text

from zm_api import releases
from zm_api.context import ClientContext
from zm_api.errors import NotFound
from zm_compiler.compile import _Compiler
from zm_schema import WorkflowV1
from zm_schema.models import Calendar, DeptLevel, Sla
from zm_schema.semantics import duration_seconds, stage_tasks
from zm_schema.subflows import flat_stage_models
from zm_schema.versioning import upgrade

log = logging.getLogger("zm_worker.working_days")

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DORMANT_AFTER = timedelta(days=3000)
"""A due date further ahead than this is a dormant `P3650D` one, not yet adjusted."""
_STAMP = "%Y-%m-%dT%H:%M:%S.000+0000"
_LISTENER = re.compile(r"^(?P<host>.+)_esc(?P<i>\d+)(?:_add|_del\d+)?$")


@dataclass(frozen=True)
class WorkCalendar:
    """A case's working days: the client's timezone and weekly offs, and the holidays that apply
    to it (company-wide, and its region's)."""

    tz: ZoneInfo = field(default_factory=lambda: ZoneInfo("Asia/Kolkata"))
    weekly_off: frozenset[int] = frozenset({6})
    holidays: frozenset[date] = frozenset()

    @classmethod
    def of(
        cls,
        calendar: Calendar | None,
        holidays: Iterable[tuple[date, str | None]] = (),
        region: str | None = None,
    ) -> "WorkCalendar":
        cal = calendar or Calendar()
        return cls(
            ZoneInfo(cal.timezone),
            frozenset(WEEKDAYS.index(d) for d in cal.weekly_off),
            frozenset(d for d, r in holidays if r is None or r == region),
        )

    def working(self, day: date) -> bool:
        return day.weekday() not in self.weekly_off and day not in self.holidays


def _split(duration: str) -> tuple[int, timedelta]:
    """(whole days, the rest) of an SLA duration."""
    days, rest = divmod(duration_seconds(duration), 86400)
    return days, timedelta(seconds=rest)


def _step(cal: WorkCalendar, day: date, by: int) -> date:
    """The working day `by` (±1) away from `day`. A week always has a working day (at most six
    are off), so only holidays could stop this: a year of them is refused."""
    for _ in range(366):
        day += timedelta(days=by)
        if cal.working(day):
            return day
    raise ValueError("no working day within a year")


def _at(day: date, clock: time, cal: WorkCalendar) -> datetime:
    return datetime.combine(day, clock, tzinfo=cal.tz)


def add(start: datetime, duration: str, cal: WorkCalendar) -> datetime:
    """`start` plus `duration`, its days counted on working days in the client's timezone: P2D
    from Friday 17:00 with Saturday and Sunday off is Tuesday 17:00. The hours are then added as
    clock time, and a result on a day off moves to the next working day, same time."""
    days, rest = _split(duration)
    local = start.astimezone(cal.tz)
    day = local.date()
    for _ in range(days):
        day = _step(cal, day, 1)
    end = _at(day, local.time(), cal) + rest
    if not cal.working(end.date()):
        end = _at(_step(cal, end.date(), 1), end.timetz(), cal)
    return end.astimezone(UTC)


def subtract(end: datetime, duration: str, cal: WorkCalendar) -> datetime:
    """`end` minus `duration`, the reverse of `add` (a reminder before a working-day due): a
    result on a day off moves back to the working day before, same time."""
    days, rest = _split(duration)
    local = end.astimezone(cal.tz)
    day = local.date()
    for _ in range(days):
        day = _step(cal, day, -1)
    start = _at(day, local.time(), cal) - rest
    if not cal.working(start.date()):
        start = _at(_step(cal, start.date(), -1), start.timetz(), cal)
    return start.astimezone(UTC)


# ── what the compiler made dormant ──────────────────────────────────────────


@dataclass
class Plan:
    """One release's working-day SLAs: the engine ids the compiler gave them, to durations."""

    calendar: Calendar | None = None
    due: dict[str, str] = field(default_factory=dict)
    """Task definition key -> its due duration."""
    timers: dict[str, str] = field(default_factory=dict)
    """`<task>_esc<i>` or `<task>_breach` -> the escalation's or breach's `after`."""
    remind: dict[str, list[str]] = field(default_factory=dict)
    """Task definition key -> its reminder windows."""


def _escalations(sla: Sla, fixed_level: bool) -> list[str]:
    """The `after` of each escalation the compiler times, in its `_esc<i>` order: as in
    `_Compiler.sla_args`, `holders_manager` is the worker's, and a step with no fixed level
    has no `next_level`."""
    return [
        e.after
        for e in sla.escalate
        if e.to != "holders_manager" and (fixed_level or e.to != "next_level")
    ]


def plan(wf: WorkflowV1) -> Plan:
    out = Plan(calendar=wf.org.calendar)

    def put(key: str, sla: Sla | None, fixed_level: bool) -> None:
        if sla is None or sla.count != "working":
            return
        if isinstance(sla.due, str):
            out.due[key] = sla.due
            out.remind[key] = list(sla.remind)
        for i, after in enumerate(_escalations(sla, fixed_level)):
            out.timers[f"{key}_esc{i}"] = after
        if sla.on_breach is not None:
            out.timers[f"{key}_breach"] = sla.on_breach.after

    for flow in wf.flows:
        for stage in flat_stage_models(wf, flow):
            for t, _, _ in stage_tasks(stage, ""):
                put(t.id, t.sla, True)
                if t.approval is not None:
                    steps = zip(_Compiler.approval_ids(t), t.approval.chain, strict=True)
                    for aid, step in steps:
                        put(aid, t.approval.sla, isinstance(step.approver, DeptLevel))
    return out


def timer_key(definition: dict[str, Any]) -> str:
    """The SLA id of a timer job's definition: a task listener timer's listener id without its
    `_add`/`_del<k>` suffix (`<task>_esc<i>`), else the boundary event's id (`<task>_breach`)."""
    config = definition.get("jobConfiguration") or ""
    _, sep, listener = config.partition("$taskListener~")
    if sep and (m := _LISTENER.fullmatch(listener)):
        return f"{m['host']}_esc{m['i']}"
    return definition.get("activityId") or ""


def _time(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%f%z")


async def holidays(ctx: ClientContext) -> list[tuple[date, str | None]]:
    async with ctx.db.connect() as conn:
        rows = (await conn.execute(text("select date, region from app.holidays"))).all()
    return [(d, r) for d, r in rows]


class Calendars:
    """Per pass: each release's plan, each case's region and its calendar."""

    def __init__(self, ctx: ClientContext, days_off: list[tuple[date, str | None]]) -> None:
        self.ctx, self.days_off = ctx, days_off
        self.plans: dict[int, Plan] = {}
        self.release_of: dict[str, int | None] = {}
        self.regions: dict[str, str | None] = {}

    async def plan(self, definition: str) -> Plan | None:
        if definition not in self.release_of:
            try:
                release = await releases.release_for_task(self.ctx, definition)
            except NotFound:
                self.release_of[definition] = None
            else:
                self.release_of[definition] = release.version
                if release.version not in self.plans:
                    doc = WorkflowV1.model_validate(
                        upgrade(dict(release.workflow)), context={"structural_only": True}
                    )
                    self.plans[release.version] = plan(doc)
        version = self.release_of[definition]
        return None if version is None else self.plans[version]

    async def of(self, found: Plan, instance: str) -> WorkCalendar:
        """The calendar of a case: its region's holidays too, when the client names a region
        field and the case has one."""
        region = None
        cal = found.calendar
        if cal is not None and cal.region_field is not None and instance:
            if instance not in self.regions:
                value = await self.ctx.operaton.variable(instance, cal.region_field)
                self.regions[instance] = value if isinstance(value, str) else None
            region = self.regions[instance]
        return WorkCalendar.of(cal, self.days_off, region)


async def _record(ctx: ClientContext, operaton_id: str, kind: str, due: datetime) -> None:
    async with ctx.db.begin() as conn:
        await conn.execute(
            text(
                "insert into app.sla_adjusted (operaton_id, kind, due_at)"
                " values (:i, :k, :d) on conflict do nothing"
            ),
            {"i": operaton_id, "k": kind, "d": due},
        )


async def adjust(ctx: ClientContext, now: datetime | None = None) -> Counter[str]:
    """Set the real due date of every dormant working-day timer and task: counts
    `timer_adjusted`, `due_adjusted` and `adjust_failed` (retried next pass: still dormant)."""
    now = now or datetime.now(UTC)
    out: Counter[str] = Counter()
    dormant = (now + DORMANT_AFTER).astimezone(UTC).strftime(_STAMP)
    jobs = await ctx.operaton.all_jobs({"timers": "true", "dueDates": f"gt_{dormant}"})
    # not a held case's (issue 220): a suspended task can't be updated; it waits for the resume
    tasks = await ctx.operaton.all_tasks({"dueAfter": dormant, "active": "true"})
    if not jobs and not tasks:
        return out
    cals = Calendars(ctx, await holidays(ctx))
    definitions: dict[str, dict[str, Any]] = {}
    for job in jobs:
        try:
            found = await cals.plan(job.get("processDefinitionId") or "")
            if found is None or not job.get("createTime"):
                continue
            jd = job.get("jobDefinitionId") or ""
            if jd not in definitions:
                definitions[jd] = await ctx.operaton.job_definition(jd)
            key = timer_key(definitions[jd])
            if key not in found.timers:
                continue
            cal = await cals.of(found, job.get("processInstanceId") or "")
            due = add(_time(job["createTime"]), found.timers[key], cal)
            await ctx.operaton.set_job_due(job["id"], due)
            await _record(ctx, job["id"], key, due)
            out["timer_adjusted"] += 1
        except Exception:  # the engine or database briefly down: still dormant, next pass
            log.warning("working-day timer not adjusted", extra={"client": ctx.client.slug})
            out["adjust_failed"] += 1
    for task in tasks:
        try:
            found = await cals.plan(task.get("processDefinitionId") or "")
            key = task.get("taskDefinitionKey") or ""
            if found is None or key not in found.due or not task.get("created"):
                continue
            cal = await cals.of(found, task.get("processInstanceId") or "")
            due = add(_time(task["created"]), found.due[key], cal)
            await ctx.operaton.set_task_due(task["id"], due)
            await _record(ctx, task["id"], "due", due)
            out["due_adjusted"] += 1
        except Exception:
            log.warning("working-day due not adjusted", extra={"client": ctx.client.slug})
            out["adjust_failed"] += 1
    return out
