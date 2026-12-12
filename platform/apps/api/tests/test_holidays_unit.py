"""The Holidays page's API (issue 257), on a stand-in database: no engine, no Postgres."""

import asyncio
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from zm_api import holidays, releases
from zm_api.errors import FormInvalid, NotFound


class Db:
    """`app.holidays`, with its unique (date, region)."""

    def __init__(self) -> None:
        self.rows: dict[int, dict[str, Any]] = {}

    def connect(self) -> "Db":
        return self

    begin = connect

    async def __aenter__(self) -> "Db":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def execute(self, query: Any, params: dict[str, Any] | None = None) -> Any:
        sql, p = str(query), params or {}
        if sql.startswith("select"):
            ordered = sorted(self.rows.values(), key=lambda r: (r["date"], r["region"] or ""))
            return [SimpleNamespace(_mapping=r) for r in ordered]
        if sql.startswith("insert"):
            taken = any(r["date"] == p["d"] and r["region"] == p["r"] for r in self.rows.values())
            row = None
            if not taken:
                row = {"id": len(self.rows) + 1, "date": p["d"], "name": p["n"], "region": p["r"]}
                self.rows[row["id"]] = row
            return SimpleNamespace(
                one_or_none=lambda: SimpleNamespace(_mapping=row) if row else None
            )
        gone = self.rows.pop(p["i"], None)
        return SimpleNamespace(rowcount=1 if gone else 0)


def ctx_with(org: dict[str, Any] | None, monkeypatch: pytest.MonkeyPatch) -> Any:
    async def active(conn: Any) -> Any:
        return None if org is None else SimpleNamespace(workflow={"org": org})

    monkeypatch.setattr(releases, "active_release", active)
    return SimpleNamespace(db=Db())


def test_a_client_without_regions_gets_no_region_column(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = ctx_with({"departments": []}, monkeypatch)
    day = holidays.HolidayIn(date=date(2026, 11, 8), name=" Diwali ")
    added = asyncio.run(holidays.add_holiday(day, ctx))
    assert (added.name, added.region) == ("Diwali", None)
    got = asyncio.run(holidays.get_holidays(ctx))
    assert got.regions == [] and got.timezone == "Asia/Kolkata"
    assert [h.name for h in got.holidays] == ["Diwali"]
    with pytest.raises(FormInvalid) as again:  # the same day twice
        asyncio.run(holidays.add_holiday(day, ctx))
    assert again.value.errors[0].path == "/date"
    asyncio.run(holidays.delete_holiday(added.id, ctx))
    assert asyncio.run(holidays.get_holidays(ctx)).holidays == []
    with pytest.raises(NotFound):
        asyncio.run(holidays.delete_holiday(added.id, ctx))
    regional = holidays.HolidayIn(date=date(2026, 11, 1), name="Rajyotsava", region="ka")
    with pytest.raises(FormInvalid):  # no regions: no regional holiday
        asyncio.run(holidays.add_holiday(regional, ctx))


def test_regions_and_the_timezone_come_from_the_release(monkeypatch: pytest.MonkeyPatch) -> None:
    org = {
        "regions": [{"key": "ka", "name": "Karnataka"}],
        "calendar": {"timezone": "Asia/Dubai", "weekly_off": ["fri"]},
    }
    ctx = ctx_with(org, monkeypatch)
    regional = holidays.HolidayIn(date=date(2026, 11, 1), name="Rajyotsava", region="ka")
    assert asyncio.run(holidays.add_holiday(regional, ctx)).region == "ka"
    # the same day company-wide is another holiday
    asyncio.run(holidays.add_holiday(regional.model_copy(update={"region": None}), ctx))
    got = asyncio.run(holidays.get_holidays(ctx))
    assert [r.key for r in got.regions] == ["ka"] and got.timezone == "Asia/Dubai"
    assert len(got.holidays) == 2


def test_nothing_published_yet_is_the_default_calendar(monkeypatch: pytest.MonkeyPatch) -> None:
    got = asyncio.run(holidays.get_holidays(ctx_with(None, monkeypatch)))
    assert got.regions == [] and got.timezone == "Asia/Kolkata"
