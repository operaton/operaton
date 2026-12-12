"""Pages against the UI packages (#37): `validate()` checks each page of `apps` against
`packages/zm-blocks/catalogue.json` and names the page and the region."""

import copy
from typing import Any

import pytest

from zm_schema import WorkflowV1, catalogue, validate
from zm_schema.semantics import page_warnings


def errors(doc: dict[str, Any], *pages: dict[str, Any]) -> list[str]:
    """The problems of `pages`, behind which a page the menu opens (pages need a menu)."""
    menu = [{"page": "start", "label": "Start", "visible_to": ["*"]}]
    doc["apps"] = {"pages": [*pages, {"key": "start", "layout": "standard"}], "nav": menu}
    return [str(e) for e in validate(doc)]


def test_pages_that_fit_their_layouts_are_valid(minimal: dict[str, Any]) -> None:
    home = {
        "key": "home",
        "layout": "standard",
        "regions": {
            "main": [{"block": "task_inbox", "props": {"scope": "team"}}, {"block": "case_table"}],
            "aside": [{"block": "task_inbox"}],
            "hero": [{"block": "kpi_strip", "props": {"tiles": [{"kind": "done"}] * 2}}],
        },
    }
    site = {
        "key": "site",
        "layout": "case",
        "flow": "site_launch",
        "regions": {
            "header": [{"block": "case_header", "props": {"title_field": "site_name"}}],
            "overview": [{"block": "case_fields"}],
            "tasks": [{"block": "case_tasks"}],
            "activity": [{"block": "case_activity"}],
        },
    }
    assert errors(minimal, home, site) == []


def test_a_kpi_strip_has_2_to_4_tiles_and_in_stage_names_its_stage(minimal: dict[str, Any]) -> None:
    """#94: the manifest's rules hold here as in the shell (an `if`/`then` per tile)."""
    strip = {"block": "kpi_strip", "props": {"tiles": [{"kind": "in_stage"}]}}
    home = {"key": "home", "layout": "standard", "regions": {"hero": [strip]}}
    on = "page 'home', region 'hero': block 'kpi_strip'"
    assert errors(minimal, home) == [
        f"apps.pages[0].regions.hero[0].props.tiles: {on}: [{{'kind': 'in_stage'}}] is too short",
        f"apps.pages[0].regions.hero[0].props.tiles[0]: {on}: 'stage' is a required property",
    ]


def test_kpi_tiles_and_case_table_stages_are_stages_of_their_flow(minimal: dict[str, Any]) -> None:
    """#94: a tile or table scoped to a stage its flow doesn't have would just show nothing."""
    stages = [s["key"] for s in minimal["flows"][0]["stages"]]
    tiles = [{"kind": "in_stage", "stage": stages[0]}, {"kind": "done", "stage": "nowhere"}]
    home = {
        "key": "home",
        "layout": "standard",
        "regions": {
            "hero": [{"block": "kpi_strip", "props": {"tiles": tiles}}],
            "main": [{"block": "case_table", "props": {"stages": [stages[0], "gone"]}}],
        },
    }
    flow = minimal["flows"][0]["key"]
    assert errors(minimal, home) == [
        "apps.pages[0].regions.hero[0].props.tiles[1].stage: page 'home', region 'hero':"
        f" block 'kpi_strip': 'nowhere' is not a stage of flow '{flow}'",
        "apps.pages[0].regions.main[0].props.stages[1]: page 'home', region 'main':"
        f" block 'case_table': 'gone' is not a stage of flow '{flow}'",
    ]
    tiles[1]["stage"] = stages[-1]
    home["regions"]["main"][0]["props"]["stages"] = stages
    assert errors(minimal, home) == []


def test_s3_40_presentation_blocks_name_stages_and_kpis_of_the_document(
    minimal: dict[str, Any],
) -> None:
    """welcome_hero's tiles and trend_chart's measure name a stage of their flow and a KPI."""
    stages = [s["key"] for s in minimal["flows"][0]["stages"]]
    tiles = [{"kind": "in_stage", "stage": "nowhere"}, {"kind": "kpi", "kpi": "nope"}]
    home = {
        "key": "home",
        "layout": "standard",
        "regions": {
            "hero": [{"block": "welcome_hero", "props": {"tiles": tiles, "summary": "tasks"}}],
            "main": [
                {"block": "trend_chart", "props": {"measure": {"stage_done": "gone"}}},
                {"block": "trend_chart", "props": {"measure": {"kpi": "nope"}}},
                {"block": "case_table", "props": {"view": "cards", "subtitle_fields": ["x"]}},
            ],
        },
    }
    flow = minimal["flows"][0]["key"]
    hero = "page 'home', region 'hero': block 'welcome_hero'"
    main = "page 'home', region 'main': block 'trend_chart'"
    assert errors(minimal, home) == [
        f"apps.pages[0].regions.hero[0].props.tiles[0].stage: {hero}:"
        f" 'nowhere' is not a stage of flow '{flow}'",
        f"apps.pages[0].regions.hero[0].props.tiles[1].kpi: {hero}: 'nope' is not a KPI",
        f"apps.pages[0].regions.main[0].props.measure.stage_done: {main}:"
        f" 'gone' is not a stage of flow '{flow}'",
        f"apps.pages[0].regions.main[1].props.measure.kpi: {main}: 'nope' is not a KPI",
    ]
    home["regions"]["hero"][0]["props"]["tiles"] = [{"kind": "in_stage", "stage": stages[0]}]
    home["regions"]["main"] = [
        {"block": "trend_chart", "props": {"measure": {"stage_done": stages[-1]}}},
        {"block": "trend_chart", "props": {"measure": {"started": True}, "ranges": [3, 12]}},
    ]
    assert errors(minimal, home) == []


@pytest.mark.parametrize(
    ("kpi", "fits"),
    [
        ({"type": "count", "per": "month"}, True),
        ({"type": "open", "per": "month"}, False),  # a snapshot: adding them up means nothing
        ({"type": "duration", "per": "month"}, False),  # medians
        ({"type": "count", "per": "week"}, False),
        ({"type": "count"}, False),  # no series at all
    ],
)
def test_s3_40_a_trend_charts_a_monthly_count_kpi_only(
    minimal: dict[str, Any], kpi: dict[str, Any], fits: bool
) -> None:
    """Review of PR 303: a trend adds up its KPI's monthly points, which only means something
    for a count per month."""
    stages = [s["key"] for s in minimal["flows"][0]["stages"]]
    extra = {"from": stages[0], "to": stages[-1]} if kpi["type"] == "duration" else {}
    to = {} if kpi["type"] == "open" else {"to": stages[-1]}
    minimal["kpis"] = [{"key": "k", "label": "K", **to, **kpi, **extra}]
    chart = {"block": "trend_chart", "props": {"measure": {"kpi": "k"}}}
    home = {"key": "home", "layout": "standard", "regions": {"main": [chart]}}
    found = errors(minimal, home)
    if fits:
        assert found == []
    else:
        assert found == [
            "apps.pages[0].regions.main[0].props.measure.kpi: page 'home', region 'main':"
            " block 'trend_chart': 'k' is not a count per month: a trend adds it up"
        ]


def test_s3_36_case_table_tabs_validate_on_v2_and_name_stages_of_their_flow(
    minimal: dict[str, Any],
) -> None:
    """S3-36: `tabs` is case_table v2 (a page without it still passes v1, D14); a tab's stage is
    one of its flow's, and an in_stage tab needs one."""
    stages = [s["key"] for s in minimal["flows"][0]["stages"]]
    flow = minimal["flows"][0]["key"]
    tabs: list[dict[str, Any]] = [
        {"kind": "in_stage", "stage": stages[0], "label": "Launching"},
        {"kind": "closed", "stage": "gone"},
    ]
    home = {
        "key": "home",
        "layout": "standard",
        "regions": {"main": [{"block": "case_table", "props": {"tabs": tabs}}]},
    }
    assert errors(minimal, home) == [
        "apps.pages[0].regions.main[0].props.tabs[1].stage: page 'home', region 'main':"
        f" block 'case_table': 'gone' is not a stage of flow '{flow}'",
    ]
    tabs[1] = {"kind": "in_stage"}
    assert errors(minimal, home) == [
        "apps.pages[0].regions.main[0].props.tabs[1]: page 'home', region 'main':"
        " block 'case_table': 'stage' is a required property",
    ]
    tabs[1] = {"kind": "closed"}
    assert errors(minimal, home) == []


def test_s3_36_two_case_table_tabs_may_not_share_a_kind_and_stage(minimal: dict[str, Any]) -> None:
    """S3-36: two tabs of one kind and stage are one `?tab=`: picking one would pick both."""
    stage = minimal["flows"][0]["stages"][0]["key"]
    tabs: list[dict[str, Any]] = [
        {"kind": "open_cases", "label": "A"},
        {"kind": "closed", "stage": stage},
        {"kind": "open_cases", "label": "B"},
        {"kind": "closed", "stage": stage, "label": "Again"},
    ]
    home = {
        "key": "home",
        "layout": "standard",
        "regions": {"main": [{"block": "case_table", "props": {"tabs": tabs}}]},
    }
    on = "page 'home', region 'main': block 'case_table'"
    assert errors(minimal, home) == [
        f"apps.pages[0].regions.main[0].props.tabs[2]: {on}: tab 2 has the same kind 'open_cases'"
        " as tab 0",
        f"apps.pages[0].regions.main[0].props.tabs[3]: {on}: tab 3 has the same kind 'closed'"
        f" and stage '{stage}' as tab 1",
    ]
    tabs[2:] = [{"kind": "open_cases", "stage": stage}]  # another stage is another tab
    assert errors(minimal, home) == []


def test_a_case_block_naming_no_flow_is_an_error_not_the_first_flow(
    minimal: dict[str, Any],
) -> None:
    home = {
        "key": "home",
        "layout": "standard",
        "regions": {"main": [{"block": "case_table", "props": {"flow": "gone"}}]},
    }
    assert errors(minimal, home) == [
        "apps.pages[0].regions.main[0].props.flow: page 'home', region 'main':"
        " block 'case_table': 'gone' is not a flow"
    ]
    home["regions"]["main"][0]["props"]["flow"] = minimal["flows"][0]["key"]
    assert errors(minimal, home) == []


def test_a_block_its_region_doesnt_take_and_a_full_region(minimal: dict[str, Any]) -> None:
    home = {
        "key": "home",
        "layout": "standard",
        "regions": {
            "main": [{"block": "case_header"}, {"block": "kpi_tile"}],
            "hero": [{"block": "task_inbox"}, {"block": "task_inbox"}],
        },
    }
    assert errors(minimal, home) == [
        "apps.pages[0].regions.main[0].block: page 'home': region 'main' of layout 'standard'"
        " doesn't take block 'case_header'",
        "apps.pages[0].regions.main[1].block: page 'home': unknown block 'kpi_tile'",
        "apps.pages[0].regions.hero: page 'home': region 'hero' holds at most 1",
        "apps.pages[0].regions.hero[0].block: page 'home': region 'hero' of layout 'standard'"
        " doesn't take block 'task_inbox'",
        "apps.pages[0].regions.hero[1].block: page 'home': region 'hero' of layout 'standard'"
        " doesn't take block 'task_inbox'",
    ]


def test_the_look_is_a_registered_preset_and_accent(minimal: dict[str, Any]) -> None:
    # catalogue.json lists the shell's presets and accents (@zm/ui theme.ts); the shell would only
    # fall back to quartz and the preset's accent for anything else
    minimal["apps"] = {"theme": "warm", "accent": "copper"}
    assert validate(minimal) == []
    minimal["apps"] = {"theme": "neon", "accent": "chartreuse"}
    assert [str(e) for e in validate(minimal)] == [
        "apps.theme: unknown theme preset 'neon'",
        "apps.accent: unknown accent 'chartreuse'",
    ]


def test_a_case_page_needs_a_flow(minimal: dict[str, Any]) -> None:
    site = {"key": "site", "layout": "case", "regions": {"header": [{"block": "case_header"}]}}
    assert errors(minimal, site) == ["apps.pages[0].flow: page 'site': layout 'case' needs flow"]


def test_an_unknown_layout_or_region(minimal: dict[str, Any]) -> None:
    dash = {"key": "dash", "layout": "dashboard"}
    home = {"key": "home", "layout": "standard", "regions": {"sidebar": [{"block": "task_inbox"}]}}
    assert errors(minimal, dash, home) == [
        "apps.pages[0].layout: page 'dash': unknown layout 'dashboard'",
        "apps.pages[1].regions.sidebar: page 'home': layout 'standard' has no region 'sidebar'",
    ]


def test_props_are_checked_against_the_blocks_manifest(minimal: dict[str, Any]) -> None:
    home = {
        "key": "home",
        "layout": "standard",
        "regions": {"main": [{"block": "task_inbox", "props": {"scope": "all", "color": "red"}}]},
    }
    assert errors(minimal, home) == [
        "apps.pages[0].regions.main[0].props: page 'home', region 'main': block 'task_inbox':"
        " Additional properties are not allowed ('color' was unexpected)",
        "apps.pages[0].regions.main[0].props.scope: page 'home', region 'main': block"
        " 'task_inbox': 'all' is not one of ['mine', 'team']",
    ]


def test_props_of_any_registered_version_pass(
    minimal: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    # task_inbox v2 renames `scope` to `audience`: a page names no version, so one built on v1
    # stays valid (the shell draws v1 for it); props neither version takes get v2's errors.
    ui = copy.deepcopy(catalogue.load())
    v1 = ui["blocks"]["task_inbox"]["1"]
    props = {**v1["props"], "properties": {"audience": {"enum": ["me"]}}}
    ui["blocks"]["task_inbox"]["2"] = {**v1, "version": 2, "props": props}
    monkeypatch.setattr(catalogue, "load", lambda: ui)
    home = {
        "key": "home",
        "layout": "standard",
        "regions": {
            "main": [
                {"block": "task_inbox", "props": {"scope": "team"}},
                {"block": "task_inbox", "props": {"audience": "me"}},
                {"block": "task_inbox", "props": {"scope": "me"}},
            ]
        },
    }
    assert errors(minimal, home) == [
        "apps.pages[0].regions.main[2].props: page 'home', region 'main': block 'task_inbox':"
        " Additional properties are not allowed ('scope' was unexpected)",
    ]


# --- page warnings (S3-43): advice for a page that doesn't look finished ---------------------


def warnings(doc: dict[str, Any], *pages: dict[str, Any]) -> list[str]:
    menu = [{"page": p["key"], "label": p["key"], "visible_to": ["*"]} for p in pages]
    doc["apps"] = {"pages": list(pages), "nav": menu}
    assert validate(doc) == []  # advice only: the pages themselves are valid
    return [str(e) for e in page_warnings(WorkflowV1.model_validate(doc))]


def page(key: str, **regions: list[dict[str, Any]]) -> dict[str, Any]:
    return {"key": key, "layout": "standard", "regions": regions}


TABLE = {"block": "case_table", "props": {"flow": "site_launch"}}
CARDS = {"block": "case_table", "props": {"view": "cards"}}
HERO = {"block": "welcome_hero", "props": {"tiles": [{"kind": "open_cases"}]}}


def test_a_lone_table_with_no_hero_is_a_warning(minimal: dict[str, Any]) -> None:
    found = warnings(minimal, page("sites", main=[TABLE]), page("empty"))
    assert found == [
        "apps.pages[0]: page 'sites' is a single table with no hero:"
        " add a hero or metric block, or show the cases as cards"
    ]


@pytest.mark.parametrize(
    "regions",
    [
        {"hero": [HERO], "main": [TABLE]},  # a hero above it
        {"main": [TABLE, {"block": "task_inbox"}]},  # not alone
        {"main": [TABLE], "aside": [{"block": "stage_pipeline"}]},
        {"main": [CARDS]},  # cards, not a table
    ],
)
def test_a_table_with_company_is_no_warning(
    minimal: dict[str, Any], regions: dict[str, Any]
) -> None:
    minimal["flows"][0]["stages"][0]["short"] = "Qualify"
    assert warnings(minimal, page("sites", **regions)) == []


def test_a_long_stage_name_with_no_short_one_warns_once_its_flow_shows_cards(
    minimal: dict[str, Any],
) -> None:
    assert warnings(copy.deepcopy(minimal), page("sites", hero=[HERO], main=[TABLE])) == []
    assert warnings(copy.deepcopy(minimal), page("sites", main=[CARDS])) == [
        "flows[0].stages[0].short: stage 'bd_qualification' has no short name:"
        " its strip will show the full name 'BD - Qualification'"
    ]
    stage = minimal["flows"][0]["stages"][0]
    stage["short"] = "Qualify"
    assert warnings(copy.deepcopy(minimal), page("sites", main=[CARDS])) == []
    stage.update(short=None, name="Qualify")  # fits as it is
    assert warnings(minimal, page("sites", main=[CARDS])) == []
