"""The cases read API against the local stack (#91): `pytest -m integration` after dev-up.sh.

pilot runs Matrix Retail with a start-form section hidden below BD L2. Three cases are driven
through the API:
- A: started by BD L2, now at Legal and Finance (parallel);
- B: still in its first stage;
- C: closed in Legal (negative verdict, change request not raised).

Another client's code is the isolation suite's check (#31, `pytest -m isolation`).
"""

import argparse
import asyncio
import dataclasses
import json
import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from zm_api import cases, repair, tasks
from zm_api.context import PlatformRegistry, Resolver
from zm_api.errors import NotFound
from zm_api.main import create_app
from zm_api.operaton import OperatonClient
from zm_api.publish import publish
from zm_api.releases import cache_clear
from zm_api.users import seed_users

from .conftest import JWT_SECRET, bearer, eventually, token
from .test_publish import ENGINES, INI, PLATFORM_URL, platform_sql, register, vault_sql
from .test_tasks import Stack
from .test_tasks_unit import matrix_retail

pytestmark = pytest.mark.integration

KEY = Fernet.generate_key().decode()
DOMAIN = "cases.test"
USERS = {
    "bd1": ("bd", 1),
    "bd2": ("bd", 2),
    "legal1": ("legal", 1),
    "legal2": ("legal", 2),
    "mgr": ("management", 1),
}
START = {
    "site_name": "Indiranagar",
    "city": "Bengaluru",
    "address": "12th Main",
    "store_model": "kiosk",
}


def engine_client(_: str = "pilot") -> httpx.Client:
    """pilot's engine as its service account (only pilot is used here)."""
    password = os.environ.get("ZM_ADMIN_USER_PASSWORD", "zm-local-only")
    return httpx.Client(base_url=ENGINES["pilot"], auth=("zm-service", password), timeout=15)


def env_vars() -> dict[str, str]:
    return {
        "SECRETS_ENCRYPTION_KEY": KEY,
        "JWT_SECRET": JWT_SECRET,
        "PLATFORM_DATABASE_URL": PLATFORM_URL,
    }


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in env_vars().items():
        monkeypatch.setenv(k, v)


def workflow() -> dict[str, Any]:
    doc = matrix_retail()
    doc["fields"]["deal_notes"] = {"type": "textarea", "label": "Deal notes"}
    doc["forms"]["start"]["sections"].append(
        {
            "key": "deal",
            "title": "Deal",
            "hidden_below_level": {"department": "bd", "level": 2},
            "rows": [[{"field": "deal_notes"}]],
        }
    )
    # #56: BD (any level) fills it, Legal sees it from level 2 only
    doc["fields"]["site_brief"] = {"type": "textarea", "label": "Brief for counsel"}
    doc["forms"]["start"]["sections"].append(
        {
            "key": "brief",
            "title": "Brief",
            "visible_to": ["bd", "legal:2"],
            "rows": [[{"field": "site_brief"}]],
        }
    )
    # also on a later task's form, visibly: fields must still follow the start form's masking
    doc["forms"]["bd_site_details"]["sections"].append(
        {"key": "deal_again", "title": "Deal", "rows": [[{"field": "deal_notes"}]]}
    )
    return doc


def clear() -> None:
    for table in ("app.cases", "app.case_counters", "app.releases", "app.drafts"):
        vault_sql("pilot", f"delete from {table}")
    vault_sql("pilot", "delete from app.users where email like %s", f"%@{DOMAIN}")


@dataclass
class World:
    http: TestClient
    slug: str
    users: dict[str, uuid.UUID]
    codes: dict[str, str]

    def auth(self, user: str) -> dict[str, str]:
        return bearer(token(client=self.slug, sub=str(self.users[user])))

    def get(self, user: str, path: str, **params: Any) -> Any:
        response = self.http.get(path, params=params, headers=self.auth(user))
        assert response.status_code == 200, response.text
        return response.json()

    def do(self, user: str, task: str, case: str, **body: Any) -> None:
        found = eventually(  # a stage starts as a job, seconds after the step before it (#261)
            lambda: [
                t
                for t in self.get(user, "/app/tasks", scope="mine", case=case)
                if t["form_key"] == f"zm:{task}"
            ]
        )
        assert found, (user, task, case)
        detail = self.get(user, f"/app/tasks/{found[0]['id']}")
        values = body.pop("values", None) or fill(detail["form"]["schema"])
        headers = {**self.auth(user), "Idempotency-Key": str(uuid.uuid4())}
        response = self.http.post(
            f"/app/tasks/{found[0]['id']}/submit", json={"values": values, **body}, headers=headers
        )
        assert response.status_code == 200, response.text


def fill(schema: dict[str, Any]) -> dict[str, Any]:
    """The required fields of a form, with plain values."""
    out: dict[str, Any] = {}
    for name in schema.get("required", []):
        prop = schema["properties"][name]
        if prop.get("x-zm-type") == "outcome":
            continue
        if "enum" in prop:
            out[name] = prop["enum"][0]
        elif prop.get("type") in {"number", "integer"}:
            out[name] = 1
        elif prop.get("type") == "boolean":
            out[name] = True
        elif prop.get("format") == "date":
            out[name] = "2026-10-01"
        else:
            out[name] = "Demo"
    return out


TO_LEGAL_FROM_L1 = [
    ("bd2", "bd_review_draft", {"outcome": "shortlist"}),
    ("bd1", "bd_site_details", {}),
    ("bd2", "bd_approve_details", {"outcome": "approve"}),
    ("bd1", "bd_upload_loi", {}),
    ("bd2", "bd_send_legal", {"outcome": "send"}),
]


@pytest.fixture(scope="module")
def world() -> Iterator[World]:
    with pytest.MonkeyPatch.context() as mp:
        for k, v in env_vars().items():
            mp.setenv(k, v)
        cfg = Config(str(INI))
        cfg.cmd_opts = argparse.Namespace(x=["db=platform"])
        command.upgrade(cfg, "head")
        clear()
        cache_clear()

        async def setup() -> tuple[uuid.UUID, str, dict[str, uuid.UUID]]:
            client_id, slug = await register("pilot", "pilot")
            vault_sql(
                "pilot",
                "insert into app.drafts (id, workflow, template_key) values (1, %s::jsonb, 'x')",
                json.dumps(workflow()),
            )
            async with Stack() as stack:
                ctx = await stack.ctx(slug)
                await publish(ctx, stack.registry.engine(), None)
                seeded = await seed_users(
                    ctx,
                    [
                        {"email": f"{u}@{DOMAIN}", "name": u.title(), "department": d, "level": n}
                        for u, (d, n) in USERS.items()
                    ],
                )
            return client_id, slug, {s.email.split("@")[0]: s.id for s in seeded}

        client_id, slug, users = asyncio.run(setup())
        try:
            with TestClient(create_app()) as http:
                w = World(http, slug, users, {})
                yield _drive(w)
        finally:
            asyncio.run(platform_sql("delete from platform.clients where id = :i", i=client_id))
            clear()
            cache_clear()
            with engine_client("pilot") as op:
                for d in op.get("deployment", params={"name": f"{slug}-release"}).json():
                    op.delete(f"deployment/{d['id']}", params={"cascade": "true"})


def _start(w: World, user: str, values: dict[str, Any]) -> str:
    response = w.http.post(
        "/app/cases", json={"flow": "store_launch", "values": values}, headers=w.auth(user)
    )
    assert response.status_code == 201, response.text
    return response.json()["code"]


def _drive(w: World) -> World:
    # A: BD L2 starts it (so the deal section is filled; its own review step is skipped)
    a = _start(
        w,
        "bd2",
        {
            **START,
            "site_name": "Indiranagar",
            "deal_notes": "Rent can drop 5%",
            "site_brief": "Title chain is long",
        },
    )
    for user, task, body in TO_LEGAL_FROM_L1[1:]:
        w.do("bd2" if user == "bd1" else user, task, a, **body)
    # B: first stage, after BD L2's review with a comment
    b = _start(w, "bd1", {**START, "site_name": "Koramangala"})
    w.do("bd2", "bd_review_draft", b, outcome="shortlist", comment="Good corner plot")
    # C: closed in Legal
    c = _start(w, "bd1", {**START, "site_name": "HSR Layout"})
    for user, task, body in TO_LEGAL_FROM_L1:
        w.do(user, task, c, **body)
    w.do("legal1", "legal_dd_checklist", c)
    w.do("legal2", "legal_dd_verdict", c, outcome="negative")
    w.do("bd2", "legal_change_request", c, outcome="accept")
    w.codes = {"A": a, "B": b, "C": c}
    return w


def rows(w: World, user: str = "bd1", **params: Any) -> dict[str, dict[str, Any]]:
    return {r["code"]: r for r in w.get(user, "/app/cases", **params)}


def states(row: dict[str, Any]) -> dict[str, str]:
    return {s["key"]: s["state"] for s in row["stages"]}


def test_the_list_matches_operaton_with_one_history_request(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    real = OperatonClient.history_variables

    async def counting(self: OperatonClient, ids: list[str], names: list[str], **kw: Any) -> Any:
        calls.append(len(ids))
        return await real(self, ids, names, **kw)

    activities: list[str] = []
    real_activities = OperatonClient.history_activities

    async def counting_activities(self: OperatonClient, pi: str, *a: Any) -> Any:
        activities.append(pi)
        return await real_activities(self, pi, *a)

    monkeypatch.setattr(OperatonClient, "history_variables", counting)
    monkeypatch.setattr(OperatonClient, "history_activities", counting_activities)
    found = rows(world)
    assert calls == [3]  # one request for every case's variables
    assert len(activities) == 1  # only the closed case reads its call activities
    a, b = found[world.codes["A"]], found[world.codes["B"]]
    assert a["title"] == "Indiranagar" and a["status"] == "open"
    assert states(b)["bd_qualification"] == "open"
    assert set(states(b).values()) == {"open", "queued"}

    # the same states Operaton holds for A
    pi = vault_sql("pilot", "select process_instance_id from app.cases where code = %s", a["code"])[
        0
    ][0]
    with engine_client("pilot") as op:
        found_vars = op.post("history/variable-instance", json={"processInstanceIdIn": [pi]}).json()
    m = {v["name"].removeprefix("m_"): v["value"] for v in found_vars if v["name"].startswith("m_")}
    expect = {k: ("open" if v == "in progress" else "done") for k, v in m.items()}
    assert {k: s for k, s in states(a).items() if s != "queued"} == expect


def test_the_list_has_stage_starts_for_days_in_stage(world: World) -> None:
    """S2-29 (overdue): an open case's started stages carry their start, as the detail has it."""
    code = world.codes["A"]
    listed = {s["key"]: s for s in rows(world)[code]["stages"]}
    detail = {s["key"]: s for s in world.get("legal1", f"/app/cases/{code}")["stages"]}
    for k in ("bd_qualification", "legal", "finance"):
        at = [datetime.fromisoformat(s[k]["started_at"]) for s in (listed, detail)]
        assert abs((at[0] - at[1]).total_seconds()) < 1, k
    assert listed["design"]["started_at"] is None


def test_parallel_stages_are_open_together(world: World) -> None:
    a = rows(world)[world.codes["A"]]
    assert states(a)["legal"] == states(a)["finance"] == "open"
    assert states(a)["bd_qualification"] == states(a)["bd_loi"] == "done"
    assert a["open_tasks"] == 2  # legal_dd_checklist + fin_ca_entry


def test_a_case_closed_in_legal(world: World) -> None:
    c = rows(world)[world.codes["C"]]
    assert c["status"] == "closed"
    assert states(c)["legal"] == "closed"
    assert states(c)["finance"] == "closed"  # cancelled by the close, not finished
    assert all(states(c)[k] == "queued" for k in ("design", "pe_budget", "nso", "closure"))
    assert c["open_tasks"] == 0
    assert list(rows(world, status="closed")) == [world.codes["C"]]
    assert rows(world, status="completed") == {}
    assert world.codes["C"] not in rows(world, status="open")
    assert len(rows(world, flow="store_launch")) == 3 and rows(world, flow="nope") == {}


def test_past_the_cap_the_list_says_it_is_cut_off(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """More cases than MAX_CASES: the newest ones and `X-Truncated: true`, with or without
    `?status=`, so kpi_strip's counts never fall short silently."""

    def listed(**params: Any) -> tuple[list[str], str | None]:
        r = world.http.get("/app/cases", params=params, headers=world.auth("bd1"))
        assert r.status_code == 200, r.text
        return [c["code"] for c in r.json()], r.headers.get("x-truncated")

    a, b, c = (world.codes[k] for k in "ABC")
    assert listed() == ([c, b, a], None)
    monkeypatch.setattr(cases, "MAX_CASES", 2)
    assert listed() == ([c, b], "true")
    assert listed(status="open") == ([b, a], None)
    monkeypatch.setattr(cases, "MAX_CASES", 1)
    assert listed(status="open") == ([b], "true")


def test_hidden_sections_are_masked_in_both_endpoints(world: World) -> None:
    code = world.codes["A"]
    assert "deal_notes" not in rows(world, "legal1")[code]["fields"]
    assert rows(world, "bd2")[code]["fields"]["deal_notes"] == "Rent can drop 5%"
    l1 = world.get("legal1", f"/app/cases/{code}")
    assert "deal" not in [s["key"] for s in l1["sections"]]
    assert "deal_notes" not in l1["fields"]
    l2 = world.get("bd2", f"/app/cases/{code}")
    deal = next(s for s in l2["sections"] if s["key"] == "deal")
    assert deal["fields"][0]["value"] == "Rent can drop 5%"


def test_field_history_hidden_from_legal_l1_is_403_and_absent_from_all(world: World) -> None:
    """#251: `deal_notes` is in a section hidden below BD L2. Legal L1 gets 403 for its timeline
    and no entry of it in the all-fields form; BD L2 sees who set it."""
    code = world.codes["A"]
    path = f"/app/cases/{code}/history"
    refused = world.http.get(path, params={"field": "deal_notes"}, headers=world.auth("legal1"))
    assert refused.status_code == 403, refused.text
    everything = world.get("legal1", path)["entries"]
    assert "deal_notes" not in {e["field"] for e in everything}
    assert "site_name" in {e["field"] for e in everything}
    mine = world.get("bd2", path, field="deal_notes")["entries"]
    assert [(e["new"], e["old"], e["source"], e["by"], e["step"]) for e in mine] == [
        ("Rent can drop 5%", None, "start", str(world.users["bd2"]), "start")
    ]
    assert (
        world.http.get(
            f"/app/cases/{world.codes['B']}/history", headers=world.auth("legal1")
        ).status_code
        == 404
    )


def test_a_section_visible_to_legal_l2_is_masked_for_legal_l1(world: World) -> None:
    """#56: `visible_to: ["bd", "legal:2"]` on a start section: Legal L1 gets neither the
    section nor its value, in the list or the case; Legal L2 and BD get both."""
    code = world.codes["A"]
    assert "site_brief" not in rows(world, "legal1")[code]["fields"]
    l1 = world.get("legal1", f"/app/cases/{code}")
    assert "brief" not in [s["key"] for s in l1["sections"]]
    assert "site_brief" not in l1["fields"]
    for user in ("legal2", "bd1"):
        assert rows(world, user)[code]["fields"]["site_brief"] == "Title chain is long"
        brief = next(
            s for s in world.get(user, f"/app/cases/{code}")["sections"] if s["key"] == "brief"
        )
        assert brief["fields"][0]["value"] == "Title chain is long"


def test_scope_own_department_and_all(world: World) -> None:
    """#56 with the template's Legal scopes (L1 `own`, L2 `department`): A waits for Legal, B never
    reached Legal, C was closed in Legal after legal1 submitted its checklist.
    - Legal L1 (`own`): A (an open task of their group) and C (they submitted in), not B;
    - Legal L2 (`department`): A and C, which reached Legal, not B;
    - BD (no scope set: `all`): every case.
    A case outside the scope is 404, like an unknown code, and so are its files."""
    a, b, c = (world.codes[k] for k in "ABC")
    assert {a, c} <= set(rows(world, "legal1")) and b not in rows(world, "legal1")
    assert {a, c} <= set(rows(world, "legal2")) and b not in rows(world, "legal2")
    assert {a, b, c} <= set(rows(world, "bd1"))
    for user in ("legal1", "legal2"):
        hidden = world.http.get(f"/app/cases/{b}", headers=world.auth(user))
        assert hidden.status_code == 404, hidden.text
        assert hidden.json()["detail"] == "No such case"
        assert world.http.get(f"/app/cases/{a}", headers=world.auth(user)).status_code == 200
    assert world.http.get(f"/app/cases/{b}", headers=world.auth("bd1")).status_code == 200
    # nor are its files, or its tasks read by id
    files = world.http.get(f"/app/cases/{b}/files", headers=world.auth("legal1"))
    assert files.status_code in (404, 503), files.text  # 503 where the client has no Storage
    b_task = next(t["id"] for t in world.get("bd1", f"/app/cases/{b}")["tasks"])  # bd1's own
    for user in ("legal1", "legal2"):
        assert world.http.get(f"/app/tasks/{b_task}", headers=world.auth(user)).status_code == 404

    # opening it is refused in tasks.open_task itself, which every task route (files, the people
    # picker, reassign) goes through, not only GET /app/tasks/{id}
    async def opened(user: str) -> int:
        resolver = Resolver(PlatformRegistry())
        try:
            ctx = await resolver.resolve(world.slug)
            assert ctx is not None
            try:
                await tasks.open_task(ctx, world.users[user], b_task)
            except NotFound:
                return 404
            return 200
        finally:
            await resolver.aclose()

    assert asyncio.run(opened("legal2")) == 404
    assert asyncio.run(opened("bd1")) == 200


def test_a_department_list_counts_reached_cases_against_the_cap(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#194 review: Legal L2's list pages its candidates until the cap's worth REACHED Legal.
    A (an open task of Legal's stage) and C (a step committed there, then closed) are the two
    candidate kinds this stack can drive; B, which never reached Legal, is no candidate and
    never counts against the cap, with or without a `flow` filter (applied before the cap)."""

    def listed(**params: Any) -> tuple[list[str], str | None]:
        r = world.http.get("/app/cases", params=params, headers=world.auth("legal2"))
        assert r.status_code == 200, r.text
        return [c["code"] for c in r.json()], r.headers.get("x-truncated")

    a, b, c = (world.codes[k] for k in "ABC")
    monkeypatch.setattr(cases, "MAX_CASES", 2)
    assert listed() == ([c, a], None)  # two reached, none cut: B isn't counted
    assert listed(flow="store_launch") == ([c, a], None)
    monkeypatch.setattr(cases, "MAX_CASES", 1)
    assert listed() == ([c], "true")
    assert listed(flow="store_launch") == ([c], "true")
    assert b not in listed()[0]


def test_my_tasks_count_in_the_list(world: World) -> None:
    found = rows(world, "legal1")
    assert found[world.codes["A"]]["my_tasks"] == 1  # legal_dd_checklist
    assert world.codes["B"] not in found  # #56: Legal L1 is `own`, and B never reached Legal
    assert rows(world, "bd2")[world.codes["B"]]["my_tasks"] == 0  # bd_site_details is bd1's
    assert rows(world, "bd1")[world.codes["B"]]["my_tasks"] == 1


def test_the_closed_case_detail_has_its_ends(world: World) -> None:
    c = world.get("legal1", f"/app/cases/{world.codes['C']}")
    st = {s["key"]: s for s in c["stages"]}
    assert st["legal"]["state"] == "closed" and st["legal"]["ended_at"]
    assert st["finance"]["state"] == "closed" and st["finance"]["ended_at"]
    assert st["design"]["state"] == "queued" and st["design"]["started_at"] is None
    assert c["status"] == "closed" and c["open_tasks"] == 0


def test_unknown_code_is_404(world: World) -> None:
    response = world.http.get("/app/cases/MX-9999", headers=world.auth("bd1"))
    assert response.status_code == 404


def test_the_detail_has_times_tasks_and_decisions(world: World) -> None:
    a = world.get("legal1", f"/app/cases/{world.codes['A']}")
    legal = next(s for s in a["stages"] if s["key"] == "legal")
    assert legal["state"] == "open" and legal["started_at"] and legal["ended_at"] is None
    bd = next(s for s in a["stages"] if s["key"] == "bd_qualification")
    assert bd["state"] == "done" and bd["ended_at"]
    mine = {t["name"]: t for t in a["tasks"]}
    assert (
        mine["Fill DD checklist"]["can_act"] is True
        and mine["Fill DD checklist"]["stage"] == "legal"
    )
    assert a["my_tasks"] == 1
    assert a["open_tasks"] == 2  # the whole case, as in the list; `tasks` is what legal1 sees
    lead = {t["name"]: t for t in world.get("legal2", f"/app/cases/{world.codes['A']}")["tasks"]}
    assert lead["Fill DD checklist"]["can_act"] is False  # their team's task: read-only

    b = world.get("bd1", f"/app/cases/{world.codes['B']}")
    [review] = [d for d in b["history"] if d["task"] == "bd_review_draft"]
    assert review["outcome"] == "shortlist" and review["comment"] == "Good corner plot"
    assert review["by"] == str(world.users["bd2"]) and review["by_name"] == "Bd2"
    c = world.get("bd1", f"/app/cases/{world.codes['C']}")
    assert [d["task"] for d in c["history"]][-3:] == [
        "legal_dd_checklist",
        "legal_dd_verdict",
        "legal_change_request",
    ]
    assert c["history"][-1]["outcome"] == "accept" and c["tasks"] == []


def _timeline(case: dict[str, Any]) -> list[tuple[str, str | None]]:
    """(kind, task for a submission or else stage) of each event."""
    return [(e["kind"], e["task"] or e["stage"]) for e in case["events"]]


def test_the_activity_is_created_then_stage_runs_and_submissions_in_order(world: World) -> None:
    a = world.get("legal1", f"/app/cases/{world.codes['A']}")
    seen = _timeline(a)
    assert seen[:2] == [("created", None), ("stage_started", "bd_qualification")]
    assert a["events"][0]["by"] == str(world.users["bd2"]) and a["events"][0]["by_name"] == "Bd2"
    # each submission once, in order (BD L2 started A, so its own review step was skipped)
    assert [s for s in seen if s[0] == "submitted"] == [
        ("submitted", t)
        for t in ("bd_site_details", "bd_approve_details", "bd_upload_loi", "bd_send_legal")
    ]
    assert seen.index(("submitted", "bd_approve_details")) < seen.index(
        ("stage_done", "bd_qualification")
    )
    assert seen.index(("stage_done", "bd_qualification")) < seen.index(("stage_started", "bd_loi"))
    assert seen.index(("submitted", "bd_send_legal")) < seen.index(("stage_started", "legal"))
    assert seen[-2:] in (
        [("stage_started", "legal"), ("stage_started", "finance")],
        [("stage_started", "finance"), ("stage_started", "legal")],  # parallel: the same instant
    )
    times = [datetime.fromisoformat(e["at"]) for e in a["events"][1:]]
    assert times == sorted(times)
    # no values: what legal1 can't see on the case page can't leak through the timeline
    keys = {"kind", "at", "stage", "task", "task_name", "by", "by_name", "from_name", "to_name"}
    keys |= {"action", "reason"}  # repair events (#243): always present, null on the others
    keys |= {"field", "label", "old", "new"}  # correction events (#260): likewise
    keys |= {"outcome", "connector"}  # sla_breach (#219), a connector's step (#245)
    assert all(set(e) == keys for e in a["events"])


def test_the_closed_case_activity_ends_with_its_stages_closed(world: World) -> None:
    seen = _timeline(world.get("bd1", f"/app/cases/{world.codes['C']}"))
    assert ("submitted", "legal_change_request") in seen
    assert {("stage_closed", "legal"), ("stage_closed", "finance")} <= set(seen)
    assert ("stage_done", "legal") not in seen


def test_a_newer_release_hides_a_field_in_list_case_files_and_task(world: World) -> None:
    """#194, like test_hidden_sections_are_masked_in_both_endpoints but for a rule only a NEWER
    release has: v2 shows `deal_notes` to Legal only, in every section that places it. BD L2 saw
    it on cases started on v1; now the list, the case page, its files and a task read on v1's form
    all leave it out. Runs last: it publishes v2, which stays active for the module."""
    a, b = world.codes["A"], world.codes["B"]
    bd2 = "bd2"
    assert rows(world, bd2)[a]["fields"]["deal_notes"] == "Rent can drop 5%"

    def reading() -> dict[str, Any]:
        """bd2 reads bd1's open bd_site_details task on B. It is assigned to bd1 (the initiator)
        with no candidate group, so the team list doesn't carry it: bd1 names it, and bd2, level 2
        of its stage's department, opens it read-only."""
        task = next(
            t
            for t in world.get("bd1", "/app/tasks", scope="mine", case=b)
            if t["form_key"] == "zm:bd_site_details"
        )
        return world.get(bd2, f"/app/tasks/{task['id']}")

    assert "deal_notes" in reading()["form"]["schema"]["properties"]

    v2 = workflow()
    for form, key in (("start", "deal"), ("bd_site_details", "deal_again")):
        section = next(s for s in v2["forms"][form]["sections"] if s["key"] == key)
        section.pop("hidden_below_level", None)
        section["visible_to"] = ["legal"]
    vault_sql("pilot", "update app.drafts set workflow = %s::jsonb where id = 1", json.dumps(v2))

    async def release() -> None:
        async with Stack() as stack:
            await publish(await stack.ctx(world.slug), stack.registry.engine(), None)

    asyncio.run(release())
    cache_clear()

    assert "deal_notes" not in rows(world, bd2)[a]["fields"]  # the list
    detail = world.get(bd2, f"/app/cases/{a}")  # the case page
    assert "deal_notes" not in detail["fields"]
    assert "deal" not in [s["key"] for s in detail["sections"]]
    files = world.http.get(
        f"/app/cases/{a}/files", params={"field": "deal_notes"}, headers=world.auth(bd2)
    )
    assert files.status_code in (404, 503), files.text  # its files: 404 (503 without Storage)
    assert "deal_notes" not in reading()["form"]["schema"]["properties"]  # the task


# --- #243: repair a case ------------------------------------------------------------------------


def _repair(w: World, user: str, code: str, **body: Any) -> httpx.Response:
    return w.http.post(
        f"/app/cases/{code}/repair", json={"reason": "Wrong stage", **body}, headers=w.auth(user)
    )


def _case_at_legal(w: World, name: str) -> str:
    code = _start(w, "bd1", {**START, "site_name": name})
    for user, task, body in TO_LEGAL_FROM_L1:
        w.do(user, task, code, **body)
    return code


def _events(w: World, code: str, kind: str) -> list[dict[str, Any]]:
    found = w.get("legal1", f"/app/cases/{code}")["events"]
    return [e for e in found if e["kind"] == kind]


def _open_keys(code: str) -> set[str]:
    """The task definition keys of the case's open tasks, from the engine (every stage), once no
    stage start is still waiting as a job (#261: a moved or reopened stage starts as one)."""
    with engine_client() as op:
        ids = [p["id"] for p in op.get("process-instance", params={"businessKey": code}).json()]

        def pending() -> bool:
            params = {"executable": "true"}
            return any(op.get("job", params={**params, "processInstanceId": i}).json() for i in ids)

        eventually(pending, lambda p: not p)
        found = op.get("task", params={"processInstanceBusinessKey": code}).json()
    return {t["taskDefinitionKey"] for t in found}


def _stage_states(w: World, code: str) -> dict[str, str]:
    return {s["key"]: s["state"] for s in w.get("bd1", f"/app/cases/{code}")["stages"]}


FINANCE = [
    ("bd1", "fin_ca_entry", {}),
    ("bd2", "fin_supervisor", {"outcome": "approve"}),
    ("mgr", "fin_admin", {"outcome": "approve"}),
]
# the licensing step loops on itself until all five licences are ticked, and `fill` only fills
# required fields: tick them here
LICENCES = {
    "values": dict.fromkeys(
        ["lic_fssai", "lic_health_trade", "lic_shops_estab", "lic_fire_noc", "lic_storage"], True
    )
}
LEGAL = [
    ("legal1", "legal_dd_checklist", {}),
    ("legal2", "legal_dd_verdict", {"outcome": "positive"}),
    ("legal2", "legal_agreement", {}),
    ("legal2", "legal_licensing", LICENCES),
]


def _run(w: World, code: str, steps: list[tuple[str, str, dict[str, Any]]]) -> None:
    for user, task, body in steps:
        w.do(user, task, code, **body)


def _case_at_design(w: World, name: str) -> str:
    code = _case_at_legal(w, name)
    _run(w, code, FINANCE + LEGAL)
    assert _open_keys(code) == {"design_allocate"}
    return code


def test_reopen_a_case_closed_in_legal(world: World) -> None:
    """AC1: the same code is open in Legal again, the earlier stages stay done, and the activity
    says who reopened it, why and when."""
    code = _case_at_legal(world, "Reopen Nagar")
    world.do("legal1", "legal_dd_checklist", code)
    world.do("legal2", "legal_dd_verdict", code, outcome="negative")
    world.do("bd2", "legal_change_request", code, outcome="accept")
    assert world.get("bd1", f"/app/cases/{code}")["status"] == "closed"
    assert _open_keys(code) == set()
    assert _repair(world, "bd2", code, action="reopen", stage="legal").status_code == 403
    done = _repair(world, "mgr", code, action="reopen", stage="legal")
    assert done.status_code == 200, done.text
    case = world.get("bd1", f"/app/cases/{code}")
    found = {s["key"]: s["state"] for s in case["stages"]}
    assert case["status"] == "open" and found["legal"] == "open"
    assert found["bd_qualification"] == found["bd_loi"] == "done"
    assert {"legal_dd_checklist", "fin_ca_entry"} <= _open_keys(
        code
    )  # Legal, and Finance it cut short
    (event,) = _events(world, code, "repaired")
    assert (event["action"], event["stage"], event["reason"]) == ("reopen", "legal", "Wrong stage")
    assert event["by_name"] == "Mgr" and event["at"]
    # a reopen can't run twice: the case is open now
    assert _repair(world, "mgr", code, action="reopen", stage="legal").status_code == 409


def test_reopen_after_finance_finished_still_reaches_design(world: World) -> None:
    """C1: Finance was done when the case closed in Legal; reopened at Legal, Design must still
    start once Legal is done (the join needs Finance's token)."""
    code = _case_at_legal(world, "Reopen Design Nagar")
    _run(world, code, FINANCE)
    world.do("legal1", "legal_dd_checklist", code)
    world.do("legal2", "legal_dd_verdict", code, outcome="negative")
    world.do("bd2", "legal_change_request", code, outcome="accept")
    assert world.get("bd1", f"/app/cases/{code}")["status"] == "closed"
    assert _repair(world, "mgr", code, action="reopen", stage="legal").status_code == 200
    assert _open_keys(code) == {"legal_dd_checklist"}  # Finance stays done
    # #243: the reopened case has the start's empty seeds, so a route on an unfilled field resolves
    with engine_client() as op:
        runs = op.get(
            "history/process-instance",
            params={"processInstanceBusinessKey": code, "active": "true"},
        ).json()
        (main,) = [r for r in runs if r["superProcessInstanceId"] is None]
        assert "lic_fssai" in op.get(f"process-instance/{main['id']}/variables").json()
    _run(world, code, LEGAL)
    assert _open_keys(code) == {"design_allocate"}


def test_move_back_from_design_to_legal(world: World) -> None:
    """AC2: a case moved back to Legal from Design has Design's tasks cancelled and Legal's first
    task open, and Design starts again once Legal is done."""
    code = _case_at_design(world, "Move Nagar")
    preview = world.http.get(
        f"/app/cases/{code}/repair/preview",
        params={"action": "move", "stage": "legal"},
        headers=world.auth("mgr"),
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["starts"] == ["legal"]
    cancels = preview.json()["cancels"]
    assert cancels and {c["stage"] for c in cancels} == {"design"}
    done = _repair(world, "mgr", code, action="move", stage="legal")
    assert done.status_code == 200, done.text
    assert _open_keys(code) == {"legal_dd_checklist"}  # Design's cancelled, Legal's first is open
    found = _stage_states(world, code)
    assert found["legal"] == "open" and found["design"] == "queued"
    assert world.get("bd1", f"/app/cases/{code}")["status"] == "open"
    _run(world, code, LEGAL)  # Finance stays done: the join still fires
    assert _open_keys(code) == {"design_allocate"}


def test_skip_a_stuck_stage(world: World) -> None:
    """AC3: skipping a running stage continues after it (the next stage starts), and the tracker
    reads it `skipped`."""
    code = _case_at_legal(world, "Skip Nagar")
    assert _repair(world, "mgr", code, action="skip", stage="design").status_code == 409
    _run(world, code, LEGAL)  # Legal done; Design waits for Finance
    assert "design_allocate" not in _open_keys(code)
    done = _repair(world, "mgr", code, action="skip", stage="finance")
    assert done.status_code == 200, done.text
    assert _stage_states(world, code)["finance"] == "skipped"
    assert _open_keys(code) == {"design_allocate"}
    kinds = [(e["kind"], e["stage"]) for e in _events(world, code, "stage_closed")]
    assert ("stage_closed", "finance") not in kinds  # its own `repaired` event says it


def test_a_refused_modification_changes_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The engine refusing a modification is a 422, and the case, its tasks and its activity are
    as they were."""
    code = _case_at_legal(world, "Refused Nagar")
    before = (_open_keys(code), _stage_states(world, code))
    real = repair.plan

    async def bad(*args: Any, **kwargs: Any) -> repair.Plan:
        found = await real(*args, **kwargs)
        broken = {"type": "startBeforeActivity", "activityId": "call_nowhere"}
        return dataclasses.replace(found, instructions=[*found.instructions, broken])

    monkeypatch.setattr(repair, "plan", bad)
    refused = _repair(world, "mgr", code, action="move", stage="design")
    assert refused.status_code == 422, refused.text
    assert (_open_keys(code), _stage_states(world, code)) == before
    assert _events(world, code, "repaired") == []
    assert world.get("bd1", f"/app/cases/{code}")["status"] == "open"


def test_field_history_of_monthly_rent_has_its_step_and_no_engine_copies(world: World) -> None:
    """#251 acceptance: `monthly_rent` is set at `bd_site_details`, by BD L2 (drives A); a
    stage's variable copies (`in`/`out variables="all"`) are no changes: no entry repeats its
    field's value."""
    path = f"/app/cases/{world.codes['A']}/history"
    rent = world.get("bd2", path, field="monthly_rent")["entries"]
    assert [(e["old"], e["source"], e["step"], e["by"]) for e in rent] == [
        (None, "submission", "bd_site_details", str(world.users["bd2"]))
    ]
    every = world.get("bd2", path)["entries"]
    for name in {e["field"] for e in every}:
        mine = [e for e in every if e["field"] == name]
        assert all(e["old"] != e["new"] for e in mine), (name, mine)
    assert (
        world.http.get(path, params={"field": "initiator"}, headers=world.auth("bd2")).status_code
        == 404
    )


def test_correct_rent_after_bd_submits(world: World) -> None:
    """#260 AC1/AC3: with no `correct_by` only a client admin may correct a value; the correction
    keeps the old one with who and why, and shows in the case's activity; BD L1 is refused (403)."""
    code = world.codes["A"]
    path = f"/app/cases/{code}"
    entries = world.get("bd2", f"{path}/history", field="monthly_rent")["entries"]
    old = entries[0]["new"]
    body = {"value": old + 1, "reason": "typo in LOI"}
    url = f"{path}/fields/monthly_rent/correct"
    refused = world.http.post(url, json=body, headers=world.auth("bd1"))
    assert refused.status_code == 403, refused.text
    admin = world.users["bd2"]
    vault_sql("pilot", "update app.users set is_client_admin = true where id = %s", admin)
    try:
        assert world.get("bd2", path)["can_correct"] is True
        done = world.http.post(url, json=body, headers=world.auth("bd2"))
        assert done.status_code == 200, done.text
        assert (done.json()["old"], done.json()["new"]) == (old, old + 1)
        same = world.http.post(url, json=body, headers=world.auth("bd2"))
        assert same.status_code == 422, same.text  # no change
    finally:
        vault_sql("pilot", "update app.users set is_client_admin = false where id = %s", admin)
    fixed = world.get("bd2", f"{path}/history", field="monthly_rent")["entries"][0]
    assert (fixed["source"], fixed["old"], fixed["new"], fixed["reason"], fixed["by"]) == (
        "correction",
        old,
        old + 1,
        "typo in LOI",
        str(admin),
    )
    events = [e for e in world.get("bd2", path)["events"] if e["kind"] == "corrected"]
    assert [(e["field"], e["old"], e["new"], e["reason"]) for e in events] == [
        ("monthly_rent", old, old + 1, "typo in LOI")
    ]


def test_a_stuck_case_is_listed_and_a_retry_moves_it_on(world: World) -> None:
    """#261, #245: a stage whose start fails for good is in "needs attention", with the engine's
    reason for the owner only. Retried too early it is back in the list; once the cause is fixed,
    a retry starts the stage."""
    code = _case_at_legal(world, "Stuck Nagar")
    (row,) = asyncio.run(
        platform_sql("select id from platform.clients where slug = :s", s=world.slug)
    )
    client = row["id"]
    owner = bearer(token("owner", client=None))
    admin = world.users["bd2"]
    vault_sql("pilot", "update app.users set is_client_admin = true where id = %s", admin)
    with engine_client() as op:
        found = op.get("process-instance", params={"businessKey": code}).json()
        # what the stage lookup reads: our process keys don't fit in the engine's 64-character ids
        assert all(i["definitionKey"] and ":" not in i["definitionId"] for i in found)
        main = next(i["id"] for i in found if i["definitionKey"].endswith("__store_launch"))
        groups = op.get(f"process-instance/{main}/variables/initiator_groups").json()

        def give_up() -> None:
            """Let the start fail, then spend its tries now rather than wait a minute for each."""
            params = {"processInstanceId": main, "withException": "true"}
            (job,) = eventually(lambda: op.get("job", params=params).json())
            op.put(f"job/{job['id']}/retries", json={"retries": 0}).raise_for_status()

        def listed(who: str) -> list[dict[str, Any]]:
            if who == "owner":
                response = world.http.get(f"/owner/clients/{client}/attention", headers=owner)
                assert response.status_code == 200, response.text
                rows = response.json()
            else:
                rows = world.get(who, "/app/admin/attention")
            return [i for i in rows if i["case_code"] == code]

        try:
            # the first stage's first step is skipped by who started the case: make that fail
            op.delete(f"process-instance/{main}/variables/initiator_groups").raise_for_status()
            moved = _repair(world, "mgr", code, action="move", stage="bd_qualification")
            assert moved.status_code == 200, moved.text
            give_up()

            (item,) = eventually(lambda: listed("bd2"))
            assert item["stage"] == "BD - Site qualification" and item["step"] is None
            assert item["message"] is None  # the engine's own words are for the owner
            assert "initiator_groups" in listed("owner")[0]["message"]
            assert world.get("bd1", f"/app/cases/{code}")["starting"][0]["stuck"] is True
            assert (
                world.http.get("/app/admin/attention", headers=world.auth("bd1")).status_code == 403
            )

            retry = f"/app/admin/attention/{item['id']}/retry"
            assert world.http.post(retry, headers=world.auth("bd2")).status_code == 204
            (again,) = eventually(  # one try, at once: no minute to wait
                lambda: [i for i in listed("owner") if i["id"] != item["id"]]
            )
            assert world.http.post(retry, headers=world.auth("bd2")).status_code == 404  # resolved

            fixed = {"value": groups["value"], "type": groups["type"]}
            path = f"process-instance/{main}/variables/initiator_groups"
            op.put(path, json=fixed).raise_for_status()
            url = f"/owner/clients/{client}/attention/{again['id']}/retry"
            assert world.http.post(url, headers=owner).status_code == 204
            assert eventually(lambda: _open_keys(code)) == {"bd_review_draft"}
            assert listed("owner") == []
        finally:
            vault_sql("pilot", "update app.users set is_client_admin = false where id = %s", admin)
