"""Connector steps (#245) on the real engine, database and storage, against a mock ERP: the values
saved and the case moved on, a refusal sent back to a person, and an outage that ends under "Needs
attention", where a retry runs it again and a person does it by hand."""

import argparse
import asyncio
import json
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
import respx
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from zm_api.context import PlatformRegistry, Resolver
from zm_api.main import create_app
from zm_api.publish import publish
from zm_api.releases import cache_clear
from zm_api.users import seed_users
from zm_worker import connectors, external_tasks
from zm_worker.provision.supabase import ensure_bucket

from .conftest import bearer, eventually, token
from .test_cases_integration import World, engine_client
from .test_files_integration import (
    DOMAIN,
    STORAGE_KEY,
    STORAGE_URL,
    clear,
    env_vars,
    register,
    storage,
)
from .test_publish import INI, platform_sql, vault_sql
from .test_tasks import Stack

pytestmark = pytest.mark.integration

IP = "93.184.216.34"
ERP = f"https://{IP}/vendors"
DEPT = {"key": "legal", "name": "Legal", "levels": [{"n": 1, "name": "Exec"}]}
ANY = {"department": "legal", "level": 1}


def form(*fields: str) -> dict[str, Any]:
    return {"sections": [{"key": "s", "title": "S", "rows": [[{"field": f}] for f in fields]}]}


WORKFLOW: dict[str, Any] = {
    "schema_version": 4,
    "org": {"departments": [DEPT]},
    "flows": [
        {
            "key": "vendor",
            "name": "Vendor",
            "case_label": "Vendor",
            "case_code": {"pattern": "V-{seq:4}"},
            "start": {"performers": [ANY], "form": "start"},
            "stages": [
                {
                    "key": "setup",
                    "name": "Setup",
                    "department": "legal",
                    "tasks": [
                        {"id": "gst", "name": "Enter GSTIN", "performer": ANY, "form": "gst"},
                        {
                            "id": "create_vendor",
                            "name": "Create vendor",
                            "integration": {
                                "connector": "http_post",
                                "connection": "erp",
                                "inputs": {"name": {"field": "name"}, "gstin": {"field": "gstin"}},
                                "outputs": {"vendor.code": "vendor_code"},
                                "on_error": {"to": "gst"},
                            },
                        },
                        {
                            "id": "letter",
                            "name": "Write the letter",
                            "integration": {
                                "connector": "pdf_letter",
                                "inputs": {"title": "Welcome {{name}}", "body": "{{vendor_code}}"},
                                "outputs": {"file": "welcome"},
                            },
                        },
                        {
                            "id": "ask_code",
                            "name": "Ask for the code",
                            "performer": ANY,
                            "skip_if": {"field": "vendor_code", "op": "is_set"},
                        },
                        {
                            "id": "confirm",
                            "name": "Confirm",
                            "performer": ANY,
                            "show": ["vendor_code", "welcome"],
                        },
                    ],
                }
            ],
        }
    ],
    "fields": {
        "name": {"type": "text", "label": "Name"},
        "gstin": {"type": "text", "label": "GSTIN"},
        "vendor_code": {"type": "text", "label": "Vendor code"},
        "welcome": {
            "type": "document",
            "label": "Welcome letter",
            "document": {"accept": ["pdf"], "max_mb": 5},
        },
    },
    "forms": {"start": form("name"), "gst": form("gstin")},
}


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in env_vars().items():
        monkeypatch.setenv(k, v)

    async def public(host: str, port: int) -> str:
        assert host == "erp.example.com"
        return IP

    monkeypatch.setattr(connectors, "address_of", public)


@pytest.fixture(scope="module")
def world() -> Iterator[World]:
    if not STORAGE_KEY:
        pytest.fail("set LOCAL_STORAGE_SERVICE_KEY: SERVICE_ROLE_KEY of `supabase status -o env`")
    with pytest.MonkeyPatch.context() as mp:
        for k, v in env_vars().items():
            mp.setenv(k, v)
        cfg = Config(str(INI))
        cfg.cmd_opts = argparse.Namespace(x=["db=platform"])
        command.upgrade(cfg, "head")
        clear()
        vault_sql("pilot", "delete from app.connections")
        cache_clear()
        with httpx.Client(timeout=15) as http:
            ensure_bucket(http, STORAGE_URL, STORAGE_KEY)

        async def setup() -> tuple[uuid.UUID, str, dict[str, uuid.UUID]]:
            client_id, slug = await register()
            vault_sql(
                "pilot",
                "insert into app.drafts (id, workflow, template_key) values (1, %s::jsonb, 'x')",
                json.dumps(WORKFLOW),
            )
            async with Stack() as stack:
                ctx = await stack.ctx(slug)
                await publish(ctx, stack.registry.engine(), None)
                person = {"email": f"legal1@{DOMAIN}", "name": "Asha", **ANY}
                seeded = await seed_users(ctx, [person])
            return client_id, slug, {"legal1": seeded[0].id}

        client_id, slug, users = asyncio.run(setup())
        vault_sql(
            "pilot", "update app.users set is_client_admin = true where id = %s", users["legal1"]
        )
        try:
            with TestClient(create_app()) as http:
                url = f"/owner/clients/{client_id}/connections"
                owner = bearer(token("owner", client=None))
                body = {
                    "url": "https://erp.example.com/vendors",
                    "kind": "hmac",
                    "secret": "a-long-shared-secret",
                }
                sent = http.put(f"{url}/erp", json=body, headers=owner)
                assert sent.status_code == 204, sent.text
                (row,) = http.get(url, headers=owner).json()
                assert (row["key"], row["host"]) == ("erp", "erp.example.com")
                assert "a-long-shared-secret" not in json.dumps(row)
                yield World(http, slug, users, {})
        finally:
            keys = [k for (k,) in vault_sql("pilot", "select key from app.files")]
            if keys:
                storage("DELETE", "object/files", json={"prefixes": keys})
            asyncio.run(platform_sql("delete from platform.clients where id = :i", i=client_id))
            clear()
            vault_sql("pilot", "delete from app.connections")
            cache_clear()
            with engine_client("pilot") as op:
                for d in op.get("deployment", params={"name": f"{slug}-release"}).json():
                    op.delete(f"deployment/{d['id']}", params={"cascade": "true"})


@pytest.fixture
def erp() -> Iterator[respx.Router]:
    """The ERP; the engine and the storage stay real."""
    with respx.mock(assert_all_called=False) as router:
        for host in ("localhost", "127.0.0.1"):
            router.route(host=host).pass_through()
        yield router


def work(world: World) -> Counter[str]:
    """One pass of the worker over the client's external tasks."""

    async def go() -> Counter[str]:
        resolver = Resolver(PlatformRegistry())
        try:
            ctx = await resolver.resolve(world.slug)
            assert ctx is not None
            return await external_tasks.run_client(ctx)
        finally:
            await resolver.aclose()

    return asyncio.run(go())


def until(world: World, outcome: str) -> None:
    """Work until a step ends as `outcome`: the engine opens it a moment after the one before."""
    seen = eventually(lambda: work(world), lambda c: bool(c))
    assert seen == Counter({outcome: 1})


def start(world: World, name: str) -> str:
    response = world.http.post(
        "/app/cases",
        json={"flow": "vendor", "values": {"name": name}},
        headers={**world.auth("legal1"), "Idempotency-Key": uuid.uuid4().hex},
    )
    assert response.status_code == 201, response.text
    return response.json()["code"]


def opened(world: World, code: str) -> Callable[[], list[str]]:
    return lambda: [t["name"] for t in world.get("legal1", "/app/tasks", scope="mine", case=code)]


def saved(code: str) -> list[tuple[Any, ...]]:
    """The connector submissions of the case: step, form, outcome, comment, and who."""
    return vault_sql(
        "pilot",
        "select s.task_def_key, s.form_key, s.outcome, s.comment, u.is_system"
        " from app.submissions s join app.cases c on c.id = s.case_id"
        " join app.users u on u.id = s.submitted_by"
        " where c.code = %s and starts_with(s.form_key, 'integration:') order by s.created_at",
        code,
    )


def test_a_refusal_goes_to_a_person_and_the_next_answer_is_saved(
    world: World, erp: respx.Router
) -> None:
    code = start(world, "Phoenix & Co")
    vendors = erp.post(ERP).respond(422, json={"message": "GSTIN isn't valid"})
    world.do("legal1", "gst", code, values={"gstin": "27AAAAA0000A1Z5"})
    until(world, "sent_back")
    assert eventually(opened(world, code)) == ["Enter GSTIN"]  # back, and no incident
    assert world.get("legal1", "/app/admin/attention") == []

    vendors.respond(200, json={"vendor": {"code": "V-90210"}})
    world.do("legal1", "gst", code, values={"gstin": "27AAPFU0939F1ZV"})
    until(world, "ran")  # the ERP
    until(world, "ran")  # the letter
    # the code the ERP gave skips "Ask for the code": it reached the engine too
    assert eventually(opened(world, code)) == ["Confirm"]
    sent = json.loads(vendors.calls.last.request.content)
    assert sent["data"] == {"name": "Phoenix & Co", "gstin": "27AAPFU0939F1ZV"}
    assert sent["case_code"] == code

    said = "erp.example.com answered 422: GSTIN isn't valid"
    assert saved(code) == [
        ("create_vendor", "integration:http_post", "refused", said, True),
        ("create_vendor", "integration:http_post", "done", None, True),
        ("letter", "integration:pdf_letter", "done", None, True),
    ]
    (task,) = world.get("legal1", "/app/tasks", scope="mine", case=code)
    shown = world.get("legal1", f"/app/tasks/{task['id']}")["show"]
    assert shown["vendor_code"] == "V-90210"
    assert shown["welcome"]["name"] == "Welcome Phoenix & Co.pdf"
    stored = storage("GET", f"object/files/{shown['welcome']['key']}")
    assert stored.content.startswith(b"%PDF-")
    (row,) = world.get("legal1", f"/app/cases/{code}/files")
    assert (row["name"], row["version"]) == ("Welcome Phoenix & Co.pdf", 1)

    case = world.get("legal1", f"/app/cases/{code}")
    did = [(e["task_name"], e["connector"]) for e in case["events"] if e["kind"] == "submitted"]
    assert [d for d in did if d[1]] == [
        ("Create vendor", "refused"),
        ("Create vendor", "done"),
        ("Write the letter", "done"),
    ]


def test_an_outage_needs_attention_and_a_person_can_do_the_step(
    world: World, erp: respx.Router
) -> None:
    code = start(world, "Orchid")
    erp.post(ERP).respond(500)
    world.do("legal1", "gst", code, values={"gstin": "27AAPFU0939F1ZV"})
    until(world, "retry")
    assert world.get("legal1", "/app/admin/attention") == []  # it tries again by itself
    assert work(world) == Counter()  # a minute from now

    with engine_client() as op:
        (task,) = op.get("external-task", params={"topicName": "zm.http_post"}).json()
        assert task["retries"] == 2
        op.put(f"external-task/{task['id']}/retries", json={"retries": 1}).raise_for_status()
        op.post(f"external-task/{task['id']}/unlock").raise_for_status()
    until(world, "retry")  # its last
    (item,) = world.get("legal1", "/app/admin/attention")
    assert (item["case_code"], item["stage"], item["step"]) == (code, "Setup", "Create vendor")
    assert item["message"] == "erp.example.com answered 500"
    assert [f["key"] for f in item["by_hand"]] == ["vendor_code"]

    # Retry, right away: nothing holds it
    at = f"/app/admin/attention/{item['id']}"
    assert world.http.post(f"{at}/retry", headers=world.auth("legal1")).status_code == 204
    until(world, "retry")
    (again,) = world.get("legal1", "/app/admin/attention")
    assert again["id"] != item["id"] and saved(code) == []

    at = f"/app/admin/attention/{again['id']}/by-hand"
    refused = world.http.post(at, json={"values": {}}, headers=world.auth("legal1"))
    assert refused.status_code == 422, refused.text
    done = world.http.post(
        at, json={"values": {"vendor_code": "V-77"}}, headers=world.auth("legal1")
    )
    assert done.status_code == 204, done.text
    assert world.get("legal1", "/app/admin/attention") == []
    assert saved(code) == [("create_vendor", "integration:http_post", "by_hand", None, False)]
    until(world, "ran")  # the letter, with the code the person gave
    assert eventually(opened(world, code)) == ["Confirm"]
    (row,) = world.get("legal1", "/app/tasks", scope="mine", case=code)
    assert world.get("legal1", f"/app/tasks/{row['id']}")["show"]["vendor_code"] == "V-77"
    gone = world.http.post(at, json={"values": {"vendor_code": "X"}}, headers=world.auth("legal1"))
    assert gone.status_code == 404
