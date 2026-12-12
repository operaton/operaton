"""`/mcp` (S3-05, #179): the agent's draft tools for an outside assistant (Claude, ChatGPT).

MCP Streamable HTTP, stateless, answering JSON. A platform owner signs in with a personal access
token (`zm_api.owner_tokens`) or, from a claude.ai or ChatGPT connector, an OAuth access token
(`zm_api.mcp_oauth`, S3-06); anything else is 401 before any tool runs, and its WWW-Authenticate
names the protected-resource metadata that starts the OAuth sign-in. The tools are
`list_clients`, every tool in `agent.tools` with one more argument, `client_id`, and
`preview_link`. A call goes through `agent.tools.call` as the dock's do, with the same validation,
change log (its `tool` is `mcp:<tool>`, its author the owner) and undo. There is no publish tool:
publishing stays a person's click in the console (PRODUCT.md). Resources are the read-only
catalogues the tools pick from: field types, layouts, blocks and the starter templates.
"""

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, get_args
from uuid import UUID

import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from sqlalchemy import text
from starlette.requests import Request
from starlette.types import Receive, Scope, Send

from zm_api import drafts, imports, mcp_oauth, owner_tokens, releases, settings, templates
from zm_api.agent import tools
from zm_api.auth import RateLimit
from zm_api.context import ClientContext
from zm_api.errors import ApiError, NotFound, TooManyRequests, Unauthorized
from zm_api.owner_tokens import TokenOwner
from zm_api.registry import get_client
from zm_api.sources import PlatformSources
from zm_schema import catalogue
from zm_schema.models import FieldType

log = logging.getLogger("zm_api.mcp")

PATH = "/mcp"
VIA = "mcp"
OWN = {"preview_link", "propose_import_mapping"}
"""Tools this endpoint answers itself (besides list_clients), for a client."""
"""The change log's `tool` of an edit made here is `mcp:<tool>`."""
_OWNER = "zm_owner"  # the signed-in owner, in the ASGI scope's state

_PROMPT = Path(tools.__file__).parents[1] / "prompts" / "configure.md"
_METHOD = "Read before you edit."
"""configure.md from here on is the method and limits; before it, the dock's turn protocol."""


def instructions() -> str:
    """The server's instructions; the whole prompt if its method's first line was reworded, so a
    prompt edit can never stop the API from starting."""
    prompt = _PROMPT.read_text()
    return (
        "Z-Matrix: configure a client's draft workflow.json for a platform owner. Call"
        " list_clients first; every other tool takes the client's `client_id`, and one change"
        " never mixes clients. Nothing you do is live until a person publishes it in the owner"
        " console; preview_link gives the console page where they preview and publish.\n\n"
        + prompt[max(prompt.find(_METHOD), 0) :].strip()
    )


# --- tools ---------------------------------------------------------------------------------------

_CLIENT_ID = {
    "type": "string",
    "format": "uuid",
    "description": "The client's `id`, from list_clients.",
}


def _with_client(schema: dict[str, Any]) -> dict[str, Any]:
    return {
        **schema,
        "properties": {"client_id": _CLIENT_ID, **schema.get("properties", {})},
        "required": ["client_id", *schema.get("required", [])],
    }


def tool_list() -> list[types.Tool]:
    only_client = _with_client({"type": "object", "additionalProperties": False})
    own = [
        types.Tool(
            name="list_clients",
            description="Every client: its `id` (the other tools' `client_id`), name, slug and"
            " status. Only a `ready` client's draft can be read or changed.",
            input_schema={"type": "object", "additionalProperties": False, "properties": {}},
        ),
        types.Tool(
            name="preview_link",
            description="The owner console page of a client, where a person previews the draft"
            " as a role and publishes it.",
            input_schema=only_client,
        ),
        types.Tool(
            name="propose_import_mapping",
            description="S3-59: a mapping of a sites sheet's headers to a flow's fields, from"
            " the client's published release: `columns` (header → field key), `id_column`,"
            " `status_column`, and the flow's `stages` to map each status value to. It never"
            " imports: the client admin checks it in the Import wizard's dry run.",
            input_schema=_with_client(
                {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "flow": {"type": "string", "description": "The flow's key"},
                        "headers": {
                            "type": "array",
                            "items": {"type": "string"},
                            "maxItems": 200,
                            "description": "The sheet's header row",
                        },
                    },
                    "required": ["flow", "headers"],
                }
            ),
        ),
    ]
    agent = [
        types.Tool(
            name=d["name"],
            description=d["description"],
            input_schema=_with_client(d["input_schema"]),
        )
        for d in tools.definitions()
    ]
    return own + agent


def _result(found: dict[str, Any]) -> types.CallToolResult:
    content = [types.TextContent(text=json.dumps(found, default=str))]
    return types.CallToolResult(content=content, is_error=not found.get("ok", False))


def _refused(summary: str) -> types.CallToolResult:
    return _result({"ok": False, "summary": summary})


async def list_clients(request: Request) -> dict[str, Any]:
    async with request.app.state.platform.engine().connect() as conn:
        rows = await conn.execute(
            text("select id, name, slug, status from platform.clients order by name, slug")
        )
        found = [{**r, "id": str(r["id"]), "status": str(r["status"])} for r in rows.mappings()]
    return {"ok": True, "summary": f"{len(found)} clients", "data": found}


async def client_context(request: Request, client_id: Any) -> ClientContext:
    """The ready client `client_id` names; NotFound or 503 (not ready) as a tool error."""
    try:
        cid = UUID(str(client_id))
    except ValueError:
        raise NotFound("No such client: use an `id` from list_clients") from None
    async with request.app.state.platform.engine().connect() as conn:
        row = await get_client(conn, "id", cid)
    if row is None:
        raise NotFound("No such client: use an `id` from list_clients")
    ctx = await request.app.state.resolver.context(row)
    sources = PlatformSources(request.app.state.resolver, request.app.state.platform)
    # a copy sharing the engines (never closed): an owner may read other clients' releases
    return replace(ctx, sources=sources)


async def call_tool(request: Request, name: str, args: dict[str, Any]) -> types.CallToolResult:
    owner: TokenOwner = request.scope["state"][_OWNER]
    if name == "list_clients":
        return _result(await list_clients(request))
    if name not in OWN and name not in tools.TOOLS:
        return _refused(f"No tool '{name}'")
    if "client_id" not in args:
        return _refused("Name the client: `client_id`, from list_clients")
    rest = {k: v for k, v in args.items() if k != "client_id"}
    try:
        ctx = await client_context(request, args["client_id"])
    except ApiError as e:
        return _refused(e.detail or "Refused")
    if name == "preview_link":
        base = settings.console_base_url()
        if base is None:  # never a localhost link in a deployed environment
            return _refused("The console's address isn't set (CONSOLE_BASE_URL); open it yourself")
        url = f"{base.rstrip('/')}/clients/{ctx.client.id}"
        return _result(
            {"ok": True, "summary": "Open it, pick Preview as, then Preview", "url": url}
        )
    if name == "propose_import_mapping":
        return _result(await propose_import_mapping(ctx, rest))
    return _result(await tools.call(ctx, owner.owner_id, name, rest, via=VIA))


async def propose_import_mapping(ctx: ClientContext, args: dict[str, Any]) -> dict[str, Any]:
    """S3-59: header similarity against the published release's fields; never imports."""
    headers = [str(h) for h in args.get("headers", [])][:200]
    async with ctx.db.connect() as conn:
        release = await releases.active_release(conn)
    if release is None:
        return {"ok": False, "summary": "Nothing is published for this client yet"}
    try:
        stages = imports.flow_stages(release.workflow, str(args.get("flow", "")))
    except ApiError:
        return {"ok": False, "summary": "No such flow in the published release"}
    mapping = imports.suggest_cases(release.workflow, headers)
    left = [
        h
        for h in headers
        if h not in mapping.columns and h not in (mapping.id_column, mapping.status_column)
    ]
    return {
        "ok": True,
        "summary": f"{len(mapping.columns)} of {len(headers)} columns matched a field",
        "mapping": mapping.model_dump(),
        "unmatched": left,
        "stages": [{"key": s["key"], "name": s["name"]} for s in stages],
    }


# --- resources -----------------------------------------------------------------------------------

_JSON = "application/json"


def _resources() -> dict[str, tuple[str, Any]]:
    """uri → (description, contents), from the catalogues the tools read."""
    ui = catalogue.load()
    found: dict[str, tuple[str, Any]] = {
        "zm://field-types": (
            "The field types a field can have, each with whether the app can fill it yet.",
            [{"type": t, "v1_renders": t in drafts.FILLABLE} for t in get_args(FieldType)],
        ),
        "zm://layouts": (
            "The page layouts, their regions and the blocks each takes.",
            ui["layouts"],
        ),
        "zm://blocks": ("Every block's manifests, by version.", ui["blocks"]),
    }
    for t in templates.load_templates():
        found[f"zm://templates/{t.key}"] = (f"Starter template: {t.name}", t.workflow)
    return found


# --- the server ----------------------------------------------------------------------------------


def _request(ctx: Any) -> Request:
    return ctx.request  # the HTTP request this message came in (stateless: one per call)


async def _on_list_tools(ctx: Any, _params: Any) -> types.ListToolsResult:
    return types.ListToolsResult(tools=tool_list())


async def _on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
    args = params.arguments or {}
    try:
        return await call_tool(_request(ctx), params.name, args)
    except Exception:  # as the dock: the assistant hears that it failed, never the error's text
        extra = {"client": str(args.get("client_id")), "op": params.name}
        log.exception("mcp tool failed", extra=extra)
        return _refused(f"{params.name} failed")


async def _on_list_resources(ctx: Any, _params: Any) -> types.ListResourcesResult:
    found = [
        types.Resource(uri=uri, name=uri.removeprefix("zm://"), description=d, mime_type=_JSON)
        for uri, (d, _) in _resources().items()
    ]
    return types.ListResourcesResult(resources=found)


async def _on_read_resource(
    ctx: Any, params: types.ReadResourceRequestParams
) -> types.ReadResourceResult:
    found = _resources().get(str(params.uri))
    if found is None:
        raise ValueError(f"No resource {params.uri}")
    body = types.TextResourceContents(uri=params.uri, mime_type=_JSON, text=json.dumps(found[1]))
    return types.ReadResourceResult(contents=[body])


def server() -> Server:
    return Server(
        "zmatrix",
        instructions=instructions(),
        on_list_tools=_on_list_tools,
        on_call_tool=_on_call_tool,
        on_list_resources=_on_list_resources,
        on_read_resource=_on_read_resource,
    )


RATE = (120, 60.0)
"""Requests a token may send per that many seconds; past it a 429, so a looping assistant can't
churn every client's vault pool."""
RATE_IP = (300, 60.0)
"""Requests an address may send per that many seconds, before its token is looked up: junk tokens
can't hold the platform pool the console and sign-in need."""


class Endpoint:
    """The ASGI app at `/mcp`: the address's rate (429), the owner's token (401 without a live
    one), its rate (429), then MCP."""

    def __init__(self) -> None:
        self.manager = StreamableHTTPSessionManager(
            app=server(), stateless=True, json_response=True
        )
        self.limit = RateLimit(*RATE)
        self.ip_limit = RateLimit(*RATE_IP)

    @asynccontextmanager
    async def run(self) -> AsyncIterator[None]:
        async with self.manager.run():
            yield

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope)
        scheme, _, raw = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not raw:
            raise _unauthorized("Sign in, or send an owner token: Authorization: Bearer zmpat_…")
        if not self.ip_limit.allow(request.client.host if request.client else "-"):
            raise TooManyRequests(retry_after=60)
        owner = await owner_for_token(request, raw.strip())
        if owner is None:
            raise _unauthorized("This token isn't valid, or was revoked", "invalid_token")
        if not self.limit.allow(str(owner.token_id)):
            raise TooManyRequests(retry_after=60)
        scope.setdefault("state", {})[_OWNER] = owner
        await self.manager.handle_request(scope, receive, send)


def _unauthorized(detail: str, error: str | None = None) -> Unauthorized:
    found = Unauthorized(detail)
    found.headers = {"WWW-Authenticate": mcp_oauth.challenge(error)}
    return found


async def owner_for_token(request: Request, raw: str) -> TokenOwner | None:
    if raw.startswith(mcp_oauth.ACCESS_PREFIX):
        return await mcp_oauth.verify(request, raw)
    if not raw.startswith(owner_tokens.PREFIX):  # never a token: no connection for it
        return None
    async with request.app.state.platform.engine().begin() as conn:
        return await owner_tokens.verify(conn, raw)
