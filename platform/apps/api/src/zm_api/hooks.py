"""Events from outside (issue 244): another system tells a client's case that something happened.

`POST /hooks/{client}/{event}` takes a JSON delivery for one of the active release's `events`.
It is authenticated by the event's own secret, which a platform owner sets in the console
(`app.event_secrets`, sealed with `zm_api.secrets`): `X-Zm-Signature: sha256=<hex>`, an
HMAC-SHA256 of `<X-Zm-Timestamp>.<X-Zm-Delivery>.<raw body>` with a Unix timestamp no more than
five minutes off (so a captured delivery can't be replayed, nor sent again under a new id), or,
for a sender that can't sign, `Authorization: Bearer <secret>`, which can't stop a replay. No such
client: 404. No such event, no secret, or a bad signature: 401, nothing stored.

A delivery is stored once in `app.events_inbox` by its delivery id (`X-Zm-Delivery`, else the
body's SHA-256): the same one again is ignored (200 `duplicate`). Its values (`sets`) are checked
against their fields' types first (422, nothing stored). Then, for the case its `case_code_from`
names, they are saved as a submission of the client's system user (issue 246) with the source
`event:<key>` and the delivery id, and the message `zm_<key>` is correlated by the case code (the
business key of the case's every instance) to whatever waits for it, with only the values a rule
reads (D5, the release's `routing_vars["event:<key>"]`). Waits for it in a for-each's items all
take the one delivery. Nothing waiting (the case is past the wait or not yet at it, on hold, or
there is no such case): the submission goes again, and the delivery is kept as `unmatched` for the
console, where an owner can deliver it again. The engine unreachable: 503 and nothing kept but the
values (the outcome is unknown), so the sender retries.

"Mark received" (`POST /app/cases/{code}/events/{key}`) is the same by hand: someone of the
department of a stage that waits for the event saves the values they enter as their submission and
correlates the same message; 409 when nothing waits.
"""

import hashlib
import hmac
import json
import time
from collections.abc import Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Any, Literal
from uuid import UUID, uuid4

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, JsonValue, StringConstraints
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection

from zm_api import releases, secrets, tasks
from zm_api.context import ClientContext, owner_router
from zm_api.drafts import OwnedClient
from zm_api.errors import (
    Conflict,
    FieldError,
    Forbidden,
    FormInvalid,
    NotFound,
    ServiceUnavailable,
    TooManyRequests,
    Unauthorized,
    UnprocessableContent,
)
from zm_api.operaton import OperatonError
from zm_compiler import event_message
from zm_compiler.forms import field_schema
from zm_schema.blocks import steps_in
from zm_schema.forms import submission_errors
from zm_schema.models import FieldDef

if TYPE_CHECKING:  # auth imports brand → files → cases → hooks: a runtime import would be circular
    from zm_api.auth import RateLimit

MAX_BYTES = 64 * 1024
SIGNATURE = "x-zm-signature"
DELIVERY = "x-zm-delivery"
TIMESTAMP = "x-zm-timestamp"
SKEW = 300
"""Seconds a signed delivery's timestamp may be off from now."""
RATE = (120, 60.0)
"""Deliveries a client takes a minute from one address, all events together."""
NOTHING_WAITS = "Nothing of the case waits for this event now"
HELD = "The case is on hold"

_MISSING = object()


# --- pure ----------------------------------------------------------------------------------------


def path_value(payload: Any, path: str) -> Any:
    """The value at a dot path (`data.signed_on`, a number picks a list item); `_MISSING` if
    there is none."""
    here = payload
    for part in path.split("."):
        if isinstance(here, dict) and part in here:
            here = here[part]
        elif isinstance(here, list) and part.isdigit() and int(part) < len(here):
            here = here[int(part)]
        else:
            return _MISSING
    return here


def event_def(workflow: Mapping[str, Any], key: str) -> dict[str, Any] | None:
    return next((e for e in workflow.get("events", []) if e["key"] == key), None)


def check_values(
    workflow: Mapping[str, Any], event: Mapping[str, Any], values: Mapping[str, Any]
) -> dict[str, Any]:
    """Only the event's fields, each as its field's type allows (422 otherwise)."""
    return check_fields(workflow, [s["field"] for s in event.get("sets", [])], values)


def check_fields(
    workflow: Mapping[str, Any], keys: list[str], values: Mapping[str, Any], required: bool = False
) -> dict[str, Any]:
    """Only those fields, each as its type allows; with `required`, every one of them."""
    defs = workflow.get("fields", {})
    extra = sorted(set(values) - set(keys))
    props = {k: field_schema(k, FieldDef.model_validate(defs[k])) for k in keys if k in defs}
    schema = {"type": "object", "properties": {k: v for k, v in props.items() if v is not None}}
    schema["required"] = keys if required else []
    errors = [FieldError(path=f"/{k}", message="Not a field of this step") for k in extra]
    errors += [FieldError(**e) for e in submission_errors(schema, dict(values))]
    if errors:
        raise FormInvalid(sorted(errors, key=lambda e: e.path))
    return {k: values[k] for k in keys if k in values}


def mapped(event: Mapping[str, Any], payload: Any) -> dict[str, Any]:
    """The values the event's `sets` find in the payload; a path that isn't there sets nothing."""
    out: dict[str, Any] = {}
    for s in event.get("sets", []):
        found = path_value(payload, s["from"])
        if found is not _MISSING:
            out[s["field"]] = found
    return out


def signed_content(timestamp: str, delivery: str, body: bytes) -> bytes:
    """What an hmac sender signs: `<timestamp>.<delivery id>.<body>` (the id may be empty)."""
    return f"{timestamp}.{delivery}.".encode() + body


def authentic(
    sealed: Mapping[str, Any], body: bytes, headers: Mapping[str, str], now: float | None = None
) -> bool:
    """The event's secret signed the timestamp, the delivery id and the body, the timestamp
    within `SKEW` of now (hmac), or is the bearer token (bearer)."""
    secret = str(sealed.get("secret", ""))
    if not secret:
        return False
    if sealed.get("kind") == "bearer":
        scheme, _, token = headers.get("authorization", "").partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(token.encode(), secret.encode())
    stamp = headers.get(TIMESTAMP, "")
    if not stamp.isdigit() or abs(int(stamp) - (time.time() if now is None else now)) > SKEW:
        return False
    content = signed_content(stamp, headers.get(DELIVERY, ""), body)
    given = headers.get(SIGNATURE, "").removeprefix("sha256=").lower()
    want = hmac.new(secret.encode(), content, hashlib.sha256).hexdigest()
    return hmac.compare_digest(given.encode(), want.encode())


def wait_departments(workflow: Mapping[str, Any], flow_key: str, event_key: str) -> set[str]:
    """The departments of the flow's stages that wait for the event."""
    flow = tasks._flow(workflow, flow_key) or {"stages": []}
    return {
        s["department"]
        for s in flow["stages"]
        if any((i.get("wait") or {}).get("event") == event_key for i in steps_in(s["tasks"]))
    }


# --- the database --------------------------------------------------------------------------------


async def _sealed(conn: AsyncConnection, key: str) -> dict[str, Any] | None:
    """The event's secret; None when there is none, or it no longer opens (a dropped key)."""
    box = (
        await conn.execute(
            text("select sealed from app.event_secrets where event_key = :k"), {"k": key}
        )
    ).scalar_one_or_none()
    try:
        return None if box is None else secrets.unseal(bytes(box))
    except InvalidToken:
        return None


async def _system_user(conn: AsyncConnection) -> UUID:
    found = (
        await conn.execute(text("select id from app.users where is_system"))
    ).scalar_one_or_none()
    if found is None:
        raise ServiceUnavailable("This workspace has no system user yet")
    return found


async def _held(conn: AsyncConnection, case_id: UUID) -> bool:
    """The case's last hold or resume (issue 220) was a hold."""
    last = (
        await conn.execute(
            text(
                "select action from app.case_controls where case_id = :c"
                " and action in ('hold', 'resume') order by at desc, id desc limit 1"
            ),
            {"c": case_id},
        )
    ).scalar_one_or_none()
    return last == "hold"


async def _case_workflow(conn: AsyncConnection, case: tasks.Case) -> dict[str, Any]:
    return (
        await conn.execute(
            text("select workflow from app.releases where version = :v"),
            {"v": case.release_version},
        )
    ).scalar_one()


async def deliver(
    ctx: ClientContext,
    case: tasks.Case,
    event_key: str,
    values: Mapping[str, Any],
    by: UUID,
    source: str,
) -> UUID | None:
    """Save `values` as `by`'s submission for the event, then correlate its message to the case.
    The submission id, or None when nothing waited (the submission is gone again)."""
    key = f"event:{event_key}"
    async with ctx.db.begin() as conn:
        submission = await tasks.save_step(
            conn, case, key=key, source=source, form_key=key, values=values, by=by
        )
        engine = await tasks.step_routing(conn, case, key, values)
    try:
        took = await ctx.operaton.correlate_all(event_message(event_key), case.code, engine)
    except OperatonError as e:
        if e.upstream_status is None or e.upstream_status >= 500:
            # unknown whether it took it: the values stay, the sender (or person) tries again
            raise ServiceUnavailable("The process engine is unavailable; try again") from None
        took = 0  # it refused the message
    if took:
        return submission
    async with ctx.db.begin() as conn:  # its values go with it
        await conn.execute(text("delete from app.submissions where id = :s"), {"s": submission})
    return None


# --- the webhook ---------------------------------------------------------------------------------


class HookOut(BaseModel):
    status: Literal["matched", "unmatched", "duplicate"]
    """`unmatched`: kept for review; nothing of the case waited for it (or there is no case)."""


hook_routes = APIRouter(prefix="/hooks", tags=["hooks"])


async def _read(request: Request) -> bytes:
    """The body, refused (422) once it passes `MAX_BYTES`: never buffered whole first, so a
    chunked delivery with no Content-Length can't fill the memory."""
    length = request.headers.get("content-length")
    if length is not None and (not length.isdigit() or int(length) > MAX_BYTES):
        raise UnprocessableContent("The delivery is too large")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BYTES:
            raise UnprocessableContent("The delivery is too large")
    return bytes(body)


async def settle(
    ctx: ClientContext, row: int, event_key: str, values: Mapping[str, Any], code: str | None
) -> Literal["matched", "unmatched"]:
    """Deliver inbox row `row`'s values to its case, and record how it went on the row."""
    async with ctx.db.connect() as conn:
        case = (await tasks._cases_by_code(conn, [code])).get(code) if code else None
        held = case is not None and await _held(conn, case.id)
        workflow = await _case_workflow(conn, case) if case is not None else {}
    took, reason = None, "No case has that code"
    if case is not None and held:
        reason = HELD  # its instances are suspended: nothing of it waits until it resumes
    elif case is not None:
        ev = event_def(workflow, event_key)  # the case's own release, which may be older
        try:
            fit = check_values(workflow, ev, values) if ev is not None else None
        except FormInvalid:
            fit = None
        reason = "The case's release doesn't take these values"
        if fit is not None:
            async with ctx.db.connect() as conn:
                system = await _system_user(conn)
            source = f"event:{event_key}:{row}:{uuid4().hex[:8]}"
            took = await deliver(ctx, case, event_key, fit, system, source)
            reason = None if took else NOTHING_WAITS
    async with ctx.db.begin() as conn:
        await conn.execute(
            text(
                "update app.events_inbox set status = :s, reason = :r, case_id = :c,"
                " submission_id = :sub where id = :id"
            ),
            {
                "s": "matched" if took else "unmatched",
                "r": reason,
                "c": case.id if case else None,
                "sub": took,
                "id": row,
            },
        )
    return "matched" if took else "unmatched"


@hook_routes.post(
    "/{client}/{event}",
    status_code=202,
    responses={200: {"model": HookOut, "description": "The same delivery again: ignored"}},
)
async def receive(client: str, event: str, request: Request, response: Response) -> HookOut:
    """A delivery of an event from another system (issue 244). Authenticated by the event's
    secret: `X-Zm-Signature: sha256=<HMAC-SHA256 of "<X-Zm-Timestamp>.<X-Zm-Delivery>.<body>",
    hex>` with a Unix `X-Zm-Timestamp` within five minutes, or `Authorization: Bearer <secret>`.
    `X-Zm-Delivery` names the delivery (else the body's SHA-256): sent again, it is ignored. 503:
    the engine was unavailable, send it again."""
    ctx = await request.app.state.resolver.resolve(client)
    if ctx is None:
        raise NotFound("No such client")
    limit: RateLimit = request.app.state.hook_limit
    if not limit.allow(f"{ctx.client.slug} {request.client.host if request.client else '-'}"):
        raise TooManyRequests(retry_after=60)
    body = await _read(request)
    async with ctx.db.connect() as conn:
        sealed = await _sealed(conn, event)
        release = await releases.active_release(conn) if sealed is not None else None
    ev = event_def(release.workflow, event) if release is not None else None
    if sealed is None or ev is None or not authentic(sealed, body, request.headers):
        raise Unauthorized("The signature doesn't match")  # also no such event: nothing to probe
    try:
        payload = json.loads(body)
    except ValueError:
        raise UnprocessableContent("The delivery is not JSON") from None
    values = check_values(release.workflow, ev, mapped(ev, payload))
    code = path_value(payload, ev["case_code_from"])
    code = code if isinstance(code, str) else None
    delivery = (request.headers.get(DELIVERY) or "").strip()[:200]
    delivery = delivery or hashlib.sha256(body).hexdigest()
    async with ctx.db.begin() as conn:
        row = (
            await conn.execute(
                text(
                    "insert into app.events_inbox (event_key, delivery_id, case_code, payload)"
                    " values (:k, :d, :c, :p) on conflict (event_key, delivery_id) do nothing"
                    " returning id"
                ).bindparams(bindparam("p", type_=JSONB)),
                {"k": event, "d": delivery, "c": code, "p": payload},
            )
        ).scalar_one_or_none()
    if row is None:
        response.status_code = 200
        return HookOut(status="duplicate")
    try:
        return HookOut(status=await settle(ctx, row, event, values, code))
    except Exception:  # not settled: forget it, so the sender's retry isn't a duplicate
        async with ctx.db.begin() as conn:
            await conn.execute(text("delete from app.events_inbox where id = :id"), {"id": row})
        raise


# --- "Mark received" -----------------------------------------------------------------------------


class ReceivedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, JsonValue] = {}
    """The event's fields (its `sets`), as their types allow."""


class ReceivedOut(BaseModel):
    code: str
    event: str


async def mark_received(
    ctx: ClientContext, user_id: UUID, code: str, event_key: str, body: ReceivedIn
) -> ReceivedOut:
    """404 outside the user's scope or for an event the case's flow doesn't wait for; 403 unless
    the user is in the department of a stage that waits for it (or a client admin); 409 when
    nothing waits for it now."""
    async with ctx.db.connect() as conn:
        case = (await tasks._cases_by_code(conn, [code])).get(code)
        if case is None:
            raise NotFound("No such case")
        me = await tasks.person(conn, user_id)
        workflow = (
            await conn.execute(
                text("select workflow from app.releases where version = :v"),
                {"v": case.release_version},
            )
        ).scalar_one()
        admin = (
            await conn.execute(
                text("select is_client_admin from app.users where id = :u"), {"u": user_id}
            )
        ).scalar_one_or_none()
    from zm_api import cases  # cases reads `receivable` from here

    if not await cases.visible(ctx, user_id, case, me.levels):
        raise NotFound("No such case")
    ev = event_def(workflow, event_key)
    departments = wait_departments(workflow, case.flow, event_key)
    if ev is None or not departments:
        raise NotFound("The case doesn't wait for that event")
    if not admin and not departments & set(me.levels):
        raise Forbidden("You can't mark this event received")
    values = check_values(workflow, ev, body.values)
    if not await deliver(ctx, case, event_key, values, user_id, f"event:{event_key}:{uuid4()}"):
        raise Conflict(NOTHING_WAITS)
    return ReceivedOut(code=code, event=event_key)


def field_input(defs: Mapping[str, Any], key: str) -> dict[str, Any]:
    """What a form needs to ask for a field's value: an event's, or a connector's by hand (#245)."""
    f = defs.get(key, {})
    return {
        "key": key,
        "label": f.get("label", key),
        "type": f.get("type", "text"),
        "options": [{"value": o["id"], "label": o["label"]} for o in f.get("options") or []],
    }


def receivable(
    workflow: Mapping[str, Any], flow_key: str, levels: Mapping[str, int], admin: bool
) -> list[dict[str, Any]]:
    """The events the user may mark received on a case of the flow, with their fields."""
    defs = workflow.get("fields", {})
    out = []
    for ev in workflow.get("events", []):
        departments = wait_departments(workflow, flow_key, ev["key"])
        if departments and (admin or departments & set(levels)):
            fields = [field_input(defs, s["field"]) for s in ev.get("sets", [])]
            out.append({"key": ev["key"], "label": ev["label"], "fields": fields})
    return out


# --- the owner console ---------------------------------------------------------------------------


class WebhookOut(BaseModel):
    key: str
    label: str
    path: str
    """The webhook's path on the API, e.g. `/hooks/acme/vendor_signed`."""
    secret_kind: Literal["hmac", "bearer"] | None
    """How deliveries authenticate; null: no secret yet (or it no longer opens with the
    encryption keys: set it again), so every delivery is refused."""
    secret_set_at: datetime | None


class SecretIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["hmac", "bearer"]
    secret: Annotated[str, StringConstraints(min_length=16, max_length=256)]
    """Never returned: the API keeps it sealed."""


class DeliveryOut(BaseModel):
    id: int
    event: str
    delivery_id: str
    case_code: str | None
    status: Literal["received", "matched", "unmatched"]
    reason: str | None
    received_at: datetime
    payload: JsonValue


owner_routes = owner_router()
EVENTS = "/clients/{client_id}/events"


@owner_routes.get(EVENTS)
async def list_events(client_id: UUID, ctx: OwnedClient) -> list[WebhookOut]:
    """The active release's events, each with its webhook path and whether its secret is set."""
    async with ctx.db.connect() as conn:
        release = await tasks._active(conn)
        rows = await conn.execute(
            text("select event_key, sealed, updated_at from app.event_secrets")
        )
        found = {r.event_key: r for r in rows}
    out = []
    for ev in release.workflow.get("events", []):
        row = found.get(ev["key"])
        try:
            kind = secrets.unseal(bytes(row.sealed))["kind"] if row else None
        except InvalidToken:  # sealed with a key since dropped: shown as unset, to set again
            kind, row = None, None
        out.append(
            WebhookOut(
                key=ev["key"],
                label=ev["label"],
                path=f"/hooks/{ctx.client.slug}/{ev['key']}",
                secret_kind=kind,
                secret_set_at=row.updated_at if row else None,
            )
        )
    return out


@owner_routes.put(EVENTS + "/{key}/secret", status_code=204)
async def put_secret(client_id: UUID, key: str, body: SecretIn, ctx: OwnedClient) -> None:
    """Set (or replace) the event's secret; the sender must use the new one from now on. An
    event's secret is kept by its key: a later release's event of the same key takes it too."""
    async with ctx.db.begin() as conn:
        release = await tasks._active(conn)
        if event_def(release.workflow, key) is None:
            raise NotFound("No such event in the live release")
        await conn.execute(
            text(
                "insert into app.event_secrets (event_key, sealed) values (:k, :s)"
                " on conflict (event_key) do update set sealed = excluded.sealed,"
                " updated_at = now()"
            ),
            {"k": key, "s": secrets.seal({"kind": body.kind, "secret": body.secret})},
        )


@owner_routes.get(EVENTS + "/deliveries")
async def list_deliveries(
    client_id: UUID,
    ctx: OwnedClient,
    status: Literal["unmatched", "all"] = "unmatched",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DeliveryOut]:
    """The newest deliveries, newest first: unmatched ones (to review), or all of them."""
    where = "" if status == "all" else "where status <> 'matched'"
    async with ctx.db.connect() as conn:
        rows = await conn.execute(
            text(
                "select id, event_key as event, delivery_id, case_code, status, reason,"
                f" received_at, payload from app.events_inbox {where}"
                " order by received_at desc, id desc limit :n"
            ),
            {"n": limit},
        )
        return [DeliveryOut(**r) for r in rows.mappings()]


@owner_routes.post(EVENTS + "/deliveries/{delivery}/deliver")
async def deliver_again(client_id: UUID, delivery: int, ctx: OwnedClient) -> HookOut:
    """Deliver an unmatched delivery again, from its stored payload: once its case resumed, or
    reached the wait (a sender that came early). 404: no such delivery, or its event is no
    longer in the live release; 409: it isn't unmatched (or is being delivered now)."""
    async with ctx.db.begin() as conn:  # claimed, so two clicks deliver it once
        row = (
            await conn.execute(
                text(
                    "update app.events_inbox set status = 'received' where id = :id"
                    " and status = 'unmatched' returning event_key, payload"
                ),
                {"id": delivery},
            )
        ).one_or_none()
        known = (
            row is not None
            or (
                await conn.execute(
                    text("select 1 from app.events_inbox where id = :id"), {"id": delivery}
                )
            ).scalar_one_or_none()
        )
        release = await tasks._active(conn)
    if not known:
        raise NotFound("No such delivery")
    if row is None:
        raise Conflict("Only an unmatched delivery is delivered again")
    try:
        ev = event_def(release.workflow, row.event_key)
        if ev is None:
            raise NotFound("No such event in the live release")
        values = check_values(release.workflow, ev, mapped(ev, row.payload))
        code = path_value(row.payload, ev["case_code_from"])
        code = code if isinstance(code, str) else None
        return HookOut(status=await settle(ctx, delivery, row.event_key, values, code))
    except Exception:  # not settled: unmatched again, to try later
        async with ctx.db.begin() as conn:
            await conn.execute(
                text("update app.events_inbox set status = 'unmatched' where id = :id"),
                {"id": delivery},
            )
        raise
