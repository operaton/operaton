"""`/mcp` (#179): an in-process MCP client over the ASGI app.

Unit tests fake the token check, the client lookup and the agent's tools; the `integration` ones
make real draft edits on the pilot vault (`pytest -m integration` after dev-up.sh).
"""

import argparse
import asyncio
import hashlib
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx2
import pytest
from alembic import command
from alembic.config import Config
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.ext.asyncio import create_async_engine

from zm_api import mcp_endpoint, owner_tokens
from zm_api.agent import tools
from zm_api.context import PlatformRegistry
from zm_api.errors import ServiceUnavailable
from zm_api.main import create_app
from zm_api.owner_tokens import TokenOwner
from zm_api.users import create_owner

from .conftest import token
from .test_draft import owner_api, pilot  # noqa: F401
from .test_publish import PLATFORM_URL, Clients, clients, platform_sql, vault_sql  # noqa: F401

OWNER = TokenOwner(uuid.uuid4(), "adi@example.com")
GOOD = "zmpat_good"
CLIENT = str(uuid.uuid4())
pytestmark = pytest.mark.anyio  # anyio's own pytest plugin (asyncio backend)
REAL_CALL = tools.call  # before the `app` fixture fakes it
TOOLS_LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}


@asynccontextmanager
async def mcp_client(app: Any, auth: str | None) -> AsyncIterator[Client]:
    headers = {"Authorization": f"Bearer {auth}"} if auth else {}
    http = httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url="http://api.test", headers=headers
    )
    async with app.router.lifespan_context(app), http:
        transport = streamable_http_client("http://api.test/mcp", http_client=http)
        async with Client(transport) as client:
            yield client


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Any:
    calls: list[tuple] = []

    async def owner_for_token(_request: Any, raw: str) -> TokenOwner | None:
        return OWNER if raw == GOOD else None

    async def client_context(_request: Any, client_id: Any) -> Any:
        if client_id != CLIENT:
            raise ServiceUnavailable("This workspace isn't available yet")
        return "ctx"

    async def call(ctx: Any, author: Any, name: str, args: Any, **kw: Any) -> dict:
        calls.append((ctx, author, name, args, kw))
        return {"ok": name != "add_field", "summary": "faked"}

    monkeypatch.setattr(mcp_endpoint, "owner_for_token", owner_for_token)
    monkeypatch.setattr(mcp_endpoint, "client_context", client_context)
    monkeypatch.setattr(tools, "call", call)
    app = create_app()
    app.state.calls = calls
    return app


def _found(result: Any) -> dict:
    return json.loads(result.content[0].text)


async def test_an_owner_sees_the_draft_tools_each_taking_client_id_and_no_publish(app) -> None:
    async with mcp_client(app, GOOD) as client:
        listed = {t.name: t for t in (await client.list_tools()).tools}
    assert set(listed) == {"list_clients", *mcp_endpoint.OWN, *tools.TOOLS}
    # check_publish (#226) only tries the draft on the sandbox engine; nothing here publishes
    assert [n for n in listed if "publish" in n] == ["check_publish"]
    assert tools.TOOLS["check_publish"].edit is None
    for name in [*tools.TOOLS, *mcp_endpoint.OWN]:
        schema = listed[name].input_schema
        assert "client_id" in schema["required"], name
        assert schema["properties"]["client_id"]["type"] == "string"


async def test_a_call_goes_through_the_agents_tools_as_the_owner_via_mcp(app) -> None:
    async with mcp_client(app, GOOD) as client:
        args = {"client_id": CLIENT, "draft_sha256": "abc", "key": "fire_noc"}
        result = await client.call_tool("add_document_slot", args)
    assert not result.is_error
    ctx, author, name, sent, kw = app.state.calls[0]
    assert (ctx, author, name, kw) == ("ctx", OWNER.owner_id, "add_document_slot", {"via": "mcp"})
    assert sent == {"draft_sha256": "abc", "key": "fire_noc"}  # client_id is the server's


async def test_a_refused_edit_is_a_tool_error_with_the_tools_answer(app) -> None:
    async with mcp_client(app, GOOD) as client:
        result = await client.call_tool("add_field", {"client_id": CLIENT})
    assert result.is_error and _found(result) == {"ok": False, "summary": "faked"}


@pytest.mark.parametrize("client_id", [str(uuid.uuid4()), "not-a-uuid"])
async def test_a_client_that_isnt_ready_or_doesnt_exist_is_a_clear_tool_error(app, client_id):
    async with mcp_client(app, GOOD) as client:
        result = await client.call_tool("get_overview", {"client_id": client_id})
    assert result.is_error and _found(result)["summary"]
    assert app.state.calls == []


async def test_a_tool_that_breaks_is_a_tool_error_without_the_errors_text(app, monkeypatch):
    async def broken(*_args: Any, **_kw: Any) -> dict:
        raise RuntimeError("connection to db.internal:5432 failed: select * from app.drafts")

    monkeypatch.setattr(tools, "call", broken)
    async with mcp_client(app, GOOD) as client:
        result = await client.call_tool("get_overview", {"client_id": CLIENT})
    assert result.is_error  # the dock's answer, never the SQL or the host
    assert _found(result) == {"ok": False, "summary": "get_overview failed"}


async def test_no_client_id_and_unknown_tools_are_tool_errors(app) -> None:
    async with mcp_client(app, GOOD) as client:
        assert (await client.call_tool("get_overview", {})).is_error
        assert (await client.call_tool("publish", {"client_id": CLIENT})).is_error
    assert app.state.calls == []


async def test_preview_link_is_the_clients_console_page(app, monkeypatch) -> None:
    class Row:
        id = CLIENT

    class Ctx:
        client = Row()

    async def client_context(_request: Any, _client_id: Any) -> Any:
        return Ctx()

    monkeypatch.setattr(mcp_endpoint, "client_context", client_context)
    monkeypatch.setenv("CONSOLE_BASE_URL", "https://console.example/")
    async with mcp_client(app, GOOD) as client:
        result = await client.call_tool("preview_link", {"client_id": CLIENT})
    assert _found(result)["url"] == f"https://console.example/clients/{CLIENT}"


async def test_propose_import_mapping_maps_headers_and_never_imports(app, monkeypatch) -> None:
    """S3-59: the agent's mapping of a sites sheet, from the published release."""
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from zm_api import releases

    workflow = {
        "fields": {
            "city": {"type": "text", "label": "City"},
            "monthly_rent": {"type": "currency", "label": "Monthly rent"},
        },
        "flows": [{"key": "site", "stages": [{"key": "bd", "name": "BD", "after": []}]}],
    }

    @asynccontextmanager
    async def connect() -> Any:
        yield None

    found: list[Any] = [SimpleNamespace(workflow=workflow), None]

    async def active_release(_conn: Any) -> Any:
        return found.pop(0)

    async def client_context(_request: Any, _client_id: Any) -> Any:
        return SimpleNamespace(db=SimpleNamespace(connect=connect))

    monkeypatch.setattr(mcp_endpoint, "client_context", client_context)
    monkeypatch.setattr(releases, "active_release", active_release)
    headers = ["Site ID", "City", "Rent (monthly)", "Status", "Landlord"]
    async with mcp_client(app, GOOD) as client:
        ok = _found(
            await client.call_tool(
                "propose_import_mapping", {"client_id": CLIENT, "flow": "site", "headers": headers}
            )
        )
        bad = await client.call_tool(
            "propose_import_mapping", {"client_id": CLIENT, "flow": "site", "headers": headers}
        )
    assert ok["mapping"]["id_column"] == "Site ID"
    assert ok["mapping"]["status_column"] == "Status"
    assert ok["mapping"]["columns"]["City"] == "city"
    assert "Landlord" in ok["unmatched"]
    assert ok["stages"] == [{"key": "bd", "name": "BD"}]
    assert bad.is_error  # nothing published
    assert app.state.calls == []


async def test_resources_are_the_catalogues_read_only(app) -> None:
    async with mcp_client(app, GOOD) as client:
        uris = {str(r.uri) for r in (await client.list_resources()).resources}
        types = json.loads((await client.read_resource("zm://field-types")).contents[0].text)
    assert {"zm://field-types", "zm://layouts", "zm://blocks"} <= uris
    assert any(u.startswith("zm://templates/") for u in uris)
    assert {"type": "document", "v1_renders": True} in types
    assert all(t["v1_renders"] for t in types)  # S3-55: the app draws every type
    assert {"multi_select", "date_range", "percent", "rating", "address", "info"} <= {
        t["type"] for t in types
    }


def test_the_instructions_keep_the_method_and_say_never_publish() -> None:
    said = mcp_endpoint.instructions()
    assert said.count("Read before you edit.") == 1
    assert "You never publish" in said and "list_clients" in said


async def _post(app: Any, headers: dict[str, str], method: str = "POST") -> Any:
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://api.test"
        ) as http:
            return await http.request(method, "/mcp", json=TOOLS_LIST, headers=headers)


async def test_a_token_past_its_rate_gets_429_and_runs_nothing(app) -> None:
    from zm_api.auth import RateLimit

    [route] = [r for r in app.router.routes if getattr(r, "path", None) == mcp_endpoint.PATH]
    route.endpoint.limit = RateLimit(2, 60.0)
    headers = {"Authorization": f"Bearer {GOOD}", "Accept": "application/json, text/event-stream"}
    codes = []
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://api.test"
        ) as http:
            for _ in range(3):
                codes.append(
                    (await http.post("/mcp", json=TOOLS_LIST, headers=headers)).status_code
                )
    assert codes == [200, 200, 429]


async def test_an_address_past_its_rate_gets_429_before_its_token_is_looked_up(app) -> None:
    from zm_api.auth import RateLimit

    [route] = [r for r in app.router.routes if getattr(r, "path", None) == mcp_endpoint.PATH]
    route.endpoint.ip_limit = RateLimit(2, 60.0)
    headers = {"Authorization": "Bearer zmpat_junk", "Accept": "application/json"}
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://api.test"
        ) as http:
            codes = [(await http.post("/mcp", json=TOOLS_LIST, headers=headers)).status_code]
            codes += [(await http.post("/mcp", json=TOOLS_LIST, headers=headers)).status_code]
            codes += [(await http.post("/mcp", json=TOOLS_LIST, headers=headers)).status_code]
    assert codes == [401, 401, 429]


async def test_a_bearer_that_isnt_a_token_never_opens_a_connection() -> None:
    no_app = SimpleNamespace(app=None)  # any database access would raise
    assert await mcp_endpoint.owner_for_token(no_app, "junk") is None  # type: ignore[arg-type]


@pytest.mark.parametrize("prefix", ["", "1234567"])
async def test_a_short_id_prefix_revokes_nothing(prefix: str) -> None:
    assert await owner_tokens.revoke(None, OWNER.owner_id, prefix) == []  # type: ignore[arg-type]


async def test_only_post_reaches_mcp(app) -> None:
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://api.test"
        ) as http:
            for method in ("GET", "DELETE"):
                answer = await http.request(
                    method, "/mcp", headers={"Authorization": f"Bearer {GOOD}"}
                )
                assert answer.status_code == 405, method


async def test_an_extra_argument_is_refused_before_the_draft_is_read(app, monkeypatch) -> None:
    monkeypatch.setattr(tools, "call", REAL_CALL)  # client_context stays faked: "ctx", no vault
    async with mcp_client(app, GOOD) as client:
        result = await client.call_tool("get_overview", {"client_id": CLIENT, "sql": "drop"})
    assert result.is_error
    assert _found(result)["summary"] == "The arguments don't fit the tool"


async def test_preview_link_says_so_while_the_console_address_isnt_set(app, monkeypatch) -> None:
    monkeypatch.delenv("CONSOLE_BASE_URL", raising=False)
    async with mcp_client(app, GOOD) as client:
        result = await client.call_tool("preview_link", {"client_id": CLIENT})
    assert result.is_error and "CONSOLE_BASE_URL" in _found(result)["summary"]


def test_a_reworded_prompt_falls_back_to_the_whole_prompt(monkeypatch) -> None:
    monkeypatch.setattr(mcp_endpoint, "_METHOD", "A sentence the prompt doesn't have.")
    said = mcp_endpoint.instructions()
    assert "## Role" in said and "You never publish" in said


@pytest.mark.parametrize(
    "auth", [None, "zmpat_revoked", "not-a-pat", token("client"), token("owner", client=None)]
)
async def test_no_token_a_revoked_one_or_a_sign_in_token_is_401_and_runs_nothing(app, auth):
    headers = {"Authorization": f"Bearer {auth}"} if auth else {}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://api.test"
        ) as http:
            response = await http.post("/mcp", json=body, headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert app.state.calls == []


# --- integration: the pilot vault ----------------------------------------------------------

SLOT = {
    "accept": ["pdf"],
    "max_mb": 25,
    "required": False,
    "keep_versions": True,
    "section": None,
    "required_if": None,
    "min_files": None,
    "max_files": None,
}


async def _token(c: Clients) -> str:
    engine = create_async_engine(PLATFORM_URL)
    try:
        async with engine.begin() as conn:
            made = await owner_tokens.create(conn, c.owner, "test")
    finally:
        await engine.dispose()
    return made.token


def _log() -> list[tuple]:
    return vault_sql("pilot", "select tool, summary from app.draft_changes order by id")


@pytest.mark.integration
async def test_a_fire_noc_slot_over_mcp_is_the_docks_change_and_undoes_in_the_console(
    pilot: Clients,  # noqa: F811
) -> None:
    client_id = str(pilot.ids["pilot"])
    async with mcp_client(create_app(), await _token(pilot)) as client:
        read = _found(await client.call_tool("get_overview", {"client_id": client_id}))
        before = vault_sql("pilot", "select workflow from app.drafts")
        slot = {"task_id": "legal_licensing", "key": "fire_noc", "label": "Fire NOC", **SLOT}
        sha = {"client_id": client_id, "draft_sha256": read["draft_sha256"]}
        bad = await client.call_tool("add_document_slot", {**sha, **slot, "max_mb": 500})
        assert bad.is_error and _found(bad)["errors"]  # the dock's problems, nothing written
        assert vault_sql("pilot", "select workflow from app.drafts") == before
        added = _found(await client.call_tool("add_document_slot", {**sha, **slot}))
        chain = [{"department": "legal", "level": 2, "mode": "one", "of": 1, "k": 1}]
        approve = {"task_id": "legal_licensing", "chain": chain, "send_back_to": []}  # #52
        sha["draft_sha256"] = added["draft_sha256"]
        approved = await client.call_tool(
            "set_approval_chain",
            {
                **sha,
                **approve,
                "allow_reject": True,
                "reject_reasons": [],
                "on_reject": "close_case",
            },
        )
        assert not approved.is_error, _found(approved)
    assert [t for t, _ in _log()] == ["mcp:add_document_slot", "mcp:set_approval_chain"]
    api, auth, url = owner_api(pilot)
    with api:
        for _ in range(2):
            assert api.post(f"{url}/undo", headers=auth).status_code == 200
        log = api.get(f"{url}/changes", headers=auth).json()
    assert vault_sql("pilot", "select workflow from app.drafts") == before
    assert {c["author_owner_id"] for c in log} == {str(pilot.owner)}


@pytest.mark.integration
async def test_a_revoked_token_is_401(pilot: Clients) -> None:  # noqa: F811
    raw = await _token(pilot)
    await platform_sql(  # this token alone: a developer's own on the dev stack stays live
        "update platform.owner_tokens set revoked_at = now() where token_hash = :h",
        h=hashlib.sha256(raw.encode()).hexdigest(),
    )
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://api.test"
        ) as http:
            response = await http.post(
                "/mcp", json=body, headers={"Authorization": f"Bearer {raw}"}
            )
    assert response.status_code == 401


@dataclass
class Owner:
    id: uuid.UUID
    email: str


@pytest.fixture
def owner(monkeypatch: pytest.MonkeyPatch) -> Iterator[Owner]:
    """An owner on the migrated platform database alone (no vault or engine needed)."""
    monkeypatch.setenv("PLATFORM_DATABASE_URL", PLATFORM_URL)
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.cmd_opts = argparse.Namespace(x=["db=platform"])
    command.upgrade(cfg, "head")
    email = f"mcp+{uuid.uuid4().hex[:8]}@zm.demo"

    async def make() -> uuid.UUID:
        registry = PlatformRegistry()
        try:
            return await create_owner(registry, email, "MCP", "x" * 16)
        finally:
            await registry.aclose()

    found = Owner(asyncio.run(make()), email)
    yield found
    asyncio.run(platform_sql("delete from platform.owners where id = :o", o=found.id))


async def _owner_token(o: Owner, name: str = "test") -> str:
    engine = create_async_engine(PLATFORM_URL)
    try:
        async with engine.begin() as conn:
            made = (await owner_tokens.create(conn, o.id, name)).token
    finally:
        await engine.dispose()
    assert made is not None
    return made


def _mcp_headers(raw: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {raw}", "Accept": "application/json, text/event-stream"}


@pytest.mark.integration
async def test_a_tokens_use_is_noted_and_a_suspended_owner_is_401(owner: Owner) -> None:
    raw = await _owner_token(owner)
    assert (await _post(create_app(), _mcp_headers(raw))).status_code == 200
    [used] = await platform_sql(
        "select last_used_at from platform.owner_tokens where owner_id = :o", o=owner.id
    )
    assert used["last_used_at"] is not None
    await platform_sql("update platform.owners set status = 'suspended' where id = :o", o=owner.id)
    assert (await _post(create_app(), _mcp_headers(raw))).status_code == 401


@pytest.mark.integration
async def test_revoke_by_id_prefix_needs_exactly_one_match(owner: Owner) -> None:
    raw = await _owner_token(owner)
    engine = create_async_engine(PLATFORM_URL)
    try:
        async with engine.begin() as conn:
            [mine] = await owner_tokens.listed(conn, owner.id)
            assert await owner_tokens.owner_by_email(conn, "nobody+" + owner.email) is None
            assert await owner_tokens.revoke(conn, owner.id, "zzzzzzzz") == []
            assert await owner_tokens.revoke(conn, owner.id, str(mine.id)[:8]) == [mine.id]
            assert await owner_tokens.listed(conn, owner.id) == []
    finally:
        await engine.dispose()
    assert (await _post(create_app(), _mcp_headers(raw))).status_code == 401
