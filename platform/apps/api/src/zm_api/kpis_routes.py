"""`GET /app/kpis` (S3-41): the HTTP side of `zm_api.kpis`."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, date, datetime, tzinfo
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Query
from pydantic import BaseModel, ConfigDict

from zm_api import cases, kpis, preview, releases, scope, tasks
from zm_api.context import ClientContext, ClientCtx, Preview, Viewer, client_router
from zm_api.errors import FieldError, Forbidden, NotFound, UnprocessableContent

routes = client_router()
TZ = "Asia/Kolkata"
"""The pilot's clients' time zone: months and weeks start at its midnight. shortcut: a client
setting once a client works elsewhere."""


class _Model(BaseModel):
    model_config = ConfigDict(use_attribute_docstrings=True)


class KpiPoint(_Model):
    period: date
    """The first day of the month, or the Monday of the week, in the request's `tz`."""
    value: float


class KpiStageValue(_Model):
    stage: str
    name: str
    value: float
    """Days a run of the stage took (the KPI's `stat`); 0 when none ended in the range."""


class KpiValue(_Model):
    key: str
    label: str
    type: Literal["duration", "count", "open", "overdue", "stage_duration"]
    unit: Literal["count", "days"]
    value: float
    """Over the range: cases (`count`), or days (`duration`, `stage_duration`, rounded to 0.1);
    for `open` and `overdue`, how many are now."""
    previous: float | None
    """The same over the period before, of the same length: the months (or weeks) before the
    range, the last of them only as far as now is into the current one, so a partial month is
    compared with the same part of a month (for `open` and `overdue`: at that point). Null unless
    the KPI compares (`compare: previous_period`)."""
    series: list[KpiPoint]
    """One point per month or week of the range, oldest first, 0 where nothing happened; empty
    unless the KPI has `per`. The last point is the current, partial, month or week."""
    stages: list[KpiStageValue] = []
    """`stage_duration`: the value per stage, in flow order."""
    scope: Literal["mine", "department", "client"] = "mine"
    """Whose cases it is counted over: those the user may see (their case list's), those that
    reached one of their departments (`departments`), or every case of the client. A tile wider
    than `mine` says so ("All sites", "Legal sites")."""
    scopes: list[Literal["mine", "department", "client"]] = ["mine"]
    """The views the user may ask for (`?scope=`): the client's `kpi_scope` (`switchable`: all
    three), or the KPI's own `scope` alone."""
    departments: list[str] = []
    """`department` view: the names of the user's departments it is counted over."""


def _now() -> datetime:
    return datetime.now(UTC)


def _zone(name: str) -> tzinfo:
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):  # ZoneInfoNotFoundError is a KeyError
        pass
    error = FieldError(path="/tz", message="an IANA time zone, e.g. Asia/Kolkata")
    raise UnprocessableContent(f"Unknown time zone '{name}'", errors=[error])


async def _mine(ctx: ClientContext, uid: UUID, levels: Mapping[str, int]) -> frozenset[str] | None:
    """The codes of the cases the user's scope admits (S3-D4), as their case list reads them;
    None for `all`."""
    async with ctx.db.connect() as conn:
        sc, _ = await scope.user_scope(conn, uid, levels)
    if sc == "all":
        return None
    inbox = await tasks.list_tasks(ctx, uid, "mine")
    who = await cases.viewer(ctx, uid, levels, inbox)
    return None if who.scope == "all" else who.seen


def _names(workflow: Mapping[str, Any], levels: Mapping[str, int]) -> list[str]:
    org = workflow.get("org", {}).get("departments", [])
    return [d["name"] for d in org if d["key"] in levels]


def _asked(workflow: Mapping[str, Any], asked: kpis.View | None) -> kpis.View:
    """The view asked for, if the client's `kpi_scope` allows it (403 otherwise); its default
    when none is."""
    allowed = kpis.views(workflow)
    if asked is None:
        return allowed[0]
    if asked not in allowed:
        raise Forbidden(f"KPIs here are counted over {' or '.join(allowed)} cases, not {asked}")
    return asked


def _answer(found: Sequence[kpis.Value], names: list[str]) -> list[KpiValue]:
    out = [KpiValue.model_validate(v, from_attributes=True) for v in found]
    for v in out:
        if v.scope == "department":
            v.departments = names
    return out


async def _cuts(
    views: set[kpis.View],
    mine: Callable[[], Awaitable[frozenset[str] | None]],
    workflow: Mapping[str, Any],
    facts: kpis.Facts,
    levels: Mapping[str, int],
) -> dict[kpis.View, frozenset[str] | None]:
    """The codes of each view the answer needs (None: every case). Department: the cases that
    reached one of the user's departments, and their own."""
    out: dict[kpis.View, frozenset[str] | None] = {"client": None}
    if views & {"mine", "department"}:
        out["mine"] = await mine()
    if "department" in views:
        own = out["mine"] or frozenset()
        out["department"] = own | kpis.reached(workflow, facts, levels.keys())
    return out


def _needed(
    workflow: Mapping[str, Any], shown: Sequence[Mapping[str, Any]], asked: kpis.View
) -> set[kpis.View]:
    found: set[kpis.View] = set()
    for k in shown:
        mine = kpis.choices(workflow, k)
        found.add(asked if asked in mine else mine[0])
    return found


@routes.get("/kpis")
async def get_kpis(
    ctx: ClientCtx,
    uid: Viewer,
    keys: Annotated[str | None, Query(description="Comma-separated KPI keys; none: all.")] = None,
    range_: Annotated[str, Query(alias="range", pattern=r"^[1-9][0-9]?[mw]$")] = "12m",
    tz: Annotated[str, Query(max_length=64, description="IANA time zone of the months.")] = TZ,
    scope_: Annotated[
        kpis.View | None,
        Query(alias="scope", description="mine, department or client; none: the client's default."),
    ] = None,
) -> list[KpiValue]:
    """The active release's KPIs the user may see (each KPI's `visible_to`; without one, every
    user), those named in `keys` only when given, over `range`: `12m` is this month and the 11
    before, `8w` this week and the 7 before, months and weeks in `tz` (the client's,
    Asia/Kolkata). Over whose cases (`scope`) is what the client's `kpi_scope` allows, 403
    otherwise: `viewer` (the default), `mine` only, the cases the user's scope admits (S3-D4), as
    their case list; `client`, every case only; `switchable`, any of `mine` (the default),
    `department` (the cases that reached one of the user's departments) and `client`. A KPI's own
    `scope` pins it. Counts and durations only, from the client's stage history, read at most
    once per 5 minutes per client and cut to the user on every request: nothing of one user's is
    kept. Under a preview token (S2-08): the draft's KPIs over the mock cases' history (S3-42),
    cut to the persona as its case list is."""
    zone = _zone(tz)
    wanted = [k for k in keys.split(",") if k] if keys is not None else None
    now = _now()
    if isinstance(uid, Preview):
        view = await preview.open_view(ctx, uid, now)
        wf, levels = view.workflow, view.levels
        asked = _asked(wf, scope_)
        shown = kpis.visible(wf.get("kpis", []), levels, wanted)
        made_up = preview.kpi_facts(view)
        restricted = uid.initiator or scope.scope_of(wf, levels, admin=False) != "all"

        async def preview_mine() -> frozenset[str] | None:
            return preview.seen_codes(view) if restricted else None

        cuts = await _cuts(_needed(wf, shown, asked), preview_mine, wf, made_up, levels)
        found = kpis.answer(wf, shown, made_up, cuts, asked, now, range_, zone)
        return _answer(found, _names(wf, levels))
    async with ctx.db.connect() as conn:
        me = await tasks.person(conn, uid)
        release = await releases.active_release(conn)
    if release is None:
        raise NotFound("Nothing has been published yet")
    wf = release.workflow
    asked = _asked(wf, scope_)
    shown = kpis.visible(wf.get("kpis", []), me.levels, wanted)
    if not shown:
        return []

    async def load() -> kpis.Facts:
        async with ctx.db.connect() as conn:
            return await kpis.load_facts(conn)

    # the client's facts, unscoped, are all that is kept: each user's cut is made here
    every = await kpis.facts(ctx.client.slug, load)

    async def live_mine() -> frozenset[str] | None:
        return await _mine(ctx, uid, me.levels)

    cuts = await _cuts(_needed(wf, shown, asked), live_mine, wf, every, me.levels)
    found = kpis.answer(wf, shown, every, cuts, asked, now, range_, zone)
    return _answer(found, _names(wf, me.levels))
