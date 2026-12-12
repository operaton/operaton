"""Working-day SLAs (issue 257): the arithmetic, and the pass that wakes dormant timers, against a
mock engine and a stand-in database."""

import asyncio
import copy
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from zm_api import releases
from zm_api.errors import NotFound
from zm_schema import WorkflowV1
from zm_schema.models import Calendar
from zm_schema.versioning import upgrade
from zm_worker import working_days as wd

IST = ZoneInfo("Asia/Kolkata")
SAT_SUN = Calendar(weekly_off=["sat", "sun"])


def ist(*args: int) -> datetime:
    return datetime(*args, tzinfo=IST)  # type: ignore[misc]


def cal(holidays: list[tuple[date, str | None]] = (), region: str | None = None, **kw: Any):  # type: ignore[assignment]
    return wd.WorkCalendar.of(Calendar(**kw) if kw else SAT_SUN, holidays, region)


# ── arithmetic ──


def test_two_working_days_from_friday_evening_is_tuesday_evening() -> None:
    friday = ist(2026, 12, 11, 17, 0)
    assert wd.add(friday, "P2D", cal()) == ist(2026, 12, 15, 17, 0)
    # the default calendar: Asia/Kolkata, only Sunday off
    assert wd.add(friday, "P2D", wd.WorkCalendar.of(None)) == ist(2026, 12, 14, 17, 0)
    # calendar time would have been Sunday
    assert friday + timedelta(days=2) == ist(2026, 12, 13, 17, 0)


def test_a_monday_holiday_moves_it_to_wednesday() -> None:
    off = [(date(2026, 12, 14), None)]
    assert wd.add(ist(2026, 12, 11, 17, 0), "P2D", cal(off)) == ist(2026, 12, 16, 17, 0)


def test_a_regional_holiday_moves_only_its_regions_cases() -> None:
    off = [(date(2026, 12, 14), "ka")]
    friday = ist(2026, 12, 11, 17, 0)
    assert wd.add(friday, "P2D", cal(off, "ka")) == ist(2026, 12, 16, 17, 0)
    assert wd.add(friday, "P2D", cal(off, "mh")) == ist(2026, 12, 15, 17, 0)
    assert wd.add(friday, "P2D", cal(off)) == ist(2026, 12, 15, 17, 0)


def test_the_timezone_decides_the_day() -> None:
    """23:30 UTC on Friday is 05:00 Saturday in India: counting starts from Saturday."""
    late = datetime(2026, 12, 11, 23, 30, tzinfo=UTC)
    assert wd.add(late, "P1D", cal()) == ist(2026, 12, 14, 5, 0)
    # in London it's still Friday
    london = wd.WorkCalendar.of(Calendar(timezone="Europe/London", weekly_off=["sat", "sun"]))
    assert wd.add(late, "P1D", london) == datetime(2026, 12, 14, 23, 30, tzinfo=UTC)


def test_month_and_year_ends_and_hours() -> None:
    off = [(date(2027, 1, 1), None)]
    assert wd.add(ist(2026, 12, 31, 10, 0), "P1D", cal(off)) == ist(2027, 1, 4, 10, 0)
    assert wd.add(ist(2026, 11, 30, 10, 0), "P1D", cal()) == ist(2026, 12, 1, 10, 0)
    # hours are clock time; landing on a day off moves to the next working day
    assert wd.add(ist(2026, 12, 11, 20, 0), "PT6H", cal()) == ist(2026, 12, 14, 2, 0)
    assert wd.add(ist(2026, 12, 10, 9, 0), "P1DT2H", cal()) == ist(2026, 12, 11, 11, 0)
    # from a day off, the next working day is the first one counted
    assert wd.add(ist(2026, 12, 12, 9, 0), "P1D", cal()) == ist(2026, 12, 14, 9, 0)


def test_subtract_is_the_reverse_for_reminders() -> None:
    assert wd.subtract(ist(2026, 12, 15, 17, 0), "P2D", cal()) == ist(2026, 12, 11, 17, 0)
    assert wd.subtract(ist(2026, 12, 15, 17, 0), "PT4H", cal()) == ist(2026, 12, 15, 13, 0)
    # 12 hours before Monday 10:00 is Sunday night: back to Friday, same time
    assert wd.subtract(ist(2026, 12, 14, 10, 0), "PT12H", cal()) == ist(2026, 12, 11, 22, 0)


def test_a_year_of_holidays_is_refused() -> None:
    every = [(date(2026, 1, 1) + timedelta(days=i), None) for i in range(800)]
    with pytest.raises(ValueError, match="no working day"):
        wd.add(ist(2026, 1, 1, 9, 0), "P1D", cal(every))


# ── what the compiler made dormant ──


def doc(raw: dict[str, Any]) -> WorkflowV1:
    return WorkflowV1.model_validate(upgrade(copy.deepcopy(raw)))


WORKFLOW: dict[str, Any] = {
    "schema_version": 2,
    "org": {
        "departments": [
            {"key": "bd", "name": "BD", "levels": [{"n": 1, "name": "E"}, {"n": 2, "name": "M"}]}
        ],
        "calendar": {"timezone": "Asia/Kolkata", "weekly_off": ["sat", "sun"]},
    },
    "flows": [
        {
            "key": "f",
            "name": "F",
            "case_label": "Site",
            "case_code": {"pattern": "T-{seq:3}"},
            "start": {"performers": [{"initiator": True}], "form": "start"},
            "stages": [
                {
                    "key": "s",
                    "name": "S",
                    "department": "bd",
                    "tasks": [
                        {
                            "id": "check",
                            "name": "Check",
                            "performer": {"department": "bd", "level": 1},
                            "sla": {
                                "due": "P2D",
                                "remind": ["PT4H"],
                                "count": "working",
                                "escalate": [
                                    {"after": "P1D", "to": "holders_manager"},
                                    {"after": "P1D", "to": "next_level"},
                                ],
                                "on_breach": {"after": "P3D", "do": "close_case"},
                            },
                        },
                        {
                            "id": "plain",
                            "name": "Plain",
                            "performer": {"department": "bd", "level": 1},
                            "sla": {"due": "P2D"},
                        },
                    ],
                }
            ],
        }
    ],
    "fields": {"site": {"type": "text", "label": "Site"}},
    "forms": {"start": {"sections": [{"key": "a", "title": "A", "rows": [[{"field": "site"}]]}]}},
}


def test_plan_names_the_compilers_ids_and_skips_calendar_slas() -> None:
    found = wd.plan(doc(WORKFLOW))
    assert found.due == {"check": "P2D"}  # `plain` counts calendar time: the engine's own
    # holders_manager is the worker's: next_level is the compiled `_esc0`
    assert found.timers == {"check_esc0": "P1D", "check_breach": "P3D"}
    assert found.remind == {"check": ["PT4H"]}


def test_plan_of_an_approvals_steps() -> None:
    wf = copy.deepcopy(WORKFLOW)
    task = wf["flows"][0]["stages"][0]["tasks"][1]
    task["approval"] = {
        "chain": [{"approver": {"department": "bd", "level": 1}}],
        "sla": {"count": "working", "escalate": [{"after": "P1D", "to": "next_level"}]},
    }
    found = wd.plan(doc(wf))
    (aid,) = [k for k in found.timers if k != "check_esc0" and k != "check_breach"]
    assert aid.startswith("plain__appr") and aid.endswith("_esc0")


def test_timer_key_reads_the_job_definition() -> None:
    listener = {"activityId": "check", "jobConfiguration": "check$taskListener~check_esc0_add"}
    assert wd.timer_key(listener) == "check_esc0"
    deleted = {"activityId": "check", "jobConfiguration": "check$taskListener~check_esc1_del0"}
    assert wd.timer_key(deleted) == "check_esc1"
    assert wd.timer_key({"activityId": "check_breach", "jobConfiguration": "check_breach"}) == (
        "check_breach"
    )


# ── the pass ──

FRIDAY = ist(2026, 12, 11, 17, 0)
STAMP = "%Y-%m-%dT%H:%M:%S.000+0000"


def stamp(at: datetime) -> str:
    return at.astimezone(UTC).strftime(STAMP)


class Db:
    def __init__(self, holidays: list[tuple[date, str | None]] = ()) -> None:  # type: ignore[assignment]
        self.holidays, self.adjusted = list(holidays), {}

    def connect(self) -> "Db":
        return self

    begin = connect

    async def __aenter__(self) -> "Db":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def execute(self, query: Any, params: dict[str, Any] | None = None) -> Any:
        sql, p = str(query), params or {}
        if "from app.holidays" in sql:
            return SimpleNamespace(all=lambda: self.holidays)
        assert "insert into app.sla_adjusted" in sql
        self.adjusted.setdefault((p["i"], p["k"]), p["d"])
        return SimpleNamespace()


class Engine:
    """Timer jobs and tasks; a job or task is dormant until its due date is set."""

    def __init__(self, created: datetime, region: str | None = None) -> None:
        dormant = stamp(created + timedelta(days=3650))
        base = {"processDefinitionId": "def1", "processInstanceId": "p1"}
        self.jobs = {
            "j_esc": {**base, "id": "j_esc", "jobDefinitionId": "d_esc", "dueDate": dormant},
            "j_breach": {**base, "id": "j_breach", "jobDefinitionId": "d_br", "dueDate": dormant},
            "j_other": {**base, "id": "j_other", "jobDefinitionId": "d_x", "dueDate": dormant},
        }
        for j in self.jobs.values():
            j["createTime"] = stamp(created)
        self.definitions = {
            "d_esc": {"activityId": "check", "jobConfiguration": "check$taskListener~check_esc0"},
            "d_br": {"activityId": "check_breach", "jobConfiguration": "check_breach"},
            "d_x": {"activityId": "elsewhere", "jobConfiguration": "elsewhere"},
        }
        self.tasks = {
            "t1": {
                **base,
                "id": "t1",
                "taskDefinitionKey": "check",
                "created": stamp(created),
                "due": dormant,
            }
        }
        self.region, self.queries, self.fail = region, [], 0

    async def all_jobs(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        self.queries.append(query)
        after = query["dueDates"].removeprefix("gt_")
        return [j for j in self.jobs.values() if j["dueDate"] > after]

    async def all_tasks(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        return [t for t in self.tasks.values() if t["due"] > query["dueAfter"]]

    async def job_definition(self, definition_id: str) -> dict[str, Any]:
        return self.definitions[definition_id]

    async def variable(self, instance: str, name: str) -> Any:
        assert name == "state"
        return self.region

    async def set_job_due(self, job_id: str, at: datetime) -> None:
        if self.fail:
            self.fail -= 1
            raise RuntimeError("engine down")
        self.jobs[job_id]["dueDate"] = stamp(at)

    async def set_task_due(self, task_id: str, at: datetime) -> None:
        self.tasks[task_id]["due"] = stamp(at)


def release_of(workflow: dict[str, Any]) -> Any:
    async def lookup(ctx: Any, definition: str) -> SimpleNamespace:
        if definition != "def1":
            raise NotFound("no release")
        return SimpleNamespace(version=1, workflow=workflow)

    return lookup


@pytest.fixture(autouse=True)
def release(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(releases, "release_for_task", release_of(WORKFLOW))


def run(db: Db, engine: Engine, now: datetime) -> Counter[str]:
    ctx = SimpleNamespace(db=db, operaton=engine, client=SimpleNamespace(slug="p"))
    return asyncio.run(wd.adjust(ctx, now=now))


def test_the_pass_sets_each_timer_and_the_due_once() -> None:
    db, engine = Db(), Engine(FRIDAY)
    now = FRIDAY + timedelta(minutes=1)
    assert run(db, engine, now) == Counter(timer_adjusted=2, due_adjusted=1)
    assert engine.tasks["t1"]["due"] == stamp(ist(2026, 12, 15, 17, 0))  # Tuesday 17:00 IST
    assert engine.jobs["j_esc"]["dueDate"] == stamp(ist(2026, 12, 14, 17, 0))  # P1D: Monday
    assert engine.jobs["j_breach"]["dueDate"] == stamp(ist(2026, 12, 16, 17, 0))  # P3D
    assert engine.jobs["j_other"]["dueDate"] > stamp(FRIDAY + timedelta(days=3000))  # not ours
    assert set(db.adjusted) == {
        ("j_esc", "check_esc0"),
        ("j_breach", "check_breach"),
        ("t1", "due"),
    }
    # idempotent: what's set is no longer dormant, so the next pass finds nothing to do
    assert run(db, engine, now) == Counter()


def test_holidays_and_regions_in_the_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    wf = copy.deepcopy(WORKFLOW)
    wf["org"]["regions"] = [{"key": "ka", "name": "Karnataka"}, {"key": "mh", "name": "MH"}]
    wf["org"]["calendar"]["region_field"] = "state"
    wf["fields"]["state"] = {
        "type": "select",
        "label": "State",
        "options": [{"id": "ka", "label": "Karnataka"}, {"id": "mh", "label": "MH"}],
    }
    wf["forms"]["start"]["sections"][0]["rows"].append([{"field": "state"}])
    monkeypatch.setattr(releases, "release_for_task", release_of(wf))
    monday_in_ka = [(date(2026, 12, 14), "ka")]
    engine = Engine(FRIDAY, region="mh")
    run(Db(monday_in_ka), engine, FRIDAY)
    assert engine.tasks["t1"]["due"] == stamp(ist(2026, 12, 15, 17, 0))  # Maharashtra: as is
    engine = Engine(FRIDAY, region="ka")
    run(Db(monday_in_ka), engine, FRIDAY)
    assert engine.tasks["t1"]["due"] == stamp(ist(2026, 12, 16, 17, 0))  # Karnataka: Wednesday


def test_with_the_worker_down_nothing_fires_early_and_it_catches_up() -> None:
    """The timers stay dormant while no pass runs; the first pass after the due time sets past
    due dates, which the engine's job executor runs at once."""
    db, engine = Db(), Engine(FRIDAY)
    later = ist(2026, 12, 20, 9, 0)  # the worker is back days after every deadline
    for job in engine.jobs.values():  # still dormant: nothing fires on Monday or Tuesday
        assert job["dueDate"] > stamp(later + timedelta(days=3000))
    assert run(db, engine, later) == Counter(timer_adjusted=2, due_adjusted=1)
    assert engine.jobs["j_esc"]["dueDate"] < stamp(later)
    assert engine.jobs["j_breach"]["dueDate"] < stamp(later)


def test_an_engine_failure_is_retried_next_pass() -> None:
    db, engine = Db(), Engine(FRIDAY)
    engine.fail = 1
    first = run(db, engine, FRIDAY)
    assert first["adjust_failed"] == 1 and first["timer_adjusted"] == 1
    assert run(db, engine, FRIDAY) == Counter(timer_adjusted=1)


def test_nothing_dormant_reads_no_holidays() -> None:
    engine = Engine(FRIDAY)
    engine.jobs.clear()
    engine.tasks.clear()
    assert run(Db(), engine, FRIDAY) == Counter()


def test_a_job_of_another_release_is_left_alone() -> None:
    engine = Engine(FRIDAY)
    for j in engine.jobs.values():
        j["processDefinitionId"] = "elsewhere"
    engine.tasks.clear()
    assert run(Db(), engine, FRIDAY) == Counter()
