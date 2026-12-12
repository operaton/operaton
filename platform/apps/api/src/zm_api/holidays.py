"""Holidays (issue 257): the days nobody works, which `count: working` SLAs skip
(`zm_worker.working_days`). Data, not config: the client admin keeps them on the Holidays page,
with no publish, as they change every year. A holiday is company-wide, or, only for a client that
set regions (`org.regions`, issue 256), one region's.
"""

from datetime import date as Date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import text

from zm_api import releases
from zm_api.context import ClientCtx, client_context
from zm_api.errors import FieldError, FormInvalid, NotFound
from zm_api.people import client_admin


class HolidayRegion(BaseModel):
    key: str
    name: str


class HolidayOut(BaseModel):
    id: int
    date: Date
    name: str
    region: str | None


class HolidaysOut(BaseModel):
    holidays: list[HolidayOut]
    """In date order."""
    regions: list[HolidayRegion]
    """The active release's regions: none, and the page has no region column."""
    timezone: str
    """The client's timezone (`org.calendar`), the one deadlines are counted in."""


class HolidayIn(BaseModel):
    date: Date
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    region: str | None = Field(default=None)
    """A region key; null: company-wide."""


async def _calendar(ctx: ClientCtx) -> tuple[list[HolidayRegion], str]:
    async with ctx.db.connect() as conn:
        release = await releases.active_release(conn)
    org: dict[str, Any] = release.workflow.get("org", {}) if release else {}
    regions = [HolidayRegion(key=r["key"], name=r["name"]) for r in org.get("regions", [])]
    return regions, (org.get("calendar") or {}).get("timezone", "Asia/Kolkata")


routes = APIRouter(
    prefix="/app/admin", tags=["app"], dependencies=[Depends(client_context), Depends(client_admin)]
)


@routes.get("/holidays")
async def get_holidays(ctx: ClientCtx) -> HolidaysOut:
    regions, timezone = await _calendar(ctx)
    async with ctx.db.connect() as conn:
        rows = await conn.execute(
            text(
                "select id, date, name, region from app.holidays order by date, region nulls first"
            )
        )
        found = [HolidayOut(**r._mapping) for r in rows]
    return HolidaysOut(holidays=found, regions=regions, timezone=timezone)


@routes.post("/holidays", status_code=201)
async def add_holiday(body: HolidayIn, ctx: ClientCtx) -> HolidayOut:
    """Add a holiday; a working-day deadline already set keeps its date."""
    regions, _ = await _calendar(ctx)
    if body.region is not None and body.region not in {r.key for r in regions}:
        raise FormInvalid([FieldError(path="/region", message="Not one of the client's regions")])
    async with ctx.db.begin() as conn:
        row = (
            await conn.execute(
                text(
                    "insert into app.holidays (date, name, region) values (:d, :n, :r)"
                    " on conflict do nothing returning id, date, name, region"
                ),
                {"d": body.date, "n": body.name, "r": body.region},
            )
        ).one_or_none()
    if row is None:
        message = "There is already a holiday that day" + (" in that region" if body.region else "")
        raise FormInvalid([FieldError(path="/date", message=message)])
    return HolidayOut(**row._mapping)


@routes.delete("/holidays/{holiday_id}", status_code=204)
async def delete_holiday(holiday_id: int, ctx: ClientCtx) -> Response:
    async with ctx.db.begin() as conn:
        gone = await conn.execute(text("delete from app.holidays where id = :i"), {"i": holiday_id})
    if not gone.rowcount:
        raise NotFound("No such holiday")
    return Response(status_code=204)


__all__ = ["routes"]
