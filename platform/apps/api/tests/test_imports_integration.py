"""Imports from a sheet (S3-59) against the local stack: `pytest -m integration` after dev-up.sh.

pilot runs Matrix Retail with a Cities list. A 36-site sheet is imported through the API: 18
sites in Legal and Finance ("LOI signed"), 2 in Legal with Finance done, 12 launched with their
launch dates and 4 dropped in Legal. Then the same sheet again, a small batch undone, people
invited and list rows loaded.
"""

import argparse
import asyncio
import base64
import io
import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from openpyxl import Workbook

from zm_api.main import create_app
from zm_api.publish import publish
from zm_api.releases import cache_clear
from zm_api.users import seed_users

from .conftest import eventually
from .test_cases_integration import LEGAL, USERS, World, engine_client, env_vars
from .test_publish import INI, platform_sql, register, vault_sql
from .test_tasks import Stack
from .test_tasks_unit import matrix_retail

pytestmark = pytest.mark.integration

DOMAIN = "imports.test"
FLOW = "store_launch"
HEADERS = ["Site ID", "Site", "City", "Rent", "Status", "LOI date", "Launch date"]
STATUSES = {
    "LOI signed": {"stages": ["legal", "finance"]},
    "Legal": {"stages": ["legal"]},
    "Launched": {"outcome": "completed"},
    "Dropped": {"outcome": "closed", "stages": ["legal"]},
}


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in env_vars().items():
        monkeypatch.setenv(k, v)


def workflow() -> dict[str, Any]:
    doc = matrix_retail()
    doc["lists"] = [
        {
            "key": "cities",
            "label": "Cities",
            "columns": [
                {"key": "name", "label": "Name"},
                {"key": "tier", "label": "Tier", "type": "number"},
            ],
        }
    ]
    return doc


def clear() -> None:
    for table in (
        "app.cases",
        "app.case_counters",
        "app.list_rows",
        "app.imports",
        "app.import_mappings",
        "app.releases",
        "app.drafts",
    ):
        vault_sql("pilot", f"delete from {table}")
    vault_sql("pilot", "delete from app.users where email like %s", f"%@{DOMAIN}")


@pytest.fixture(scope="module")
def world() -> Iterator[World]:
    with pytest.MonkeyPatch.context() as mp:
        for k, v in env_vars().items():
            mp.setenv(k, v)
        cfg = Config(str(INI))
        cfg.cmd_opts = argparse.Namespace(x=["db=platform"])
        command.upgrade(cfg, "head")
        clear()
        cache_clear()

        async def setup() -> tuple[uuid.UUID, str, dict[str, uuid.UUID]]:
            client_id, slug = await register("pilot", "pilot")
            vault_sql(
                "pilot",
                "insert into app.drafts (id, workflow, template_key) values (1, %s::jsonb, 'x')",
                json.dumps(workflow()),
            )
            async with Stack() as stack:
                ctx = await stack.ctx(slug)
                await publish(ctx, stack.registry.engine(), None)
                seeded = await seed_users(
                    ctx,
                    [
                        {"email": f"{u}@{DOMAIN}", "name": u.title(), "department": d, "level": n}
                        for u, (d, n) in {**USERS, "admin": ("management", 1)}.items()
                    ],
                )
            return client_id, slug, {s.email.split("@")[0]: s.id for s in seeded}

        client_id, slug, users = asyncio.run(setup())
        vault_sql(
            "pilot", "update app.users set is_client_admin = true where id = %s", users["admin"]
        )
        try:
            with TestClient(create_app()) as http:
                yield World(http, slug, users, {})
        finally:
            asyncio.run(platform_sql("delete from platform.clients where id = :i", i=client_id))
            clear()
            cache_clear()
            with engine_client("pilot") as op:
                for d in op.get("deployment", params={"name": f"{slug}-release"}).json():
                    op.delete(f"deployment/{d['id']}", params={"cascade": "true"})


def xlsx(rows: list[list[Any]]) -> bytes:
    book = Workbook()
    for r in rows:
        book.active.append(r)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def sites(prefix: str = "S") -> bytes:
    rows: list[list[Any]] = [HEADERS]
    for n in range(1, 37):
        status = (
            "LOI signed"
            if n <= 18
            else "Legal"
            if n <= 20
            else "Launched"
            if n <= 32
            else "Dropped"
        )
        launch = f"15/{(n % 6) + 1:02}/2025" if status == "Launched" else None
        rows.append(
            [f"{prefix}-{n:02}", f"Site {n}", "Bengaluru", "2,20,000", status, "05/03/2025", launch]
        )
    return xlsx(rows)


def post(w: World, path: str, body: Any = None, status: int = 200) -> Any:
    response = w.http.post(path, json=body, headers=w.auth("admin"))
    assert response.status_code == status, response.text
    return response.json()


def upload(w: World, kind: str, target: str | None, name: str, data: bytes) -> dict[str, Any]:
    body = {
        "kind": kind,
        "target": target,
        "file_name": name,
        "content": base64.b64encode(data).decode(),
    }
    return post(w, "/app/admin/imports", body, 201)


def run_all(w: World, import_id: str) -> dict[str, Any]:
    while not (progress := post(w, f"/app/admin/imports/{import_id}/run"))["done"]:
        assert progress["position"] > 0
    return progress


def site_mapping(found: dict[str, Any]) -> dict[str, Any]:
    """What the admin confirms: the suggested columns, the two headers too short to suggest a
    field for ("Rent" could be Monthly rent or Rent terms), the statuses and the dates."""
    return {
        **found["mapping"],
        "columns": {**found["mapping"]["columns"], "Site": "site_name", "Rent": "monthly_rent"},
        "statuses": STATUSES,
        "dates": {"bd_loi": {"ended": "LOI date"}, "launch": {"ended": "Launch date"}},
    }


def codes(prefix: str) -> dict[str, str]:
    rows = vault_sql(
        "pilot",
        "select imported_ref, code from app.cases where imported_ref like %s",
        f"{prefix}-%",
    )
    return dict(rows)


def open_keys(code: str) -> set[str]:
    with engine_client() as op:
        found = op.get("task", params={"processInstanceBusinessKey": code}).json()
    return {t["taskDefinitionKey"] for t in found}


@pytest.fixture(scope="module")
def imported(world: World) -> dict[str, str]:
    found = upload(world, "cases", FLOW, "sites.xlsx", sites())
    assert found["total"] == 36 and found["mapping"]["id_column"] == "Site ID"
    assert set(found["values"]["Status"]) == set(STATUSES)
    dry = post(world, f"/app/admin/imports/{found['id']}/dry-run", site_mapping(found))
    assert (len(dry["rows"]), dry["ready"], dry["refused"]) == (36, 36, 0)
    done = run_all(world, found["id"])
    assert (done["imported"], done["failed"], done["status"]) == (36, 0, "done")
    world.codes = codes("S")
    world.codes["import"] = found["id"]
    return world.codes


def test_loi_signed_sites_have_open_legal_tasks(world: World, imported: dict[str, str]) -> None:
    code = imported["S-01"]
    keys = eventually(lambda: open_keys(code), lambda k: "legal_dd_checklist" in k)
    assert "legal_dd_checklist" in keys and "fin_ca_entry" in keys
    case = world.get("bd1", f"/app/cases/{code}")
    states = {s["key"]: s["state"] for s in case["stages"]}
    assert states["bd_loi"] == "done" and states["legal"] == states["finance"] == "open"
    # the case page's fields are the start form's; a later stage's value is in the field's history
    assert (case["fields"]["site_name"], case["fields"]["city"]) == ("Site 1", "Bengaluru")
    rent = world.get("bd1", f"/app/cases/{code}/history", field="monthly_rent")["entries"]
    assert [e["new"] for e in rent] == [220000]


def test_launched_sites_are_completed_and_counted_in_their_launch_month(
    world: World, imported: dict[str, str]
) -> None:
    case = world.get("bd1", f"/app/cases/{imported['S-21']}")
    assert case["status"] == "completed"
    assert {s["state"] for s in case["stages"]} == {"done"}
    months = vault_sql(
        "pilot",
        "select to_char(ended_at, 'YYYY-MM'), count(*) from app.wh_v2_stages('-infinity')"
        " where stage = 'launch' group by 1 order by 1",
    )
    assert sum(n for _, n in months) == 12
    assert all(m.startswith("2025-0") for m, _ in months)
    dropped = world.get("bd1", f"/app/cases/{imported['S-33']}")
    assert dropped["status"] == "closed"


def test_legal_with_finance_done_reaches_design(world: World, imported: dict[str, str]) -> None:
    code = imported["S-19"]
    eventually(lambda: open_keys(code), lambda k: "legal_dd_checklist" in k)
    assert "fin_ca_entry" not in open_keys(code)
    for user, task, body in LEGAL:
        world.do(user, task, code, **body)
    assert eventually(lambda: open_keys(code), lambda k: "design_allocate" in k) == {
        "design_allocate"
    }


def test_the_same_sheet_twice_imports_nothing(world: World, imported: dict[str, str]) -> None:
    found = upload(world, "cases", FLOW, "sites.xlsx", sites())
    assert found["mapping"]["statuses"]  # the saved mapping comes back
    dry = post(world, f"/app/admin/imports/{found['id']}/dry-run", site_mapping(found))
    assert (dry["ready"], dry["skipped"]) == (0, 36)
    done = run_all(world, found["id"])
    assert (done["imported"], done["skipped"]) == (0, 36)


def test_an_unmapped_status_is_refused_by_name(world: World, imported: dict[str, str]) -> None:
    data = xlsx([HEADERS, ["X-1", "Odd", "Pune", 1, "On hold", None, None]])
    found = upload(world, "cases", FLOW, "odd.xlsx", data)
    dry = post(world, f"/app/admin/imports/{found['id']}/dry-run", site_mapping(found))
    assert dry["refused"] == 1
    assert dry["rows"][0]["errors"] == ["The status 'On hold' isn't mapped to a stage"]


def test_an_untouched_batch_is_undone_and_a_worked_one_isnt(
    world: World, imported: dict[str, str]
) -> None:
    """A running and an ended instance: both gone, with their history."""
    small = upload(
        world,
        "cases",
        FLOW,
        "u1.xlsx",
        xlsx([HEADERS, ["U-1", "U1", "Pune", 1, "Legal", None, None]]),
    )
    launched = ["U-2", "U2", "Pune", 1, "Launched", None, "01/01/2025"]
    found = upload(world, "cases", FLOW, "u2.xlsx", xlsx([HEADERS, launched]))
    for f in (found, small):
        post(world, f"/app/admin/imports/{f['id']}/dry-run", site_mapping(f))
        run_all(world, f["id"])
    made = codes("U")
    instances = [
        r[0]
        for r in vault_sql(
            "pilot", "select process_instance_id from app.cases where imported_ref like 'U-%%'"
        )
    ]
    assert post(world, f"/app/admin/imports/{small['id']}/undo")["count"] == 1
    assert post(world, f"/app/admin/imports/{found['id']}/undo")["count"] == 1
    assert codes("U") == {} and len(made) == 2
    with engine_client() as op:
        for i in instances:
            assert op.get(f"history/process-instance/{i}").status_code == 404
    # the big batch has had Legal's steps done since (the join test): it stays
    world.http.post(f"/app/admin/imports/{imported['import']}/undo", headers=world.auth("admin"))
    assert len(codes("S")) == 36


def test_people_are_invited_with_department_level_and_manager(world: World) -> None:
    body = (
        "Name,Email,Department,Level,Manager email\n"
        f"Asha,asha@{DOMAIN},Legal,1,legal2@{DOMAIN}\n"
        f"Ravi,ravi@{DOMAIN},bd,2,asha@{DOMAIN}\n"
    ).encode()
    found = upload(world, "people", None, "people.csv", body)
    assert found["mapping"]["columns"]["Manager email"] == "manager_email"
    assert "region" not in {f["key"] for f in found["fields"]}  # no regions here
    dry = post(world, f"/app/admin/imports/{found['id']}/dry-run", found["mapping"])
    assert dry["ready"] == 2
    assert run_all(world, found["id"])["imported"] == 2
    rows = vault_sql(
        "pilot",
        "select u.email, u.status, m.department, m.level, b.email from app.users u"
        " join app.memberships m on m.user_id = u.id left join app.users b on b.id = u.reports_to"
        " where u.email in (%s, %s) order by u.email",
        f"asha@{DOMAIN}",
        f"ravi@{DOMAIN}",
    )
    assert rows == [
        (f"asha@{DOMAIN}", "invited", "legal", 1, f"legal2@{DOMAIN}"),
        (f"ravi@{DOMAIN}", "invited", "bd", 2, f"asha@{DOMAIN}"),
    ]


def test_list_rows_load_once_and_undo_deactivates_them(world: World) -> None:
    body = b"City,Tier\nPune,2\nMysuru,3\n"
    found = upload(world, "list", "cities", "cities.csv", body)
    assert found["mapping"]["columns"] == {"City": "name", "Tier": "tier"} or found["mapping"][
        "columns"
    ] == {"Tier": "tier"}
    mapping = {"columns": {"City": "name", "Tier": "tier"}}
    post(world, f"/app/admin/imports/{found['id']}/dry-run", mapping)
    assert run_all(world, found["id"])["imported"] == 2
    again = upload(world, "list", "cities", "cities.csv", body)
    assert post(world, f"/app/admin/imports/{again['id']}/dry-run", mapping)["skipped"] == 2
    listed = world.http.get("/app/admin/imports", headers=world.auth("admin")).json()
    assert listed[0]["id"] == again["id"]
    assert post(world, f"/app/admin/imports/{found['id']}/undo")["count"] == 2
    [(active,)] = vault_sql("pilot", "select count(*) from app.list_rows where active")
    assert active == 0
