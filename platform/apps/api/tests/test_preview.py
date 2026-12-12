"""Preview (#42): a 15-minute read-only token shows the draft in the client shell as one role,
with mock cases and tasks (S3-42: any persona, seed or release, by header); nothing reaches
Operaton or the client's real cases."""

import copy
import re
import time
import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from zm_api import auth, drafts, preview, preview_mock, publish, scope, tasks, ui
from zm_api.context import PREVIEW_ROUTES, Preview, Resolver
from zm_api.errors import NotFound
from zm_api.main import create_app
from zm_api.operaton import OperatonClient
from zm_api.registry import Client
from zm_api.releases import ReleaseRow
from zm_schema.blocks import stage_steps, tasks_in

from .conftest import JWT_SECRET, bearer, token
from .test_publish_unit import FakePlatform, FakeRegistry, matrix_retail

LEGAL_L1 = Preview("legal", 1, "Legal L1")
BD_L1 = Preview("bd", 1, "BD L1")
LEGAL_L2 = Preview("legal", 2, "Legal L2")
AS_LEGAL_L1 = {"as": {"department": "legal", "level": 1}, "label": "Legal L1"}
AS_BD_L1 = {"as": {"department": "bd", "level": 1}, "label": "BD L1"}
AS_MGMT_L2 = {"as": {"department": "management", "level": 2}, "label": "Management L2"}


def with_field() -> dict[str, Any]:
    """The template plus one field on `legal_dd_checklist` (the issue's first criterion)."""
    draft = copy.deepcopy(matrix_retail())
    draft["fields"]["dd_extra"] = {"type": "text", "label": "Extra check"}
    management = next(d for d in draft["org"]["departments"] if d["key"] == "management")
    management["levels"].append({"n": 2, "name": "Management Head"})  # S3-42: Management L2
    draft["forms"]["legal_dd_checklist"]["sections"][0]["rows"].append([{"field": "dd_extra"}])
    return draft


def preview_token(**claims: Any) -> str:
    return token("preview", **{**AS_LEGAL_L1, **claims})


@pytest.fixture
def state(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The client's draft, as `preview.draft_release` would read and compile it."""
    state: dict[str, Any] = {"draft": with_field()}

    async def draft_release(ctx: Any) -> ReleaseRow:
        return preview.build(ctx.client.slug, state["draft"])

    monkeypatch.setattr(preview, "draft_release", draft_release)
    return state


@pytest.fixture
def api(rows: dict[str, Client], monkeypatch: pytest.MonkeyPatch) -> TestClient:
    async def get_client(_conn: Any, by: str, value: Any) -> Client | None:
        return next((row for row in rows.values() if row.id == value), None)

    monkeypatch.setattr(drafts, "get_client", get_client)
    app = create_app(resolver=Resolver(FakeRegistry(rows)))
    app.state.platform = FakePlatform()
    return TestClient(app)


# --- the token ---------------------------------------------------------------------------------


def test_an_owner_gets_a_15_minute_preview_token_for_a_role(
    api: TestClient, rows: dict[str, Client], state: dict[str, Any]
) -> None:
    url = f"/owner/clients/{rows['pilot-local'].id}/preview-token"
    body = {"as": {"department": "legal", "level": 1}}
    assert api.post(url, json=body).status_code == 401
    assert api.post(url, json=body, headers=bearer(token("client"))).status_code == 403

    owner = bearer(token("owner", client=None))
    out = api.post(url, json=body, headers=owner)
    assert out.status_code == 200, out.text
    assert out.json()["expires_in"] == 900
    claims = jwt.decode(out.json()["access_token"], JWT_SECRET, algorithms=["HS256"])
    assert claims["kind"] == "preview" and claims["client"] == "pilot-local"
    assert claims["as"] == {"department": "legal", "level": 1}
    assert claims["label"] == "Legal L1"
    assert 890 <= claims["exp"] - time.time() <= 900

    for role in ({"department": "nope", "level": 1}, {"department": "legal", "level": 9}):
        assert api.post(url, json={"as": role}, headers=owner).status_code == 422


def test_a_preview_token_without_a_role_is_401(api: TestClient) -> None:
    assert api.get("/app/me", headers=bearer(token("preview"))).status_code == 401
    expired = preview_token(exp=int(time.time()) - 1)
    assert api.get("/app/me", headers=bearer(expired)).status_code == 401


# --- criterion 2: read-only --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/app/tasks/legal_dd_checklist/submit"),
        ("post", "/app/cases"),
        ("put", "/app/me/preferences"),
        ("post", "/app/admin/users"),
        ("post", "/app/admin/change-requests"),
        ("get", "/app/admin/users"),  # a read, but of the client's real people
        ("get", "/app/admin/change-requests"),
        ("get", "/owner/me"),
    ],
)
def test_a_preview_token_cant_write_or_read_real_data(
    api: TestClient, state: dict[str, Any], method: str, path: str
) -> None:
    body = {} if method == "get" else {"json": {}}
    out = api.request(method, path, headers=bearer(preview_token()), **body)
    assert out.status_code == 403, out.text


SIGN_IN = ("/auth/", "/owner/auth/")  # public sign-in namespaces (zm_api.context)


def test_every_route_outside_the_preview_allowlist_refuses_a_preview_token(
    api: TestClient, state: dict[str, Any]
) -> None:
    """Closed by default: every operation that needs a token, other than the GETs in
    `PREVIEW_ROUTES`, is 403 to a preview token, so a route added later (e.g. a GET taking only
    `ClientCtx`) can't answer one by mistake. Walks the app's own OpenAPI paths."""
    paths = api.app.openapi()["paths"]
    assert set(paths) >= PREVIEW_ROUTES  # the allowlist names live routes only
    probed = 0
    for template, operations in paths.items():
        if template.startswith(SIGN_IN):
            continue
        path = re.sub(r"\{[^}]+\}", lambda _: str(uuid.uuid4()), template)
        for method in operations:
            if method == "get" and template in PREVIEW_ROUTES:
                continue
            anonymous = api.request(method, path)
            if anonymous.status_code != 401:  # public, e.g. /healthz
                assert not template.startswith(("/app", "/owner")), (method, template)
                continue
            out = api.request(method, path, headers=bearer(preview_token()))
            assert out.status_code == 403, (method, template, out.status_code, out.text)
            probed += 1
    assert probed >= 10  # the walk found the app's routes


def test_a_preview_never_calls_operaton(
    api: TestClient, state: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    async def no_call(self: Any, op: str, method: str, path: str, **kwargs: Any) -> Any:
        calls.append(f"{op} {method} {path}")
        raise AssertionError("a preview called Operaton")

    async def no_send(self: Any, request: httpx.Request, **kwargs: Any) -> Any:
        calls.append(str(request.url))
        raise AssertionError("a preview made an outbound request")

    monkeypatch.setattr(OperatonClient, "_call", no_call)
    monkeypatch.setattr(httpx.AsyncClient, "send", no_send)
    who = bearer(preview_token(**{"as": {"department": "legal", "level": 2}}))
    code = api.get("/app/cases", headers=who).json()[0]["code"]
    for path in (
        "/app/me",
        "/app/ui",
        "/app/tasks",
        "/app/tasks?scope=team",
        "/app/tasks/legal_dd_checklist",
        "/app/cases",
        f"/app/cases/{code}",
        "/app/kpis",
    ):
        assert api.get(path, headers=who).status_code == 200, path
    assert calls == []


# --- criterion 1: the draft's field shows, and the diff lists it -------------------------------


def test_a_field_added_to_the_draft_shows_in_the_preview_and_the_diff(
    api: TestClient, state: dict[str, Any]
) -> None:
    out = api.get("/app/tasks/legal_dd_checklist", headers=bearer(preview_token()))
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["editable"] is False  # a preview can't submit
    assert body["form"]["schema"]["properties"]["dd_extra"]["title"] == "Extra check"
    assert body["task"]["stage"] == "legal" and body["task"]["case_code"] == body["case"]["code"]

    assert drafts.diff(matrix_retail(), state["draft"]).fields.added == ["dd_extra"]


def _steps(draft: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        t["id"]: t
        for flow in tasks.flat_flows(draft)
        for stage in flow["stages"]
        for t in tasks_in(stage_steps(stage))
    }


def test_tasks_follow_the_live_rules_for_the_persona(
    api: TestClient, state: dict[str, Any]
) -> None:
    """S3-42: a step is the persona's by its candidate groups (the compiler's rule), unless
    someone else holds it; then it is only their team's, at level 2+."""
    release = preview.build("pilot-local", state["draft"])
    for who in (LEGAL_L1, LEGAL_L2, BD_L1, Preview("management", 2, "Management L2")):
        view = preview.view_of("pilot-local", release, who)
        flows = {f["key"]: f for f in tasks.flat_flows(release.workflow)}
        mine = {t.id for t in preview.list_tasks(view, "mine", None, None)}
        expected = {
            t.id
            for c in view.data.cases
            for t in c.open
            if preview._sees(release.workflow, flows[c.flow], t.step, who) == "mine"
            and (t.assignee is None or t.assignee.id == view.me.id)
            and c.status == "open"
        }
        assert mine == expected, who
    view = preview.view_of("pilot-local", release, LEGAL_L1)
    me = view.me.name
    rows = api.get("/app/tasks", headers=bearer(preview_token())).json()
    assert rows and {r["assignee_name"] for r in rows} <= {me, None}
    assert {r["id"].split("~")[0] for r in rows} <= {"legal_dd_checklist"}
    assert all(r["form_key"] == "zm:" + r["id"].split("~")[0] for r in rows)
    # team tasks are for level 2 and above, as live
    assert api.get("/app/tasks?scope=team", headers=bearer(preview_token())).status_code == 403

    l2 = bearer(preview_token(**{"as": {"department": "legal", "level": 2}}))
    team = api.get("/app/tasks?scope=team", headers=l2).json()
    steps = _steps(state["draft"])
    assert team and {steps[t["id"].split("~")[0]]["performer"]["department"] for t in team} == {
        "legal"
    }
    assert "legal_change_request" not in {t["id"].split("~")[0] for t in team}  # bd's step
    # another department's task isn't there to open
    assert api.get("/app/tasks/bd_send_legal", headers=l2).status_code == 404
    opened = api.get(f"/app/tasks/{team[0]['id']}", headers=l2).json()
    assert opened["editable"] is False and opened["task"]["id"] == team[0]["id"]


def test_a_task_assigned_from_a_field_is_mine_in_the_department_its_picker_lists() -> None:
    """Anyone the picker lists could be the one picked (#171): as live, the department of the
    field's first stage."""
    doc = matrix_retail()
    flow = tasks.flat_flows(doc)[0]
    steps = _steps(doc)
    for who, step, how in (
        (Preview("design", 1, "Design L1"), "design_recce", "mine"),
        (Preview("project", 1, "Project L1"), "fc_actuals", "mine"),
        (Preview("management", 1, "Management L1"), "fc_actuals", None),
    ):
        assert preview._sees(doc, flow, steps[step], who) == how


def test_me_is_the_personas_mock_person(api: TestClient, state: dict[str, Any]) -> None:
    me = api.get("/app/me", headers=bearer(preview_token())).json()
    view = preview.view_of("pilot-local", preview.build("pilot-local", state["draft"]), LEGAL_L1)
    assert me["preview"] is True and me["name"] == view.me.name and not me["is_client_admin"]
    assert len(view.me.initials) == 2
    assert me["client"] == {"slug": "pilot-local", "name": "Pilot-Local"}
    assert [(m["department"], m["level"]) for m in me["memberships"]] == [("legal", 1)]
    studio = me["preview_as"]
    assert studio["persona"] == "legal:1" and studio["role"] == "Legal L1"
    assert studio["release"] == "draft" and studio["seed"] == 0
    assert studio["placeholder_brand"] is True  # the template has no logo
    keys = [p["key"] for p in studio["personas"]]
    assert "management:2" in keys and keys[-1] == "initiator"


# --- S3-42: the mock dataset -------------------------------------------------------------------

DAY = datetime(2026, 12, 11, 9, tzinfo=UTC)


def test_home_as_legal_l1_has_a_name_tasks_and_a_trend_and_sites_about_40_believable_cases(
    api: TestClient, state: dict[str, Any]
) -> None:
    """The issue's first criterion, at the API: the hero's name and tasks, a trend over several
    months, and Sites with about 40 cases across stages, with believable names and cities."""
    legal = bearer(preview_token())
    assert api.get("/app/me", headers=legal).json()["name"]
    assert api.get("/app/tasks", headers=legal).json()
    kpi = {
        k["key"]: k
        for k in api.get("/app/kpis", headers=bearer(preview_token(**AS_MGMT_L2))).json()
    }
    months = [p for p in kpi["sites_launched"]["series"] if p["value"]]
    assert len(months) >= 3, kpi["sites_launched"]["series"]

    rows = api.get("/app/cases", headers=bearer(preview_token(**AS_BD_L1))).json()
    assert len(rows) == preview_mock.PER_FLOW
    assert len({r["status"] for r in rows}) == 3  # open, completed and closed
    at = {
        next((s["key"] for s in r["stages"] if s["state"] == "open"), None)
        for r in rows
        if r["status"] == "open"
    }
    assert len(at) >= 4  # spread across stages
    cities = {c[0] for c in preview_mock.CITIES}
    areas = {a for c in preview_mock.CITIES for a in c[3]}
    for r in rows:
        assert r["fields"]["city"] in cities
        assert any(r["title"].startswith(a + " ") for a in areas)
        assert r["title"] == r["fields"]["site_name"]
    mine = api.get("/app/cases", headers=legal).json()
    assert 0 < len(mine) < len(rows)
    assert api.get("/app/cases?status=closed", headers=legal).status_code == 200
    assert api.get("/app/cases?flow=nope", headers=legal).json() == []

    code = next(r["code"] for r in mine if r["my_tasks"])
    detail = api.get(f"/app/cases/{code}", headers=legal).json()
    fields = {f["key"]: f["value"] for f in detail["sections"][0]["fields"]}
    assert fields["site_name"] == detail["title"] and fields["city"] in cities
    assert any(t["can_act"] for t in detail["tasks"])
    kinds = [e["kind"] for e in detail["events"]]
    assert kinds[0] == "created" and "stage_done" in kinds and "submitted" in kinds
    assert all(e["by_name"] for e in detail["events"] if e["kind"] == "submitted")
    assert api.get("/app/cases/MX-9999", headers=legal).status_code == 404


def test_the_mock_data_is_the_same_for_the_same_seed_and_draft() -> None:
    release = preview.build("pilot-local", matrix_retail())
    first = preview.view_of("pilot-local", release, BD_L1, DAY)
    preview_mock._MADE.clear()
    again = preview.view_of("pilot-local", release, BD_L1, DAY + timedelta(hours=5))
    assert first.data is not again.data
    assert preview.list_cases(first, None, None) == preview.list_cases(again, None, None)
    assert first.data.facts == again.data.facts
    other = preview.view_of("pilot-local", release, replace(BD_L1, seed=7), DAY)
    assert preview.list_cases(other, None, None) != preview.list_cases(first, None, None)
    # another client's preview has other cases
    elsewhere = preview.view_of("test-client1", release, BD_L1, DAY)
    assert preview.list_cases(elsewhere, None, None) != preview.list_cases(first, None, None)


def test_stage_times_follow_the_flows_graph() -> None:
    """Every stage that ran started after the stages it waits on ended; parallel stages run side
    by side; only a running case has open stages; times are in the past year."""
    release = preview.build("pilot-local", matrix_retail())
    (flow,) = tasks.flat_flows(release.workflow)
    after = {s["key"]: s.get("after", []) for s in flow["stages"]}
    data = preview.view_of("pilot-local", release, BD_L1, DAY).data
    parallel = 0
    for c in data.cases:
        stages = {s.key: s for s in c.stages}
        assert c.created_at >= data.now - timedelta(days=366)
        open_ = [s for s in c.stages if s.state == "open"]
        assert bool(open_) == (c.status == "open"), c.code
        parallel += len(open_) > 1
        for s in c.stages:
            if s.state == "queued":
                assert s.started_at is None and s.ended_at is None
                continue
            assert s.started_at is not None and c.created_at <= s.started_at <= data.now
            for a in after[s.key]:
                assert stages[a].state == "done" and stages[a].ended_at <= s.started_at
            if s.state in ("done", "closed"):
                assert s.started_at < s.ended_at <= data.now
        if c.status == "completed":
            assert {s.state for s in c.stages} == {"done"}
        if c.status == "closed":
            assert [s.state for s in c.stages].count("closed") == 1
    assert parallel  # legal and finance run side by side


def test_about_15_percent_of_open_cases_are_overdue() -> None:
    draft = matrix_retail()
    for stage in draft["flows"][0]["stages"]:
        stage["sla_days"] = 6
    release = preview.build("pilot-local", draft)
    data = preview_mock.dataset("pilot-local", release.workflow, 0, DAY.date(), 400)
    open_ = [c for c in data.cases if c.status == "open"]
    overdue = [
        c
        for c in open_
        if any(
            s.state == "open" and (data.now - s.started_at) > timedelta(days=6) for s in c.stages
        )
    ]
    assert 0.09 <= len(overdue) / len(open_) <= 0.21, len(overdue) / len(open_)
    assert 0.15 <= sum(c.status == "completed" for c in data.cases) / 400 <= 0.35
    # an open start date is a planned one, ahead of now; dates are believable
    starts = [c.values.get("loi_signed_on") for c in open_]
    assert all(d for d in starts)
    rents = [c.values["monthly_rent"] for c in data.cases]
    assert all(60_000 <= r <= 600_000 and r % 1000 == 0 for r in rents)
    assert {True, False} <= {c.values["dd_title_doc"] for c in data.cases}
    assert len({c.values["store_model"] for c in data.cases}) > 1


def test_a_start_date_of_an_open_case_is_planned_ahead() -> None:
    draft = matrix_retail()
    draft["fields"]["planned_open"] = {"type": "date", "label": "Planned opening"}
    form = draft["forms"][draft["flows"][0]["start"]["form"]]
    form["sections"][0]["rows"].append([{"field": "planned_open"}])
    release = preview.build("pilot-local", draft)
    data = preview.view_of("pilot-local", release, BD_L1, DAY).data
    for c in data.cases:
        planned = date.fromisoformat(c.values["planned_open"])
        assert (planned > data.now.date()) == (c.status == "open"), c.code


def test_values_follow_the_field_types() -> None:
    """Each mock value passes its compiled schema and rules (S3-55), so the shell shows it."""
    from zm_compiler.forms import field_schema
    from zm_schema import submission_errors
    from zm_schema.models import FieldDef

    options = [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]
    kinds: list[dict[str, Any]] = [
        {"type": kind, "label": "X", **({"options": options} if "select" in kind else {})}
        for kind in (
            "multi_select", "select", "date_range", "date", "percent", "rating", "address",
            "yes_no", "number", "text", "textarea", "lookup",
        )
    ]  # fmt: skip
    kinds += [
        {"type": "percent", "label": "X", "validate": v}
        for v in ({"min": 150}, {"max": -5}, {"min": 10, "max": 50})
    ]
    kinds += [
        {"type": "number", "label": "Monthly rent", "validate": {"min": 1, "max": 50}},
        {"type": "document", "label": "LOI"},
        {"type": "document", "label": "Photos", "document": {"accept": ["jpg"], "max_files": 3}},
        {"type": "select", "label": "City", "options_from": {"list": "cities", "label": "name"}},
    ]
    where = preview_mock.place(preview_mock._rng("x"))
    for field in kinds:
        for n in (1, 7, 250):
            ctx = preview_mock.Context(where, DAY, n=n)
            value = preview_mock.value(field, ctx, preview_mock._rng(n))
            prop = field_schema("x", FieldDef.model_validate(field))
            form = {"type": "object", "properties": {"x": prop}}
            assert value is not None, field
            assert submission_errors(form, {"x": value}) == [], (field, value)
    assert preview_mock.value({"type": "user", "label": "Owner"}, ctx, preview_mock._rng(1)) is None

    def text(label: str) -> Any:
        return preview_mock.value({"type": "text", "label": label}, ctx, preview_mock._rng(1))

    assert text("City") == where.city and text("Store name").startswith(where.area)
    assert text("CA code").startswith("CC-") and text("Owner name") == ctx.person
    assert text("Contact email").endswith("@example.in") and text("Mobile").startswith("+91 9")
    assert text("State") == where.state and text("Locality") == where.area
    assert text("Remarks") in preview_mock.NOTES and where.city in text("Postal address")


# --- S3-42: the studio's switches --------------------------------------------------------------


def test_the_persona_switches_with_a_header_and_no_new_token(
    api: TestClient, state: dict[str, Any]
) -> None:
    token_ = preview_token()
    legal = api.get("/app/tasks", headers=bearer(token_)).json()
    switched = {**bearer(token_), "X-Preview-As": "management:2"}
    me = api.get("/app/me", headers=switched).json()
    assert (
        me["preview_as"]["role"] == "Management L2"
        and me["preview_as"]["persona"] == "management:2"
    )
    assert [(m["department"], m["level"]) for m in me["memberships"]] == [("management", 2)]
    # the template gives Management L2 no step of its own: its team's, as live
    assert api.get("/app/tasks", headers=switched).json() == []
    team = api.get("/app/tasks?scope=team", headers=switched).json()
    assert team and {t["id"] for t in team}.isdisjoint({t["id"] for t in legal})
    ui_ = api.get("/app/ui", headers=switched).json()
    assert "management" in [n["page"] for n in ui_["nav"]]
    for bad in ("nope:1", "legal:9"):
        out = api.get("/app/me", headers={**bearer(token_), "X-Preview-As": bad})
        assert out.status_code == 422, bad
    for name, bad in (
        ("X-Preview-As", "Legal L1"),
        ("X-Preview-Seed", "x"),
        ("X-Preview-Release", "v2"),
    ):  # noqa: E501
        assert api.get("/app/me", headers={**bearer(token_), name: bad}).status_code == 422
    seeded = api.get("/app/cases", headers={**bearer(token_), "X-Preview-Seed": "3"}).json()
    assert seeded != api.get("/app/cases", headers=bearer(token_)).json()


def test_initiator_only_sees_the_cases_they_started(api: TestClient, state: dict[str, Any]) -> None:
    who = {**bearer(preview_token()), "X-Preview-As": "initiator"}
    me = api.get("/app/me", headers=who).json()
    assert (
        me["preview_as"]["role"] == "Initiator only" and me["preview_as"]["persona"] == "initiator"
    )
    view = preview.view_of(
        "pilot-local",
        preview.build("pilot-local", state["draft"]),
        replace(LEGAL_L1, initiator=True),
    )
    assert me["name"] == view.me.name and view.who.department == "bd"
    rows = api.get("/app/cases", headers=who).json()
    started = [c.code for c in view.data.cases if c.initiator.id == view.me.id]
    assert [r["code"] for r in rows] == started and started
    steps = _steps(state["draft"])
    for t in api.get("/app/tasks", headers=who).json():
        assert steps[t["id"].split("~")[0]]["performer"].get("initiator")
    assert api.get("/app/ui", headers=who).json()["flows"][0]["start_form"] is not None
    assert api.get("/app/kpis", headers=who).status_code == 200


def test_the_live_side_draws_the_active_release_over_the_same_mock_data(
    api: TestClient, state: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    live: dict[str, Any] = {"row": None}

    async def live_release(ctx: Any) -> ReleaseRow | None:
        return live["row"]

    monkeypatch.setattr(preview, "live_release", live_release)
    who = {**bearer(preview_token()), "X-Preview-Release": "live"}
    assert api.get("/app/ui", headers=who).status_code == 404  # nothing published yet
    live["row"] = preview.build("pilot-local", matrix_retail())
    out = api.get("/app/tasks/legal_dd_checklist", headers=who).json()
    assert "dd_extra" not in out["form"]["schema"]["properties"]  # the draft's new field
    assert api.get("/app/me", headers=who).json()["preview_as"]["release"] == "live"
    draft = api.get("/app/cases", headers=bearer(preview_token(**AS_BD_L1))).json()
    shown = api.get(
        "/app/cases", headers={**bearer(preview_token(**AS_BD_L1)), "X-Preview-Release": "live"}
    ).json()  # noqa: E501
    assert [r["code"] for r in shown] == [r["code"] for r in draft]
    assert [r["title"] for r in shown] == [r["title"] for r in draft]


def test_a_draft_that_cant_be_published_refuses_the_preview(
    api: TestClient, state: dict[str, Any]
) -> None:
    state["draft"]["flows"][0]["stages"][0]["department"] = "nope"
    out = api.get("/app/ui", headers=bearer(preview_token()))
    assert out.status_code == 422, out.text


def test_flows_sharing_a_code_pattern_get_unique_codes() -> None:
    built = preview.build("pilot-local", matrix_retail())
    first = built.workflow["flows"][0]
    workflow = {**built.workflow, "flows": [first, {**copy.deepcopy(first), "key": "second"}]}
    release = replace(
        built,
        workflow=workflow,
    )
    view = preview.view_of("pilot-local", release, BD_L1, DAY)
    rows = preview.list_cases(view, None, None)  # BD sets no scope: every case
    codes = [r.code for r in rows]
    assert len(set(codes)) == len(codes) == 2 * preview_mock.PER_FLOW
    later = next(r for r in rows if r.flow == "second")
    assert preview.get_case(view, later.code).row.flow == "second"


def test_a_preview_role_sees_the_cases_its_scope_admits() -> None:
    """#56 in preview, with the template's Legal scopes: L1 (`own`) the cases it started, worked
    on or can act on, L2 (`department`) adds every one that reached Legal, BD (no scope) all."""
    release = preview.build("pilot-local", matrix_retail())
    every = preview.list_cases(preview.view_of("pilot-local", release, BD_L1, DAY), None, None)
    l1 = preview.view_of("pilot-local", release, LEGAL_L1, DAY)
    own = {r.code for r in preview.list_cases(l1, None, None)}
    l2 = preview.view_of("pilot-local", release, LEGAL_L2, DAY)
    wide = {r.code for r in preview.list_cases(l2, None, None)}
    reached = {r.code for r in every if "legal" in scope.reached(r.stages)}
    assert own and reached <= wide < {r.code for r in every}
    by_code = {c.code: c for c in l1.data.cases}
    for code in own:
        assert l1.me.id in by_code[code].involved or preview.get_case(l1, code).row.my_tasks
    outside = next(r.code for r in every if r.code not in own)
    with pytest.raises(NotFound):
        preview.get_case(l1, outside)  # outside the scope: 404, as live


def test_a_mock_task_shows_the_values_of_its_own_case(
    api: TestClient, state: dict[str, Any]
) -> None:
    l2 = bearer(preview_token(**{"as": {"department": "legal", "level": 2}}))
    team = api.get("/app/tasks?scope=team", headers=l2).json()
    for task in team[:3]:
        detail = api.get(f"/app/tasks/{task['id']}", headers=l2).json()
        code = detail["case"]["code"]
        assert code == task["case_code"]
        case = api.get(f"/app/cases/{code}", headers=l2).json()
        for key, value in detail["show"].items():
            if key in case["fields"]:
                assert case["fields"][key] == value
    assert api.get("/app/tasks/nope~MX-0001", headers=l2).status_code == 404


def test_the_compiled_draft_is_reused_until_it_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    preview._COMPILED.clear()
    compiles: list[str] = []
    real = publish._compile

    def counted(slug: str, draft: dict[str, Any], published: Any = ()) -> Any:
        compiles.append(slug)
        return real(slug, draft, published)

    monkeypatch.setattr(publish, "_compile", counted)
    first = preview.build("pilot-local", matrix_retail())
    first.forms["legal_dd_checklist"]["schema"]["title"] = "changed by a reader"
    again = preview.build("pilot-local", matrix_retail())
    assert compiles == ["pilot-local"]
    assert again.forms["legal_dd_checklist"]["schema"].get("title") != "changed by a reader"
    preview.build("pilot-local", with_field())
    assert len(compiles) == 2


# --- criterion 4: preview equals what publish makes live ---------------------------------------


def test_the_preview_ui_equals_the_live_ui_once_the_draft_is_published(
    api: TestClient, state: dict[str, Any]
) -> None:
    shown = api.get("/app/ui", headers=bearer(preview_token())).json()
    assert shown["release"] == {"version": 1}
    assert [n["page"] for n in shown["nav"]] == ["home", "sites", "legal"]

    # what publish records for the same draft (publish.publish, step 4), read as legal L1 does
    wf, compiled = publish._compile("pilot-local", state["draft"])
    live = ReleaseRow(
        version=1,
        deployment_id="dep-1",
        **publish.release_values(wf, compiled, [], 1),
        published_by=None,
        published_at=datetime(2026, 11, 14, tzinfo=UTC),
        active=True,
    )
    assert (
        ui.visible_ui("Pilot-Local", live, {"legal": 1}, slug="pilot-local").model_dump(mode="json")
        == shown
    )


def test_a_bd_l1_preview_opens_the_start_form_and_starting_is_read_only(
    api: TestClient, state: dict[str, Any]
) -> None:
    """#170: the role's start form comes from the draft as for a live BD L1; submitting it under
    the preview token is the usual read-only 403. Legal L1 may not start a site: no form."""
    bd1 = bearer(preview_token(**{"as": {"department": "bd", "level": 1}, "label": "BD L1"}))
    (flow,) = api.get("/app/ui", headers=bd1).json()["flows"]
    required = flow["start_form"]["schema"]["required"]
    assert required == ["site_name", "city", "address", "store_model"]
    (legal,) = api.get("/app/ui", headers=bearer(preview_token())).json()["flows"]
    assert legal["start_form"] is None

    values = {"site_name": "Indiranagar", "city": "Bengaluru", "address": "12th Main"}
    out = api.post("/app/cases", json={"flow": "store_launch", "values": values}, headers=bd1)
    assert out.status_code == 403
    assert out.json()["detail"] == "A preview is read-only"


def test_an_unchanged_draft_previews_as_the_live_release() -> None:
    first = preview.build("pilot-local", matrix_retail())
    live = ReleaseRow(**{**first.__dict__, "version": 4, "active": True})
    assert preview.build("pilot-local", matrix_retail(), active=live, version=5) is live
    changed = preview.build("pilot-local", with_field(), active=live, version=5)
    assert changed.version == 5 and changed.workflow["fields"]["dd_extra"]["label"] == "Extra check"


def test_the_token_helper_signs_what_the_routes_read() -> None:
    out = auth.preview_token(uuid.uuid4(), "pilot-local", LEGAL_L1)
    claims = jwt.decode(out.access_token, JWT_SECRET, algorithms=["HS256"])
    assert (claims["kind"], claims["as"], claims["label"]) == (
        "preview",
        {"department": "legal", "level": 1},
        "Legal L1",
    )


def test_a_role_step_is_seen_by_any_previewer() -> None:
    doc = matrix_retail()
    doc["org"]["roles"] = [{"key": "cfo", "name": "CFO"}]
    flow = doc["flows"][0]
    task = {"id": "sign", "name": "Sign", "performer": {"role": "cfo"}}
    for who in (LEGAL_L1, BD_L1, Preview("legal", 2, "Legal L2")):
        assert preview._sees(doc, flow, task, who) == "mine"
