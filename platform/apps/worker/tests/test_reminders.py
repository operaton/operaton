"""Due-soon reminders (#219): a frozen clock, a mock engine and a mail sink; no database."""

import asyncio
import copy
import json
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from zm_api import releases
from zm_worker import reminders

NOW = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
CASE_ID = uuid.uuid4()
WORKFLOW = {
    "schema_version": 2,
    "org": {"departments": [{"key": "bd", "name": "BD", "levels": [{"n": 1, "name": "Exec"}]}]},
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
                            "sla": {"due": "P2D", "remind": ["PT4H"]},
                        }
                    ],
                }
            ],
        }
    ],
    "fields": {"site": {"type": "text", "label": "Site"}},
    "forms": {"start": {"sections": [{"key": "a", "title": "A", "rows": [[{"field": "site"}]]}]}},
}


class Db:
    """`ctx.db`: the claim table and who sits in which group."""

    def __init__(self) -> None:
        self.claims: set[tuple[str, str]] = set()
        self.members = {"bd__L1": ["ana@x.test", "ben@x.test"]}
        self.active_user = {"u1": "ana@x.test"}
        self.events: dict[str, dict[str, Any]] = {}

    def connect(self) -> "Db":
        return self

    begin = connect

    async def __aenter__(self) -> "Db":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def execute(self, query: Any, params: dict[str, Any] | None = None) -> Any:
        sql, p = str(query), params or {}
        if "insert into app.sla_notices" in sql:
            key = (p["t"], p["k"])
            new = key not in self.claims
            self.claims.add(key)
            return SimpleNamespace(first=lambda: (1,) if new else None)
        if "delete from app.sla_notices" in sql:
            self.claims.discard((p["t"], p["k"]))
            return SimpleNamespace()
        if "from app.cases where code" in sql:
            case = {
                "id": CASE_ID,
                "code": "T-001",
                "flow": "f",
                "release_version": 1,
                "process_instance_id": "p1",
                "created_at": NOW,
                "started_version": 1,
                "status_key": None,
                "status_label": None,
            }
            return SimpleNamespace(mappings=lambda: iter([case]))
        if "insert into app.events" in sql:
            new = p["dedupe"] not in self.events
            self.events.setdefault(p["dedupe"], p)
            return SimpleNamespace(scalar_one_or_none=lambda: 1 if new else None)
        if "from app.holidays" in sql:  # issue 257: none
            return SimpleNamespace(all=lambda: [])
        if "app.memberships" in sql:
            rows = [(e.split("@")[0], e) for e in self.members[f"{p['a']}__L{p['b']}"]]
        else:
            rows = [(p["a"], self.active_user[p["a"]])]
        return SimpleNamespace(all=lambda: rows)


class Engine:
    def __init__(self, tasks: list[dict[str, Any]]) -> None:
        self.tasks, self.queries = tasks, []

    async def all_tasks(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        self.queries.append(query)
        # as Operaton's `active=true`: no suspended task (a held case's, issue 220)
        return [t for t in self.tasks if not (query.get("active") and t.get("suspended"))]

    async def identity_links(self, task_id: str) -> list[dict[str, Any]]:
        return [{"groupId": "bd__L1", "type": "candidate"}]

    async def process_instances(self, ids: list[str]) -> list[dict[str, Any]]:
        return [{"id": i, "businessKey": "T-001"} for i in ids]


def with_remind(*windows: str) -> dict[str, Any]:
    """WORKFLOW with the task's reminder windows replaced."""
    wf = copy.deepcopy(WORKFLOW)
    wf["flows"][0]["stages"][0]["tasks"][0]["sla"]["remind"] = list(windows)
    return wf


def due_in(**kw: float) -> str:
    return (NOW + timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%S.000+0000")


def task(**kw: Any) -> dict[str, Any]:
    return {
        "id": "t1",
        "name": "Check",
        "taskDefinitionKey": "check",
        "processInstanceId": "p1",
        **kw,
    }


def run(
    db: Db, tasks: list[dict[str, Any]], fail: list[bool] | None = None, mailed: bool = True
) -> tuple[Counter[str], list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []

    def resend(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        if fail and fail.pop(0):
            return httpx.Response(500)
        return httpx.Response(200, json={"id": "e"})

    async def go() -> Counter[str]:
        ctx = SimpleNamespace(db=db, operaton=Engine(tasks), client=SimpleNamespace(slug="p"))
        if not mailed:
            return await reminders.send(ctx, None, now=NOW)
        async with httpx.AsyncClient(transport=httpx.MockTransport(resend)) as mail:
            return await reminders.send(ctx, mail, now=NOW)

    return asyncio.run(go()), sent


def release_of(by_definition: dict[str, tuple[int, dict[str, Any]]]) -> Any:
    """A stand-in for `releases.release_for_task`: process definition id -> (version, workflow);
    any other definition is release 1 of WORKFLOW. Counts its lookups in `.calls`."""

    async def lookup(ctx: Any, definition: str) -> SimpleNamespace:
        lookup.calls += 1  # type: ignore[attr-defined]
        version, workflow = by_definition.get(definition, (1, WORKFLOW))
        return SimpleNamespace(version=version, workflow=workflow)

    lookup.calls = 0  # type: ignore[attr-defined]
    return lookup


@pytest.fixture(autouse=True)
def mail_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(releases, "release_for_task", release_of({}))
    monkeypatch.setenv("EMAIL_FROM", "Z <noreply@x.test>")
    monkeypatch.setenv("CLIENT_APP_BASE_URL", "https://app.x.test")


def test_a_due_soon_task_is_reminded_once_across_two_passes() -> None:
    db = Db()
    soon = [task(due=due_in(hours=3))]
    first, sent = run(db, soon)
    assert first == Counter(reminded=1) and len(sent) == 2  # both members of bd__L1
    assert list(db.events) == ["due_soon:t1:14400"]  # #231: the bell hears of it once
    second, sent2 = run(db, soon)
    assert second == Counter() and sent2 == []
    # outside the 4 h window, or already due: nothing
    assert run(Db(), [task(due=due_in(hours=5))])[0] == Counter()
    assert run(Db(), [task(due=due_in(hours=-1))])[0] == Counter()


def test_a_held_cases_task_is_not_reminded() -> None:
    held = [{**task(due=due_in(hours=3)), "suspended": True}]
    assert run(Db(), held) == (Counter(), [])


def test_a_failed_send_is_retried_next_pass() -> None:
    db = Db()
    soon = [task(due=due_in(hours=1))]
    first, _ = run(db, soon, fail=[True])
    assert first == Counter(remind_failed=1) and db.claims == set()
    second, _ = run(db, soon)
    assert second == Counter(reminded=1) and len(db.claims) == 1


def test_recipients_are_the_assignee_else_the_candidate_groups_members() -> None:
    _, sent = run(Db(), [task(due=due_in(hours=1), assignee="u1")])
    assert [m["to"] for m in sent] == [["ana@x.test"]]
    _, sent = run(Db(), [task(due=due_in(hours=1))])
    assert sorted(m["to"][0] for m in sent) == ["ana@x.test", "ben@x.test"]


def test_without_mail_the_event_is_emitted_and_the_email_waits() -> None:
    db = Db()
    soon = [task(due=due_in(hours=3))]
    assert run(db, soon, mailed=False)[0] == Counter()
    assert list(db.events) == ["due_soon:t1:14400"] and db.claims == set()  # nothing claimed
    done, sent = run(db, soon)  # once mail is configured the reminder goes out, once
    assert done == Counter(reminded=1) and len(sent) == 2 and len(db.events) == 1


def test_each_task_is_reminded_by_the_windows_of_its_own_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lookup = release_of({"old": (1, with_remind("PT4H")), "new": (2, with_remind("PT1H"))})
    monkeypatch.setattr(releases, "release_for_task", lookup)
    # both are due in 2 h: inside release 1's 4 h window, outside release 2's 1 h window
    old = task(id="t-old", processDefinitionId="old", due=due_in(hours=2))
    new = task(id="t-new", processDefinitionId="new", due=due_in(hours=2))
    db = Db()
    first, _ = run(db, [old, new])
    assert first == Counter(reminded=1) and {t for t, _ in db.claims} == {"t-old"}
    # 40 min before the due: now release 2's window has opened too, and only the new task is left
    old, new = (dict(t, due=due_in(minutes=40)) for t in (old, new))
    second, _ = run(db, [old, new])
    assert second == Counter(reminded=1)
    assert db.claims == {("t-old", "remind:14400"), ("t-new", "remind:3600")}


def test_a_release_is_looked_up_once_per_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    lookup = release_of({})
    monkeypatch.setattr(releases, "release_for_task", lookup)
    run(Db(), [task(id=f"t{i}", due=due_in(hours=1), processDefinitionId="d") for i in range(3)])
    assert lookup.calls == 1  # type: ignore[attr-defined]


def test_a_working_day_reminder_counts_back_over_the_weekend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue 257: 12 working hours before Monday 10:00 IST is Friday 22:00, not Sunday 22:00;
    the email shows the due time in the client's timezone."""
    wf = with_remind("PT12H")
    wf["org"]["calendar"] = {"timezone": "Asia/Kolkata", "weekly_off": ["sat", "sun"]}
    wf["flows"][0]["stages"][0]["tasks"][0]["sla"]["count"] = "working"
    monkeypatch.setattr(releases, "release_for_task", release_of({"d": (2, wf)}))
    # NOW is Saturday 5 Dec 2026 15:30 IST; due Monday 7 Dec 10:00 IST
    monday = datetime(2026, 12, 7, 4, 30, tzinfo=UTC)
    due = monday.strftime("%Y-%m-%dT%H:%M:%S.000+0000")
    got, sent = run(Db(), [task(due=due, processDefinitionId="d")])
    assert got == Counter(reminded=1)
    assert "is due 07 Dec 2026 10:00 IST." in sent[0]["text"]
    # the same SLA counted in calendar time opens on Sunday 22:00: not yet
    wf["flows"][0]["stages"][0]["tasks"][0]["sla"]["count"] = "calendar"
    assert run(Db(), [task(due=due, processDefinitionId="d")])[0] == Counter()
