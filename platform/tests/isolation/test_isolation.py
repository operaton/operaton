"""Isolation suite v1 (#31): two local clients can't reach each other. Checks 1–7 of the issue,
plus a negative control proving check 1 catches a leak. Check 7 runs last: a wrong service
password makes Operaton refuse that account for a few seconds, so it waits for it to recover."""

import time
import uuid

import httpx
import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient

from zm_api.context import Resolver
from zm_api.main import create_app

from . import checks
from .conftest import JWT_SECRET, PILOT, QSR, World, engine_client, token, vault_sql

pytestmark = pytest.mark.isolation


def test_1_another_clients_ids_are_404(world: World) -> None:
    assert checks.run_all(world.http, world.pilot, world.qsr) == []
    # and the client's own task still opens: the 404 isn't a blanket refusal
    own = world.http.get(f"/app/tasks/{world.pilot.task_id}", headers=world.pilot.auth("bd2"))
    assert own.status_code == 200, own.text


def test_1_another_clients_case_is_404(world: World) -> None:
    paths = world.http.app.openapi()["paths"]
    if not any(p.startswith("/app/cases/{") for p in paths):
        pytest.skip("GET /app/cases/{id} arrives with #91; this check runs from then on")
    for me, other in ((world.pilot, world.qsr), (world.qsr, world.pilot)):
        # positive control: the client's own case opens, so the 404 below isn't a blanket one
        own = world.http.get(f"/app/cases/{me.case['code']}", headers=me.auth())
        assert own.status_code == 200, own.text
        assert checks.cross_client_case(world.http, me.auth(), other.case["code"]) == []


def test_1_another_clients_task_has_nobody_to_pick(world: World) -> None:
    """#171: the people picker opens the task first, so another client's task id is 404 there
    too, whatever the field."""
    for me, other in ((world.qsr, world.pilot), (world.pilot, world.qsr)):
        found = world.http.get(
            "/app/fields/design_exec/people",
            params={"task_id": other.task_id},
            headers=me.auth(),
        )
        assert found.status_code == 404, found.text


def test_1_ui_is_the_clients_own(world: World) -> None:
    pilot_pages = {"home", "sites", "bd", "legal", "design", "pe", "project", "nso", "management"}
    qsr_pages = {"home", "stores", "bd", "legal", "design", "budget"}  # department pages: S3-43
    pages = {"pilot": pilot_pages | {"site"}, "qsr": qsr_pages | {"store"}}
    for me, other in ((world.pilot, world.qsr), (world.qsr, world.pilot)):
        leaks = checks.own_ui_only(
            world.http,
            me.auth(),
            me.foreign_auth(other),
            pages[me.side.name],
            pages[other.side.name],
        )
        assert leaks == [], me.side.slug


def test_2_a_forged_client_claim_is_401(world: World) -> None:
    claims = {
        "sub": str(world.pilot.users["bd1"]),
        "kind": "client",
        "client": QSR.slug,
        "exp": int(time.time()) + 600,
    }
    for forged in (
        jwt.encode(claims, "not-the-platform-key-0123456789abcdef0123456789", algorithm="HS256"),
        jwt.encode(claims, None, algorithm="none"),
    ):
        response = world.http.get("/app/me", headers={"Authorization": f"Bearer {forged}"})
        assert response.status_code == 401, forged
    # even signed with the platform's key, a pilot user's id names nobody in qsr-local
    real = jwt.encode(claims, JWT_SECRET, algorithm="HS256")
    assert world.http.get("/app/me", headers={"Authorization": f"Bearer {real}"}).status_code == 401


def test_3_each_engine_holds_only_its_own_client(world: World) -> None:
    """Each engine has its client's processes and none of the other family's: no `zm_qsr*`
    (any qsr test client, e.g. test_publish's `qsr-<hex>`) on operaton-pilot, no `zm_pilot*` on
    operaton-iso."""
    families = {"pilot": "zm_pilot", "qsr": "zm_qsr"}
    for side, other in ((PILOT, QSR), (QSR, PILOT)):
        with engine_client(side) as op:
            found = op.get("process-definition", params={"maxResults": 5000}).json()
        keys = {d["key"] for d in found}
        assert any(k.startswith(side.key_prefix) for k in keys), side.slug
        strays = sorted(k for k in keys if k.startswith(families[other.name]))
        assert strays == [], (side.slug, strays)


def _connects(dsn: str) -> bool:
    try:
        with psycopg.connect(dsn, connect_timeout=5):
            return True
    except psycopg.OperationalError:
        return False


def test_4_database_credentials_dont_cross(world: World) -> None:
    for side, other in ((PILOT, QSR), (QSR, PILOT)):
        assert _connects(side.role_dsn("zm_api", side.api_password)), side.slug
        # this client's zm_api password, on the other client's vault
        assert not _connects(other.role_dsn("zm_api", side.api_password)), (side.slug, other.slug)
    with psycopg.connect(PILOT.role_dsn("zm_engine", PILOT.engine_password)) as engine:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            engine.execute("select count(*) from app.users")


def test_5_a_user_with_another_clients_code_is_401(world: World) -> None:
    body = {
        "workspace_code": QSR.code,
        "email": world.pilot.email("bd1"),
        "password": world.pilot.passwords["bd1"],
    }
    assert world.http.post("/auth/login", json=body).status_code == 401
    own = {**body, "workspace_code": PILOT.code}
    assert world.http.post("/auth/login", json=own).status_code == 200  # the password is right


def test_6_a_client_token_on_the_owner_console_is_403(world: World) -> None:
    assert checks.owner_surface(world.http, world.pilot.auth()) == []


class LeakyResolver(Resolver):
    """A deliberately broken resolver (negative control): every token gets qsr-local, whatever
    its `client` claim says."""

    async def resolve(self, slug: str):  # noqa: ANN201
        return await super().resolve(QSR.slug)


def test_8_negative_control_a_leaky_resolver_is_caught(world: World) -> None:
    """With the leak in place, a pilot token naming a qsr user reads qsr's task (200, its real
    data), and check 1 reports it."""
    from zm_api.context import PlatformRegistry

    with TestClient(create_app(LeakyResolver(PlatformRegistry()))) as leaky:
        auth = world.pilot.foreign_auth(world.qsr)
        read = leaky.get(f"/app/tasks/{world.qsr.task_id}", headers=auth)
        assert read.status_code == 200 and read.json()["case"]["code"] == world.qsr.case["code"]
        leaks = checks.run_all(leaky, world.pilot, world.qsr)
    assert any("answered 200" in leak for leak in leaks), leaks
    # the same probe on the real app is the 404 check 1 asserts
    assert checks.cross_client_ids(world.http, auth, world.qsr.task_id) == []


def test_9_a_preview_token_for_one_client_cant_reach_the_other(world: World) -> None:
    """A preview token (#42) minted for pilot-local shows pilot's draft only: qsr-local's task
    and case ids aren't found through it, its UI is pilot's, and a write is still refused."""
    claims = {"kind": "preview", "as": {"department": "legal", "level": 1}, "label": "Legal L1"}
    preview = {"Authorization": f"Bearer {token(PILOT, uuid.uuid4(), **claims)}"}
    # positive control: the preview answers, from pilot's draft
    own = world.http.get("/app/cases", headers=preview)
    assert own.status_code == 200, own.text
    codes = {c["code"] for c in own.json()}
    assert codes and world.qsr.case["code"] not in codes
    ui = world.http.get("/app/ui", headers=preview)
    assert ui.status_code == 200, ui.text
    pages = {p["key"] for p in ui.json()["pages"]}
    assert pages and "stores" not in pages  # qsr's page

    other_task = world.http.get(f"/app/tasks/{world.qsr.task_id}", headers=preview)
    assert other_task.status_code in {401, 403, 404}, other_task.text
    other_case = world.http.get(f"/app/cases/{world.qsr.case['code']}", headers=preview)
    assert other_case.status_code in {401, 403, 404}, other_case.text
    sent = world.http.post(
        f"/app/tasks/{world.qsr.task_id}/submit",
        json={"values": {}},
        headers={**preview, "Idempotency-Key": f"isolation-{uuid.uuid4()}"},
    )
    assert sent.status_code in {401, 403, 404}, sent.text


def test_10_another_clients_file_is_404(world: World) -> None:
    """A file id of qsr-local (#51), confirmed in its vault, is 404 to pilot's token on confirm
    and download; qsr's own uploader still gets it (no Storage needed to repeat a confirm)."""
    file_id = uuid.uuid4()
    vault_sql(
        QSR,
        "insert into app.files (id, case_id, flow_key, task_def_key, field, key, name,"
        " size_bytes, sha256, version, status, uploaded_by) values (%s, %s, 'store_launch',"
        " 'start', 'fire_noc', %s, 'noc.pdf', 9, %s, 1, 'confirmed', %s)",
        file_id,
        world.qsr.case["id"],
        f"cases/{world.qsr.case['code']}/start/fire_noc/{file_id}-noc.pdf",
        "0" * 64,
        world.qsr.users["bd1"],
    )
    own = world.http.post(f"/app/files/{file_id}/confirm", headers=world.qsr.auth())
    assert own.status_code == 200 and own.json()["name"] == "noc.pdf", own.text
    for method, path in (("POST", "confirm"), ("GET", "download")):
        response = world.http.request(
            method, f"/app/files/{file_id}/{path}", headers=world.pilot.auth()
        )
        assert response.status_code == 404, (path, response.text)


def test_7_one_clients_service_account_cant_use_the_others_engine(world: World) -> None:
    """Runs last (see the module docstring)."""
    with engine_client(QSR) as own:  # not locked out already, so the 401 below means something
        assert own.get("user/count").status_code == 200
    with httpx.Client(base_url=QSR.engine, auth=("zm-service", PILOT.service_password)) as op:
        assert op.get("user/count").status_code == 401
    deadline = time.monotonic() + 70  # Operaton's login delay: 3 s, doubling up to 60 s
    with engine_client(QSR) as own:
        while own.get("user/count").status_code != 200:
            assert time.monotonic() < deadline, "operaton-iso still refuses its own account"
            time.sleep(2)
