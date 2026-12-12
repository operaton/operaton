"""Publish pieces without the stack (#23): the release resource, blocks, the endpoint's guards,
draft seeding and the sign-in look. The full flow runs in test_publish.py (`-m integration`)."""

import asyncio
import copy
import json
import uuid
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from zm_api import auth, publish, releases
from zm_api.context import Resolver
from zm_api.errors import (
    EngineMessage,
    NotFound,
    ServiceUnavailable,
    UnprocessableContent,
)
from zm_api.main import create_app
from zm_api.registry import Client
from zm_api.templates import load_templates
from zm_compiler import compile
from zm_schema import migrate

from .conftest import bearer, token


def matrix_retail() -> dict[str, Any]:
    return copy.deepcopy(next(t.workflow for t in load_templates() if t.key == "matrix-retail"))


def test_release_json_is_stable_and_changes_with_a_form_label() -> None:
    doc = matrix_retail()
    first = publish.release_json(compile(migrate(doc), "pilot-local"))
    assert first == publish.release_json(compile(migrate(copy.deepcopy(doc)), "pilot-local"))
    doc["fields"]["site_name"]["label"] = "Site name (as on the lease)"
    changed = compile(migrate(doc), "pilot-local")
    assert publish.release_json(changed) != first
    body = json.loads(first)
    assert set(body) == {"digest", "forms", "ui", "routing_vars", "process_keys"}
    # the BPMN itself doesn't change with a label: zm-release.json is what makes a new deployment
    assert changed.bpmn == compile(migrate(matrix_retail()), "pilot-local").bpmn


def test_blocks_used_lists_each_placed_block_once() -> None:
    ui = compile(migrate(matrix_retail()), "pilot-local").ui
    assert publish.blocks_used(ui) == {
        "case_fields": None,
        "case_header": None,
        "case_table": None,
        "case_tasks": None,
        "kpi_strip": None,
        "stage_pipeline": None,
        "task_inbox": None,
        "trend_chart": None,
        "welcome_hero": None,
    }
    assert publish.blocks_used({}) == {}


def test_an_invalid_draft_is_422() -> None:
    with pytest.raises(UnprocessableContent, match="can't be published"):
        publish._compile("pilot-local", {"schema_version": 2})
    broken = matrix_retail()
    broken["flows"][0]["stages"][0]["after"] = ["nowhere"]
    with pytest.raises(UnprocessableContent):
        publish._compile("pilot-local", broken)


@pytest.mark.parametrize("draft", [[], "workflow", None])
def test_a_non_object_draft_is_422_not_500(draft: Any) -> None:
    with pytest.raises(UnprocessableContent, match="JSON object"):
        publish._compile("pilot-local", draft)


@pytest.mark.usefixtures("address_unfillable")
def test_a_required_field_the_app_cant_fill_is_one_422_with_the_versioning_problems() -> None:
    """Publish and preview (#42) both compile through `_compile`; like /validate, it lists every
    problem at once."""
    draft = matrix_retail()
    # a type the app can't fill yet
    draft["fields"]["site_photos"] = {"type": "address", "label": "Photos", "required": True}
    published = [{"gone": {"type": "text", "label": "Gone"}}]  # a released field it deleted
    with pytest.raises(UnprocessableContent, match="can't be published") as e:
        publish._compile("pilot-local", draft, published)
    assert [x.path for x in e.value.errors or []] == [
        "forms.bd_site_details.sections[0].rows[4][0].field",
        "fields.gone",
    ]


class FakeRegistry:
    def __init__(self, rows: dict[str, Client]) -> None:
        self.rows = rows

    async def __call__(self, slug: str) -> Client | None:
        return self.rows.get(slug)


class FakePlatform:
    """Stands in for app.state.platform; `get_client` is patched, so the connection is unused."""

    def engine(self) -> "FakePlatform":
        return self

    @asynccontextmanager
    async def connect(self):  # noqa: ANN201
        yield None

    async def aclose(self) -> None:
        return None


@pytest.fixture
def api(rows: dict[str, Client], monkeypatch: pytest.MonkeyPatch) -> TestClient:
    async def get_client(_conn: Any, by: str, value: Any) -> Client | None:
        assert by == "id"
        return next((row for row in rows.values() if row.id == value), None)

    monkeypatch.setattr(publish, "get_client", get_client)
    app = create_app(resolver=Resolver(FakeRegistry(rows)))
    app.state.platform = FakePlatform()
    return TestClient(app)


def test_publish_needs_an_owner_token(api: TestClient, rows: dict[str, Client]) -> None:
    url = f"/owner/clients/{rows['pilot-local'].id}/publish"
    assert api.post(url).status_code == 401
    assert api.post(url, headers=bearer(token("client"))).status_code == 403


def test_publish_of_an_unknown_client_is_404(api: TestClient) -> None:
    response = api.post(
        f"/owner/clients/{uuid.uuid4()}/publish",
        headers=bearer(token("owner", client=None)),
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "No such client"


def test_publish_of_a_client_not_ready_is_503(api: TestClient, rows: dict[str, Client]) -> None:
    from dataclasses import replace

    rows["pilot-local"] = replace(rows["pilot-local"], status="provisioning")
    response = api.post(
        f"/owner/clients/{rows['pilot-local'].id}/publish",
        headers=bearer(token("owner", client=None)),
    )
    assert response.status_code == 503


def test_seed_draft_refuses_an_unknown_template() -> None:
    with pytest.raises(NotFound, match="No template"):
        asyncio.run(releases.seed_draft(None, "../../etc/passwd"))  # type: ignore[arg-type]


def test_cli_drafts_seed_reports_an_unknown_client(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    from zm_api import cli

    class NoClients:
        async def resolve(self, slug: str) -> None:
            return None

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr(cli, "Resolver", lambda *_: NoClients())
    monkeypatch.setattr(cli, "PlatformRegistry", lambda: None)
    assert cli.main(["drafts", "seed", "--client", "nobody", "--template", "qsr"]) == 1
    assert "no client nobody" in capsys.readouterr().err
    assert cli.main(["drafts", "publish", "--client", "nobody"]) == 1
    assert "no client nobody" in capsys.readouterr().err


@pytest.mark.parametrize("active", [None, 3])
def test_cli_drafts_publish_if_none_skips_a_client_with_a_release(
    monkeypatch: pytest.MonkeyPatch, capsys, active: int | None
) -> None:
    """#187: local setup publishes the seeded draft once, never a second release on a rerun."""
    from types import SimpleNamespace

    from zm_api import cli

    class Db:
        @asynccontextmanager
        async def connect(self):  # type: ignore[no-untyped-def]
            yield None

    class One:
        async def resolve(self, slug: str) -> Any:
            return SimpleNamespace(db=Db())

        async def aclose(self) -> None:
            return None

    published: list[Any] = []

    async def active_release(_conn: Any) -> Any:
        return None if active is None else SimpleNamespace(version=active)

    async def fake_publish(ctx: Any, engine: Any, by: Any) -> Any:
        published.append(by)
        return SimpleNamespace(version=1)

    monkeypatch.setattr(cli, "Resolver", lambda *_: One())
    monkeypatch.setattr(cli, "PlatformRegistry", lambda: SimpleNamespace(engine=lambda: None))
    monkeypatch.setattr(cli.releases, "active_release", active_release)
    monkeypatch.setattr(cli.publish, "publish", fake_publish)
    assert cli.main(["drafts", "publish", "--client", "pilot-local", "--if-none"]) == 0
    out = capsys.readouterr().out
    if active is None:
        assert published == [None] and "published v1" in out
    else:
        assert published == [] and "v3 is active" in out


def test_sign_in_look_falls_back_when_the_vault_is_unreachable(rows: dict[str, Client]) -> None:
    resolver = Resolver(FakeRegistry(rows))

    async def go() -> tuple[str, str | None]:
        try:
            return await auth._look(resolver, rows["pilot-local"])
        finally:
            await resolver.aclose()

    assert asyncio.run(go()) == ("quartz", None, {})


def test_sign_in_look_reads_the_active_release(
    rows: dict[str, Client], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Ctx:
        class db:  # noqa: N801
            @staticmethod
            @asynccontextmanager
            async def connect():  # noqa: ANN205
                yield None

    class OneClient:
        async def context(self, row: Client) -> Ctx:
            return Ctx()

    async def active(_conn: Any) -> Any:
        return type("R", (), {"ui": {"theme": "quartz", "accent": "copper"}})()

    monkeypatch.setattr(releases, "active_release", active)
    assert asyncio.run(auth._look(OneClient(), rows["pilot-local"])) == (
        "quartz",
        "copper",
        {"theme": "quartz", "accent": "copper"},
    )  # type: ignore[arg-type]

    async def none(_conn: Any) -> None:
        return None

    monkeypatch.setattr(releases, "active_release", none)
    assert asyncio.run(auth._look(OneClient(), rows["pilot-local"])) == ("quartz", None, {})  # type: ignore[arg-type]


BASE = "http://operaton.test/engine-rest"


@respx.mock
def test_groups_are_created_once_even_when_two_publishes_race() -> None:
    from zm_api.operaton import OperatonClient

    op = OperatonClient(BASE, auth=("zm-service", "pw"), client="pilot-local")
    ctx = type("Ctx", (), {"operaton": op})()
    release = compile(migrate(matrix_retail()), "pilot-local")
    names = {g.id: g.name for g in release.groups}
    existing = {"bd__L1"}
    raced = {"bd__L2"}  # another publish creates it between our read and our create

    def get_group(request):  # noqa: ANN001, ANN202
        gid = request.url.path.rsplit("/", 1)[-1]
        if gid in existing:
            return httpx.Response(200, json={"id": gid, "name": names[gid]})
        return httpx.Response(404, json={"type": "InvalidRequestException", "message": "none"})

    def create(request):  # noqa: ANN001, ANN202
        gid = json.loads(request.content)["id"]
        if gid in raced:
            existing.add(gid)
            return httpx.Response(400, json={"type": "BadUserRequestException", "message": "dup"})
        existing.add(gid)
        return httpx.Response(204)

    respx.get(url__regex=rf"{BASE}/group/[^/]+$").mock(side_effect=get_group)
    created = respx.post(f"{BASE}/group/create").mock(side_effect=create)
    asyncio.run(publish._ensure_groups(ctx, release))  # type: ignore[arg-type]
    assert existing == {g.id for g in release.groups}
    assert created.call_count == len(release.groups) - 1  # bd__L1 already existed

    # a refused create where the group still doesn't exist stops the publish
    respx.post(f"{BASE}/group/create").respond(500, json={"type": "X", "message": "boom"})
    existing.clear()
    with pytest.raises(NotFound):
        asyncio.run(publish._ensure_groups(ctx, release))  # type: ignore[arg-type]
    asyncio.run(op.aclose())


@respx.mock
def test_a_renamed_level_updates_the_group_name() -> None:
    from zm_api.operaton import OperatonClient

    op = OperatonClient(BASE, auth=("zm-service", "pw"), client="pilot-local")
    ctx = type("Ctx", (), {"operaton": op})()
    release = compile(migrate(matrix_retail()), "pilot-local")
    names = {g.id: g.name for g in release.groups}
    names["legal__L1"] = "Legal L1 · old name"
    respx.get(url__regex=rf"{BASE}/group/[^/]+$").mock(
        side_effect=lambda r: httpx.Response(
            200,
            json={
                "id": r.url.path.rsplit("/", 1)[-1],
                "name": names[r.url.path.rsplit("/", 1)[-1]],
            },
        )
    )
    renamed = respx.put(f"{BASE}/group/legal__L1").respond(204)
    others = respx.put(url__regex=rf"{BASE}/group/(?!legal__L1$)[^/]+$").respond(204)
    asyncio.run(publish._ensure_groups(ctx, release))  # type: ignore[arg-type]
    assert renamed.call_count == 1 and not others.called
    assert json.loads(renamed.calls[0].request.content)["name"] != "Legal L1 · old name"
    asyncio.run(op.aclose())


def test_a_database_failure_is_503_with_a_retry_hint() -> None:
    class Db:
        def begin(self):  # noqa: ANN202
            raise OSError("connection refused")

    client = type("C", (), {"slug": "pilot-local", "id": uuid.uuid4()})()
    ctx = type("Ctx", (), {"db": Db(), "client": client})()
    with pytest.raises(ServiceUnavailable, match="publish again"):
        asyncio.run(publish.publish(ctx, None, None))  # type: ignore[arg-type]


def test_an_engine_refusal_lists_each_message_with_its_resource() -> None:
    from .test_operaton_client import PARSE_REFUSAL

    assert publish.engine_messages(PARSE_REFUSAL["details"]) == [
        EngineMessage(
            resource="zm_pilot__store_launch__legal.bpmn",
            message=PARSE_REFUSAL["details"]["zm_pilot__store_launch__legal.bpmn"]["errors"][0][
                "message"
            ],
            elements=["ma_note_gw"],
        )
    ]


def test_publish_answers_400_with_the_engines_reasons(
    api: TestClient, rows: dict[str, Client], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Route → `publish()` → `_deploy()`: only the vault and the engine are stand-ins."""
    from zm_api.operaton import OperatonError

    from .test_operaton_client import PARSE_REFUSAL

    class Conn:
        async def execute(self, *_: Any) -> None:  # the advisory lock
            return None

    class Db:
        @asynccontextmanager
        async def begin(self):  # noqa: ANN202
            yield Conn()

    async def draft(*_: Any, **__: Any) -> dict[str, Any]:
        return matrix_retail()

    async def empty(*_: Any) -> Any:
        return []

    monkeypatch.setattr(releases, "get_draft", draft)
    monkeypatch.setattr(releases, "published_fields", empty)
    monkeypatch.setattr(publish.decisions, "load", lambda _conn: asyncio.sleep(0, {}))
    monkeypatch.setattr(publish, "_ensure_groups", empty)
    monkeypatch.setattr(releases, "active_release", lambda _conn: asyncio.sleep(0, None))
    refusal = OperatonError("deploy", 400, "ParseException", PARSE_REFUSAL["details"])
    row = rows["pilot-local"]
    ctx = type("Ctx", (), {"db": Db(), "client": row, "operaton": _Engine(refusal)})()

    async def context(_row: Client) -> Any:
        return ctx

    monkeypatch.setattr(api.app.state.resolver, "context", context)  # type: ignore[attr-defined]
    response = api.post(
        f"/owner/clients/{row.id}/publish", headers=bearer(token("owner", client=None))
    )
    assert response.status_code == 400, response.text
    (message,) = response.json()["engine"]
    assert message["resource"] == "zm_pilot__store_launch__legal.bpmn"
    assert message["elements"] == ["ma_note_gw"]
    assert "only one outgoing sequence flow" in message["message"]


class _Engine:
    def __init__(self, error: Exception | None) -> None:
        self.error = error

    async def deploy(self, name: str, files: dict[str, str], source: str) -> dict[str, Any]:
        if self.error:
            raise self.error
        return {"id": f"{name}:{source}:{len(files)}"}


def test_deploy_turns_the_engines_parse_report_into_a_400_and_passes_other_errors_on() -> None:
    from zm_api.operaton import OperatonError

    from .test_operaton_client import PARSE_REFUSAL

    files = {"a.bpmn": "<x/>"}
    assert (
        asyncio.run(publish._deploy(_Engine(None), "c", files))["id"]
        == f"c-release:{publish.SOURCE}:1"
    )

    with pytest.raises(publish.BadRequest) as refused:
        asyncio.run(
            publish._deploy(
                _Engine(OperatonError("deploy", 400, "ParseException", PARSE_REFUSAL["details"])),
                "c",
                files,
            )
        )
    assert refused.value.engine == publish.engine_messages(PARSE_REFUSAL["details"])

    unreadable = OperatonError("deploy", 400, "ParseException", {})
    with pytest.raises(OperatonError) as kept:
        asyncio.run(publish._deploy(_Engine(unreadable), "c", files))
    assert kept.value is unreadable

    down = OperatonError("deploy", 503, None)
    with pytest.raises(OperatonError) as passed:
        asyncio.run(publish._deploy(_Engine(down), "c", files))
    assert passed.value is down


def test_publish_warns_for_a_used_role_nobody_holds() -> None:
    """AC3: the warning names the role, where it is used and what to do; it never blocks."""
    doc = matrix_retail()
    doc["org"]["roles"] = [{"key": "cfo", "name": "CFO"}, {"key": "coo", "name": "COO"}]
    doc["flows"][0]["start"]["performers"].append({"role": "cfo"})
    doc["flows"][0]["stages"][0]["tasks"][0]["performer"] = {"role": "coo"}
    wf = migrate(doc)
    task = doc["flows"][0]["stages"][0]["tasks"][0]["id"]
    assert publish.role_warnings(wf, {"cfo", "coo"}) == ()
    assert publish.role_warnings(wf, {"coo"}) == (
        'Nobody holds the role "CFO" (cfo), used by start of store_launch; its steps reach no one'
        " until a client admin assigns it on People",
    )
    (warning,) = publish.role_warnings(wf, set())[1:]
    assert f'"COO" (coo), used by task {task};' in warning
    assert publish.role_warnings(migrate(matrix_retail()), set()) == ()  # no roles, no warnings
    assert "warnings" in publish.PublishOut.model_fields


def test_a_rule_table_row_no_case_reaches_is_a_warning() -> None:
    """Issue 228: a `first` table's row an earlier one covers never blocks Publish."""
    from pathlib import Path

    from zm_schema import migrate

    path = Path(__file__).parents[3] / "packages/schema/tests/valid/rule_tables.json"
    doc = json.loads(path.read_text())
    assert publish.rule_warnings(migrate(doc)) == ()
    rows = doc["rules"]["approver_matrix"]["rows"]
    doc["rules"]["approver_matrix"]["rows"] = [rows[2], rows[0]]
    assert publish.rule_warnings(migrate(doc)) == (
        "Rule table approver_matrix: row 2 is never reached: row 1 matches every case it does",
    )
