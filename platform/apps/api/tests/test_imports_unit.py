"""S3-59 without the stack: where an imported case starts (`stage_tokens` on linear, parallel and
join flows), the dry run of a 36-site sheet, people and list rows, and the mappings."""

import uuid
from datetime import date
from typing import Any

import pytest

from zm_api import imports
from zm_api.errors import UnprocessableContent
from zm_schema.models import Department, Region

from .test_tasks_unit import matrix_retail

LINEAR = [{"key": "a", "after": []}, {"key": "b", "after": ["a"]}, {"key": "c", "after": ["b"]}]
# a → (legal, finance) → design → launch; matrix-retail's shape
JOINED = [
    {"key": "bd", "after": []},
    {"key": "legal", "after": ["bd"]},
    {"key": "finance", "after": ["bd"]},
    {"key": "design", "after": ["legal", "finance"]},
    {"key": "launch", "after": ["design"]},
]
# two last stages, joined at the end
FORKED = [{"key": "a", "after": []}, {"key": "x", "after": ["a"]}, {"key": "y", "after": ["a"]}]


def test_linear_flow_starts_at_its_stage_with_the_earlier_ones_done() -> None:
    assert imports.stage_tokens(LINEAR, ["b"]) == (["call_b"], ["a"])
    assert imports.stage_tokens(LINEAR, ["a"]) == (["call_a"], [])


def test_parallel_stages_start_together_and_the_join_waits_for_both() -> None:
    assert imports.stage_tokens(JOINED, ["legal", "finance"]) == (
        ["call_legal", "call_finance"],
        ["bd"],
    )


def test_legal_open_with_finance_done_puts_a_token_on_designs_join() -> None:
    before, done = imports.stage_tokens(JOINED, ["legal"])
    assert done == ["bd", "finance"]
    assert before == ["call_legal", "join_design"]


def test_a_join_end_gets_a_token_per_done_last_stage() -> None:
    assert imports.stage_tokens(FORKED, ["x"]) == (["call_x", "join_end"], ["a", "y"])
    assert imports.stage_tokens(FORKED, ["x", "y"]) == (["call_x", "call_y"], ["a"])


STATUSES = {
    "LOI signed": imports.StatusMap(stages=["legal", "finance"]),
    "Legal": imports.StatusMap(stages=["legal"]),
    "Launched": imports.StatusMap(outcome="completed"),
    "Dropped": imports.StatusMap(outcome="closed", stages=["legal"]),
}
MAPPING = imports.ImportMapping(
    columns={"Site": "site_name", "City": "city", "Rent": "monthly_rent", "Model": "store_model"},
    id_column="ID",
    status_column="Status",
    statuses=STATUSES,
    dates={
        "bd_loi": imports.StageDates(ended="LOI date"),
        "launch": imports.StageDates(started="Launch start", ended="Launch date"),
    },
)
HEADERS = [
    "ID",
    "Site",
    "City",
    "Rent",
    "Model",
    "Status",
    "LOI date",
    "Launch start",
    "Launch date",
]


def site(n: int, status: str, **more: Any) -> dict[str, Any]:
    return {
        "ID": f"S-{n:02}",
        "Site": f"Site {n}",
        "City": "Bengaluru",
        "Rent": "2,20,000",
        "Model": "Kiosk",
        "Status": status,
        "LOI date": "05/03/2025",
        **more,
    }


def sheet36() -> list[dict[str, Any]]:
    rows = [site(n, "LOI signed") for n in range(1, 21)]
    rows += [site(n, "Launched", **{"Launch date": "2025-06-15"}) for n in range(21, 33)]
    rows += [site(n, "Dropped") for n in range(33, 37)]
    return rows


def test_the_36_site_dry_run_lists_every_row_and_places_it() -> None:
    planned = imports.plan_cases(
        matrix_retail(), "store_launch", MAPPING, HEADERS, sheet36(), set()
    )
    out = imports.summary(planned, [])
    assert (len(out.rows), out.ready, out.refused, out.skipped) == (36, 36, 0, 0)
    loi = planned[0]
    assert loi.plan.outcome == "open" and loi.plan.stages == ["legal", "finance"]
    assert loi.before == ["call_legal", "call_finance"]
    assert loi.done == ["bd_qualification", "bd_loi"]
    assert loi.values == {
        "site_name": "Site 1",
        "city": "Bengaluru",
        "monthly_rent": 220000,
        "store_model": "kiosk",
    }
    assert loi.dates == {"bd_loi": (None, date(2025, 3, 5))}
    launched = planned[20]
    assert launched.plan.outcome == "completed" and launched.before == ["completed_end"]
    assert "closure" in launched.done and launched.dates["launch"] == (None, date(2025, 6, 15))
    dropped = planned[35]
    assert dropped.before == ["closed_legal_end"]
    assert dropped.done == ["bd_qualification", "bd_loi", "finance"]


def test_the_same_sheet_again_imports_nothing() -> None:
    refs = {f"S-{n:02}" for n in range(1, 37)}
    planned = imports.plan_cases(matrix_retail(), "store_launch", MAPPING, HEADERS, sheet36(), refs)
    out = imports.summary(planned, [])
    assert (out.ready, out.skipped) == (0, 36)
    assert out.rows[0].errors == ["Imported before"]


def test_an_unmapped_status_refuses_the_row_and_names_it() -> None:
    rows = [site(1, "On hold"), site(2, ""), site(3, "Legal", **{"ID": None})]
    rows.append(site(4, "Legal", **{"ID": "S-04", "Rent": "lots", "Model": "Kiosk XL"}))
    rows.append(site(5, "Legal", **{"ID": "S-04", "LOI date": "someday"}))
    planned = imports.plan_cases(matrix_retail(), "store_launch", MAPPING, HEADERS, rows, set())
    errors = [p.plan.errors for p in planned]
    assert all(p.plan.action == "refuse" for p in planned)
    assert errors[0] == ["The status 'On hold' isn't mapped to a stage"]
    assert errors[1] == ["No status"]
    assert errors[2] == ["No ID"]
    assert errors[3] == [
        "Rent: 'lots' isn't a number",
        "Model: 'Kiosk XL' isn't an option of Store model",
    ]
    assert errors[4] == ["The ID S-04 is also on row 5", "LOI date: 'someday' isn't a date"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"id_column": None}, "Pick the column with each site's ID"),
        ({"status_column": None}, "Pick the column with each site's status"),
        ({"status_column": "Nope"}, "No column 'Nope' in the sheet"),
        ({"columns": {"Gone": "city"}}, "No column 'Gone' in the sheet"),
        ({"statuses": {"X": imports.StatusMap(stages=["nope"])}}, "no stage nope"),
        ({"statuses": {"X": imports.StatusMap()}}, "pick the stage(s)"),
        ({"statuses": {"X": imports.StatusMap(outcome="closed")}}, "the one stage"),
        ({"dates": {"nope": imports.StageDates()}}, "Dates: no stage nope"),
        ({"dates": {"bd_loi": imports.StageDates(ended="Gone")}}, "No column 'Gone'"),
    ],
)
def test_a_mapping_that_cant_work_is_refused_whole(change: dict[str, Any], message: str) -> None:
    mapping = MAPPING.model_copy(update=change)
    with pytest.raises(UnprocessableContent) as e:
        imports.plan_cases(matrix_retail(), "store_launch", mapping, HEADERS, sheet36(), set())
    assert message in str(e.value.detail)


def test_a_column_mapped_to_no_field_is_a_row_error() -> None:
    mapping = MAPPING.model_copy(update={"columns": {"Site": "nope"}})
    planned = imports.plan_cases(
        matrix_retail(), "store_launch", mapping, HEADERS, [site(1, "Legal")], set()
    )
    assert planned[0].plan.errors == ["Site: no field nope"]


def test_unknown_flow_is_404() -> None:
    with pytest.raises(imports.NotFound):
        imports.flow_stages(matrix_retail(), "nope")


def test_rule_warnings_count_rows_lacking_a_rule_field() -> None:
    rows = [site(1, "Legal"), site(2, "Legal", Rent=None), site(3, "Legal", Rent=None)]
    planned = imports.plan_cases(matrix_retail(), "store_launch", MAPPING, HEADERS, rows, set())
    found = imports.rule_warnings(
        planned, ["monthly_rent", "carpet_area"], {"monthly_rent": "Rent"}
    )
    assert found == [
        "3 rows lack carpet_area, which a rule uses",
        "2 rows lack Rent, which a rule uses",
    ]
    one = imports.rule_warnings(planned[:2], ["monthly_rent"], {})
    assert one == ["1 row lacks monthly_rent, which a rule uses"]


def test_a_sites_sheet_is_mapped_by_its_headers() -> None:
    found = imports.suggest_cases(
        matrix_retail(), ["Site ID", "Site name", "City", "Status", "LOI signed on"]
    )
    assert found.id_column == "Site ID" and found.status_column == "Status"
    assert found.columns == {
        "Site name": "site_name",
        "City": "city",
        "LOI signed on": "loi_signed_on",
    }
    fields = {f.key for f in imports.case_fields(matrix_retail())}
    assert "site_name" in fields and "loi_file" not in fields  # a document can't come from a cell


DEPTS = [
    Department.model_validate(
        {
            "key": "bd",
            "name": "Business development",
            "levels": [
                {"n": 1, "name": "Executive"},
                {"n": 2, "name": "Supervisor", "scope": "department"},
            ],
        }
    )
]
PEOPLE = imports.ImportMapping(
    columns={
        "Name": "name",
        "Email": "email",
        "Dept": "department",
        "Level": "level",
        "Manager": "manager_email",
        "Region": "region",
    }
)


def person(n: int, **more: Any) -> dict[str, Any]:
    return {"Name": f"P{n}", "Email": f"p{n}@x.in", "Dept": "BD", "Level": 1, **more}


def test_people_are_invited_with_department_level_and_manager() -> None:
    boss = uuid.uuid4()
    rows = [
        person(1, Manager="boss@x.in", Region="North"),
        person(2, Level="Supervisor", Dept="Business development", Manager="p1@x.in"),
        person(3, Email="Boss@X.in"),
    ]
    planned = imports.plan_people(DEPTS, [], PEOPLE, rows, {"boss@x.in": boss})
    first, second, third = planned
    assert first.plan.action == "import"
    m = first.values["membership"]
    assert (m.department, m.level, m.scope, m.region) == (
        "bd",
        1,
        "all",
        None,
    )  # no regions: ignored
    assert first.values["manager"] == "boss@x.in"
    assert second.values["membership"].scope == "department"
    assert second.values["manager"] == "p1@x.in"  # someone in the same sheet
    assert third.plan.action == "skip" and third.plan.errors == ["Already here"]


def test_people_rows_that_cant_be_invited_say_why() -> None:
    regions = [Region.model_validate({"key": "north", "name": "North"})]
    rows = [
        person(1, Email="nope", Name=None),
        person(2, Dept="Ops"),
        person(3, Level=7),
        person(4, Manager="p4@x.in"),
        person(5, Manager="ghost@x.in", Region="Mars"),
        person(6, Email="p5@x.in"),
        person(7, Email=None, Dept=None),
        person(8, Region="north"),
    ]
    planned = imports.plan_people(DEPTS, regions, PEOPLE, rows, {})
    assert [p.plan.errors for p in planned] == [
        ["'nope' isn't an email", "No name"],
        ["No department 'Ops'"],
        ["Business development has no level '7'"],
        ["Someone can't be their own manager"],
        ["No region 'Mars'", "No one with the email ghost@x.in"],
        ["p5@x.in is also on row 6"],
        ["No email"],
        [],
    ]
    assert planned[7].values["membership"].region == "north"


COLUMNS = [
    {"key": "name", "label": "Name"},
    {"key": "budget", "label": "Budget", "type": "currency"},
    {"key": "open", "label": "Open", "type": "yes_no"},
]
LIST = imports.ImportMapping(columns={"Name": "name", "Budget": "budget", "Open": "open"})


def test_list_rows_load_with_types_and_skip_repeats() -> None:
    rows = [
        {"Name": "CC-1", "Budget": "1.5 L", "Open": "yes"},
        {"Name": "CC-2", "Budget": "x", "Open": None},
        {"Name": "CC-1", "Budget": "1.5 L", "Open": "yes"},
        {"Name": "CC-3", "Budget": None, "Open": None},
        {"Name": None, "Budget": None, "Open": None},
    ]
    planned = imports.plan_list(COLUMNS, LIST, rows, {"cc-3"})
    assert planned[0].values == {"name": "CC-1", "budget": 150000, "open": True}
    assert planned[0].plan.ref == "CC-1 150000 True"
    assert planned[1].plan.errors == ["Budget: 'x' isn't a number"]
    assert planned[2].plan.errors == ["The same as row 2"]
    assert [p.plan.action for p in planned] == ["import", "refuse", "refuse", "import", "refuse"]
    assert planned[4].plan.errors == ["Fill at least one column"]
    bad = imports.plan_list(
        COLUMNS, imports.ImportMapping(columns={"Name": "nope"}), rows[:1], set()
    )
    assert bad[0].plan.errors == ["Name: no column nope in this list"]
    skip = imports.plan_list(COLUMNS, LIST, rows[:1], {"CC-1 150000 True"})
    assert skip[0].plan.action == "skip"


def test_a_saved_mapping_drops_the_columns_this_sheet_lacks() -> None:
    kept = imports._kept(MAPPING.model_dump(), ["ID", "Site"])
    assert kept.columns == {"Site": "site_name"} and kept.id_column == "ID"
    assert kept.status_column is None
