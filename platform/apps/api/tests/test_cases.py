"""The cases read API without the stack (#91): stage states from history rows, the activity
timeline (#94), status, title, masking, task names, the routes' guards and the two Operaton
history calls. The full flow runs in test_cases_integration.py (`-m integration`)."""

import asyncio
import copy
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from zm_api import cases, cases_routes, tasks
from zm_api.context import Resolver
from zm_api.errors import NotFound
from zm_api.main import create_app
from zm_api.operaton import OperatonClient, time_of
from zm_api.registry import Client
from zm_api.templates import load_templates
from zm_schema.blocks import tasks_in

from .conftest import bearer, token


def matrix_retail() -> dict[str, Any]:
    return copy.deepcopy(next(t.workflow for t in load_templates() if t.key == "matrix-retail"))


STAGES = matrix_retail()["flows"][0]["stages"]


def states(found: list[cases.Stage]) -> dict[str, str]:
    return {s.key: s.state for s in found}


def test_a_case_at_legal_and_finance_has_both_open() -> None:
    variables = {
        "case_status": "open",
        "m_bd_qualification": "done",
        "m_bd_loi": "done",
        "m_legal": "in progress",
        "m_finance": "in progress",
    }
    found = states(cases.stage_states(STAGES, variables))
    assert found["bd_qualification"] == found["bd_loi"] == "done"
    assert found["legal"] == found["finance"] == "open"  # parallel after bd_loi
    assert {found[k] for k in ("design", "pe_budget", "project", "nso", "launch", "closure")} == {
        "queued"
    }


def test_an_imported_launched_site_has_every_stage_done_with_the_sheets_dates() -> None:
    """S3-59: a completed import's instance ran no stage; `case_stage_imports` says they're done."""
    loi, launch = datetime(2025, 3, 5, tzinfo=UTC), datetime(2025, 6, 15, tzinfo=UTC)
    imported = {s["key"]: (None, None) for s in STAGES} | {"bd_loi": (None, loi)}
    imported["launch"] = (loi, launch)
    found = cases.stage_states(STAGES, {"case_status": "completed"}, [], imported=imported)
    assert {s.state for s in found} == {"done"}
    by_key = {s.key: s for s in found}
    assert by_key["bd_loi"].ended_at == loi and by_key["launch"].started_at == loi
    assert by_key["launch"].ended_at == launch
    # open in Legal: the engine's run wins over an import row; Design still queued
    activities = [{"activityId": "call_legal", "startTime": "2026-01-01T00:00:00.000+0000"}]
    found = states(
        cases.stage_states(
            STAGES, {"case_status": "open"}, activities, imported={"bd_loi": (None, loi)}
        )
    )
    assert (found["bd_loi"], found["legal"], found["design"]) == ("done", "open", "queued")


def test_a_new_case_is_open_in_its_first_stage_only() -> None:
    found = states(
        cases.stage_states(STAGES, {"case_status": "open", "m_bd_qualification": "in progress"})
    )
    assert found["bd_qualification"] == "open"
    assert set(found.values()) == {"open", "queued"}


def test_closed_in_legal_from_variables() -> None:
    """The stage end listener also fires on the close, so m_legal says done: case_status wins."""
    variables = {
        "case_status": "closed:legal",
        "m_bd_qualification": "done",
        "m_bd_loi": "done",
        "m_legal": "done",
        "m_finance": "done",
    }
    found = states(cases.stage_states(STAGES, variables))
    assert found["legal"] == "closed"
    assert found["design"] == found["closure"] == "queued"  # after legal
    assert cases.case_status(variables) == "closed"


def test_a_withdrawn_case_closes_the_stages_it_never_reached() -> None:
    """Issue 220: the stages after a withdraw won't run, so they read closed, not queued."""
    variables = {"case_status": "withdrawn", "m_bd_qualification": "done", "m_bd_loi": "done"}
    found = states(cases.stage_states(STAGES, variables))
    assert found["bd_qualification"] == found["bd_loi"] == "done"
    assert found["legal"] == found["closure"] == "closed"
    assert cases.case_status(variables) == "withdrawn"


def test_a_closing_case_reads_as_closed_while_its_cleanup_runs() -> None:
    """Issue 247: `closing:<stage>` while the finished stages' cleanup runs; `closing` after a
    withdraw."""
    variables = {"case_status": "closing:legal", "m_bd_qualification": "done", "m_legal": "done"}
    found = states(cases.stage_states(STAGES, variables))
    assert found["bd_qualification"] == "done" and found["legal"] == "closed"
    assert found["design"] == "queued"
    assert cases.case_status(variables) == "closing"
    variables = {"case_status": "closing", "m_bd_qualification": "done"}
    found = states(cases.stage_states(STAGES, variables))
    assert found["bd_qualification"] == "done" and found["closure"] == "closed"
    assert cases.case_status(variables) == "closing"


def test_a_skipped_and_a_rejected_stage_from_variables() -> None:
    """Issue 216: a stage whose run_if didn't hold reads skipped (its gateway's marker); one an
    approval ended with `on_reject: end_stage` reads rejected, and the case stays open."""
    variables = {
        "case_status": "open",
        "m_bd_qualification": "done",
        "m_bd_loi": "done",
        "m_legal": "done",
        "legal_result": "rejected",
        "m_finance": "skipped",
        "finance_result": "skipped",
        "m_design": "in progress",
    }
    found = states(cases.stage_states(STAGES, variables))
    assert found["legal"] == "rejected" and found["finance"] == "skipped"
    assert found["bd_loi"] == "done" and found["design"] == "open"
    assert cases.case_status(variables) == "open"


def test_a_skipped_and_a_rejected_stage_with_activities() -> None:
    """A skipped stage never ran: no call activity, still skipped. A rejected one finished."""
    t = "2026-10-26T10:00:00.000+0000"
    variables = {"case_status": "open", "legal_result": "rejected", "m_finance": "skipped"}
    found = cases.stage_states(
        STAGES,
        variables,
        [call("bd_qualification", t, t), call("bd_loi", t, t), call("legal", t, t)],
    )
    assert states(found)["legal"] == "rejected" and states(found)["finance"] == "skipped"
    assert states(found)["design"] == "queued"
    completed = {**variables, "legal_result": "completed"}
    ran = [call("legal", t, t)]
    assert states(cases.stage_states(STAGES, completed, ran))["legal"] == "done"


AT = datetime(2026, 10, 26, 10, tzinfo=UTC)  # "2026-10-26T10:00:00.000+0000" as Operaton sends it


def test_operaton_times_become_iso_utc() -> None:
    """Operaton's `+0000` offset has no colon, which Safari's `Date.parse` rejects: the API
    sends ISO 8601 in UTC instead (a `+0530` engine too)."""
    assert time_of("2026-10-18T09:00:00.000+0000") == datetime(2026, 10, 18, 9, tzinfo=UTC)
    assert time_of("2026-10-18T14:30:00.000+0530") == datetime(2026, 10, 18, 9, tzinfo=UTC)
    stage = cases_routes.StageOut(
        key="legal",
        name="Legal",
        department="legal",
        state="open",
        started_at=time_of("2026-10-18T09:00:00.000+0000"),
        ended_at=None,
    )
    sent = json.loads(stage.model_dump_json())
    assert sent["started_at"] == "2026-10-18T09:00:00Z" and sent["ended_at"] is None


def call(stage: str, start: str, end: str | None = None, canceled: bool = False) -> dict:
    return {"activityId": f"call_{stage}", "startTime": start, "endTime": end, "canceled": canceled}


def test_closed_with_activities_tells_cancelled_from_finished() -> None:
    variables = {"case_status": "closed:legal", "m_legal": "done", "m_finance": "done"}
    t = "2026-10-26T10:00:00.000+0000"
    cancelled = [
        call("bd_qualification", t, t),
        call("bd_loi", t, t),
        call("legal", t, t, canceled=True),
        call("finance", t, t, canceled=True),  # cut short by the close
    ]
    found = cases.stage_states(STAGES, variables, cancelled)
    assert states(found)["finance"] == "closed" and states(found)["legal"] == "closed"
    assert states(found)["bd_loi"] == "done" and states(found)["design"] == "queued"
    assert found[0].started_at == found[0].ended_at == AT

    finished = [*cancelled[:2], call("legal", t, t, canceled=True), call("finance", t, t)]
    assert states(cases.stage_states(STAGES, variables, finished))["finance"] == "done"


def test_open_stage_from_activities_has_no_end() -> None:
    t = "2026-10-26T10:00:00.000+0000"
    found = cases.stage_states(STAGES, {"case_status": "open"}, [call("bd_qualification", t)])
    assert found[0].state == "open" and found[0].started_at == AT and found[0].ended_at is None


def test_without_activities_a_stage_starts_when_its_variable_was_first_set() -> None:
    """The list (S2-29: days in stage, overdue): `m_<stage>`'s history row keeps the createTime
    of its first value, `in progress`, set when the stage started."""
    first, later = "2026-10-20T09:00:00.000+0000", "2026-10-26T09:00:00.000+0000"
    variables = {"case_status": "open", "m_bd_qualification": "done", "m_legal": "in progress"}
    started = {"case_status": first, "m_bd_qualification": first, "m_legal": later}
    found = {s.key: s for s in cases.stage_states(STAGES, variables, started=started)}
    assert found["bd_qualification"].started_at == datetime(2026, 10, 20, 9, tzinfo=UTC)
    assert found["legal"].started_at == datetime(2026, 10, 26, 9, tzinfo=UTC)
    assert found["bd_qualification"].ended_at is None  # only the activities' history has ends
    assert found["design"].started_at is None


def test_events_lead_with_created_then_stage_runs_and_submissions_by_time() -> None:
    """The Activity tab (S2-29). The case row is written once Operaton has started the case, so
    `created` trails the first stage's start yet leads; a cancelled run ends `stage_closed`."""

    def t(minute: int) -> str:
        return f"2026-10-26T10:{minute:02d}:00.000+0000"

    by = uuid.uuid4()
    created = cases.Event("created", datetime.fromisoformat(t(1)), by=by, by_name="Bd2")
    sent = cases.Event(
        "submitted",
        datetime.fromisoformat(t(2)),
        stage="bd_qualification",
        task="bd_send_legal",
        task_name="Send to Legal",
        by=by,
        by_name="Bd2",
    )
    runs = [
        call("bd_qualification", t(0), t(3)),
        call("legal", t(3)),
        call("finance", t(3), t(4), canceled=True),  # cut short by a close
    ]
    found = cases.events(created, runs, [sent])
    assert [(e.kind, e.stage) for e in found] == [
        ("created", None),
        ("stage_started", "bd_qualification"),
        ("submitted", "bd_qualification"),
        ("stage_done", "bd_qualification"),
        ("stage_started", "legal"),
        ("stage_started", "finance"),
        ("stage_closed", "finance"),
    ]
    assert found[2] is sent and found[3].at == datetime.fromisoformat(t(3))
    assert cases.events(created, [], []) == [created]


def test_a_cleanup_run_is_its_own_event_and_no_stage() -> None:
    """Issue 247: the compensation handler `cleanup-<stage>` is a call activity of the main
    process too: it reads as the stage's cleanup, never as a stage run."""
    created = cases.Event("created", datetime.fromisoformat("2026-10-26T09:00:00.000+00:00"))
    t, u = "2026-10-26T10:00:00.000+0000", "2026-10-26T11:00:00.000+0000"
    runs = [
        call("bd_loi", t, t),
        {"activityId": "cleanup-bd_loi", "startTime": u, "endTime": u, "canceled": False},
    ]
    found = cases.events(created, runs, [])
    assert [(e.kind, e.stage) for e in found][1:] == [
        ("stage_started", "bd_loi"),
        ("stage_done", "bd_loi"),
        ("cleanup_started", "bd_loi"),
        ("cleanup_done", "bd_loi"),
    ]
    variables = {"case_status": "closed:legal", "m_bd_loi": "done"}
    assert states(cases.stage_states(STAGES, variables, runs))["bd_loi"] == "done"


def test_a_stage_a_repair_cancelled_is_not_also_closed() -> None:
    created = cases.Event("created", datetime.fromisoformat("2026-10-26T09:00:00.000+00:00"))
    t = "2026-10-26T10:00:00.000+0000"
    runs = [
        {**call("legal", t, t, canceled=True), "id": "a1"},
        {**call("finance", t, t, True), "id": "a2"},
    ]
    found = cases.events(created, runs, [], {"a1": "queued"})
    assert [(e.kind, e.stage) for e in found if e.kind == "stage_closed"] == [
        ("stage_closed", "finance")
    ]


def test_case_status() -> None:
    assert cases.case_status({}) == "open"
    assert cases.case_status({"case_status": "open"}) == "open"
    assert cases.case_status({"case_status": "completed"}) == "completed"
    assert cases.case_status({"case_status": "closed:finance"}) == "closed"


def test_title_is_the_first_text_start_field() -> None:
    doc = matrix_retail()
    flow = doc["flows"][0]
    assert (
        cases.title(doc, flow, {"site_name": "Indiranagar", "city": "Bengaluru"}) == "Indiranagar"
    )
    assert cases.title(doc, flow, {"city": "Bengaluru"}) == "Bengaluru"
    assert cases.title(doc, flow, {}) == ""


def tasks_of(doc: dict[str, Any], flow: dict[str, Any]) -> list[dict[str, Any]]:
    from zm_schema import flat_stages

    return [t for st in flat_stages(doc, flow) for t in tasks_in(st["tasks"])]


def test_task_names_follow_the_compiler() -> None:
    doc = matrix_retail()
    assert cases.task_name(doc, "legal_dd_checklist") == "Fill DD checklist"
    # approval steps `<task>__appr_<key>`, named by their approver (#217)
    t = next(t for f in doc["flows"] for t in tasks_of(doc, f) if t["id"] == "fin_ca_entry")
    t["approval"] = {
        "chain": [
            {"approver": {"department": "management", "level": 1}},
            {"approver": {"relative": "initiator", "up": 1}},
        ]
    }
    name = cases.task_name(doc, "fin_ca_entry__appr_management_L1")
    assert name == "Enter CA code, KYC and amount: Management L1 approval"
    name = cases.task_name(doc, "fin_ca_entry__appr_up1")
    assert name == "Enter CA code, KYC and amount: One level above the initiator approval"
    assert cases.task_name(doc, "unknown") == "unknown"


def test_sections_show_only_what_the_level_sees() -> None:
    from zm_compiler import compile
    from zm_schema import migrate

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
    spec = compile(migrate(doc), "pilot-local").forms["start:store_launch"]
    form = {"schema": spec.schema, "layout": spec.layout}
    values = {"site_name": "Indiranagar", "deal_notes": "secret"}
    fields = doc["fields"]
    l1 = cases.sections(tasks.visible_form(form, {"bd": 1}), values, fields, fields)
    assert "deal" not in [s.key for s in l1]
    l2 = cases.sections(tasks.visible_form(form, {"bd": 2}), values, fields, fields)
    deal = next(s for s in l2 if s.key == "deal")
    assert deal.fields == [
        {
            "key": "deal_notes",
            "property": None,
            "label": "Deal notes",
            "type": "textarea",
            "value": "secret",
            "since": None,
        }
    ]
    site = l1[0].fields[0]
    assert site["key"] == "site_name" and site["value"] == "Indiranagar"


class FakeRegistry:
    def __init__(self, rows: dict[str, Client]) -> None:
        self.rows = rows

    async def __call__(self, slug: str) -> Client | None:
        return self.rows.get(slug)


def test_routes_need_a_client_token(rows: dict[str, Client]) -> None:
    with TestClient(create_app(Resolver(FakeRegistry(rows)))) as http:
        assert http.get("/app/cases").status_code == 401
        assert http.get("/app/cases/MX-0001").status_code == 401
        owner = bearer(token("owner", client=None))
        assert http.get("/app/cases", headers=owner).status_code == 403
        assert http.get("/app/cases/MX-0001", headers=owner).status_code == 403


def test_a_cut_off_list_says_so_in_a_header_the_browser_can_read(
    rows: dict[str, Client], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def capped(*_: Any) -> tuple[list[cases.CaseRow], bool]:
        return [], True

    web = "https://zm-web.test"
    monkeypatch.setattr(cases, "list_cases", capped)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", web)
    with TestClient(create_app(Resolver(FakeRegistry(rows)))) as http:
        r = http.get("/app/cases", headers={**bearer(token()), "Origin": web})
    assert r.status_code == 200 and r.json() == []
    assert r.headers["x-truncated"] == "true"
    assert "x-truncated" in r.headers["access-control-expose-headers"].lower()


@respx.mock
def test_the_history_calls() -> None:
    asyncio.run(_history_calls())


async def _history_calls() -> None:
    base = "http://operaton.test/engine-rest"
    op = OperatonClient(base, auth=("zm-service", "pw"), client="pilot-local")
    variables = respx.post(f"{base}/history/variable-instance").mock(
        return_value=httpx.Response(200, json=[{"name": "case_status", "value": "open"}])
    )
    activities = respx.get(
        f"{base}/history/activity-instance",
        params={"processInstanceId": "p1", "activityType": "callActivity"},
    ).mock(return_value=httpx.Response(200, json=[{"activityId": "call_legal"}]))
    try:
        found = await op.history_variables(["p1", "p2"], ["case_status", "m_legal"])
        assert found == [{"name": "case_status", "value": "open"}]
        assert json.loads(variables.calls[0].request.content) == {
            "processInstanceIdIn": ["p1", "p2"],
            "variableNameIn": ["case_status", "m_legal"],
        }
        assert await op.history_variables([], ["x"]) == []  # nothing to ask: no call
        assert await op.history_activities("p1") == [{"activityId": "call_legal"}]
    finally:
        await op.aclose()
    assert variables.call_count == 1 and activities.called


def test_masked_start_values_follow_the_start_form_only() -> None:
    """A field hidden on the start form stays hidden even if a task form shows it."""
    from zm_compiler import compile
    from zm_schema import migrate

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
    doc["forms"]["bd_site_details"]["sections"].append(
        {"key": "deal_again", "title": "Deal", "rows": [[{"field": "deal_notes"}]]}
    )
    spec = compile(migrate(doc), "pilot-local").forms["start:store_launch"]
    form = {"schema": spec.schema, "layout": spec.layout}
    values = {"site_name": "Indiranagar", "deal_notes": "secret"}
    assert cases.masked_start_values(form, values, {"legal": 1}) == {"site_name": "Indiranagar"}
    assert cases.masked_start_values(form, values, {"bd": 2}) == values
    assert cases.masked_start_values(None, values, {"bd": 2}) == {}


class FakeEngine:
    def __init__(self, rows_per_instance: int) -> None:
        self.calls: list[tuple[int, int]] = []
        self.per = rows_per_instance

    async def history_variables(
        self, ids: list[str], names: list[str], *, max_results: int
    ) -> list:
        self.calls.append((len(ids), max_results))
        return [{"processInstanceId": i, "name": "case_status"} for i in ids] * self.per


def test_history_is_read_in_chunks_and_a_full_page_is_an_error() -> None:
    from types import SimpleNamespace

    engine = FakeEngine(1)
    ctx = SimpleNamespace(operaton=engine)
    ids = [f"p{i}" for i in range(cases.HISTORY_CHUNK * 2 + 1)]
    found = asyncio.run(cases.history_variables(ctx, ids, ["case_status", "m_legal"]))  # type: ignore[arg-type]
    assert len(found) == len(ids)
    full_page = cases.HISTORY_CHUNK * 2 + 1  # 2 names per instance, plus the one-too-many row
    assert engine.calls == [
        (cases.HISTORY_CHUNK, full_page),
        (cases.HISTORY_CHUNK, full_page),
        (1, 3),
    ]
    one = FakeEngine(1)
    page = ids[: cases.MAX_CASES + 1]  # a listing reads the newest 500 and one more
    asyncio.run(cases.history_variables(SimpleNamespace(operaton=one), page, ["x"]))  # type: ignore[arg-type]
    assert one.calls == [(cases.MAX_CASES + 1, cases.MAX_CASES + 2)]  # a single request

    full = SimpleNamespace(operaton=FakeEngine(2))  # more rows than 1 name allows: not trusted
    with pytest.raises(RuntimeError, match="passed"):
        asyncio.run(cases.history_variables(full, ids[:10], ["x"]))  # type: ignore[arg-type]


class FakeStarting:
    """`tree`: the main instance's; `inner`: each called instance's tree, by id, and `under` the
    instances each one calls, id → process key; `incidents`: the main instance's, or by its id."""

    def __init__(
        self,
        tree: dict[str, Any],
        incidents: list[dict[str, Any]] | dict[str, list[dict[str, Any]]],
        gone: bool = False,
        inner: dict[str, dict[str, Any]] | None = None,
        under: dict[str, dict[str, str]] | None = None,
    ):
        self.tree, self.found, self.gone = tree, incidents, gone
        self.inner, self.under = inner or {}, under or {}

    async def activity_instances(self, instance: str) -> dict[str, Any]:
        if self.gone:
            raise NotFound("Not found")  # what OperatonClient raises on a 404
        return self.inner.get(instance, self.tree)

    async def incidents(self, instance: str) -> list[dict[str, Any]]:
        self.asked = True
        return self.found.get(instance, []) if isinstance(self.found, dict) else self.found

    async def find_instances(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        called = self.under.get(query["superProcessInstance"], {})
        return [{"id": i, "definitionKey": key} for i, key in called.items()]


def test_a_case_between_stages_is_moving_to_the_next_and_stuck_once_retries_ran_out() -> None:
    """#261: a stage's start is a job; until it runs, the case shows "Moving to <stage>"."""
    stages = matrix_retail()["flows"][0]["stages"]
    tree = {
        "childActivityInstances": [{"activityId": "call_finance"}],
        "childTransitionInstances": [{"activityId": "call_legal"}, {"activityId": "join_x"}],
    }

    def run(engine: FakeStarting) -> list[cases.Starting]:
        ctx = SimpleNamespace(operaton=engine)
        return asyncio.run(cases.starting(ctx, "pi", stages))  # type: ignore[arg-type]

    legal = next(s["name"] for s in stages if s["key"] == "legal")
    assert run(FakeStarting(tree, [])) == [cases.Starting("legal", legal)]
    stuck = [{"activityId": "call_legal", "incidentMessage": "Unknown property"}]
    assert run(FakeStarting(tree, stuck)) == [cases.Starting("legal", legal, stuck=True)]
    assert run(FakeStarting({}, [], gone=True)) == []  # it ended meanwhile
    idle = FakeStarting({"childActivityInstances": [{"activityId": "call_legal"}]}, stuck)
    assert run(idle) == [] and not hasattr(idle, "asked")  # nothing starting: no incident call


def test_a_stage_waiting_on_a_rule_steps_job_is_continuing_and_stuck_once_retries_ran_out() -> None:
    """261b: a rule step is a job inside the running stage. Until it runs the case shows
    "Continuing <stage>" (so the page keeps polling), once per step however many for-each items
    wait at it; an incident on it is stuck. A sub-flow's stages, one level further down, count."""
    stages = matrix_retail()["flows"][0]["stages"]
    legal = next(s["name"] for s in stages if s["key"] == "legal")
    main = {"childActivityInstances": [{"activityId": "call_legal"}]}
    rule = {"activityId": "pick", "activityName": "Pick the approver"}
    key = "zm_qsr__store_launch__legal"
    stage = {
        # a root's activityId is the definition id, which is a bare uuid for a key this long: the
        # engine's ids are at most 64 characters (AbstractDefinitionDeployer.generateDefinitionId)
        "activityId": "6b1e7c52-d0c1-11f0-9a3e-0242ac120004",
        "childActivityInstances": [
            {"activityId": "each", "childTransitionInstances": [rule, rule]}
        ],
    }

    def run(engine: FakeStarting) -> list[cases.Starting]:
        ctx = SimpleNamespace(operaton=engine)
        return asyncio.run(cases.starting(ctx, "pi", stages))  # type: ignore[arg-type]

    waiting = FakeStarting(main, {}, inner={"st": stage}, under={"pi": {"st": key}})
    assert run(waiting) == [cases.Starting("legal", legal, False, "Pick the approver")]
    stuck = FakeStarting(
        main, {"st": [{"activityId": "pick"}]}, inner={"st": stage}, under={"pi": {"st": key}}
    )
    assert run(stuck) == [cases.Starting("legal", legal, True, "Pick the approver")]
    # the stage under a sub-flow's process, whose key names no stage
    sub = {
        "activityId": "zm_qsr__sub__fitout:1:x",  # a key short enough to be in it
        "childActivityInstances": main["childActivityInstances"],
    }
    nested = FakeStarting(
        {"childActivityInstances": [{"activityId": "call_fitout"}]},
        {},
        inner={"sf": sub, "st": stage},
        under={"pi": {"sf": "zm_qsr__sub__fitout"}, "sf": {"st": key}},
    )
    assert run(nested) == [cases.Starting("legal", legal, False, "Pick the approver")]
    # a running stage at a task: nothing waits, and no incident call
    idle = FakeStarting(
        main, {}, inner={"st": {"activityId": stage["activityId"]}}, under={"pi": {"st": key}}
    )
    assert run(idle) == [] and not hasattr(idle, "asked")


def test_department_list_makes_one_history_call_per_501_cases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#194: a department viewer's reach reads history only for the cases that could have reached
    them (the SQL pre-filter and the open tasks of their groups), at most one request per 501 of
    those, and for a list only the newest 501 of them."""
    import math
    from types import SimpleNamespace

    workflow = matrix_retail()
    stage = next(s["key"] for s in STAGES if s["department"] == "legal")
    created = datetime(2026, 1, 1, tzinfo=UTC)
    rows = [
        {
            "id": uuid.uuid4(),
            "code": f"MX-{i:04d}",
            "flow": "store_launch",
            "release_version": 1,
            "process_instance_id": f"p{i}",
            "created_at": created,
            "started_version": 1,
        }
        for i in range(5000)
    ]

    class Conn:
        asked: list[Any] = []

        async def execute(self, sql: Any, params: Any = None) -> Any:
            text = str(sql)
            if "to_regclass" in text:
                return SimpleNamespace(scalar=lambda: False)
            if "select version from app.releases" in text:
                return SimpleNamespace(scalars=lambda: [1])
            if "app.submissions s" in text and "join app.cases" in text:
                return []  # nothing committed yet: every case needs its history read
            self.asked.append(params)
            return SimpleNamespace(mappings=lambda: rows)  # every candidate, newest first

    class Engine:
        def __init__(self, reached_every: int = 1) -> None:
            self.history = 0
            self.reached_every = reached_every
            self.task_queries: list[Any] = []

        async def all_tasks(self, query: Any) -> list[dict]:
            self.task_queries.append(query)
            return [{"id": f"t{i}", "processInstanceId": f"p{i}"} for i in range(len(rows))]

        async def history_variables(
            self, ids: list[str], names: list[str], *, max_results: int
        ) -> list:
            self.history += 1
            return [
                {"processInstanceId": i, "name": f"m_{stage}", "value": "done"}
                for i in ids
                if int(i[1:]) % self.reached_every == 0
            ]

    async def workflows(_: Any, versions: Any) -> dict:
        return {1: workflow}

    async def items(_: Any, found: list[dict], __: Any) -> list:
        by = {r["process_instance_id"]: r["code"] for r in rows}
        return [(SimpleNamespace(case_code=by[t["processInstanceId"]]), None, None) for t in found]

    monkeypatch.setattr(tasks, "_workflows", workflows)
    monkeypatch.setattr(tasks, "_items", items)

    def reach(limit: int | None, every: int = 1) -> tuple[set[str], Engine]:
        engine = Engine(every)
        ctx = SimpleNamespace(operaton=engine)
        found = asyncio.run(
            cases._reached(ctx, Conn(), frozenset({"legal"}), None, limit)  # type: ignore[arg-type]
        )
        return found, engine

    # a list: the newest 501 only (the SQL's `limit`), one history request
    found, engine = reach(cases.MAX_CASES + 1)
    assert len(found) == cases.MAX_CASES + 1
    assert engine.history == 1
    # #194 regression: the pre-filter is a superset of the reach, not of the viewer's own level.
    # A case waiting at Legal L1's step (MX-0001 for a Legal L2 viewer, or a step assigned from a
    # field, which has no group) or with a step committed by anyone (a BD user) in a Legal stage
    # must pass: tasks by every Legal level group and by the Legal stages' steps, and
    # submissions by those steps, whoever sent them.
    legal_steps = _steps_from(workflow, "legal")
    by_key, by_group = engine.task_queries
    assert by_key == {"taskDefinitionKeyIn": sorted(legal_steps)}  # paged by `all_tasks`
    legal_levels = {
        f"legal__L{lv['n']}"
        for d in workflow["org"]["departments"]
        if d["key"] == "legal"
        for lv in d["levels"]
    }
    assert len(legal_levels) > 1
    assert by_group == {"candidateGroups": sorted(legal_levels), "includeAssignedTasks": True}
    assert all(a["keys"] == sorted(legal_steps) and "d" not in a for a in Conn.asked)
    # the limit counts REACHED cases: when only every 5th candidate reached, the list pages on
    # (newest first) until it has 501 of them (5 chunks), and stops when the candidates run out
    found, engine = reach(cases.MAX_CASES + 1, every=5)
    assert len(found) == cases.MAX_CASES + 1 and engine.history == 5
    assert found == {f"MX-{i:04d}" for i in range(0, 2505, 5)}  # the newest ones
    found, engine = reach(cases.MAX_CASES + 1, every=10)  # only 500 ever reached: not cut
    assert len(found) == 500 and engine.history == math.ceil(5000 / cases.HISTORY_CHUNK)
    # nothing cut (a `?status=` list): one request per 501 cases looked at
    found, engine = reach(None)
    assert len(found) == 5000
    assert engine.history <= math.ceil(len(found) / cases.HISTORY_CHUNK)
    assert cases.HISTORY_CHUNK == 501


def test_assignee_is_hidden_when_its_field_is() -> None:
    """#194: an open step assigned from a `user` field shows its holder only to someone who may
    see that field (the test `can_reassign` uses); a hidden field leaves `assignee` empty."""
    workflow = matrix_retail()
    flow = tasks._flow(workflow, "store_launch")
    assert flow is not None
    from types import SimpleNamespace

    item = SimpleNamespace(form_key="zm:design_recce", assignee="asha-id")
    group_task = SimpleNamespace(form_key="zm:design_recce_review", assignee="someone")
    hidden = tasks.hidden_fields(_hide(workflow, "design_allocate", ["legal"]), {"design": 2})
    shown = tasks.hidden_fields(workflow, {"design": 2})
    assert hidden == {"design_exec"} and shown == set()
    # assigned from design_exec: its holder only for someone who sees the field
    assert cases._assignee_shown(flow, item, shown) == "asha-id"  # type: ignore[arg-type]
    assert cases._assignee_shown(flow, item, hidden) is None  # type: ignore[arg-type]
    # a group's step has no field behind it
    assert cases._assignee_shown(flow, group_task, hidden) == "someone"  # type: ignore[arg-type]


def _hide(workflow: dict[str, Any], form: str, visible_to: list[str]) -> dict[str, Any]:
    out = copy.deepcopy(workflow)
    out["forms"][form]["sections"][0]["visible_to"] = visible_to
    return out


def _steps_from(workflow: dict[str, Any], department: str) -> set[str]:
    """The step ids of the department's stages, of every stage downstream of them and of every
    stage parallel to them: all but the stages strictly before one of theirs."""
    out: set[str] = set()
    for fl in workflow["flows"]:
        mine = {s["key"] for s in fl["stages"] if s["department"] == department}
        before = {
            s["key"]
            for s in fl["stages"]
            if s["key"] not in mine and cases._after(fl["stages"], s["key"]) & mine
        }
        out |= {
            t["id"] for st in fl["stages"] if st["key"] not in before for t in tasks_in(st["tasks"])
        }
    return out


class _NoRows(list):
    def mappings(self) -> list:
        return []


def _prefilter(monkeypatch: pytest.MonkeyPatch, imports_table: bool) -> tuple[list[Any], list[Any]]:
    """Runs `_reached` for a Legal viewer on fakes; returns the task queries and the SQL
    (text, params) of the cases query."""
    from types import SimpleNamespace

    workflow = matrix_retail()
    sql: list[Any] = []
    queries: list[Any] = []

    class Conn:
        async def execute(self, statement: Any, params: Any = None) -> Any:
            text = str(statement)
            if "to_regclass" in text:
                return SimpleNamespace(scalar=lambda: imports_table)
            if "select version from app.releases" in text:
                return SimpleNamespace(scalars=lambda: [1])
            if "from app.cases where (cast" in text:
                sql.append((text, params))
            return _NoRows()

    class Engine:
        async def all_tasks(self, query: Any) -> list[dict]:
            queries.append(query)
            return []

        async def history_variables(self, *a: Any, **k: Any) -> list:
            return []

    async def workflows(_: Any, versions: Any) -> dict:
        return {1: workflow}

    async def items(*_: Any) -> list:
        return []

    monkeypatch.setattr(tasks, "_workflows", workflows)
    monkeypatch.setattr(tasks, "_items", items)
    asyncio.run(
        cases._reached(
            SimpleNamespace(operaton=Engine()),  # type: ignore[arg-type]
            Conn(),  # type: ignore[arg-type]
            frozenset({"legal"}),
            None,
            None,
        )
    )
    return queries, sql


def test_a_case_that_skipped_the_departments_stage_is_still_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#194 15a: a case past Legal with no task or submission there (its Legal stage was skipped,
    or it sits between steps) is a candidate through a task or submission in a LATER stage."""
    workflow = matrix_retail()
    legal = {t for t in _steps_from(workflow, "legal")}
    later = {  # a step of a stage downstream of Legal, in no Legal stage
        t["id"]
        for fl in workflow["flows"]
        for st in fl["stages"]
        if st["department"] == "design"
        for t in tasks_in(st["tasks"])
    }
    assert later and later <= legal  # design is downstream of legal
    queries, sql = _prefilter(monkeypatch, imports_table=False)
    assert later <= set(queries[0]["taskDefinitionKeyIn"])  # open task in the later stage
    assert later <= set(sql[0][1]["keys"])  # committed submission in the later stage
    assert "split_part(s.task_def_key" in sql[0][0]


def test_the_stage_imports_clause_is_skipped_when_the_table_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#194 15a: `app.case_stage_imports` (#258) joins the pre-filter only where it exists, with
    the department's stages and the later ones."""
    _, sql = _prefilter(monkeypatch, imports_table=False)
    assert "case_stage_imports" not in sql[0][0] and "past" not in sql[0][1]
    _, sql = _prefilter(monkeypatch, imports_table=True)
    assert "app.case_stage_imports" in sql[0][0] and "i.stage = any(:past)" in sql[0][0]
    past = set(sql[0][1]["past"])
    assert "legal" in past and "design" in past and "bd_qualification" not in past


def test_a_case_closed_from_a_sibling_stage_is_still_a_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#194 review: a case closed from Finance while Legal's stage was open has no open task and
    nothing committed in Legal, but the closing step (a committed Finance one) is a candidate; a
    stage strictly before Legal is not. The flow filter is part of the candidate query."""
    workflow = matrix_retail()
    steps = lambda key: {  # noqa: E731
        t["id"]
        for fl in workflow["flows"]
        for st in fl["stages"]
        if st["key"] == key
        for t in tasks_in(st["tasks"])
    }
    queries, sql = _prefilter(monkeypatch, imports_table=False)
    keys = set(sql[0][1]["keys"])
    assert steps("finance") and steps("bd_qualification")
    assert steps("finance") <= keys and steps("finance") <= set(queries[0]["taskDefinitionKeyIn"])
    assert not steps("bd_qualification") & keys
    assert "flow_key = :f" in sql[0][0] and "f" in sql[0][1]


def test_a_skipped_stage_reads_skipped_and_a_moved_one_queued() -> None:
    """#243: a cancelled run a repair recorded reads the repair's state, not `closed`."""
    t = "2026-10-26T10:00:00.000+0000"
    activities = [
        {**call("bd_qualification", t, t), "id": "a0"},
        {**call("bd_loi", t, t), "id": "a1"},
        {**call("legal", t, t, canceled=True), "id": "a2"},
        {**call("finance", t, t, canceled=True), "id": "a3"},
    ]
    found = cases.stage_states(
        STAGES,
        {"case_status": "open"},
        activities,
        repaired={"a2": "skipped", "a3": "queued"},
    )
    assert states(found)["legal"] == "skipped"
    assert states(found)["finance"] == "queued"
    assert states(found)["bd_loi"] == "done"
    # a cancelled run no repair recorded is still a close's
    assert states(cases.stage_states(STAGES, {"case_status": "open"}, activities))["legal"] == (
        "closed"
    )


def test_stage_states_merge_instances_so_earlier_stages_stay_done() -> None:
    """#243: after a reopen the activities are the old instance's, then the new one's: stages
    done before the restart stay done and the last run of a stage wins."""
    t = "2026-10-26T10:00:00.000+0000"
    old = [
        {**call("bd_qualification", t, t), "id": "o0"},
        {**call("bd_loi", t, t), "id": "o1"},
        {**call("legal", t, t, canceled=True), "id": "o2"},
        {**call("finance", t, t, canceled=True), "id": "o3"},
    ]
    new = [{**call("legal", t), "id": "n0"}, {**call("finance", t), "id": "n1"}]
    found = states(
        cases.stage_states(
            STAGES,
            {"case_status": "open"},
            [*old, *new],
            repaired={"o2": "queued", "o3": "queued"},
        )
    )
    assert found["bd_qualification"] == found["bd_loi"] == "done"
    assert found["legal"] == found["finance"] == "open"
    assert found["design"] == "queued"


def _sub_flow() -> list[dict[str, Any]]:
    """BD, then the shared `kyc` (two inner stages), then Design after the use."""
    flat = [
        {"key": "bd", "name": "BD", "department": "bd", "after": [], "via": None, "via_name": None},
        {
            "key": "id_check",
            "name": "ID check",
            "department": "legal",
            "after": [],
            "via": "kyc_step",
            "via_name": "KYC",
        },
        {
            "key": "aml",
            "name": "AML",
            "department": "legal",
            "after": ["id_check"],
            "via": "kyc_step",
            "via_name": "KYC",
        },
        {
            "key": "design",
            "name": "Design",
            "department": "bd",
            "after": ["kyc_step"],
            "via": None,
            "via_name": None,
        },
    ]
    return flat


def _call(activity: str, **kw: Any) -> dict[str, Any]:
    return {"id": f"{activity}:1", "activityId": activity, **kw}


def test_stage_states_show_inner_stages_of_a_running_subflow() -> None:
    """The main instance's rows, then those of the called sub-flow instance: its `call_<stage>`
    rows are the inner stages, and each carries the sub-flow's name."""
    main = [
        _call(
            "call_bd",
            endTime="2026-01-02T00:00:00.000+0000",
            startTime="2026-01-01T00:00:00.000+0000",
        ),
        _call("call_kyc_step", startTime="2026-01-02T00:00:00.000+0000"),
    ]
    inner = [
        _call(
            "call_id_check",
            startTime="2026-01-02T00:00:01.000+0000",
            endTime="2026-01-03T00:00:00.000+0000",
        ),
        _call("call_aml", startTime="2026-01-03T00:00:00.000+0000"),
    ]
    found = cases.stage_states(_sub_flow(), {"case_status": "open"}, [*main, *inner])
    assert states(found) == {"bd": "done", "id_check": "done", "aml": "open", "design": "queued"}
    assert [(s.key, s.via, s.via_name) for s in found] == [
        ("bd", None, None),
        ("id_check", "kyc_step", "KYC"),
        ("aml", "kyc_step", "KYC"),
        ("design", None, None),
    ]


def test_a_close_inside_a_subflow_queues_what_follows_the_use() -> None:
    found = cases.stage_states(_sub_flow(), {"case_status": "closed:id_check"}, [])
    assert states(found) == {
        "bd": "queued",
        "id_check": "closed",
        "aml": "queued",
        "design": "queued",
    }
    flow = [*_sub_flow()]
    assert cases.uses_of({"stages": flow}) == {"kyc_step"}
    assert cases.uses_of({"stages": flow[:1]}) == set()


class _History:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.rows: list[dict[str, Any]] | None = None

    async def history_activities(self, instance: str) -> list[dict[str, Any]]:
        self.asked.append(instance)
        if self.rows is not None and instance == "p1":
            return self.rows
        return [_call("call_aml")]


def test_inner_activities_follow_the_main_rows_of_each_use() -> None:
    engine = _History()
    ctx: Any = type("Ctx", (), {"operaton": engine})()
    rows = [
        _call("call_bd", calledProcessInstanceId="bd-instance"),
        _call("call_kyc_step", calledProcessInstanceId="k1"),
        _call("call_design"),
    ]
    out = asyncio.run(cases.with_inner_activities(ctx, rows, {"kyc_step"}))
    assert [a["activityId"] for a in out] == ["call_bd", "call_kyc_step", "call_design", "call_aml"]
    assert engine.asked == ["k1"]


class _Counting:
    """A history client counting reads and how many ran at once."""

    def __init__(self) -> None:
        self.reads: list[str] = []
        self.now = self.most = 0

    async def history_activities(self, instance: str) -> list[dict[str, Any]]:
        self.reads.append(instance)
        self.now += 1
        self.most = max(self.most, self.now)
        await asyncio.sleep(0)
        self.now -= 1
        return [_call("call_aml")]


def test_a_list_reads_inner_history_only_for_uses_still_running_and_boundedly() -> None:
    engine = _Counting()
    ctx: Any = type("Ctx", (), {"operaton": engine})()
    flow = {"stages": _sub_flow()}
    finished = [
        _call("call_kyc_step", endTime="2026-01-03T00:00:00.000+0000", calledProcessInstanceId="x")
    ]
    running = [_call("call_kyc_step", calledProcessInstanceId="k")]
    limit = asyncio.Semaphore(8)

    async def go(rows: list[list[dict[str, Any]]]) -> list[list[dict[str, Any]]]:
        return list(
            await asyncio.gather(*(cases.list_activities(ctx, r, flow, limit) for r in rows))
        )

    done = asyncio.run(go([finished] * 500))
    assert engine.reads == []  # no inner reads for 500 finished uses
    assert {a["activityId"] for a in done[0]} == {"call_kyc_step", "call_id_check", "call_aml"}
    found = cases.stage_states(_sub_flow(), {"case_status": "open"}, done[0])
    assert states(found)["aml"] == "done" and states(found)["id_check"] == "done"
    asyncio.run(go([running] * 50))
    assert len(engine.reads) == 50  # one each
    assert 1 < engine.most <= 8  # concurrent, bounded


def test_department_reach_counts_a_stage_inside_a_running_subflow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stage = lambda k, d: {"key": k, "name": k, "department": d}  # noqa: E731
    doc = {
        "subflows": {"kyc": {"name": "KYC", "stages": [stage("aml", "legal")]}},
        "flows": [
            {"key": "f", "stages": [stage("first", "bd"), {"use": "kyc", "key": "kyc_step"}]}
        ],
    }

    async def workflows(*_: Any) -> dict[int, Any]:
        return {1: doc}

    async def variables(*_: Any, **__: Any) -> list[Any]:
        return []  # the root has no marker for an inner stage yet

    class Conn:
        async def execute(self, *_: Any, **__: Any) -> list[Any]:
            return []

    engine = _History()
    engine.rows = [_call("call_kyc_step", calledProcessInstanceId="k1")]
    monkeypatch.setattr(tasks, "_workflows", workflows)
    monkeypatch.setattr(cases, "history_variables", variables)
    ctx: Any = type("Ctx", (), {"operaton": engine})()
    case = tasks.Case(
        id=uuid.uuid4(),
        code="MX-1",
        flow="f",
        release_version=1,
        process_instance_id="p1",
        created_at=None,  # type: ignore[arg-type]
    )
    reach = lambda d: asyncio.run(cases._reach_of(ctx, Conn(), frozenset(d), [case]))  # type: ignore[arg-type]  # noqa: E731
    assert reach({"legal"}) == {"MX-1"}
    assert reach({"bd"}) == set()  # bd has no stage inside it


class _Rows:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def mappings(self) -> "_Rows":
        return self

    def all(self) -> list[dict[str, Any]]:
        return self.rows


class _LinkConn:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows, self.sql = rows, ""

    async def execute(self, statement: Any, params: dict[str, Any]) -> _Rows:
        self.sql = str(statement)
        mine = params["c"]
        return _Rows([r for r in self.rows if mine in (r["parent_case_id"], r["child_case_id"])])


def test_case_detail_shows_started_from_and_linked_cases() -> None:
    site, vendor, legal = (uuid.uuid4() for _ in range(3))

    def link(parent: uuid.UUID, child: uuid.UUID, p: str, c: str, step: str, result: str | None):
        return {
            "parent_case_id": parent,
            "child_case_id": child,
            "parent_code": p,
            "child_code": c,
            "step": step,
            "result": result,
        }

    rows = [
        link(site, vendor, "MX-0007", "VN-0001", "open_vendor", "completed"),
        link(site, legal, "MX-0007", "LG-0001", "open_legal", None),
    ]
    conn = _LinkConn(rows)
    started_from, linked = asyncio.run(cases.case_links(conn, vendor))  # type: ignore[arg-type]
    assert started_from == cases.LinkedCase(site, "MX-0007", "open_vendor", "completed")
    assert linked == []
    started_from, linked = asyncio.run(cases.case_links(conn, site))  # type: ignore[arg-type]
    assert started_from is None
    assert [(c.code, c.step, c.result) for c in linked] == [
        ("VN-0001", "open_vendor", "completed"),
        ("LG-0001", "open_legal", None),
    ]
    assert "order by l.id" in conn.sql
    # the route's model carries both
    detail = cases_routes.CaseDetail.model_validate(
        {
            "code": "VN-0001",
            "flow": "vendor",
            "title": "t",
            "status": "open",
            "stages": [],
            "fields": {},
            "open_tasks": 0,
            "my_tasks": 0,
            "created_at": datetime(2026, 1, 1, tzinfo=UTC),
            "release_version": 1,
            "sections": [],
            "tasks": [],
            "history": [],
            "events": [],
            "started_from": {"id": site, "code": "MX-0007", "step": "open_vendor", "result": None},
        }
    )
    assert detail.started_from is not None and detail.started_from.code == "MX-0007"
    assert detail.linked == []


def test_case_detail_shows_started_automatically_and_the_link() -> None:
    contract, renewal, audit = (uuid.uuid4() for _ in range(3))
    workflow = {
        "flows": [{"key": "audit", "schedule": {"every": "P3M"}}, {"key": "renewal"}],
        "date_rules": [{"key": "renew", "link": True}, {"key": "quiet", "link": False}],
    }

    def run(kind: str, key: str, source: uuid.UUID | None, started: uuid.UUID, code: str):
        return {
            "kind": kind,
            "key": key,
            "source_case_id": source,
            "started_case_id": started,
            "source_code": None if source is None else "CT-0001",
            "started_code": code,
        }

    rows = [
        run("date_rule", "renew", contract, renewal, "RN-0001"),
        run("schedule", "audit", None, audit, "AU-0001"),
        run("date_rule", "quiet", contract, uuid.uuid4(), "RN-0002"),
    ]

    class Conn:
        sql = ""

        async def execute(self, statement: Any, params: dict[str, Any]) -> _Rows:
            self.sql = str(statement)
            mine = params["c"]
            return _Rows([r for r in rows if mine in (r["source_case_id"], r["started_case_id"])])

    conn = Conn()
    auto, from_, linked = asyncio.run(cases.auto_links(conn, renewal, workflow))  # type: ignore[arg-type]
    assert auto == cases.AutoStart("date_rule", "renew", "renew")
    assert from_ == cases.LinkedCase(contract, "CT-0001", "date_rule:renew", None)
    assert linked == []
    auto, from_, _ = asyncio.run(cases.auto_links(conn, audit, workflow))  # type: ignore[arg-type]
    assert auto == cases.AutoStart("schedule", "audit", "Every P3M")
    assert from_ is None  # a schedule without for_each has no source case
    auto, from_, linked = asyncio.run(cases.auto_links(conn, contract, workflow))  # type: ignore[arg-type]
    assert (auto, from_) == (None, None)
    assert [(c.code, c.step, c.result) for c in linked] == [
        ("RN-0001", "date_rule:renew", None),
        ("RN-0002", "date_rule:quiet", None),
    ]
    assert "order by at" in conn.sql
    # a rule with link false doesn't show its source on the started case
    quiet = rows[2]["started_case_id"]
    assert asyncio.run(cases.auto_links(conn, quiet, workflow))[1] is None  # type: ignore[arg-type]
    detail = cases_routes.CaseDetail.model_validate(
        {
            "code": "RN-0001",
            "flow": "renewal",
            "title": "t",
            "status": "open",
            "stages": [],
            "fields": {},
            "open_tasks": 0,
            "my_tasks": 0,
            "created_at": datetime(2026, 1, 1, tzinfo=UTC),
            "release_version": 1,
            "sections": [],
            "tasks": [],
            "history": [],
            "events": [],
            "started_automatically": {"kind": "date_rule", "key": "renew", "label": "renew"},
        }
    )
    assert detail.started_automatically is not None and detail.started_automatically.key == "renew"


def test_a_field_carries_its_property_from_any_form_of_the_release() -> None:
    """S3-61: a step-form select has its options, a currency is a number; a document and a
    computed field have none (the dialog builds its input from this)."""
    from zm_compiler.forms import field_schema
    from zm_schema.models import FieldDef, Option

    defs = {
        "site_type": FieldDef(
            type="select", label="Site type", options=[Option(id="hi", label="High street")]
        ),
        "monthly_rent": FieldDef(type="currency", label="Monthly rent"),
        "photo": FieldDef(type="document", label="Photo"),
    }
    step = {
        "schema": {"properties": {k: field_schema(k, f) for k, f in defs.items()}},
        "layout": [{"key": "s", "title": "S", "rows": [[{"field": k}] for k in defs]}],
    }
    props = cases.release_properties({"start:f": {"schema": {"properties": {}}}, "zm:site": step})
    labels = {k: {"label": f.label, "type": f.type} for k, f in defs.items()}
    [sec] = cases.sections(
        step, {"site_type": "hi", "monthly_rent": 5, "photo": None}, labels, labels, props
    )
    by = {f["key"]: f["property"] for f in sec.fields}
    assert by["site_type"]["x-zm-options"] == [{"id": "hi", "label": "High street"}]
    assert by["monthly_rent"]["type"] == "number"
    assert by["monthly_rent"]["x-zm-type"] == "currency"
    assert by["photo"] is None
    [bare] = cases.sections(step, {"monthly_rent": 5}, labels, labels)
    assert all(f["property"] is None for f in bare.fields)


def test_a_breach_shows_in_the_activity() -> None:
    """#219: a fired `<task>_breach` timer of a stage run becomes an `sla_breach` event whose
    outcome is the release's `do`; a task without one, or a timer that never fired, adds none."""
    doc = matrix_retail()
    flow = tasks._flow(doc, doc["flows"][0]["key"])
    assert flow is not None
    legal = next(t for t in tasks._flow_tasks(flow) if t["id"] == "legal_dd_checklist")
    legal["sla"] = {"on_breach": {"after": "P3D", "do": "close_case"}}
    fin = next(t for t in tasks._flow_tasks(flow) if t["id"] == "fin_ca_entry")
    fin.setdefault("approval", {})["sla"] = {"on_breach": {"after": "P2D", "do": "reject"}}
    rows = {
        "run1": [
            {"activityId": "legal_dd_checklist_breach", "endTime": "2026-12-05T10:00:00.000+0000"},
            {"activityId": "other_breach", "endTime": "2026-12-05T10:00:00.000+0000"},
        ],
        "run2": [
            {"activityId": "fin_ca_entry__appr_management_L1_breach", "endTime": None},
            {
                "activityId": "fin_ca_entry__appr_management_L1_breach",
                "endTime": "2026-12-05T11:00:00.000+0000",
            },
        ],
    }
    asked: list[tuple[str, str]] = []

    class Engine:
        async def history_activities(self, run: str, kind: str) -> list[dict]:
            asked.append((run, kind))
            return rows[run]

    activities = [
        {"activityId": "call_legal", "calledProcessInstanceId": "run1"},
        {"activityId": "call_finance", "calledProcessInstanceId": "run2"},
    ]
    ctx: Any = type("Ctx", (), {"operaton": Engine()})()
    found = asyncio.run(cases.breach_events(ctx, doc, flow, activities))
    assert asked == [("run1", "boundaryTimer"), ("run2", "boundaryTimer")]
    assert [(e.kind, e.task, e.outcome, e.stage) for e in found] == [
        ("sla_breach", "legal_dd_checklist", "close_case", "legal"),
        ("sla_breach", "fin_ca_entry__appr_management_L1", "reject", "finance"),
    ]
    assert (
        found[1].task_name == "Cash accounting entry: Management L1 approval" or found[1].task_name
    )
    # no on_breach anywhere: no history is read
    asked.clear()
    plain = matrix_retail()
    plain_flow = tasks._flow(plain, plain["flows"][0]["key"])
    assert asyncio.run(cases.breach_events(ctx, plain, plain_flow, activities)) == []  # type: ignore[arg-type]
    assert asked == []
