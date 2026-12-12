"""Request context (#21): which client a request is for, and that client's resources.

The client comes only from the JWT claim `client` (its registry slug), never from the path, query
or body, so a token can only reach its own client's database and Operaton: another client's ids
simply don't exist there (404). Tokens are issued by `zm_api.auth` (#22): HS256 with
`JWT_SECRET`, claims `{sub, kind: "client" | "owner", client, exp}`. A missing or invalid token is
401; a valid token of the wrong kind (owner on `/app`, client on `/owner`) is 403.

A third kind, `preview` (#42), is an owner looking at a client's draft as one role: `{sub: the
owner, kind: "preview", client, as: {department, level}, label, exp}`, 15 minutes. It passes
only on the reads in `PREVIEW_ROUTES` (by route template and method), which answer it from the
draft and fixtures; every other route is 403, so a new `/app` route is closed to previews until
it is added there, and a preview never reads a client's real cases or people.

The preview studio (S3-42) switches what a preview shows without a new token: the token carries
the owner's grant and its role is only the default. Headers on each read pick the persona, the
mock data's seed and the release (`PREVIEW_HEADERS`, `_studio`).
"""

import asyncio
import re
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Annotated, Any, Protocol
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, Request
from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from zm_api import secrets, settings
from zm_api.errors import Forbidden, ServiceUnavailable, Unauthorized, UnprocessableContent
from zm_api.logs import client as client_var
from zm_api.operaton import OperatonClient
from zm_api.registry import Client, get_client
from zm_api.storage import Storage
from zm_api.templates import TemplateRow

SERVICE_ACCOUNT = "zm-service"  # ZM_ADMIN_USER_ID on every client's Operaton (#25)
VAULT_POOL = 5  # connections per client vault engine, in each API process
PREVIEW = "preview"
"""`Problem.code` of every 403 a preview token gets (#185): the shell says "off in preview"."""
PREVIEW_ROUTES = frozenset(
    {
        "/app/me",
        "/app/ui",
        "/app/tasks",
        "/app/tasks/{task_id}",
        "/app/cases",
        "/app/cases/{code}",
        "/app/kpis",
    }
)
"""The only routes a preview token (#42) reaches, GET/HEAD only: each answers it from the draft
and fixtures (`zm_api.preview`). Add a route here only once it does."""


class Registry(Protocol):
    """Where client rows come from: `PlatformRegistry` in production, fakes in unit tests."""

    async def __call__(self, slug: str) -> Client | None: ...

    async def by_code(self, workspace_code: str) -> Client | None: ...


class Sources(Protocol):
    """What the agent may read beyond its own client (#227): another client's published release
    and the saved templates. Owners are platform-wide, so any owner may read; never a draft or a
    case."""

    async def release(self, client: str, version: int) -> dict[str, Any]:
        """That release's `workflow`; 404 `No release v<n> of <client>`."""
        ...

    async def templates(self) -> list[TemplateRow]: ...


@dataclass(frozen=True)
class ClientContext:
    client: Client
    db: AsyncEngine  # the client's database as role zm_api
    operaton: OperatonClient  # the client's own engine as its service account
    bucket: str | None
    storage: Storage | None = None
    """The client's bucket (#51); None for a workspace without Storage (qsr-local, D11)."""
    sources: Sources | None = None
    """Cross-client reads for an owner's tools (#227); None where there is no owner (client
    sign-in). Set by `dataclasses.replace` on a copy that shares the engines."""

    async def aclose(self) -> None:
        await self.operaton.aclose()
        if self.storage is not None:
            await self.storage.aclose()
        await self.db.dispose()


@dataclass(frozen=True)
class Preview:
    """The role a preview token (#42) looks at the draft as."""

    department: str
    level: int
    label: str
    """e.g. "Legal L1": the role's name for the shell's banner."""
    seed: int = 0
    """The mock data's seed (S3-42)."""
    live: bool = False
    """Show the active release instead of the draft, over the same mock data (S3-42)."""
    initiator: bool = False
    """"Initiator only" (S3-42): someone who only starts cases and follows the ones they started;
    `department` and `level` become the first flow's starter group (`zm_api.preview`)."""


@dataclass(frozen=True)
class OwnerContext:
    """A platform owner (owner console); deliberately has no client resources."""

    owner_id: UUID


def _asyncpg(dsn: str) -> URL:
    """Any Postgres DSN (`postgres://`, `postgresql://`, any driver) on asyncpg."""
    return make_url(dsn).set(drivername="postgresql+asyncpg")


def _resources(row: Client) -> tuple[str | bytes | None, ...]:
    """What a ClientContext is built from; other row changes (name, updated_at) don't rebuild it."""
    return row.operaton_url, row.secrets, row.bucket, row.supabase_ref


def _storage(row: Client, sealed: dict[str, Any]) -> Storage | None:
    """The bucket through Storage, with the sealed service key, at the sealed `storage_url`
    (local, #51) or the client's Supabase project; None without a key or a URL."""
    key = sealed.get("service_role_key")
    url = sealed.get("storage_url") or (
        f"https://{row.supabase_ref}.supabase.co" if row.supabase_ref else None
    )
    if not (key and url and row.bucket):
        return None
    return Storage(
        url, key, row.bucket, client=row.slug, public_url=sealed.get("storage_public_url")
    )


def open_context(row: Client, **pool: Any) -> ClientContext:
    """A client's own vault engine (`pool`: create_async_engine's pool options) and Operaton
    client, from its registry row; 503 without its secrets or Operaton URL. The caller closes
    them (`aclose`)."""
    if not row.operaton_url or not row.secrets:
        raise ServiceUnavailable("This workspace isn't available yet")
    sealed = secrets.unseal(row.secrets)
    return ClientContext(
        client=row,
        db=create_async_engine(_asyncpg(sealed["zm_api_dsn"]), **pool),
        operaton=OperatonClient(
            row.operaton_url,
            auth=(SERVICE_ACCOUNT, sealed["service_account_password"]),
            client=row.slug,
        ),
        bucket=row.bucket,
        storage=_storage(row, sealed),
    )


class Resolver:
    """Slug (or workspace code) → ClientContext. Registry rows are cached for `ttl` seconds; each
    client's engine and Operaton client are built lazily, rebuilt when the row's resources change,
    and closed when evicted. Registry queries run outside the lock with a timeout, so a slow
    control-plane database answers 503 instead of holding up every other client."""

    def __init__(
        self,
        lookup: Registry | Callable[[str], Awaitable[Client | None]],
        *,
        ttl: float = 60.0,
        max_clients: int = 32,
        lookup_timeout: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lookup, self._ttl, self._max, self._clock = lookup, ttl, max_clients, clock
        self._lookup_timeout = lookup_timeout
        self._rows: dict[str, tuple[float, Client | None]] = {}
        self._live: OrderedDict[str, ClientContext] = OrderedDict()
        # shortcut: one lock for all clients' resources; per-slug locks if it shows up in latency
        self._lock = asyncio.Lock()

    async def _query(self, query: Awaitable[Client | None]) -> Client | None:
        try:
            async with asyncio.timeout(self._lookup_timeout):
                return await query
        except TimeoutError:
            raise ServiceUnavailable("The workspace registry isn't answering") from None

    async def resolve(self, slug: str) -> ClientContext | None:
        cached = self._rows.get(slug)
        if cached is not None and self._clock() - cached[0] < self._ttl:
            row = cached[1]
        else:
            row = await self._query(self._lookup(slug))
            self._rows[slug] = (self._clock(), row)
        return None if row is None else await self.context(row)

    async def find_code(self, workspace_code: str) -> Client | None:
        """The client row for a workspace code (sign-in); always asks the registry."""
        row = await self._query(self._lookup.by_code(workspace_code))  # type: ignore[union-attr]
        if row is not None:
            self._rows[row.slug] = (self._clock(), row)
        return row

    async def context(self, row: Client) -> ClientContext:
        """The live resources of a ready client; 503 while it isn't ready."""
        if row.status != "ready":
            raise ServiceUnavailable("This workspace isn't available yet")
        slug = row.slug
        async with self._lock:
            ctx = self._live.get(slug)
            if ctx is not None and _resources(ctx.client) == _resources(row):
                if ctx.client != row:
                    ctx = self._live[slug] = replace(ctx, client=row)
                self._live.move_to_end(slug)
                return ctx
            if ctx is not None:
                await self._live.pop(slug).aclose()
            ctx = self._live[slug] = open_context(row, pool_size=VAULT_POOL, max_overflow=0)
            # shortcut: closing on eviction or a resource change can cut off a request still using
            # the old resources; fine while max_clients is far above the client count, refcount
            # them if not.
            while len(self._live) > self._max:
                await self._live.popitem(last=False)[1].aclose()
            return ctx

    async def aclose(self) -> None:
        async with self._lock:
            while self._live:
                await self._live.popitem()[1].aclose()
        close = getattr(self._lookup, "aclose", None)
        if close is not None:
            await close()


class PlatformRegistry:
    """The control-plane database (`PLATFORM_DATABASE_URL`): client rows for the Resolver, and
    the engine for the owner tables. Created on first use, disposed by `aclose` (called from
    `Resolver.aclose` at shutdown)."""

    def __init__(self) -> None:
        self._engine: AsyncEngine | None = None

    def engine(self) -> AsyncEngine:
        if self._engine is None:
            self._engine = create_async_engine(settings.platform_database_url(), pool_size=5)
        return self._engine

    async def __call__(self, slug: str) -> Client | None:
        async with self.engine().connect() as conn:
            return await get_client(conn, "slug", slug)

    async def by_code(self, workspace_code: str) -> Client | None:
        async with self.engine().connect() as conn:
            return await get_client(conn, "workspace_code", workspace_code)

    async def aclose(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None


def _claims(request: Request, kind: str) -> dict[str, Any]:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not value:
        raise Unauthorized()
    try:
        claims = jwt.decode(
            value, settings.jwt_secret(), algorithms=["HS256"], options={"require": ["exp", "sub"]}
        )
    except jwt.PyJWTError:
        raise Unauthorized() from None
    if claims.get("kind") not in {"client", "owner", "preview"}:
        raise Unauthorized()
    if claims["kind"] == "preview" and kind == "client":
        if request.method not in {"GET", "HEAD"}:
            raise Forbidden("A preview is read-only", code=PREVIEW)
        route = request.scope.get("route")  # set by FastAPI when the route matched
        if getattr(route, "path", None) not in PREVIEW_ROUTES:
            raise Forbidden("This isn't part of the preview", code=PREVIEW)
        return claims
    if claims["kind"] != kind:
        raise Forbidden("This sign-in can't be used here")
    return claims


async def client_context(request: Request) -> ClientContext:
    slug = _claims(request, "client").get("client")
    if not isinstance(slug, str):
        raise Unauthorized()
    resolver: Resolver = request.app.state.resolver
    ctx = await resolver.resolve(slug)
    if ctx is None:  # the client was removed after the token was issued
        raise Unauthorized()
    request.state.client = slug  # for the request log line
    client_var.set(slug)  # for anything else this request logs
    return ctx


def user_id(request: Request) -> UUID:
    """The signed-in client user (`sub`); use after ClientCtx, which has checked the token.
    A preview token is nobody in the client: 403."""
    claims = _claims(request, "client")
    if claims["kind"] == "preview":
        raise Forbidden("This isn't part of the preview", code=PREVIEW)
    try:
        return UUID(claims["sub"])
    except ValueError:
        raise Unauthorized() from None


def viewer(request: Request) -> UUID | Preview:
    """Who a read is for: the signed-in user, or the role a preview token looks as."""
    claims = _claims(request, "client")
    if claims["kind"] != "preview":
        return user_id(request)
    role, label = claims.get("as"), claims.get("label")
    if (
        not isinstance(role, dict)
        or not isinstance(role.get("department"), str)
        or type(role.get("level")) is not int
        or not isinstance(label, str)
    ):
        raise Unauthorized()
    return _studio(request, Preview(role["department"], role["level"], label))


PREVIEW_HEADERS = ("X-Preview-As", "X-Preview-Seed", "X-Preview-Release")
"""What the preview studio (S3-42) switches a preview by, on any read."""
PREVIEW_AS = re.compile(r"^(?:(initiator)|([a-z][a-z0-9_]{0,39}):([1-9][0-9]?))$")
"""`X-Preview-As`: `initiator`, or a department key and a level."""


def _studio(request: Request, default: Preview) -> Preview:
    """The token's role, switched by the preview studio's headers (S3-42); 422 when malformed.
    The persona is checked against the release by `zm_api.preview`."""
    found = default
    asked = request.headers.get("x-preview-as")
    if asked:
        match = PREVIEW_AS.match(asked)
        if match is None:
            raise UnprocessableContent("X-Preview-As is `initiator` or `<department>:<level>`")
        if match[1]:
            found = replace(found, initiator=True)
        else:
            found = Preview(match[2], int(match[3]), f"{match[2]} L{match[3]}")
    seed = request.headers.get("x-preview-seed", "0")
    if not seed.isdigit() or len(seed) > 6:
        raise UnprocessableContent("X-Preview-Seed is a number from 0 to 999999")
    release = request.headers.get("x-preview-release", "draft")
    if release not in {"draft", "live"}:
        raise UnprocessableContent("X-Preview-Release is `draft` or `live`")
    return replace(found, seed=int(seed), live=release == "live")


def owner_context(request: Request) -> OwnerContext:
    try:
        return OwnerContext(owner_id=UUID(_claims(request, "owner")["sub"]))
    except ValueError:
        raise Unauthorized() from None


ClientCtx = Annotated[ClientContext, Depends(client_context)]
UserId = Annotated[UUID, Depends(user_id)]
Viewer = Annotated[UUID | Preview, Depends(viewer)]
OwnerCtx = Annotated[OwnerContext, Depends(owner_context)]


# Route namespaces (#21): `/auth/*` and `/owner/auth/*` are sign-in (plain APIRouters); `/app/*` and
# `/owner/*` routers come from these, so every route on them needs the right token even without a
# Ctx parameter.
def client_router() -> APIRouter:
    return APIRouter(prefix="/app", tags=["app"], dependencies=[Depends(client_context)])


def owner_router() -> APIRouter:
    return APIRouter(prefix="/owner", tags=["owner"], dependencies=[Depends(owner_context)])
