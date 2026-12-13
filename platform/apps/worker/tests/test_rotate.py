"""`zm-worker rotate-service-account` and `zm-worker reseal` (S2-18, #58).

Unit tests mock Operaton (with its login delay) and Railway; the integration test rotates
operaton-iso's service account for real and puts the password back: `pytest -m integration`.
"""

import argparse
import base64
import json
import logging
import os
import time
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
import respx
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet

import zm_worker.__main__ as worker_main
from zm_api import secrets as sealed
from zm_worker import logs, security
from zm_worker.provision import railway
from zm_worker.provision.runner import Context, Settings

ENGINE = "http://operaton-pilot.railway.internal:8080/engine-rest"
OLD = "old-service-password-0123456789ab"
LOCAL = Settings("t", "o", "ap-southeast-1", "micro", "zm-")
CLOUD = Settings(
    "t",
    "o",
    "ap-southeast-1",
    "micro",
    "zm-",
    railway_token="rw-token",
    railway_project="proj",
    railway_environment="env",
)


@pytest.fixture(autouse=True)
def key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRETS_ENCRYPTION_KEY", Fernet.generate_key().decode())


class FakeEngine:
    """zm-service on one Operaton: its password, and the login delay a failed sign-in starts
    (3 s, doubling up to 60 s; even the right password is refused meanwhile)."""

    def __init__(self, password: str, now: list[float]) -> None:
        self.password, self.now = password, now
        self.attempts, self.locked_until = 0, 0.0
        self.down = 0  # task queries answered 503 (the engine restarting)
        self.puts: list[dict[str, str]] = []
        self.sealed_at_put: list[dict[str, Any]] = []
        self.persisted: list[dict[str, Any]] = []
        self.events: list[Any] = []  # ("task", password, status), "put", "find", "upsert"

    def signed_in(self, request: httpx.Request) -> bool:
        _, password = base64.b64decode(request.headers["authorization"][6:]).decode().split(":")
        if self.now[0] < self.locked_until:
            return False
        if password == self.password:
            self.attempts = 0
            return True
        self.attempts += 1
        self.locked_until = self.now[0] + min(3 * 2 ** (self.attempts - 1), 60)
        return False

    def task(self, request: httpx.Request) -> httpx.Response:
        _, password = base64.b64decode(request.headers["authorization"][6:]).decode().split(":")
        if self.down:
            self.down -= 1
            status = 503
        else:
            status = 200 if self.signed_in(request) else 401
        self.events.append(("task", password, status))
        return httpx.Response(status, json=[])

    def credentials(self, request: httpx.Request) -> httpx.Response:
        self.events.append("put")
        self.sealed_at_put.append(dict(self.persisted[-1]) if self.persisted else {})
        if not self.signed_in(request):
            return httpx.Response(401)
        body = json.loads(request.content)
        self.puts.append(body)
        if body["authenticatedUserPassword"] != self.password:
            return httpx.Response(400, json={"message": "not valid"})
        self.password = body["password"]
        return httpx.Response(204)

    def mock(self, after_put: Callable[[], None] = lambda: None) -> None:
        """Routes for the engine; `after_put` runs once the PUT was answered."""

        def credentials(request: httpx.Request) -> httpx.Response:
            answer = self.credentials(request)
            after_put()
            return answer

        respx.get(f"{ENGINE}/task").mock(side_effect=self.task)
        respx.put(f"{ENGINE}/user/zm-service/credentials").mock(side_effect=credentials)


def context(engine: FakeEngine, secrets: dict[str, Any], settings: Settings = LOCAL) -> Context:
    row = dict(secrets)  # platform.clients.secrets as the database holds it

    def persist(changes: dict[str, Any]) -> dict[str, Any]:  # open_context's locked merge
        row.update(changes)
        for key in [k for k, v in row.items() if v is None]:
            del row[key]
        engine.persisted.append(dict(row))
        return dict(row)

    def sleep(seconds: float) -> None:
        engine.now[0] += seconds

    return Context(
        client_id="00000000-0000-0000-0000-000000000001",
        slug="pilot",
        settings=settings,
        secrets=secrets,
        mgmt=httpx.Client(),
        http=httpx.Client(),
        persist_secrets=persist,
        persist_columns=lambda _: None,
        heartbeat=lambda: None,
        sleep=sleep,
        clock=lambda: engine.now[0],
    )


def rail(variables: dict[str, str], calls: list[Any]):
    """Railway's GraphQL API: this environment has operaton-pilot (svc-1)."""

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        query, v = body["query"], body["variables"]
        if "environment(" in query:
            calls.append("find")
            edges = [{"node": {"serviceId": "svc-1", "serviceName": "operaton-pilot"}}]
            found = {"environment": {"serviceInstances": {"edges": edges}}}
            return httpx.Response(200, json={"data": found})
        if "variableCollectionUpsert(" in query:
            calls.append("upsert")
            assert v["input"]["serviceId"] == "svc-1" and v["input"]["skipDeploys"] is True
            variables.update(v["input"]["variables"])
            return httpx.Response(200, json={"data": {"variableCollectionUpsert": True}})
        calls.append(query)  # anything else (a deploy) is a test failure below
        return httpx.Response(200, json={"data": {}})

    return answer


# --- rotation ---------------------------------------------------------------------------------


@respx.mock
def test_rotation_seals_first_then_proves_the_new_password_works_and_the_old_fails() -> None:
    engine = FakeEngine(OLD, [0.0])
    engine.mock()
    secrets: dict[str, Any] = {"service_account_password": OLD, "zm_api_dsn": "postgresql://x"}

    security.rotate(context(engine, secrets), ENGINE)

    (put,) = engine.puts
    new = put["password"]
    assert put["authenticatedUserPassword"] == OLD and new != OLD and len(new) == 32
    # sealed before the PUT, so a crash right after it can't lose the password that now works
    assert engine.sealed_at_put[0][security.NEXT] == new
    assert engine.sealed_at_put[0]["service_account_password"] == OLD
    assert engine.persisted[-1] == {"service_account_password": new, "zm_api_dsn": "postgresql://x"}
    assert engine.password == new
    # the old one was refused (the proof), and the login delay it caused is over
    assert engine.attempts == 0


@respx.mock
def test_a_cloud_client_gets_the_railway_variable_without_a_redeploy() -> None:
    engine = FakeEngine(OLD, [0.0])
    engine.mock()
    variables: dict[str, str] = {}
    respx.post(railway.GRAPHQL).mock(side_effect=rail(variables, engine.events))
    secrets = {"service_account_password": OLD, "supabase_ref": "abcdefghijklmnopqrst"}

    security.rotate(context(engine, secrets, CLOUD), ENGINE)

    assert variables == {"ZM_ADMIN_USER_PASSWORD": engine.password}
    # right after the engine took it, before the proofs; and no serviceInstanceDeployV2
    assert engine.events[:3] == ["put", "find", "upsert"]
    assert all(isinstance(e, tuple) for e in engine.events[3:])


@respx.mock
def test_a_local_client_skips_railway() -> None:
    engine = FakeEngine(OLD, [0.0])
    engine.mock()
    graphql = respx.post(railway.GRAPHQL)
    security.rotate(context(engine, {"service_account_password": OLD}), ENGINE)
    assert not graphql.called


@respx.mock
def test_a_cloud_client_without_railway_settings_changes_nothing() -> None:
    engine = FakeEngine(OLD, [0.0])
    engine.mock()
    secrets = {"service_account_password": OLD, "supabase_ref": "abcdefghijklmnopqrst"}
    with pytest.raises(RuntimeError, match="RAILWAY_API_TOKEN"):
        security.rotate(context(engine, secrets, LOCAL), ENGINE)
    assert engine.password == OLD and engine.persisted == []


@respx.mock
def test_a_retry_after_a_crash_before_the_put_uses_the_sealed_password() -> None:
    engine = FakeEngine(OLD, [0.0])
    engine.mock()
    pending = "pending-password-0123456789abcdef"
    secrets = {"service_account_password": OLD, security.NEXT: pending}
    security.rotate(context(engine, secrets), ENGINE)
    assert engine.password == pending
    assert engine.persisted[-1] == {"service_account_password": pending}


@respx.mock
def test_a_retry_after_the_put_went_through_finishes_the_rotation() -> None:
    """Crashed after the PUT: the engine already has the sealed password, the old one is refused
    (and, refused, starts a login delay), and the retry waits it out instead of failing."""
    pending = "pending-password-0123456789abcdef"
    engine = FakeEngine(pending, [0.0])
    engine.mock()
    secrets = {"service_account_password": OLD, security.NEXT: pending}
    security.rotate(context(engine, secrets), ENGINE)
    assert engine.puts == []  # refused as the old password: 401
    assert engine.persisted[-1] == {"service_account_password": pending}
    assert engine.attempts == 0


@respx.mock
def test_a_first_run_put_refused_401_fails_at_once_and_changes_nothing() -> None:
    """No pending password before this run, so a 401 can't mean an earlier PUT went through: the
    sealed password is wrong or the account is in a login delay. Probing a password the engine
    never saw would only lock zm-service (and the API with it) for longer."""
    engine = FakeEngine("what-the-engine-really-has-0123456", [0.0])
    engine.mock()
    secrets = {"service_account_password": OLD}
    with pytest.raises(RuntimeError, match=r"refused the current password \(401\)"):
        security.rotate(context(engine, secrets), ENGINE)
    assert secrets == {"service_account_password": OLD}  # the pending password is dropped
    assert engine.persisted[-1] == {"service_account_password": OLD}
    assert engine.events == ["put"] and engine.now[0] == 0  # no probe, no wait


@respx.mock
def test_a_resumed_put_refused_401_waits_for_the_pending_password() -> None:
    """The same 401 with a pending password sealed by an earlier run: it may have gone through,
    and the API (still on the old one) may hold the account in a login delay meanwhile."""
    pending = "pending-password-0123456789abcdef"
    engine = FakeEngine(pending, [0.0])
    engine.locked_until = 10.0  # the API just signed in with the old password
    engine.mock()
    secrets = {"service_account_password": OLD, security.NEXT: pending}
    security.rotate(context(engine, secrets), ENGINE)
    assert secrets == {"service_account_password": pending}
    assert engine.now[0] >= 10.0


@respx.mock
def test_the_old_password_is_checked_right_after_a_200_with_the_new_one() -> None:
    """During a login delay every password gets 401, so a 401 for the old one proves something
    only straight after the new one got 200."""
    engine = FakeEngine(OLD, [0.0])
    # the API's next call, with the old password, starts a login delay
    engine.mock(after_put=lambda: setattr(engine, "locked_until", engine.now[0] + 20))
    security.rotate(context(engine, {"service_account_password": OLD}), ENGINE)
    tasks = [e for e in engine.events if isinstance(e, tuple)]
    first_old = next(i for i, (_, pw, _) in enumerate(tasks) if pw == OLD)
    assert tasks[first_old - 1] == ("task", engine.password, 200)
    assert tasks[first_old][2] == 401


@respx.mock
def test_an_engine_briefly_down_is_waited_for() -> None:
    engine = FakeEngine(OLD, [0.0])
    engine.mock(after_put=lambda: setattr(engine, "down", 2))
    security.rotate(context(engine, {"service_account_password": OLD}), ENGINE)
    assert [e[2] for e in engine.events if isinstance(e, tuple)][:3] == [503, 503, 200]


@respx.mock
def test_a_put_that_errors_keeps_the_pending_password_for_a_retry() -> None:
    """A 5xx may have happened half-way: the pending password stays, so a retry can tell."""
    engine = FakeEngine(OLD, [0.0])
    respx.get(f"{ENGINE}/task").mock(side_effect=engine.task)
    respx.put(f"{ENGINE}/user/zm-service/credentials").respond(500, text=f"echo {OLD}")
    secrets = {"service_account_password": OLD}
    with pytest.raises(RuntimeError, match="answered 500") as err:
        security.rotate(context(engine, secrets), ENGINE)
    assert OLD not in str(err.value)
    assert secrets["service_account_password"] == OLD and security.NEXT in secrets


@respx.mock
def test_a_new_password_that_never_signs_in_times_out() -> None:
    engine = FakeEngine(OLD, [0.0])
    respx.get(f"{ENGINE}/task").mock(side_effect=engine.task)
    respx.put(f"{ENGINE}/user/zm-service/credentials").respond(204)  # but nothing changed
    with pytest.raises(RuntimeError, match="the engine took the new password"):
        security.rotate(context(engine, {"service_account_password": OLD}), ENGINE)
    assert engine.now[0] >= security.UNLOCK_TIMEOUT


@respx.mock
def test_a_resumed_rotation_whose_pending_password_never_works_keeps_both() -> None:
    engine = FakeEngine(OLD, [0.0])
    respx.get(f"{ENGINE}/task").mock(side_effect=engine.task)
    respx.put(f"{ENGINE}/user/zm-service/credentials").respond(401)  # e.g. a long login delay
    secrets = {"service_account_password": OLD, security.NEXT: "pending-0123456789abcdef"}
    with pytest.raises(RuntimeError, match="neither the current nor the pending password"):
        security.rotate(context(engine, secrets), ENGINE)
    assert secrets == {"service_account_password": OLD, security.NEXT: "pending-0123456789abcdef"}


def test_seal_none_removes_a_key_and_keeps_the_rest() -> None:
    rec: dict[str, Any] = {"a": "1"}
    ctx = Context(
        client_id="c",
        slug="s",
        settings=LOCAL,
        secrets=rec,
        mgmt=httpx.Client(),
        http=httpx.Client(),
        persist_secrets=lambda changes: None,  # a double that doesn't read the row back
        persist_columns=lambda _: None,
        heartbeat=lambda: None,
    )
    ctx.seal(b="2")
    ctx.seal(a=None)
    assert rec == {"b": "2"}


# --- the command ------------------------------------------------------------------------------


def test_rotate_needs_a_slug_or_all(capsys) -> None:
    with pytest.raises(SystemExit):
        worker_main.main(["rotate-service-account"])
    assert "slug" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        worker_main.main(["rotate-service-account", "pilot", "--all"])


def test_rotate_needs_the_registry(monkeypatch, capsys) -> None:
    monkeypatch.delenv("PLATFORM_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit):
        worker_main.main(["rotate-service-account", "--all"])
    assert "PLATFORM_DATABASE_URL" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "slugs", "failed", "code"),
    [
        (["pilot"], ["pilot"], [], None),
        (["--all"], None, ["qsr"], 1),
    ],
)
def test_rotate_command(monkeypatch, argv, slugs, failed, code) -> None:
    monkeypatch.setenv("PLATFORM_DATABASE_URL", "postgresql://unused/postgres")
    monkeypatch.setenv("RAILWAY_API_TOKEN", "rw-token")  # read without the Supabase settings
    monkeypatch.delenv("SUPABASE_ACCESS_TOKEN", raising=False)
    seen: list[Any] = []

    def rotate_all(dsn: str, wanted: list[str] | None, settings: Settings) -> list[str]:
        seen.append(wanted)
        assert settings.railway_token == "rw-token"
        return failed

    monkeypatch.setattr(security, "rotate_service_accounts", rotate_all)
    if code is None:
        worker_main.main(["rotate-service-account", *argv])
    else:
        with pytest.raises(SystemExit) as exit:
            worker_main.main(["rotate-service-account", *argv])
        assert exit.value.code == code
    assert seen == [slugs]


# --- reseal -----------------------------------------------------------------------------------


class FakeConn:
    """platform.clients for reseal: (id, slug, secrets) rows, updated in place."""

    def __init__(self, rows: list[tuple[str, str, bytes]]) -> None:
        self.rows = {row[0]: list(row) for row in rows}
        self.in_transaction = False

    @contextmanager
    def transaction(self):
        self.in_transaction = True
        yield
        self.in_transaction = False

    def execute(self, query: str, params: tuple = ()) -> Any:
        assert self.in_transaction
        if query.startswith("select"):
            assert "for update" in query

            class Rows:
                def fetchall(_) -> list[tuple]:
                    return [tuple(r) for r in self.rows.values()]

            return Rows()
        box, client_id = params
        self.rows[client_id][2] = box
        return None


def test_reseal_moves_every_row_to_the_current_key(monkeypatch, caplog) -> None:
    previous = os.environ["SECRETS_ENCRYPTION_KEY"]
    a, b = sealed.seal({"service_account_password": "a"}), sealed.seal({"zm_api_dsn": "b"})
    stranger = Fernet(Fernet.generate_key()).encrypt(b"{}")
    conn = FakeConn([("1", "a", a), ("2", "b", b), ("3", "lost", stranger)])
    monkeypatch.setenv("SECRETS_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("SECRETS_ENCRYPTION_KEY_PREVIOUS", previous)

    assert security.reseal(conn) == ["lost"]

    monkeypatch.delenv("SECRETS_ENCRYPTION_KEY_PREVIOUS")  # the new key alone opens them now
    assert sealed.unseal(conn.rows["1"][2]) == {"service_account_password": "a"}
    assert sealed.unseal(conn.rows["2"][2]) == {"zm_api_dsn": "b"}
    assert conn.rows["3"][2] == stranger  # left as it was, and named
    assert any(getattr(r, "client", None) == "lost" for r in caplog.records)


def test_reseal_command_exits_1_while_a_row_doesnt_open(monkeypatch) -> None:
    monkeypatch.setenv("PLATFORM_DATABASE_URL", "postgresql://unused/postgres")

    class Conn:
        def __enter__(self) -> "Conn":
            return self

        def __exit__(self, *_: object) -> None:
            pass

    monkeypatch.setattr(security.psycopg, "connect", lambda *a, **k: Conn())
    monkeypatch.setattr(security, "reseal", lambda conn: ["lost"])
    monkeypatch.setattr(security, "ready_clients", lambda dsn: [])
    with pytest.raises(SystemExit) as exit:
        worker_main.main(["reseal"])
    assert exit.value.code == 1


class FakeVault:
    """A client's app.event_secrets and app.connections for reseal_events: "<table>.<key>" ->
    sealed."""

    def __init__(self, rows: dict[str, bytes]) -> None:
        self.rows, self.committed = dict(rows), dict(rows)

    def __enter__(self) -> "FakeVault":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    @contextmanager
    def transaction(self):
        yield
        self.committed = dict(self.rows)  # an error inside skips this: rolled back

    def execute(self, query: str, params: tuple = ()) -> Any:
        if query.startswith("select"):
            assert "for update" in query
            table = query.split("from app.")[1].split()[0]
            rows = [(k.split(".")[1], v) for k, v in self.rows.items() if k.startswith(table)]

            class Rows:
                def fetchall(_) -> list[tuple]:
                    return rows

            return Rows()
        box, key = params
        self.rows[f"{query.split('update app.')[1].split()[0]}.{key}"] = box
        return None


def test_reseal_events_moves_each_clients_webhook_secrets(monkeypatch, caplog) -> None:
    previous = os.environ["SECRETS_ENCRYPTION_KEY"]
    good = FakeVault(
        {
            "event_secrets.vendor_signed": sealed.seal({"kind": "hmac", "secret": "s"}),
            "connections.erp": sealed.seal({"url": "https://erp.example.com", "secret": "c"}),
        }
    )
    stranger = Fernet(Fernet.generate_key()).encrypt(b"{}")
    bad = FakeVault(
        {
            "event_secrets.x": sealed.seal({"kind": "bearer", "secret": "t"}),
            "connections.y": stranger,
        }
    )
    vaults = {"dsn-a": good, "dsn-b": bad}
    clients = [
        ("a", sealed.seal({"zm_api_dsn": "dsn-a"})),
        ("b", sealed.seal({"zm_api_dsn": "dsn-b"})),
        ("local", None),  # no vault in the registry: skipped
    ]
    monkeypatch.setenv("SECRETS_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("SECRETS_ENCRYPTION_KEY_PREVIOUS", previous)

    assert security.reseal_events(clients, vaults.__getitem__) == ["b"]

    monkeypatch.delenv("SECRETS_ENCRYPTION_KEY_PREVIOUS")
    opened = {k: sealed.unseal(v)["secret"] for k, v in good.committed.items()}
    assert opened == {"event_secrets.vendor_signed": "s", "connections.erp": "c"}
    assert bad.committed["connections.y"] == stranger  # the client's transaction rolled back
    assert any(getattr(r, "client", None) == "b" for r in caplog.records)


# --- which clients ----------------------------------------------------------------------------


class Registry:
    """platform.clients for rotate_service_accounts: the ready rows its query asks for, and the
    running step (if any) of each."""

    def __init__(self, ready: list[tuple] | None = None, busy: tuple | None = None) -> None:
        self.ready = [("id-1", "pilot", ENGINE)] if ready is None else ready
        self.busy = busy  # (step, status): found only when the query asks for that status
        self.queries: list[tuple[str, Any]] = []

    def __enter__(self) -> "Registry":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def execute(self, query: str, params: Any = ()) -> Any:
        self.queries.append((query, params))
        rows = self.ready if "from platform.clients" in query else []
        asked = self.busy and "provisioning_steps" in query and f"'{self.busy[1]}'" in query
        one = self.busy if asked else None

        class Rows:
            def fetchall(self) -> list[tuple]:
                return rows

            def fetchone(self) -> tuple | None:
                return one

        return Rows()


def test_an_explicit_slug_must_be_ready_too(monkeypatch, caplog) -> None:
    conn = Registry(ready=[])  # e.g. still provisioning: the ready filter leaves it out
    monkeypatch.setattr(security.psycopg, "connect", lambda *a, **k: conn)
    opened: list[Any] = []
    monkeypatch.setattr(security, "open_context", lambda *a: opened.append(a))
    assert security.rotate_service_accounts("postgresql://unused", ["pilot"], LOCAL) == ["pilot"]
    query, params = conn.queries[0]
    assert "status = 'ready'" in query and params == {"all": False, "slugs": ["pilot"]}
    assert opened == [] and "no ready client" in caplog.text


@pytest.mark.parametrize("status", ["running", "pending", "needs_human"])
def test_a_client_with_a_step_that_runs_or_may_start_is_not_rotated(
    monkeypatch, caplog, status: str
) -> None:
    """A step that runs, or is queued to (operaton_service re-queued by a Retry, say), would
    deploy the password it read before the rotation."""
    busy = ("operaton_service", status)
    monkeypatch.setattr(security.psycopg, "connect", lambda *a, **k: Registry(busy=busy))
    opened: list[Any] = []
    monkeypatch.setattr(security, "open_context", lambda *a: opened.append(a))
    assert security.rotate_service_accounts("postgresql://unused", None, LOCAL) == ["pilot"]
    assert opened == [] and f"step operaton_service is {status}" in caplog.text


# --- logs -------------------------------------------------------------------------------------


@respx.mock
def test_worker_json_logs_never_print_a_password_a_dsn_password_or_a_sealed_secret(
    monkeypatch, caplog
) -> None:
    """A rotation that fails, and a log line carrying a DSN and a sealed box."""
    dsn = "postgresql://zm_api.ref:dsn-password-123@pooler:5432/postgres"
    secrets = {"service_account_password": OLD, "zm_api_dsn": dsn}
    box = sealed.seal(secrets)
    engine = FakeEngine(OLD, [0.0])
    monkeypatch.setattr(security.psycopg, "connect", lambda *a, **k: Registry())
    monkeypatch.setattr(security, "open_context", lambda *a: context(engine, dict(secrets)))
    respx.put(f"{ENGINE}/user/zm-service/credentials").respond(500, text=f"no: {OLD} {dsn}")
    with caplog.at_level(logging.INFO):
        failed = security.rotate_service_accounts("postgresql://unused", ["pilot"], LOCAL)
        logging.getLogger("zm_worker.test").error("box %r at %s", box, dsn)
    assert failed == ["pilot"]
    lines = "\n".join(logs.JsonFormatter().format(r) for r in caplog.records)
    assert "rotation failed" in lines
    for secret in (OLD, "dsn-password-123", box.decode()):
        assert secret not in lines


# --- integration: operaton-iso ----------------------------------------------------------------

PG_PORT = os.environ.get("PG_PLATFORM_PORT", 5433)
PG_PLATFORM = f"postgresql://postgres:postgres@localhost:{PG_PORT}/postgres"
ISO_ENGINE = os.environ.get(
    "OPERATON_ISO_URL", f"http://localhost:{os.environ.get('OPERATON_ISO_PORT', 8081)}/engine-rest"
)
ISO_PASSWORD = os.environ.get("ZM_ISO_ADMIN_USER_PASSWORD", "zm-iso-local-only")
INI = Path(__file__).resolve().parents[2] / "api/alembic.ini"


def sealed_row(conn: psycopg.Connection, slug: str) -> dict[str, Any]:
    row = conn.execute("select secrets from platform.clients where slug = %s", (slug,)).fetchone()
    assert row is not None
    return sealed.unseal(bytes(row[0]))


@pytest.mark.integration
def test_rotation_on_operaton_iso_and_back(monkeypatch) -> None:
    """A throwaway `pytest-` client on operaton-iso (local: no Railway). Rotates its service
    account, checks both ways, then rotates back to ZM_ISO_ADMIN_USER_PASSWORD through the retry
    path (the old password sealed as pending), so the shared stack keeps its password."""
    asyncpg = PG_PLATFORM.replace("postgresql", "postgresql+asyncpg")
    monkeypatch.setenv("PLATFORM_DATABASE_URL", asyncpg)
    cfg = Config(str(INI))
    cfg.cmd_opts = argparse.Namespace(x=["db=platform"])
    command.upgrade(cfg, "head")
    slug = f"pytest-{uuid.uuid4().hex[:8]}"
    box = sealed.seal({"service_account_password": ISO_PASSWORD})
    with psycopg.connect(PG_PLATFORM, autocommit=True) as conn:
        conn.execute(
            "insert into platform.clients (slug, name, workspace_code, template_key, status,"
            " operaton_url, secrets) values (%s, 'Rotation test', %s, 'qsr', 'ready', %s, %s)",
            (slug, slug.upper(), ISO_ENGINE, box),
        )
        try:
            assert security.rotate_service_accounts(PG_PLATFORM, [slug], LOCAL) == []
            new = sealed_row(conn, slug)["service_account_password"]
            assert new != ISO_PASSWORD and security.NEXT not in sealed_row(conn, slug)
            with httpx.Client(base_url=ISO_ENGINE, timeout=10) as http:
                assert http.get("task", auth=("zm-service", new)).status_code == 200
                assert http.get("task", auth=("zm-service", ISO_PASSWORD)).status_code == 401
                # that refusal started Operaton's 3 s login delay: let it pass before rotating back
                deadline = time.monotonic() + 70
                while http.get("task", auth=("zm-service", new)).status_code != 200:
                    assert time.monotonic() < deadline, "operaton-iso refuses the new password"
                    time.sleep(2)
        finally:
            current = sealed_row(conn, slug)
            if current["service_account_password"] != ISO_PASSWORD:
                back = {**current, security.NEXT: ISO_PASSWORD}
                conn.execute(
                    "update platform.clients set secrets = %s where slug = %s",
                    (sealed.seal(back), slug),
                )
                assert security.rotate_service_accounts(PG_PLATFORM, [slug], LOCAL) == []
            conn.execute("delete from platform.clients where slug = %s", (slug,))
    with httpx.Client(base_url=ISO_ENGINE, timeout=10) as http:
        assert http.get("task", auth=("zm-service", ISO_PASSWORD)).status_code == 200
