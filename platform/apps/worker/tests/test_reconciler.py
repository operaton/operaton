"""The worker's reconciler wiring (#26): the tick runs it at most once a minute and survives it
failing; one client's failure doesn't stop the others. What a pass does to a stuck submission
runs against the stack in apps/api/tests/test_tasks.py (`-m integration`)."""

import asyncio
import logging
from collections import Counter
from types import SimpleNamespace

import pytest

import zm_worker.__main__ as worker_main
from zm_worker import reconcile, storage_cleanup


async def _no_escalations(ctx: object) -> Counter[str]:
    return Counter()  # issue 256's manager escalation has its own tests


@pytest.fixture
def ticks(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    calls: list[float] = []
    monkeypatch.setenv("PLATFORM_DATABASE_URL", "postgresql://unused/postgres")
    monkeypatch.setenv("SECRETS_ENCRYPTION_KEY", "unused")
    monkeypatch.setattr(worker_main, "_last_reconcile", None)
    monkeypatch.setattr(reconcile, "run_once", lambda older_than=120.0: calls.append(older_than))
    monkeypatch.setattr(storage_cleanup, "run_once", lambda only=None: {})  # #178, its own tests
    return calls


def test_tick_reconciles_at_most_once_a_minute(
    ticks: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [1000.0]
    monkeypatch.setattr(worker_main.time, "monotonic", lambda: now[0])
    worker_main.tick()
    now[0] += 30
    worker_main.tick()
    assert len(ticks) == 1
    now[0] += 31
    worker_main.tick()
    assert len(ticks) == 2


@pytest.mark.parametrize("missing", ["PLATFORM_DATABASE_URL", "SECRETS_ENCRYPTION_KEY"])
def test_tick_skips_until_configured(
    ticks: list[float], monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.delenv(missing)
    worker_main.tick()
    assert ticks == []


def test_a_failing_pass_is_logged_and_the_loop_goes_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("PLATFORM_DATABASE_URL", "postgresql://unused/postgres")
    monkeypatch.setenv("SECRETS_ENCRYPTION_KEY", "unused")
    monkeypatch.setattr(worker_main, "_last_reconcile", None)
    monkeypatch.setattr(storage_cleanup, "run_once", lambda only=None: {})

    def boom(older_than: float = 120.0) -> None:
        raise OSError("registry down")

    monkeypatch.setattr(reconcile, "run_once", boom)
    with caplog.at_level(logging.ERROR, logger="zm_worker"):
        worker_main.tick()
    assert caplog.records[-1].getMessage() == "reconcile pass failed"


def test_reconcile_command_runs_one_pass(ticks: list[float]) -> None:
    worker_main.main(["reconcile"])
    assert ticks == [120.0]


class FakeEngine:
    def connect(self) -> "FakeEngine":
        return self

    async def __aenter__(self) -> "FakeEngine":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


class FakeResolver:
    closed = False

    def __init__(self, _registry: object) -> None:
        pass

    async def context(self, row: SimpleNamespace) -> SimpleNamespace:
        if row.slug == "broken":
            raise OSError("vault down")
        return SimpleNamespace(slug=row.slug)

    async def aclose(self) -> None:
        FakeResolver.closed = True


@pytest.fixture
def resynced(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, float]]:
    """Each client's people mirror retry (`users.resync`), instead of a database."""
    seen: list[tuple[str, float]] = []

    async def fake_resync(ctx: SimpleNamespace, older_than: float) -> Counter[str]:
        seen.append((ctx.slug, older_than))
        return Counter(mirrored=1) if ctx.slug == "qsr" else Counter()

    monkeypatch.setattr(reconcile.users, "resync", fake_resync)
    return seen


@pytest.fixture(autouse=True)
def notified(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each client's notifications pass (#231, `notify.send`; its own tests), instead of a
    database and an engine."""
    seen: list[str] = []

    async def fake_notify(ctx: SimpleNamespace, mail: object) -> Counter[str]:
        seen.append(ctx.slug)
        return Counter()

    async def fake_reminders(ctx: SimpleNamespace, mail: object) -> Counter[str]:
        return Counter()  # reminders have their own tests

    monkeypatch.setattr(reconcile.notify, "send", fake_notify)
    monkeypatch.setattr(reconcile.reminders, "send", fake_reminders)
    monkeypatch.setattr(reconcile.reminders, "escalate_to_managers", _no_escalations)
    monkeypatch.setattr(reconcile.working_days, "adjust", _no_escalations)
    return seen


@pytest.fixture
def settled(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each client's running case move, recorded once Operaton finished it (#66), instead of a
    database."""
    seen: list[str] = []

    async def fake_settle(ctx: SimpleNamespace) -> bool:
        seen.append(ctx.slug)
        return False

    monkeypatch.setattr(reconcile.migration, "settle", fake_settle)
    return seen


def test_one_clients_failure_doesnt_stop_the_others(
    monkeypatch: pytest.MonkeyPatch,
    resynced: list[tuple[str, float]],
    settled: list[str],
    notified: list[str],
) -> None:
    rows = [
        SimpleNamespace(slug="broken"),
        SimpleNamespace(slug="pilot"),
        SimpleNamespace(slug="qsr"),
    ]
    seen: list[tuple[str, float]] = []

    async def fake_ready(conn: object) -> list[SimpleNamespace]:
        return rows

    async def fake_reconcile(ctx: SimpleNamespace, older_than: float) -> Counter[str]:
        seen.append((ctx.slug, older_than))
        return Counter(committed=1) if ctx.slug == "pilot" else Counter()

    monkeypatch.setattr(reconcile, "PlatformRegistry", lambda: SimpleNamespace(engine=FakeEngine))
    monkeypatch.setattr(reconcile, "Resolver", FakeResolver)
    monkeypatch.setattr(reconcile, "ready_clients", fake_ready)
    monkeypatch.setattr(reconcile.tasks, "reconcile", fake_reconcile)

    out = asyncio.run(reconcile.reconcile_all(older_than=0))
    assert out == {
        "broken": Counter(error=1),
        "pilot": Counter(committed=1),
        "qsr": Counter(mirrored=1),
    }
    assert seen == resynced == [("pilot", 0), ("qsr", 0)]
    assert settled == ["pilot", "qsr"]  # a finished move is recorded with the console closed
    assert notified == ["pilot", "qsr"]  # the bell fills even where mail isn't configured
    assert FakeResolver.closed


@pytest.mark.usefixtures("resynced", "settled")
def test_a_pass_also_sends_each_clients_invites_once_mail_is_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_ready(conn: object) -> list[SimpleNamespace]:
        return [SimpleNamespace(slug="pilot"), SimpleNamespace(slug="qsr")]

    async def fake_reconcile(ctx: SimpleNamespace, older_than: float) -> Counter[str]:
        return Counter()

    class Mail:
        closed = False

        async def aclose(self) -> None:
            Mail.closed = True

    async def fake_send(ctx: SimpleNamespace, mail: Mail) -> Counter[str]:
        return Counter(sent=2) if ctx.slug == "pilot" else Counter()

    monkeypatch.setattr(reconcile, "PlatformRegistry", lambda: SimpleNamespace(engine=FakeEngine))
    monkeypatch.setattr(reconcile, "Resolver", FakeResolver)
    monkeypatch.setattr(reconcile, "ready_clients", fake_ready)
    monkeypatch.setattr(reconcile.tasks, "reconcile", fake_reconcile)
    monkeypatch.setattr(reconcile.invites, "client", Mail)
    monkeypatch.setattr(reconcile.invites, "send", fake_send)

    async def no_reminders(ctx: SimpleNamespace, mail: Mail) -> Counter[str]:
        return Counter()  # reminders have their own tests

    monkeypatch.setattr(reconcile.reminders, "send", no_reminders)
    monkeypatch.setattr(reconcile.reminders, "escalate_to_managers", _no_escalations)
    monkeypatch.setattr(reconcile.working_days, "adjust", _no_escalations)

    out = asyncio.run(reconcile.reconcile_all())
    assert out == {"pilot": Counter(sent=2), "qsr": Counter(mirrored=1)}
    assert Mail.closed


def test_an_unconfigured_reconciler_is_reported_once(
    ticks: list[float], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("SECRETS_ENCRYPTION_KEY")
    monkeypatch.setattr(worker_main, "_warned", False)
    with caplog.at_level(logging.WARNING, logger="zm_worker"):
        worker_main.tick()
        worker_main.tick()
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == ["reconciler off: set SECRETS_ENCRYPTION_KEY"]
    assert ticks == []
