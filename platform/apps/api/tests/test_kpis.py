"""KPIs (S3-41): values, previous, series and the per-stage breakdown on seeded fact rows
(`wh_v2_stages` and `wh_v1_cases` rows, as the client's database answers them), `GET /app/kpis`
with `visible_to`, the 5-minute cache and the preview's made-up history, and the default pack."""

import copy
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from zm_api import kpis, preview, scope, tasks, ui
from zm_api.context import Preview
from zm_api.kpis import CaseSpan, Facts, Run
from zm_api.templates import load_templates
from zm_schema import migrate

from .conftest import bearer, token
from .test_preview import LEGAL_L1, preview_token
from .test_preview import api as preview_api  # noqa: F401
from .test_preview import state as preview_state  # noqa: F401
from .test_ui import api, matrix_retail, release, vault  # noqa: F401

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)


def at(y: int, m: int, d: int) -> datetime:
    return datetime(y, m, d, 9, tzinfo=UTC)


def kpi(key: str, workflow: dict[str, Any] | None = None) -> dict[str, Any]:
    return next(k for k in (workflow or matrix_retail())["kpis"] if k["key"] == key)


def run(
    case: str,
    stage: str,
    start: datetime,
    end: datetime | None,
    state: str | None = "completed",
    flow: str = "store_launch",
) -> Run:
    return Run(case, flow, stage, start, end, state)


# 6 sites through launch in this year's 12 months, 2 in the 12 before (the issue's criterion), a
# launch run twice (counted once, at its first), a rejected one and one still running
LAUNCHED = {
    "a": at(2026, 1, 15),
    "b": at(2026, 3, 10),
    "c": at(2026, 3, 20),
    "d": at(2026, 7, 1),
    "e": at(2026, 11, 30),
    "f": at(2026, 12, 5),
    "old1": at(2025, 2, 1),
    "old2": at(2025, 12, 1),  # before 7 December: in the same part of last year
}
LOI_DAYS = {"a": 30, "b": 40, "c": 50, "d": 60, "e": 70, "f": 80, "old1": 10, "old2": 20}


def facts() -> Facts:
    runs = []
    cases = []
    for case, done in LAUNCHED.items():
        loi = done - timedelta(days=LOI_DAYS[case])
        runs.append(run(case, "bd_loi", loi, loi + timedelta(days=4)))
        runs.append(run(case, "launch", done - timedelta(days=2), done))
        cases.append(CaseSpan(case, "store_launch", loi - timedelta(days=1), done))
    runs.append(run("b", "launch", at(2026, 7, 30), at(2026, 8, 1)))  # moved back, launched again
    runs += [
        run("g", "bd_loi", at(2026, 5, 1), at(2026, 5, 2)),
        run("g", "launch", at(2026, 6, 1), at(2026, 6, 3), "rejected"),
        run("h", "bd_loi", at(2026, 10, 1), None, None),  # open since Oct 1: 7 days late by now
        run("i", "bd_loi", at(2026, 12, 6), None, None),  # open, inside its SLA
        run("j", "bd_loi", at(2026, 11, 1), at(2026, 11, 2), "skipped"),
        run("vendor", "bd_loi", at(2026, 4, 1), at(2026, 4, 2), flow="vendor_onboarding"),
    ]
    cases += [
        CaseSpan("g", "store_launch", at(2026, 5, 1), None),
        CaseSpan("h", "store_launch", at(2026, 10, 1), None),
        CaseSpan("i", "store_launch", at(2026, 12, 6), None),
        CaseSpan("j", "store_launch", at(2026, 11, 1), None),
        CaseSpan("vendor", "vendor_onboarding", at(2026, 4, 1), None),
    ]
    return Facts(cases, runs)


def compute(*keys: str, workflow: dict[str, Any] | None = None, **change: Any) -> kpis.Value:
    wf = workflow or matrix_retail()
    [found] = kpis.compute(wf, [{**kpi(k, wf), **change} for k in keys], facts(), NOW)
    return found


# --- the issue's criterion: value, previous and 12 monthly points by hand ------------------------


def test_sites_launched_is_6_against_2_with_12_monthly_points_counted_by_hand() -> None:
    out = compute("sites_launched")
    assert (out.value, out.previous, out.unit) == (6, 2, "count")
    by_hand = [1, 0, 2, 0, 0, 0, 1, 0, 0, 0, 1, 1]  # Jan .. Dec 2026; b's second launch not again
    assert [p.period for p in out.series] == [date(2026, m, 1) for m in range(1, 13)]
    assert [p.value for p in out.series] == by_hand


def test_a_kpi_without_compare_or_per_has_no_previous_and_no_series() -> None:
    out = compute("sites_launched", compare=None, per=None)
    assert (out.value, out.previous, out.series) == (6, None, [])


def test_weekly_points_cover_the_range_and_empty_weeks_are_0() -> None:
    [out] = kpis.compute(
        matrix_retail(), [{**kpi("sites_launched"), "per": "week"}], facts(), NOW, "4w"
    )
    # this week (from Monday 7 Dec) and the 3 before: e's launch on Mon 30 Nov, f's Sat 5 Dec
    assert [(p.period, p.value) for p in out.series] == [
        (date(2026, 11, 16), 0),
        (date(2026, 11, 23), 0),
        (date(2026, 11, 30), 2),
        (date(2026, 12, 7), 0),
    ]
    assert (out.value, out.previous) == (2, 0)


def test_loi_to_launch_is_the_median_or_mean_days_per_site_launched() -> None:
    out = compute("loi_to_launch")
    # the six of this year: 30..80 days LOI start to launch end; median of six = (50 + 60) / 2
    assert (out.value, out.previous, out.unit) == (55, 15, "days")
    assert compute("loi_to_launch", stat="mean").value == 55
    march = next(p for p in out.series if p.period == date(2026, 3, 1))
    assert march.value == 45  # b (40) and c (50)
    assert next(p for p in out.series if p.period == date(2026, 2, 1)).value == 0


def test_open_sites_now_and_at_the_end_of_each_month() -> None:
    out = compute("open_sites")
    assert out.value == 4  # g, h, i, j; the vendor case is another flow's
    assert out.previous == 0  # at 12:00 on 7 Dec 2025, as far into its month: a began on the 15th
    assert (
        next(p for p in out.series if p.period == date(2026, 10, 1)).value == 4
    )  # g, h, and e and f (their LOI began in September)


def test_overdue_counts_cases_longer_in_an_open_stage_than_its_sla() -> None:
    wf = matrix_retail()
    for s in wf["flows"][0]["stages"]:
        if s["key"] == "bd_loi":
            s["sla_days"] = 30
    out = compute("overdue_sites", workflow=wf)
    assert (out.value, out.previous) == (1, 0)  # h: open in bd_loi since Oct 1
    assert compute("overdue_sites").value == 0  # no stage has an SLA in the template


def test_stage_duration_overall_and_per_stage_in_flow_order() -> None:
    out = compute("stage_days")
    assert out.unit == "days"
    by_stage = {s.stage: s.value for s in out.stages}
    assert [s.stage for s in out.stages][:2] == ["bd_qualification", "bd_loi"]
    assert (
        by_stage["bd_loi"] == 4
    )  # b to f took 4 days, g 1 (a ended in 2025; h, i open; j skipped)
    assert by_stage["launch"] == 2  # the rejected run took 2 days too
    assert by_stage["legal"] == 0  # no run: 0


def test_a_count_from_before_s3_41_naming_only_from_counts_that_stage() -> None:
    wf = matrix_retail()
    [out] = kpis.compute(
        wf, [{"key": "k", "label": "K", "type": "count", "from": "launch"}], facts(), NOW
    )
    assert out.value == 6


@pytest.mark.parametrize("bad", ["0m", "12", "12d", "100m", "m", "-1m"])
def test_a_range_is_1_to_99_months_or_weeks(bad: str) -> None:
    with pytest.raises(ValueError, match="range"):
        kpis.parse_range(bad)


def midnight(y: int, m: int, d: int, tz: tzinfo = UTC) -> datetime:
    return datetime(y, m, d, tzinfo=tz)


def test_the_window_is_the_current_month_and_the_ones_before() -> None:
    # the previous period ends as far into its last month as now is into this one
    assert kpis.window(NOW, 12, "m") == kpis.Window(
        midnight(2026, 1, 1), midnight(2025, 1, 1), midnight(2025, 12, 7) + timedelta(hours=12)
    )
    assert kpis.window(NOW, 1, "w") == kpis.Window(
        midnight(2026, 12, 7), midnight(2026, 11, 30), midnight(2026, 11, 30) + timedelta(hours=12)
    )


def test_a_partial_month_is_compared_with_the_same_part_of_a_month() -> None:
    """One launch a day: this month so far against the same days of last month, not all of it."""
    days = [NOW - timedelta(days=d, hours=1) for d in range(90)]
    steady = Facts(
        [CaseSpan(f"s{i}", "store_launch", t - timedelta(days=1), t) for i, t in enumerate(days)],
        [run(f"s{i}", "launch", t - timedelta(hours=1), t) for i, t in enumerate(days)],
    )
    [out] = kpis.compute(matrix_retail(), [kpi("sites_launched")], steady, NOW, "1m")
    assert (out.value, out.previous) == (7, 7)  # 1 to 7 December 11:00, 1 to 7 November 11:00


def test_months_are_counted_in_the_readers_time_zone() -> None:
    """A launch at 02:00 IST on 1 December is 20:30 UTC on 30 November."""
    ist = ZoneInfo("Asia/Kolkata")
    late = datetime(2026, 12, 1, 2, tzinfo=ist)
    one = Facts([CaseSpan("x", "store_launch", late - timedelta(days=3), late)], [
        run("x", "launch", late - timedelta(days=1), late)
    ])  # fmt: skip
    month = {**kpi("sites_launched"), "compare": None}
    [utc] = kpis.compute(matrix_retail(), [month], one, NOW, "2m")
    [local] = kpis.compute(matrix_retail(), [month], one, NOW, "2m", ist)
    assert [(p.period.month, p.value) for p in utc.series] == [(11, 1), (12, 0)]
    assert [(p.period.month, p.value) for p in local.series] == [(11, 0), (12, 1)]


def test_stage_duration_leaves_out_a_subflow_uses_own_run() -> None:
    """A use's `call_<use>` spans its stages: it is no stage, so it neither skews the overall
    value nor shows as one."""
    wf = matrix_retail()
    inner = {**copy.deepcopy(wf["flows"][0]["stages"][0]), "key": "id_check", "after": []}
    wf["subflows"] = {"kyc": {"name": "KYC", "stages": [inner]}}
    wf["flows"][0]["stages"].append({"use": "kyc", "key": "kyc_step", "after": ["launch"]})
    t = at(2026, 6, 1)
    found = Facts(
        [CaseSpan("k", "store_launch", t - timedelta(days=40), None)],
        [
            run("k", "launch", t - timedelta(days=22), t - timedelta(days=20)),  # 2 days
            run("k", "kyc_step", t - timedelta(days=20), t),  # the use: 20 days
            run("k", "id_check", t - timedelta(days=20), t - timedelta(days=10)),  # 10 days
        ],
    )
    [out] = kpis.compute(wf, [{**kpi("stage_days"), "stat": "mean"}], found, NOW)
    assert out.value == 6  # (2 + 10) / 2, not (2 + 20 + 10) / 3
    by_stage = {s.stage: s.value for s in out.stages}
    assert (by_stage["launch"], by_stage["id_check"]) == (2, 10) and "kyc_step" not in by_stage


# --- GET /app/kpis -------------------------------------------------------------------------------


@pytest.fixture
def loaded(monkeypatch: pytest.MonkeyPatch, vault: dict[str, Any]) -> list[int]:  # noqa: F811
    """The client's facts (`facts()`, case codes a to j), counting the loads; the user's scope by
    the release's rule, their own cases in `vault["own"]` (none by default)."""
    reads: list[int] = []
    vault["own"] = set()

    async def load(_conn: Any) -> Facts:
        reads.append(1)
        return facts()

    async def user_scope(_conn: Any, _uid: Any, levels: Any) -> tuple[Any, Any]:
        workflow = vault["release"].workflow
        return scope.scope_of(workflow, levels, admin=False), workflow

    async def viewer(_conn: Any, _uid: Any, levels: Any, open_codes: Any) -> scope.Viewer:
        sc, _ = await user_scope(None, None, levels)
        return scope.Viewer(sc, own=frozenset(vault["own"]) | frozenset(open_codes))

    async def no_tasks(*_: Any, **__: Any) -> list[Any]:
        return []

    monkeypatch.setattr(kpis, "load_facts", load)
    monkeypatch.setattr(kpis, "_CACHE", type(kpis._CACHE)())
    monkeypatch.setattr(scope, "user_scope", user_scope)
    monkeypatch.setattr(scope, "viewer", viewer)
    monkeypatch.setattr(tasks, "list_tasks", no_tasks)
    return reads


def values(api: TestClient, query: str = "") -> dict[str, Any]:  # noqa: F811
    out = api.get(f"/app/kpis{query}", headers=bearer(token()))
    assert out.status_code == 200, out.text
    return {k["key"]: k["value"] for k in out.json()}


def test_a_legal_user_doesnt_get_a_management_kpi(
    api: TestClient,  # noqa: F811
    vault: dict[str, Any],  # noqa: F811
    loaded: list[int],
) -> None:
    vault["levels"] = {"bd": 1}
    assert list(values(api)) == ["sites_launched", "loi_to_launch", "open_sites", "overdue_sites"]
    vault["levels"] = {"legal": 1}
    asked = api.get("/app/kpis?keys=stage_days,open_sites", headers=bearer(token())).json()
    assert [k["key"] for k in asked] == ["open_sites"]  # stage_days is management's

    vault["levels"] = {"management": 1}
    asked = api.get("/app/kpis?keys=stage_days,nope", headers=bearer(token())).json()
    assert [k["key"] for k in asked] == ["stage_days"]  # an unknown key is left out
    assert [s["stage"] for s in asked[0]["stages"]][:1] == ["bd_qualification"]


def test_a_user_who_sees_only_their_own_cases_gets_figures_about_those(
    api: TestClient,  # noqa: F811
    vault: dict[str, Any],  # noqa: F811
    loaded: list[int],
) -> None:
    """S3-D4: Legal L1's scope is `own`. A case outside it doesn't exist for them, in the KPIs
    either; and one user's figures never reach another, whatever order they ask in."""
    everyone = {"sites_launched": 6, "open_sites": 4}
    keys = "?keys=sites_launched,open_sites"
    vault["levels"] = {"bd": 1}  # scope all
    assert values(api, keys) == everyone
    vault["levels"], vault["own"] = {"legal": 1}, {"b", "e", "h"}
    assert values(api, keys) == {"sites_launched": 2, "open_sites": 1}  # b and e; h
    vault["own"] = set()
    assert values(api, keys) == {"sites_launched": 0, "open_sites": 0}
    vault["levels"] = {"bd": 1}
    assert values(api, keys) == everyone
    assert len(loaded) == 1  # the client's facts, once: each user's cut is made per request


def scoped(vault: dict[str, Any], setting: str | None, **pins: str) -> None:  # noqa: F811
    """The release with `kpi_scope: setting` (None: absent), and `pins` as KPIs' own `scope`."""
    wf = matrix_retail()
    if setting is not None:
        wf["kpi_scope"] = setting
    for k in wf["kpis"]:
        if k["key"] in pins:
            k["scope"] = pins[k["key"]]
    vault["release"] = release(workflow=wf)


def asked(api: TestClient, query: str) -> Any:  # noqa: F811
    return api.get(f"/app/kpis?keys=sites_launched,open_sites{query}", headers=bearer(token()))


@pytest.fixture
def legal_runs(monkeypatch: pytest.MonkeyPatch, loaded: list[int]) -> None:
    """facts(), with a, c and g having reached Legal (a stage of the Legal department)."""

    async def load(_conn: Any) -> Facts:
        loaded.append(1)
        found = facts()
        legal = [run(c, "legal", at(2026, 5, 1), at(2026, 5, 3)) for c in ("a", "c", "g")]
        return Facts(found.cases, [*found.runs, legal[0], legal[1], legal[2]])

    monkeypatch.setattr(kpis, "load_facts", load)


def test_switchable_lets_legal_l1_pick_mine_department_or_all(
    api: TestClient,  # noqa: F811
    vault: dict[str, Any],  # noqa: F811
    legal_runs: None,
) -> None:
    """Legal L1 (scope `own`) sees b, e and h; a, c and g reached Legal. Mine: b and e launched,
    h open; Department: a, b, c and e, and g and h; All: every case."""
    scoped(vault, "switchable")
    vault["levels"], vault["own"] = {"legal": 1}, {"b", "e", "h"}
    by_view = {}
    for view in ("", "&scope=mine", "&scope=department", "&scope=client"):
        out = asked(api, view)
        assert out.status_code == 200, out.text
        by_view[view] = {k["key"]: (k["value"], k["scope"], k["departments"]) for k in out.json()}
        assert all(k["scopes"] == ["mine", "department", "client"] for k in out.json())
    assert (
        by_view[""]
        == by_view["&scope=mine"]
        == {
            "sites_launched": (2, "mine", []),
            "open_sites": (1, "mine", []),
        }
    )
    assert by_view["&scope=department"] == {
        "sites_launched": (4, "department", ["Legal"]),
        "open_sites": (2, "department", ["Legal"]),
    }
    assert by_view["&scope=client"] == {
        "sites_launched": (6, "client", []),
        "open_sites": (4, "client", []),
    }


def test_absent_is_viewer_and_a_client_that_doesnt_switch_cant_be_widened(
    api: TestClient,  # noqa: F811
    vault: dict[str, Any],  # noqa: F811
    legal_runs: None,
) -> None:
    vault["levels"], vault["own"] = {"legal": 1}, {"b", "e", "h"}
    for setting in (None, "viewer"):
        scoped(vault, setting)
        mine = asked(api, "").json()
        assert [(k["value"], k["scope"], k["scopes"]) for k in mine] == [
            (2, "mine", ["mine"]),
            (1, "mine", ["mine"]),
        ]
        for wider in ("department", "client"):
            assert asked(api, f"&scope={wider}").status_code == 403
    scoped(vault, "client")
    assert [k["value"] for k in asked(api, "").json()] == [6, 4]
    assert asked(api, "&scope=client").status_code == 200
    for narrower in ("mine", "department"):
        assert asked(api, f"&scope={narrower}").status_code == 403
    assert asked(api, "&scope=everyone").status_code == 422


def test_a_kpi_can_pin_its_own_scope(
    api: TestClient,  # noqa: F811
    vault: dict[str, Any],  # noqa: F811
    legal_runs: None,
) -> None:
    """open_sites is client-wide for everyone, whatever the client's setting or the pick."""
    vault["levels"], vault["own"] = {"legal": 1}, {"b", "e", "h"}
    scoped(vault, None, open_sites="client")
    out = {k["key"]: (k["value"], k["scope"], k["scopes"]) for k in asked(api, "").json()}
    assert out == {"sites_launched": (2, "mine", ["mine"]), "open_sites": (4, "client", ["client"])}
    scoped(vault, "switchable", sites_launched="viewer")
    out = {k["key"]: (k["value"], k["scope"]) for k in asked(api, "&scope=client").json()}
    assert out == {"sites_launched": (2, "mine"), "open_sites": (4, "client")}


def test_no_view_leaks_one_users_figures_to_another(
    api: TestClient,  # noqa: F811
    vault: dict[str, Any],  # noqa: F811
    loaded: list[int],
    legal_runs: None,
) -> None:
    """Only the client's unscoped facts are kept; each user's cut is made per request, so asking
    in any order gives each user their own figures."""
    scoped(vault, "switchable")
    seq = [
        ({"bd": 1}, set(), "&scope=mine", [6, 4]),
        ({"legal": 1}, {"b", "e", "h"}, "&scope=mine", [2, 1]),
        ({"legal": 1}, set(), "&scope=mine", [0, 0]),
        ({"legal": 1}, set(), "&scope=department", [2, 1]),  # a and c; g
        ({"bd": 1}, set(), "&scope=department", [6, 3]),  # j skipped BD
        ({"legal": 1}, {"b", "e", "h"}, "&scope=client", [6, 4]),
        ({"legal": 1}, {"b"}, "&scope=mine", [1, 0]),
    ]
    for levels, own, view, want in seq * 2:
        vault["levels"], vault["own"] = levels, own
        assert [k["value"] for k in asked(api, view).json()] == want, (levels, own, view)
    assert len(loaded) == 1


def test_the_facts_are_read_once_per_client_whatever_the_keys_and_range(
    api: TestClient,  # noqa: F811
    vault: dict[str, Any],  # noqa: F811
    loaded: list[int],
) -> None:
    vault["levels"] = {"bd": 1}
    for query in (
        "?keys=sites_launched",
        "?range=6m",
        "?range=8w&keys=open_sites",
        "?tz=Asia/Kolkata",
    ):
        assert api.get(f"/app/kpis{query}", headers=bearer(token())).status_code == 200
    assert len(loaded) == 1
    body = api.get("/app/kpis?keys=sites_launched&range=6m", headers=bearer(token())).json()
    assert len(body[0]["series"]) == 6 and len(loaded) == 1
    kpis._CACHE["pilot-local"] = (0.0, facts())  # expired
    api.get("/app/kpis", headers=bearer(token()))
    assert len(loaded) == 2


def test_a_bad_range_or_zone_is_422_and_before_a_publish_404(
    api: TestClient,  # noqa: F811
    vault: dict[str, Any],  # noqa: F811
    loaded: list[int],
) -> None:
    assert api.get("/app/kpis?range=12d", headers=bearer(token())).status_code == 422
    for zone in ("Mars/Olympus", "../etc", ""):
        out = api.get(f"/app/kpis?tz={zone}", headers=bearer(token()))
        assert out.status_code == 422, zone
    vault["release"] = None
    assert api.get("/app/kpis", headers=bearer(token())).status_code == 404
    assert loaded == []


def test_kpis_need_a_client_token(api: TestClient) -> None:  # noqa: F811
    assert api.get("/app/kpis").status_code == 401


# --- preview: the same computation over made-up history ------------------------------------------

BD_L1 = Preview("bd", 1, "BD L1")


def _open_cases(draft: dict[str, Any]) -> int:
    """The open mock cases of the draft (S3-42), every one of them."""
    view = preview.view_of("pilot-local", preview.build("pilot-local", draft), BD_L1)
    return sum(c.status == "open" for c in view.data.cases)


@pytest.fixture
def no_facts(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_read(_conn: Any) -> Facts:
        raise AssertionError("a preview read the client's facts")

    monkeypatch.setattr(kpis, "load_facts", no_read)


def test_a_preview_computes_the_drafts_kpis_over_made_up_history(
    preview_api: TestClient,  # noqa: F811
    preview_state: dict[str, Any],  # noqa: F811
    no_facts: None,
) -> None:
    who = bearer(preview_token(**{"as": {"department": "management", "level": 1}}))
    out = preview_api.get("/app/kpis", headers=who)
    assert out.status_code == 200, out.text
    by_key = {k["key"]: k for k in out.json()}
    assert by_key["sites_launched"]["value"] > 0 and len(by_key["sites_launched"]["series"]) == 12
    assert by_key["open_sites"]["value"] == _open_cases(preview_state["draft"])  # S3-42: mock
    assert by_key["loi_to_launch"]["value"] > 0
    assert by_key["stage_days"]["stages"]


def test_a_preview_role_with_scope_own_sees_figures_about_its_cases(
    preview_api: TestClient,  # noqa: F811
    preview_state: dict[str, Any],  # noqa: F811
    no_facts: None,
) -> None:
    """Legal L1 (`own`) sees the mock cases its case list shows (S3-42)."""
    out = preview_api.get("/app/kpis", headers=bearer(preview_token())).json()
    by_key = {k["key"]: k["value"] for k in out}
    assert "stage_days" not in by_key
    view = preview.view_of(
        "pilot-local", preview.build("pilot-local", preview_state["draft"]), LEGAL_L1
    )
    seen = preview.seen_codes(view)
    cases = preview_api.get("/app/cases", headers=bearer(preview_token())).json()
    assert seen == {c["code"] for c in cases} and 0 < len(seen) < len(view.data.cases)
    assert by_key["open_sites"] == sum(c["status"] == "open" for c in cases)


def test_preview_history_is_the_same_for_the_same_draft_and_day() -> None:
    first, again = (
        preview.kpi_facts(preview.view_of("pilot-local", release(), BD_L1, NOW)) for _ in "12"
    )
    assert first == again


# --- the default pack ----------------------------------------------------------------------------


@pytest.mark.parametrize("template", ["matrix-retail", "qsr"])
def test_a_new_client_from_a_template_shows_the_default_pack_on_its_home_hero(
    template: str,
) -> None:
    """No configuration: the template's home hero names KPIs of its pack, and each computes to
    something. Overdue is in the pack but not on the hero: no template stage has `sla_days` yet,
    so it could only show 0; the hero's fourth tile is the user's own work."""
    wf = next(t.workflow for t in load_templates() if t.key == template)
    wf = migrate(copy.deepcopy(wf)).model_dump(mode="json", by_alias=True, exclude_unset=True)
    types = sorted(k["type"] for k in wf["kpis"])
    assert types == ["count", "duration", "open", "overdue", "stage_duration"]
    home = next(p for p in wf["apps"]["pages"] if p["key"] == "home")
    [strip] = home["regions"]["hero"]
    tiles = [t["kpi"] for t in strip["props"]["tiles"] if t["kind"] == "kpi"]
    assert [t["kind"] for t in strip["props"]["tiles"]] == ["kpi", "kpi", "kpi", "awaiting_me"]
    assert set(tiles) <= {k["key"] for k in wf["kpis"]}
    assert not {k["type"] for k in wf["kpis"] if k["key"] in tiles} & {"overdue"}
    row = release(workflow=wf)
    out = ui.visible_ui("Client", row, {"bd": 1})
    assert [p.key for p in out.pages][0] == "home"
    shown = kpis.visible(wf["kpis"], {"bd": 1}, tiles)
    values_ = kpis.compute(
        wf, shown, preview.kpi_facts(preview.view_of("pilot-local", row, BD_L1, NOW)), NOW
    )
    assert [v.key for v in values_] == tiles
    assert all(v.value > 0 for v in values_)


def test_a_preview_role_switches_views_as_the_draft_allows(
    preview_api: TestClient,  # noqa: F811
    preview_state: dict[str, Any],  # noqa: F811
    no_facts: None,
) -> None:
    """Under the draft's `switchable`, Legal L1's Mine is its own mock cases, Department adds
    those that reached Legal, All is every case; without it, only Mine."""
    who = bearer(preview_token())

    def opened(view: str) -> Any:
        return preview_api.get(f"/app/kpis?keys=open_sites{view}", headers=who)

    assert opened("&scope=client").status_code == 403
    preview_state["draft"] = {**preview_state["draft"], "kpi_scope": "switchable"}
    mine, dept, every = (opened(f"&scope={v}").json()[0] for v in ("mine", "department", "client"))
    assert mine["value"] < dept["value"] <= every["value"] == _open_cases(preview_state["draft"])
    assert dept["departments"] == ["Legal"]
