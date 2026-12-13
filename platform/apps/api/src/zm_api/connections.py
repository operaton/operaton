"""Connector steps (#245): the client's connections, and what a step's run leaves on its case.

An `http_post` step names a *connection* (`erp`); a platform owner sets its URL and secret in the
console (`app.connections`, sealed with `zm_api.secrets`). The worker runs the steps
(`zm_worker.connectors`); a client admin can do a failed one by hand (`attention`). Either way the
values are saved first, as a submission whose `operaton_task_id` is the external task's id (one
per run, so a run repeated after a crash finds it), then the engine gets the few a rule reads (D5).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from cryptography.fernet import InvalidToken
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from zm_api import secrets, tasks
from zm_api.context import ClientContext, owner_router
from zm_api.drafts import OwnedClient
from zm_api.errors import NotFound, UnprocessableContent
from zm_schema import connectors
from zm_schema.blocks import steps_in

DONE, REFUSED, BY_HAND = "done", "refused", "by_hand"
"""A connector submission's outcome: it ran; the other side refused the data (its comment says
why); a person did it instead."""


def integration_of(
    workflow: Mapping[str, Any], flow_key: str, step_id: str
) -> dict[str, Any] | None:
    """The `integration` of the step in the flow's stages (sub-flow stages included)."""
    flow = tasks._flow(workflow, flow_key)
    for stage in flow["stages"] if flow else []:
        for item in steps_in(stage["tasks"]):
            if item.get("id") == step_id and "integration" in item:
                return dict(item["integration"])
    return None


@dataclass(frozen=True)
class Run:
    """What a run of the step already left, by its external task."""

    values: dict[str, Any]
    outcome: str | None
    comment: str | None


async def run_of(conn: AsyncConnection, task_id: str) -> Run | None:
    row = (
        await conn.execute(
            text(
                'select "values", outcome, comment from app.submissions'
                " where operaton_task_id = :t and status = 'committed'"
            ),
            {"t": task_id},
        )
    ).one_or_none()
    return None if row is None else Run(*row)


async def save_run(
    ctx: ClientContext,
    case: tasks.Case,
    step_id: str,
    integration: Mapping[str, Any],
    task_id: str,
    by: UUID,
    run: Run,
) -> dict[str, Any]:
    """Save the run (once per external task: an earlier one stays) and return the values the
    engine gets."""
    async with ctx.db.begin() as conn:
        saved = await tasks.save_step(
            conn,
            case,
            key=step_id,
            source=task_id,
            form_key=f"integration:{integration['connector']}",
            values=run.values,
            by=by,
            outcome=run.outcome,
            comment=run.comment,
        )
        if saved is None:
            run = await run_of(conn, task_id) or run
        return await tasks.step_routing(conn, case, step_id, run.values)


# --- the owner console ---------------------------------------------------------------------------


def url_problem(url: str) -> str | None:
    """Why the URL can't be a connection's: only https to a named host, no password in it. The
    worker checks where the name leads each time it sends (`zm_worker.connectors`)."""
    try:
        at = urlsplit(url)
        host, _ = at.hostname, at.port
    except ValueError:
        return "That isn't a URL"
    if at.scheme != "https" or not host or "." not in host:
        return "The URL must start with https:// and name a host"
    if at.username or at.password:
        return "Put the secret in the secret field, not in the URL"
    return None


class ConnectionOut(BaseModel):
    key: str
    used_by: list[str]
    """The steps that use it, of the draft or the live release."""
    host: str | None
    """Where it sends; null: not set up (or it no longer opens with the encryption keys: set it
    again), so its steps wait under Needs attention."""
    secret_kind: Literal["hmac", "bearer"] | None
    set_at: datetime | None


class ConnectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: Annotated[str, StringConstraints(max_length=2000)]
    kind: Literal["hmac", "bearer"]
    """`hmac`: `X-Zm-Signature: sha256=<HMAC-SHA256 of "<X-Zm-Timestamp>.<X-Zm-Delivery>.<body>",
    hex>`, as the events we receive are signed; `bearer`: `Authorization: Bearer <secret>`."""
    secret: Annotated[str, StringConstraints(min_length=16, max_length=2000)]
    """Never returned: the API keeps it sealed."""


async def load(conn: AsyncConnection, key: str) -> dict[str, Any] | None:
    """The connection's `{url, kind, secret}`; None when it isn't set up, or no longer opens."""
    box = (
        await conn.execute(text("select sealed from app.connections where key = :k"), {"k": key})
    ).scalar_one_or_none()
    try:
        return None if box is None else secrets.unseal(bytes(box))
    except InvalidToken:
        return None


async def _named(conn: AsyncConnection) -> dict[str, list[str]]:
    """The connections the draft and the live release name, with their steps."""
    rows = await conn.execute(
        text(
            "select workflow from app.drafts where id = 1 union all"
            " select workflow from app.releases where active"
        )
    )
    out: dict[str, list[str]] = {}
    for workflow in rows.scalars():
        for key, steps in connectors.connections(workflow).items():
            out[key] = sorted({*out.get(key, []), *steps})
    return out


async def listed(conn: AsyncConnection) -> list[ConnectionOut]:
    named = await _named(conn)
    rows = await conn.execute(text("select key, updated_at from app.connections"))
    at = {r.key: r.updated_at for r in rows}
    found = {k: await load(conn, k) if k in at else None for k in named}
    return [
        ConnectionOut(
            key=k,
            used_by=steps,
            host=urlsplit(c["url"]).hostname if (c := found[k]) else None,
            secret_kind=c["kind"] if c else None,
            set_at=at[k] if c else None,
        )
        for k, steps in sorted(named.items())
    ]


owner_routes = owner_router()
PATH = "/clients/{client_id}/connections"


@owner_routes.get(PATH)
async def list_connections(client_id: UUID, ctx: OwnedClient) -> list[ConnectionOut]:
    """The endpoints the client's connector steps name, and whether each is set up."""
    async with ctx.db.connect() as conn:
        return await listed(conn)


@owner_routes.put(PATH + "/{key}", status_code=204)
async def put_connection(client_id: UUID, key: str, body: ConnectionIn, ctx: OwnedClient) -> None:
    """Set (or replace) where the connection sends and its secret."""
    if problem := url_problem(body.url):
        raise UnprocessableContent(problem)
    async with ctx.db.begin() as conn:
        if key not in await _named(conn):
            raise NotFound("No step of this client uses that connection")
        await conn.execute(
            text(
                "insert into app.connections (key, sealed) values (:k, :s) on conflict (key)"
                " do update set sealed = excluded.sealed, updated_at = now()"
            ),
            {"k": key, "s": secrets.seal(body.model_dump())},
        )
