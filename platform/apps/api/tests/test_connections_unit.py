"""A client's connections (#245): which the workflow names, what the owner sees and what is kept."""

import asyncio
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from cryptography.fernet import Fernet

from zm_api import connections, secrets
from zm_api.errors import NotFound, UnprocessableContent

CLIENT = uuid.uuid4()


def flow(*steps: tuple[str, str]) -> dict[str, Any]:
    tasks = [
        {"id": n.lower(), "name": n, "integration": {"connector": "http_post", "connection": c}}
        for n, c in steps
    ]
    return {"flows": [{"key": "f", "stages": [{"key": "s", "tasks": tasks}]}]}


class Db:
    def __init__(self) -> None:
        self.rows: dict[str, bytes] = {}

    @asynccontextmanager
    async def connect(self) -> Any:
        async def execute(stmt: Any, params: Any = None) -> Any:
            sql = str(stmt)
            if "app.drafts" in sql:  # the draft, then the live release
                both = [flow(("Vendor", "erp")), flow(("Vendor", "erp"), ("Invoice", "books"))]
                return SimpleNamespace(scalars=lambda: iter(both))
            if "insert into" in sql:
                self.rows[params["k"]] = params["s"]
                return None
            if "where key" in sql:
                return SimpleNamespace(scalar_one_or_none=lambda: self.rows.get(params["k"]))
            return [SimpleNamespace(key=k, updated_at=None) for k in self.rows]

        yield SimpleNamespace(execute=execute)

    begin = connect


def listed(ctx: Any) -> list[tuple[Any, ...]]:
    out = asyncio.run(connections.list_connections(CLIENT, ctx))
    return [(c.key, c.used_by, c.host, c.secret_kind) for c in out]


def put(ctx: Any, key: str, url: str) -> None:
    body = connections.ConnectionIn(url=url, kind="hmac", secret="a-long-shared-secret")
    asyncio.run(connections.put_connection(CLIENT, key, body, ctx))


def test_the_owner_sets_the_url_and_secret_of_a_name_the_workflow_gives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = SimpleNamespace(db=Db())
    assert listed(ctx) == [("books", ["Invoice"], None, None), ("erp", ["Vendor"], None, None)]
    put(ctx, "erp", "https://erp.example.com/vendors")
    assert listed(ctx)[1] == ("erp", ["Vendor"], "erp.example.com", "hmac")
    assert b"example" not in ctx.db.rows["erp"]  # sealed, URL and all
    assert secrets.unseal(ctx.db.rows["erp"])["secret"] == "a-long-shared-secret"
    with pytest.raises(NotFound):
        put(ctx, "other", "https://erp.example.com/")
    with pytest.raises(UnprocessableContent):
        put(ctx, "books", "http://erp.example.com/")
    # a lost encryption key reads as not set up, not as an error
    monkeypatch.setenv("SECRETS_ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert listed(ctx)[1] == ("erp", ["Vendor"], None, None)
