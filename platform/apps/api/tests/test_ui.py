"""`GET /app/ui` (#27): the active release's UI, filtered to the user's departments by the API,
with each flow's start form for the users who may start it (#170)."""

import copy
import json
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from zm_api import preview, releases, tasks, ui
from zm_api.errors import Forbidden, NotFound, Unauthorized
from zm_api.main import create_app
from zm_api.registry import Client
from zm_api.releases import ReleaseRow
from zm_api.templates import load_templates
from zm_schema import migrate

from .conftest import bearer, token

START_FIELDS = ["site_name", "city", "address", "store_model"]


def matrix_retail() -> dict[str, Any]:
    wf = next(t.workflow for t in load_templates() if t.key == "matrix-retail")
    return migrate(copy.deepcopy(wf)).model_dump(mode="json", by_alias=True, exclude_unset=True)


def release(version: int = 1, workflow: dict[str, Any] | None = None) -> ReleaseRow:
    wf = workflow or matrix_retail()
    full = migrate(wf).apps.model_dump(mode="json", by_alias=True)
    compiled = preview.build("pilot-local", wf)  # forms and process keys as publish stores them
    return ReleaseRow(
        version=version,
        deployment_id=f"dep-{version}",
        workflow=wf,
        forms=compiled.forms,
        ui=full,
        routing_vars={},
        process_keys=compiled.process_keys,
        blocks_used={},
        sha256="x",
        published_by=None,
        published_at=datetime(2026, 10, 22, tzinfo=UTC),
        active=True,
    )


def keys(out: ui.AppUi) -> tuple[list[str], list[str]]:
    return [n.page for n in out.nav], [p.key for p in out.pages]


# --- the filter --------------------------------------------------------------------------------


def test_a_legal_user_gets_the_legal_page_and_everyones_pages() -> None:
    out = ui.visible_ui("Matrix Retail", release(), {"legal": 1})
    nav, pages = keys(out)
    assert nav == ["home", "sites", "legal"]
    assert pages == ["home", "sites", "legal", "site"]  # `site` (case layout) has no nav item
    legal = next(p for p in out.pages if p.key == "legal")
    assert legal.layout == "standard"
    assert [b.block for b in legal.regions["main"]] == ["task_inbox", "case_table"]


def test_a_bd_only_user_never_receives_the_legal_nav_item_or_page() -> None:
    nav, pages = keys(ui.visible_ui("Matrix Retail", release(), {"bd": 1}))
    assert "legal" not in nav and "legal" not in pages
    assert "bd" in nav and "bd" in pages


def test_management_sees_every_department_page() -> None:
    nav, _ = keys(ui.visible_ui("Matrix Retail", release(), {"management": 1}))
    assert nav == [
        "home",
        "sites",
        "bd",
        "legal",
        "design",
        "pe",
        "project",
        "nso",
        "management",
    ]


def test_a_user_without_memberships_sees_only_pages_for_everyone() -> None:
    nav, pages = keys(ui.visible_ui("Matrix Retail", release(), {}))
    assert nav == ["home", "sites"]
    assert pages == ["home", "sites", "site"]


def test_client_look_release_version_and_flows() -> None:
    wf = matrix_retail()
    wf["flows"][0]["stages"][2]["sla_days"] = 5  # legal (S2-29)
    out = ui.visible_ui("Matrix Retail", release(version=3, workflow=wf), {"legal": 1})
    look = {"name": "Matrix Retail", "theme": "quartz", "accent": "slate", "brand": None}
    assert out.client.model_dump() == look
    assert out.release.version == 3
    (flow,) = out.flows
    assert (flow.key, flow.case_label, flow.case_code) == ("store_launch", "Site", "MX-{seq:4}")
    assert flow.stages[0].model_dump() == {
        "key": "bd_qualification",
        "name": flow.stages[0].name,
        "department": "bd",
        "sla_days": None,
        "after": [],
        "via": None,
        "via_name": None,
        "short": "Qualify",  # S3-43: the template names each stage's short name and icon
        "icon": "map-pin",
    }
    assert [s.department for s in flow.stages][:4] == ["bd", "bd", "legal", "bd"]
    # #53: the flow map's arrows, and the document checklist's slots (none hidden from BD L1)
    assert flow.stages[1].after == ["bd_qualification"]
    assert [d.key for d in flow.document_fields][:2] == ["site_photos", "loi_file"]
    assert flow.stages[2].sla_days == 5
    assert [f.key for f in flow.start_fields] == START_FIELDS
    assert flow.start_fields[0].type == "text" and flow.start_fields[0].label


def test_a_new_release_changes_the_page_with_no_frontend_change() -> None:
    wf = matrix_retail()
    legal = next(p for p in wf["apps"]["pages"] if p["key"] == "legal")
    legal["regions"]["main"].reverse()
    out = ui.visible_ui("Matrix Retail", release(version=2, workflow=wf), {"legal": 1})
    page = next(p for p in out.pages if p.key == "legal")
    assert [b.block for b in page.regions["main"]] == ["case_table", "task_inbox"]
    assert out.release.version == 2


# --- the start form (#170) ---------------------------------------------------------------------


def start_form(out: ui.AppUi) -> dict[str, Any] | None:
    """The store launch flow's `start_form` as the API sends it."""
    (flow,) = out.flows
    return None if flow.start_form is None else flow.start_form.model_dump(by_alias=True)


def laid_out(form: dict[str, Any]) -> list[str]:
    """A form's fields in layout order (a stored release's JSONB schema keeps no key order)."""
    return [c["field"] for s in form["layout"] for row in s["rows"] for c in row]


def test_bd_l1_and_above_get_the_start_form_start_case_validates() -> None:
    """Matrix Retail lets BD L1 and above start a site: the four start fields, all required."""
    shown = release()
    form = start_form(ui.visible_ui("Matrix Retail", shown, {"bd": 1}))
    assert form == tasks.visible_form(shown.forms["start:store_launch"], {"bd": 1})
    assert laid_out(form) == START_FIELDS and set(form["schema"]["properties"]) == set(START_FIELDS)
    assert form["schema"]["required"] == START_FIELDS
    assert [s["key"] for s in form["layout"]] == ["site"]
    assert start_form(ui.visible_ui("Matrix Retail", shown, {"bd": 2, "legal": 1})) == form


def test_who_may_not_start_the_flow_gets_no_start_form() -> None:
    assert start_form(ui.visible_ui("Matrix Retail", release(), {"legal": 1})) is None
    assert start_form(ui.visible_ui("Matrix Retail", release(), {"legal": 2})) is None
    assert start_form(ui.visible_ui("Matrix Retail", release(), {})) is None


def test_a_flow_post_app_cases_would_404_gets_no_start_form() -> None:
    """The release never deployed the flow: starting it is 404, so no New Site either."""
    undeployed = release()
    undeployed.process_keys.pop("store_launch")
    assert start_form(ui.visible_ui("Matrix Retail", undeployed, {"bd": 1})) is None
    with pytest.raises(NotFound):
        tasks.startable_flow(undeployed, "store_launch", {"bd__L1"})
    with pytest.raises(NotFound):
        tasks.startable_flow(release(), "nope", {"bd__L1"})
    with pytest.raises(Forbidden):
        tasks.startable_flow(release(), "store_launch", {"legal__L1"})
    assert tasks.startable_flow(release(), "store_launch", {"bd__L1"})["key"] == "store_launch"


def test_a_release_without_the_start_form_gets_none_instead_of_failing() -> None:
    missing = release()
    del missing.forms["start:store_launch"]
    out = ui.visible_ui("Matrix Retail", missing, {"bd": 1})
    assert start_form(out) is None
    assert [n.page for n in out.nav][:2] == ["home", "sites"]  # the rest of the UI still draws


def test_the_start_form_drops_sections_hidden_below_the_users_level() -> None:
    wf = matrix_retail()
    wf["fields"]["site_lead_notes"] = {"type": "textarea", "label": "Lead notes"}
    wf["forms"]["start"]["sections"].append(
        {
            "key": "lead",
            "title": "Lead review",
            "hidden_below_level": {"department": "bd", "level": 2},
            "rows": [[{"field": "site_lead_notes"}]],
        }
    )
    shown = release(workflow=wf)
    l1 = start_form(ui.visible_ui("Matrix Retail", shown, {"bd": 1}))
    l2 = start_form(ui.visible_ui("Matrix Retail", shown, {"bd": 2}))
    assert l1 is not None and l2 is not None
    assert "site_lead_notes" not in l1["schema"]["properties"]
    assert [s["key"] for s in l1["layout"]] == ["site"]
    assert "site_lead_notes" in l2["schema"]["properties"]
    assert [s["key"] for s in l2["layout"]] == ["site", "lead"]


def test_a_nav_item_for_bd_level_2_is_neither_listed_nor_its_page_sent_to_bd_l1() -> None:
    """#56: `"bd:2"` is BD at level 2 or above; L1 gets neither the item nor its page."""
    wf = matrix_retail()
    bd = next(n for n in wf["apps"]["nav"] if n["page"] == "bd")
    bd["visible_to"] = ["bd:2"]
    out1, out2 = (ui.visible_ui("M", release(workflow=wf), {"bd": n}) for n in (1, 2))
    assert "bd" not in keys(out1)[0] and "bd" not in keys(out1)[1]
    assert "bd" in keys(out2)[0] and "bd" in keys(out2)[1]
    # another department at level 2 isn't BD at level 2
    assert "bd" not in keys(ui.visible_ui("M", release(workflow=wf), {"legal": 2}))[0]


def test_a_pages_own_visible_to_hides_it_and_its_nav_item() -> None:
    """A page may say who opens it, whatever its menu item says (a `case` page can't: cases
    follow scope)."""
    wf = matrix_retail()
    for p in wf["apps"]["pages"]:
        if p["key"] == "sites":
            p["visible_to"] = ["bd", "management"]
    legal = keys(ui.visible_ui("M", release(workflow=wf), {"legal": 2}))
    assert "sites" not in legal[0] and "sites" not in legal[1]
    bd = keys(ui.visible_ui("M", release(workflow=wf), {"bd": 1}))
    assert "sites" in bd[0] and "sites" in bd[1]


def test_a_release_without_the_new_keys_draws_as_before() -> None:
    """#56 is additive: the template, which sets none of them, gives each user what it did."""
    for levels in ({"bd": 1}, {"legal": 2}, {"management": 1}, {}):
        out = ui.visible_ui("M", release(), levels)
        before = [n.page for n in out.nav]
        assert before == [
            n["page"]
            for n in matrix_retail()["apps"]["nav"]
            if "*" in n["visible_to"] or levels.keys() & set(n["visible_to"])
        ]


def test_a_section_for_legal_level_2_leaves_legal_l1s_form() -> None:
    """`visible_to: ["legal:2"]` on a section drops its fields from the form and from every value
    the user is shown (`hidden_fields`), as `hidden_below_level` does."""
    wf = matrix_retail()
    wf["fields"]["dd_counsel_notes"] = {"type": "textarea", "label": "Counsel notes"}
    wf["forms"]["legal_dd_checklist"]["sections"].append(
        {
            "key": "counsel",
            "title": "Counsel",
            "visible_to": ["legal:2"],
            "rows": [[{"field": "dd_counsel_notes"}]],
        }
    )
    form = release(workflow=wf).forms["legal_dd_checklist"]
    l1, l2 = (tasks.visible_form(form, {"legal": n}) for n in (1, 2))
    assert "dd_counsel_notes" not in l1["schema"]["properties"]
    assert "dd_counsel_notes" in l2["schema"]["properties"]
    assert "dd_counsel_notes" in tasks.hidden_fields(wf, {"legal": 1})
    assert "dd_counsel_notes" not in tasks.hidden_fields(wf, {"legal": 2})
    assert "dd_counsel_notes" in tasks.hidden_fields(wf, {"management": 1})


# --- the endpoint ------------------------------------------------------------------------------


class FakeCtx:
    def __init__(self, row: Client) -> None:
        self.client = row

    class db:  # noqa: N801
        @staticmethod
        @asynccontextmanager
        async def connect():  # noqa: ANN205
            yield None


class FakeResolver:
    def __init__(self, rows: dict[str, Client]) -> None:
        self.rows = rows

    async def resolve(self, slug: str) -> FakeCtx | None:
        row = self.rows.get(slug)
        return None if row is None else FakeCtx(row)

    async def aclose(self) -> None:
        return None


@pytest.fixture
def api(rows: dict[str, Client]) -> TestClient:
    return TestClient(create_app(resolver=FakeResolver(rows)))  # type: ignore[arg-type]


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What the client's database holds: the active release and the user's levels."""
    state: dict[str, Any] = {"release": release(), "levels": {"legal": 1}}

    async def active(_conn: Any) -> ReleaseRow | None:
        return state["release"]

    async def person(_conn: Any, uid: uuid.UUID) -> tasks.Person:
        if state["levels"] is None:
            raise Unauthorized()
        return tasks.Person(uid, state["levels"])

    monkeypatch.setattr(releases, "active_release", active)
    monkeypatch.setattr(tasks, "person", person)
    return state


def test_app_ui_needs_a_client_token(api: TestClient) -> None:
    assert api.get("/app/ui").status_code == 401
    assert api.get("/app/ui", headers=bearer(token("owner", client=None))).status_code == 403


def test_app_ui_returns_the_filtered_release(api: TestClient, vault: dict[str, Any]) -> None:
    body = api.get("/app/ui", headers=bearer(token())).json()
    brand = body["client"].pop("brand")
    assert body["client"] == {"name": "Pilot-Local", "theme": "quartz", "accent": "slate"}
    assert brand["seed"] == "pilot-local" and brand["logo_url"] is None
    assert body["release"] == {"version": 1}
    assert [n["page"] for n in body["nav"]] == ["home", "sites", "legal"]
    assert body["flows"][0]["case_label"] == "Site"

    vault["levels"] = {"bd": 1}
    body = api.get("/app/ui", headers=bearer(token())).json()
    assert "legal" not in [p["key"] for p in body["pages"]]


def test_app_ui_sends_the_start_form_only_to_who_may_start_the_flow(
    api: TestClient, vault: dict[str, Any]
) -> None:
    """The release row as published before #170 holds no start form in its UI: it is read from
    the release's forms on every request, so an existing release gets it with no republish."""
    assert "start_form" not in json.dumps(vault["release"].ui)
    vault["levels"] = {"bd": 1}
    (flow,) = api.get("/app/ui", headers=bearer(token())).json()["flows"]
    assert laid_out(flow["start_form"]) == START_FIELDS
    assert [s["key"] for s in flow["start_form"]["layout"]] == ["site"]
    assert [f["key"] for f in flow["start_fields"]] == START_FIELDS  # kept for the other blocks

    vault["levels"] = {"legal": 1}
    (flow,) = api.get("/app/ui", headers=bearer(token())).json()["flows"]
    assert flow["start_form"] is None

    # a release row without the start form still answers, for a starter too
    vault["levels"] = {"bd": 1}
    del vault["release"].forms["start:store_launch"]
    response = api.get("/app/ui", headers=bearer(token()))
    assert response.status_code == 200
    assert response.json()["flows"][0]["start_form"] is None


def test_app_ui_before_the_first_publish_is_404(api: TestClient, vault: dict[str, Any]) -> None:
    vault["release"] = None
    response = api.get("/app/ui", headers=bearer(token()))
    assert response.status_code == 404
    assert response.json()["detail"] == "Nothing has been published yet"


def test_app_ui_for_a_deactivated_user_is_401(api: TestClient, vault: dict[str, Any]) -> None:
    vault["levels"] = None
    assert api.get("/app/ui", headers=bearer(token())).status_code == 401


def test_a_rule_a_newer_release_adds_hides_the_field_on_older_tasks_too() -> None:
    """#56: a task on v1 whose form shows a field gets it dropped when the active release hides
    it from the user (`also_hidden`, from `hidden_now`); `open_task` does this only for a task
    the user reads, never one they must fill."""
    wf = matrix_retail()
    form = release(workflow=wf).forms["legal_dd_checklist"]
    some = next(iter(form["schema"]["properties"]))
    shown = tasks.visible_form(form, {"legal": 1}, {some})
    assert some not in shown["schema"]["properties"]
    assert some not in shown["schema"].get("required", [])
    assert tasks.visible_form(form, {"legal": 1}) == {
        "schema": form["schema"],
        "layout": form["layout"],
    }


def test_hidden_now_adds_the_active_releases_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    newer = matrix_retail()
    newer["fields"]["dd_counsel_notes"] = {"type": "textarea", "label": "Counsel notes"}
    newer["forms"]["start"]["sections"][0]["visible_to"] = ["bd", "legal:2"]

    async def active(_: Any) -> ReleaseRow:
        return release(version=2, workflow=newer)

    monkeypatch.setattr(tasks.releases, "active_release", active)
    start_fields = {
        c["field"]
        for s in newer["forms"]["start"]["sections"][:1]
        for row in s["rows"]
        for c in row
    }
    hidden = asyncio.run(tasks.hidden_now(None, matrix_retail(), {"legal": 1}))  # type: ignore[arg-type]
    assert start_fields <= hidden
    assert not start_fields & asyncio.run(tasks.hidden_now(None, matrix_retail(), {"legal": 2}))  # type: ignore[arg-type]


def test_a_sub_flow_use_moves_its_arrows_to_the_stages() -> None:
    def stage(key: str, after: list[str]) -> dict[str, Any]:
        return {"key": key, "name": key, "department": "bd", "after": after}

    workflow = {
        "subflows": {"kyc": {"name": "KYC", "stages": [stage("a", []), stage("b", ["a"])]}},
        "flows": [
            {
                "key": "f",
                "stages": [
                    stage("first", []),
                    {"use": "kyc", "key": "kyc_step", "after": ["first"]},
                    stage("last", ["kyc_step"]),
                ],
            }
        ],
    }
    found = ui.ui_stages(workflow, workflow["flows"][0])
    assert [(s.key, s.after, s.via, s.via_name) for s in found] == [
        ("first", [], None, None),
        ("a", ["first"], "kyc_step", "KYC"),
        ("b", ["a"], "kyc_step", "KYC"),
        ("last", ["b"], None, None),
    ]


def test_stages_without_an_after_key_are_roots() -> None:
    """Stored workflows omit `after` when it is empty."""
    workflow = {
        "subflows": {
            "kyc": {"name": "KYC", "stages": [{"key": "a", "name": "A", "department": "bd"}]}
        },
        "flows": [
            {
                "key": "f",
                "stages": [
                    {"key": "first", "name": "F", "department": "bd"},
                    {"use": "kyc", "key": "kyc_step"},
                ],
            }
        ],
    }
    found = ui.ui_stages(workflow, workflow["flows"][0])
    assert [(s.key, s.after, s.via) for s in found] == [("first", [], None), ("a", [], "kyc_step")]
    plain = {"flows": [{"key": "f", "stages": [{"key": "x", "name": "X", "department": "bd"}]}]}
    assert ui.ui_stages(plain, plain["flows"][0])[0].after == []
    # S3-40: a stage's short name and icon reach the shell (null when unset)
    assert (found[0].short, found[0].icon) == (None, None)
    plain["flows"][0]["stages"][0] |= {"short": "X1", "icon": "scale"}
    drawn = ui.ui_stages(plain, plain["flows"][0])[0]
    assert (drawn.short, drawn.icon) == ("X1", "scale")
