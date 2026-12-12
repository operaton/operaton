import json
from pathlib import Path
from typing import Any

import pytest

from zm_compiler import compile as compile_release
from zm_schema import WorkflowV1, migrate, validate
from zm_schema.semantics import page_warnings

TEMPLATES = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted(TEMPLATES.glob("*/workflow.json"))


def test_templates_present() -> None:
    assert {p.parent.name for p in WORKFLOWS} == {"blank", "matrix-retail", "qsr"}


def test_blank_validates_and_compiles() -> None:
    doc = json.loads((TEMPLATES / "blank" / "workflow.json").read_text())
    assert validate(doc) == []
    release = compile_release(WorkflowV1.model_validate(doc), "blank")
    assert release.process_keys
    (flow,) = doc["flows"]
    assert (flow["key"], flow["case_label"], flow["case_code"]["pattern"]) == (
        "main",
        "Case",
        "C-{seq:4}",
    )
    assert [d["key"] for d in doc["org"]["departments"]] == ["admin"]
    assert [s["key"] for s in flow["stages"]] == ["work"]
    assert doc["fields"]["title"]["required"] is True
    assert {p["key"] for p in doc["apps"]["pages"]} == {"home", "list", "case"}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.parent.name)
def test_template_is_a_valid_workflow(path: Path) -> None:
    doc = json.loads(path.read_text())
    assert validate(doc) == []
    assert isinstance(migrate(doc), WorkflowV1)


def stage_keys(doc: dict[str, Any]) -> list[str]:
    return [s["key"] for f in doc["flows"] for s in f["stages"]]


def test_qsr_differs_from_matrix_retail(matrix_retail: dict, qsr: dict) -> None:
    assert not set(stage_keys(qsr)) & set(stage_keys(matrix_retail))
    assert qsr["flows"][0]["name"] != matrix_retail["flows"][0]["name"]
    assert qsr["flows"][0]["case_code"] != matrix_retail["flows"][0]["case_code"]
    # QSR's shape (local isolation client): BD -> Legal || Design -> Budget, Legal has 3 levels
    after = {s["key"]: s.get("after", []) for s in qsr["flows"][0]["stages"]}
    assert after == {
        "site_hunt": [],
        "statutory": ["site_hunt"],
        "store_design": ["site_hunt"],
        "capex": ["statutory", "store_design"],
    }
    legal = next(d for d in qsr["org"]["departments"] if d["key"] == "legal")
    assert [lv["n"] for lv in legal["levels"]] == [1, 2, 3]


def test_matrix_retail_apps(matrix_retail: dict) -> None:
    apps = matrix_retail["apps"]
    assert (apps["theme"], apps["accent"]) == ("quartz", "slate")
    pages = {p["key"]: p for p in apps["pages"]}
    assert pages["site"]["layout"] == "case" and pages["site"]["flow"] == "store_launch"
    depts = {d["key"] for d in matrix_retail["org"]["departments"]}
    stage_depts = {s["department"] for s in matrix_retail["flows"][0]["stages"]}
    # one page per department that runs a stage, visible to that department and management
    assert stage_depts <= set(pages)
    nav = {n["page"]: n["visible_to"] for n in apps["nav"]}
    for dept in stage_depts:
        assert nav[dept] == list(dict.fromkeys([dept, "management"]))  # management: once
    assert stage_depts <= depts


def test_optional_fields_can_each_be_enabled(matrix_retail: dict) -> None:
    """The optional catalogue (S2-25): new keys the draft can take as they are."""
    optional = json.loads((TEMPLATES / "matrix-retail" / "optional-fields.json").read_text())
    fields = optional["fields"]
    assert {"state", "district", "gst_no", "landlord_pan"} <= fields.keys()
    assert any(f["type"] == "document" for f in fields.values())  # document types too
    assert not fields.keys() & matrix_retail["fields"].keys()
    assert validate({**matrix_retail, "fields": {**matrix_retail["fields"], **fields}}) == []


def test_demo_users(matrix_retail: dict) -> None:
    users = json.loads((TEMPLATES / "matrix-retail" / "demo-users.json").read_text())["users"]
    assert all(set(u) == {"email", "name", "department", "level"} for u in users)  # no passwords
    levels = {
        d["key"]: {lv["n"] for lv in d["levels"]} for d in matrix_retail["org"]["departments"]
    }
    # #187: every level of every department, so a tester can take a case through every stage,
    # plus a second L1 wherever there are two levels, to pick or reassign to (#171, #186)
    have = [(u["department"], u["level"]) for u in users]
    assert set(have) == {(d, n) for d, ns in levels.items() for n in ns}
    assert all(have.count((d, 1)) == 2 for d, ns in levels.items() if len(ns) > 1)
    assert len({u["email"] for u in users}) == len(users)
    for u in users:
        assert u["level"] in levels[u["department"]]
        assert u["email"].endswith(".demo")


# --- page recipes (S3-43): a new client looks finished before any tuning -------------------------

RECIPES = ["matrix-retail", "qsr"]


def recipe(name: str) -> dict[str, Any]:
    return json.loads((TEMPLATES / name / "workflow.json").read_text())


def blocks(page: dict[str, Any], region: str) -> list[str]:
    return [b["block"] for b in page["regions"].get(region, [])]


@pytest.mark.parametrize("name", RECIPES)
def test_every_page_passes_the_page_warnings(name: str) -> None:
    doc = recipe(name)
    assert page_warnings(WorkflowV1.model_validate(doc)) == []
    for stage in (s for f in doc["flows"] for s in f["stages"]):
        assert stage["short"] and stage["icon"], stage["key"]


@pytest.mark.parametrize("name", RECIPES)
def test_home_has_a_hero_metric_cards_and_a_trend(name: str) -> None:
    doc = recipe(name)
    home = next(p for p in doc["apps"]["pages"] if p["key"] == "home")
    assert blocks(home, "hero") == ["welcome_hero"]
    assert len(home["regions"]["hero"][0]["props"]["tiles"]) >= 3  # metric cards
    assert blocks(home, "main") == ["task_inbox", "trend_chart"]
    assert blocks(home, "aside") == ["stage_pipeline"]
    kpis = {k["key"]: k for k in doc["kpis"]}
    trend = home["regions"]["main"][1]["props"]["measure"]["kpi"]
    assert (kpis[trend]["type"], kpis[trend]["per"]) == ("count", "month")


@pytest.mark.parametrize("name", RECIPES)
def test_the_list_page_shows_cards_with_tabs(name: str) -> None:
    doc = recipe(name)
    [props] = [
        b["props"]
        for p in doc["apps"]["pages"]
        if p.get("department") is None
        for b in p["regions"].get("main", [])
        if b["block"] == "case_table"
    ]
    assert props["view"] == "cards" and len(props["tabs"]) >= 2 and props["subtitle_fields"]


@pytest.mark.parametrize("name", RECIPES)
def test_each_department_page_is_its_recipe_scoped_to_its_stages(name: str) -> None:
    doc = recipe(name)
    stages: dict[str, list[str]] = {}
    for s in doc["flows"][0]["stages"]:
        stages.setdefault(s["department"], []).append(s["key"])
    pages = {p["department"]: p for p in doc["apps"]["pages"] if p.get("department")}
    assert set(pages) == set(stages)
    nav = {n["page"] for n in doc["apps"]["nav"]}
    for dept, page in pages.items():
        assert page["key"] in nav
        assert blocks(page, "hero") == ["kpi_strip"]
        assert blocks(page, "main") == ["task_inbox", "case_table"]
        assert blocks(page, "aside") == ["stage_pipeline"]
        inbox, table = (b["props"] for b in page["regions"]["main"])
        assert inbox["scope"] == "team" and table["stages"] == stages[dept]
        tiles = page["regions"]["hero"][0]["props"]["tiles"]
        assert {t["stage"] for t in tiles if t["kind"] == "in_stage"} <= set(stages[dept])


def test_qsr_wears_espresso(qsr: dict) -> None:
    assert qsr["apps"]["theme"] == "espresso"
