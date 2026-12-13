"""Connector steps (#245): what is sent, and what each answer does to the case. The real engine's
half (the error boundary, the incident, Retry) is in test_connectors_integration.py."""

import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import respx

from zm_api import connections, hooks
from zm_worker import connectors, external_tasks, invites

SYSTEM = uuid.uuid4()
ASHA = uuid.uuid4()
FIELDS = {
    "site_name": {"type": "text", "label": "Site name"},
    "rent": {"type": "currency", "label": "Rent"},
    "starts": {"type": "date", "label": "Starts on"},
    "city": {"type": "select", "label": "City", "options": [{"id": "pnq", "label": "Pune"}]},
    "owner": {"type": "user", "label": "Owner"},
    "note": {"type": "text", "label": "Note"},
    "vendor_code": {"type": "text", "label": "Vendor code"},
    "letter": {
        "type": "document",
        "label": "LOI",
        "document": {"accept": ["pdf"], "max_mb": 5},
    },
}
VALUES = {
    "site_name": "Phoenix & Co <Pune>",
    "rent": 1234567.5,
    "starts": "2027-04-01",
    "city": "pnq",
    "owner": str(ASHA),
}
POST = {
    "connector": "http_post",
    "connection": "erp",
    "inputs": {
        "name": {"field": "site_name"},
        "rent": {"field": "rent"},
        "owner": {"field": "owner"},
        "note": {"field": "note"},
        "line": "{{city}} from {{ starts }}",
        "kind": 2,
    },
    "outputs": {"vendor.code": "vendor_code"},
}
SECRET = "a-long-shared-secret"
IP = "93.184.216.34"
TASK = {"id": "t1", "activityId": "create_vendor", "businessKey": "MX-0007", "retries": None}


class World:
    """The case and the engine around one step; `saved` is what the step left on the case."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, integration: dict[str, Any]) -> None:
        self.saved: list[connections.Run] = []
        self.calls: list[tuple[Any, ...]] = []
        self.files: dict[str, bytes] = {}
        self.rows: list[dict[str, Any]] = []
        self.engine_down = False
        self.connection: dict[str, Any] | None = {
            "url": "https://erp.example.com/vendors?x=1",
            "kind": "hmac",
            "secret": SECRET,
        }
        world = self

        class Engine:
            async def complete_external(self, task: str, worker: str, values: Any) -> None:
                if world.engine_down:
                    raise httpx.ConnectError("down")
                world.calls.append(("complete", values))

            async def external_failure(self, t: str, w: str, why: str, left: int, ms: int) -> None:
                world.calls.append(("failure", why, left, ms))

            async def external_bpmn_error(self, t: str, w: str, code: str, why: str) -> None:
                world.calls.append(("error", code, why))

        class Conn:
            async def execute(self, stmt: Any, params: Any = None) -> Any:
                world.rows.append(params)
                return SimpleNamespace(scalar_one_or_none=lambda: "asha@example.com")

        class Db:
            async def __aenter__(self) -> Conn:
                return Conn()

            async def __aexit__(self, *_: Any) -> None: ...

            def connect(self) -> "Db":
                return self

            begin = connect

        async def put(key: str, data: bytes) -> None:
            self.files[key] = data

        self.ctx: Any = SimpleNamespace(
            operaton=Engine(),
            db=Db(),
            storage=SimpleNamespace(put=put),
            client=SimpleNamespace(slug="acme"),
        )
        case: Any = SimpleNamespace(id=uuid.uuid4(), code="MX-0007", flow="f")
        step = connectors.Step(
            self.ctx,
            case,
            {"fields": FIELDS},
            "create_vendor",
            integration,
            "t1",
            VALUES,
            {str(ASHA): "Asha Rao"},
            SYSTEM,
        )

        async def load(ctx: Any, task: Any) -> Any:
            return step, self.saved[0] if self.saved else None

        async def save_run(
            ctx: Any, c: Any, sid: str, it: Any, task: str, by: Any, run: Any
        ) -> Any:
            assert (sid, task, by) == ("create_vendor", "t1", SYSTEM)
            if not self.saved:
                self.saved.append(run)
            return {"vendor_code": run.values["vendor_code"]} if "vendor_code" in run.values else {}

        async def found(conn: Any, key: str) -> Any:
            assert key == "erp"
            return self.connection

        async def address_of(host: str, port: int) -> str:
            assert (host, port) == ("erp.example.com", 443)
            return IP

        monkeypatch.setattr(connectors, "load", load)
        monkeypatch.setattr(connections, "save_run", save_run)
        monkeypatch.setattr(connections, "load", found)
        monkeypatch.setattr(connectors, "address_of", address_of)

    def run(self, **task: Any) -> str:
        return asyncio.run(external_tasks.handle_connector(self.ctx, {**TASK, **task}))


def erp(status: int = 200, **answer: Any) -> respx.Route:
    return respx.post(f"https://{IP}/vendors?x=1").respond(status, **answer)


@respx.mock
def test_the_erp_gets_the_mapped_fields_signed_and_its_code_is_saved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = World(monkeypatch, POST)
    route = erp(json={"vendor": {"code": 90210}})
    assert world.run() == "ran"
    request = route.calls.last.request
    assert json.loads(request.content) == {
        "case_code": "MX-0007",
        "step": "create_vendor",
        "data": {
            "name": "Phoenix & Co <Pune>",
            "rent": 1234567.5,
            "owner": "Asha Rao",
            "note": None,
            "line": "Pune from 1 Apr 2027",
            "kind": 2,
        },
    }
    assert request.headers["host"] == "erp.example.com"
    assert request.extensions["sni_hostname"] == "erp.example.com"  # the certificate's name
    assert request.headers["x-zm-delivery"] == "t1"  # the same on every try
    # the same signature our own webhooks check
    assert hooks.authentic({"kind": "hmac", "secret": SECRET}, request.content, request.headers)
    assert world.saved == [connections.Run({"vendor_code": "90210"}, "done", None)]
    assert world.calls == [("complete", {"vendor_code": "90210"})]


@respx.mock
def test_a_run_saved_before_a_crash_is_completed_not_sent_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = World(monkeypatch, POST)
    route = erp(json={"vendor": {"code": "V1"}})
    world.engine_down = True
    assert world.run() == "retry"
    world.engine_down = False
    assert world.run() == "resumed"
    assert route.call_count == 1
    assert world.calls[-1] == ("complete", {"vendor_code": "V1"})


@respx.mock
@pytest.mark.parametrize(("left", "then", "wait"), [(None, 2, 60_000), (2, 1, 600_000), (1, 0, 0)])
def test_an_outage_is_tried_again_after_1_then_10_minutes_then_an_incident(
    monkeypatch: pytest.MonkeyPatch, left: int | None, then: int, wait: int
) -> None:
    world = World(monkeypatch, POST)
    erp(503, json={"message": "maintenance"})
    assert world.run(retries=left) == "retry"
    said = "erp.example.com answered 503: maintenance"
    assert world.calls == [("failure", said, then, wait)]
    assert world.saved == []


@respx.mock
def test_refused_data_goes_to_on_error_with_the_reason_else_it_is_an_incident(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = World(monkeypatch, {**POST, "on_error": {"to": "fix_it"}})
    erp(422, json={"detail": "GSTIN is not valid"})
    said = "erp.example.com answered 422: GSTIN is not valid"
    assert world.run() == "sent_back"
    assert world.calls == [("error", "ZM_http_post_FAILED", said)]
    assert world.saved == [connections.Run({}, "refused", said)]

    world = World(monkeypatch, POST)
    assert world.run() == "refused"
    assert world.calls == [("failure", said, 0, 0)]
    assert world.saved == []


@respx.mock
@pytest.mark.parametrize(
    ("status", "answer", "says"),
    [
        (200, {"json": {"vendor": {}}}, "answered without 'vendor.code'"),
        (200, {"text": "<html>"}, "answered without 'vendor.code'"),
        (200, {"json": {"vendor": {"code": ["V1"]}}}, "/vendor_code"),
        (200, {"content": b"x" * (connectors.MAX_ANSWER + 1)}, "more than 1 MB"),
        (302, {"headers": {"location": "https://10.0.0.1/"}}, "redirects aren't followed"),
        (401, {}, "check the connection's URL and secret"),
    ],
)
def test_an_answer_we_cant_use_is_an_incident_even_with_on_error(
    monkeypatch: pytest.MonkeyPatch, status: int, answer: dict[str, Any], says: str
) -> None:
    world = World(monkeypatch, {**POST, "on_error": {"to": "fix_it"}})
    route = erp(status, **answer)
    assert world.run() == "refused"
    ((kind, said, left, _),) = world.calls
    assert (kind, left, route.call_count) == ("failure", 0, 1) and says in said
    assert world.saved == []


def test_a_connection_nobody_set_up_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(monkeypatch, POST)
    world.connection = None
    assert world.run() == "refused"
    assert "'erp' isn't set up" in world.calls[0][1]


@respx.mock
@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
    ],
)
def test_a_private_address_is_refused_before_any_request(
    monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    async def resolve(host: str, port: int, **_: Any) -> Any:  # one public, one not
        return [(0, 0, 0, "", (IP, port)), (0, 0, 0, "", (address, port))]

    async def go() -> None:
        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
        await connectors.post({"url": "https://erp.example.com/", "kind": "bearer"}, {}, "t1")

    with pytest.raises(connectors.Refused, match="isn't a public address"):
        asyncio.run(go())
    assert respx.calls.call_count == 0


@pytest.mark.parametrize(
    "url",
    [
        "http://erp.example.com/",
        "https://localhost/",
        "https://me:secret@erp.example.com/",
        "ftp://erp.example.com",
        "https://erp.example.com:bad/",
        "",
    ],
)
def test_a_connection_is_https_to_a_named_host(url: str) -> None:
    assert connections.url_problem(url)
    assert connections.url_problem("https://erp.example.com:8443/api") is None


MAIL = {
    "connector": "email",
    "inputs": {
        "to": {"field": "owner"},
        "subject": "LOI for\n{{site_name}}",
        "body": "Rent {{rent}}",
    },
}


@pytest.fixture
def mail_on(monkeypatch: pytest.MonkeyPatch) -> None:
    for var, value in zip(
        invites.MAIL_ENV, ("re_k", "noreply@example.com", "https://a"), strict=True
    ):
        monkeypatch.setenv(var, value)


@respx.mock
def test_an_email_is_filled_from_the_case_and_sent_once_per_step(
    monkeypatch: pytest.MonkeyPatch, mail_on: None
) -> None:
    world = World(monkeypatch, MAIL)
    route = respx.post(invites.RESEND_URL).respond(200, json={})
    assert world.run() == "ran"
    request = route.calls.last.request
    assert json.loads(request.content) == {
        "from": "noreply@example.com",
        "to": ["asha@example.com"],
        "subject": "LOI for Phoenix & Co <Pune>",
        "text": "Rent ₹12,34,567.5",
    }
    assert request.headers["idempotency-key"] == "zm-step:t1"
    assert world.saved == [connections.Run({}, "done", None)]


@respx.mock
@pytest.mark.parametrize(
    ("to", "says"),
    [
        ("{{note}}", "'Note' has no value yet"),
        ("a@b.com, c@d.com", "isn't an e-mail address"),
        ("{{site_name}}", "isn't an e-mail address"),
    ],
)
def test_an_email_to_nobody_is_not_sent(
    monkeypatch: pytest.MonkeyPatch, mail_on: None, to: str, says: str
) -> None:
    world = World(monkeypatch, {**MAIL, "inputs": {**MAIL["inputs"], "to": to}})  # type: ignore[dict-item]
    assert world.run() == "refused"
    assert says in world.calls[0][1]
    assert respx.calls.call_count == 0


LETTER = {
    "connector": "pdf_letter",
    "inputs": {"title": "LOI {{site_name}}", "body": "Dear {{owner}},\n\nRent: {{rent}}\nYours"},
    "outputs": {"file": "letter"},
}


def test_a_letter_becomes_a_file_of_the_case(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(monkeypatch, LETTER)
    assert world.run() == "ran"
    ((key, data),) = world.files.items()
    assert data.startswith(b"%PDF-") and len(data) < 100_000  # only the letters used are embedded
    assert key.startswith("cases/MX-0007/create_vendor/letter/") and key.endswith(".pdf")
    (run,) = world.saved
    assert run.values["letter"]["key"] == key
    assert run.values["letter"]["name"] == "LOI Phoenix & Co <Pune>.pdf"
    row = world.rows[-1]
    assert (row["k"], row["s"], row["u"]) == (key, len(data), SYSTEM)


def test_a_letter_we_cant_print_is_refused() -> None:
    assert connectors.pdf("₹ – “é”", "a <b>&amp; c\n\n" * 200).startswith(b"%PDF-")
    with pytest.raises(connectors.Refused, match="has no 'क'"):
        connectors.pdf("LOI", "क")


@pytest.mark.parametrize(
    ("n", "says"),
    [(0, "0"), (999, "999"), (1000, "1,000"), (-1234567, "-12,34,567"), (100000.25, "1,00,000.25")],
)
def test_numbers_read_as_the_app_shows_them(n: float, says: str) -> None:
    assert connectors.grouped(n) == says
