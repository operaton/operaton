"""Start-case steps (#223) against a mock engine and an in-memory case store: no docker. What the
engine and the database do for real runs in packages/compiler/tests/test_deploy.py (integration)."""

import asyncio
import uuid
from collections import Counter
from types import SimpleNamespace
from typing import Any

import pytest

from zm_api.errors import FieldError, FormInvalid, NotFound
from zm_api.operaton import OperatonError
from zm_worker import external_tasks as ext

PARENT = ext.Parent(
    id=uuid.uuid4(),
    created_by=uuid.uuid4(),
    flow="site",
    workflow={
        "flows": [
            {
                "key": "site",
                "stages": [
                    {
                        "key": "bd",
                        "tasks": [
                            {
                                "id": "open_vendor",
                                "name": "Open",
                                "start_case": {
                                    "flow": "vendor",
                                    "map": {"vendor_name": "site_name"},
                                    "wait": True,
                                },
                            }
                        ],
                    }
                ],
            }
        ]
    },
)


class Engine:
    def __init__(self) -> None:
        self.completed: list[tuple[str, dict[str, Any]]] = []
        self.failures: list[tuple[str, str, int]] = []
        self.sent: list[tuple[str, str, dict[str, Any]]] = []
        self.receiver = False
        self.instances: dict[str, dict[str, Any]] = {}
        self.status: dict[str, str] = {}

    async def complete_external(self, task_id: str, worker: str, values: dict[str, Any]) -> None:
        self.completed.append((task_id, values))

    async def external_failure(
        self, task_id: str, worker: str, message: str, retries: int, retry_ms: int
    ) -> None:
        assert retry_ms == (60000 if retries else 0)  # the last one gives its lock back (#245)
        self.failures.append((task_id, message, retries))

    async def correlate(self, message: str, instance: str, values: dict[str, Any]) -> bool:
        if self.receiver:
            self.sent.append((message, instance, values))
        return self.receiver

    async def history_instance(self, instance_id: str) -> dict[str, Any]:
        return self.instances[instance_id]

    async def history_variables(self, ids: list[str], names: list[str], **_: Any) -> list[Any]:
        status = self.status.get(ids[0])
        return [] if status is None else [{"name": "case_status", "value": status}]


class World:
    """The store's few statements, as in-memory state; `start_case` records each call."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.engine = Engine()
        self.ctx = SimpleNamespace(operaton=self.engine, client=SimpleNamespace(slug="pilot"))
        self.links: dict[str, uuid.UUID] = {}
        self.starts: list[dict[str, Any]] = []
        self.children: dict[str, uuid.UUID] = {}  # start key -> child
        self.submitter: uuid.UUID | None = None
        self.fail: Exception | None = None

        async def linked(ctx: Any, task_id: str) -> uuid.UUID | None:
            return self.links.get(task_id)

        async def parent(ctx: Any, code: str) -> ext.Parent | None:
            return PARENT if code == "MX-0007" else None

        async def initiator(ctx: Any, p: ext.Parent) -> uuid.UUID:
            return self.submitter or p.created_by

        async def values(ctx: Any, p: ext.Parent, mapping: dict[str, str]) -> dict[str, Any]:
            return {k: "Indiranagar" for k in mapping}

        async def record(ctx: Any, p: Any, child: uuid.UUID, step: str, task: Any, wait: bool):
            self.links.setdefault(task["id"], child)

        async def start_case(ctx: Any, user: uuid.UUID, flow: str, vals: Any, **kw: Any) -> Any:
            if self.fail:
                raise self.fail
            self.starts.append({"user": user, "flow": flow, "values": vals, **kw})
            child = self.children.setdefault(kw["start_key"], uuid.uuid4())
            return SimpleNamespace(id=child), len(self.starts) == len(self.children)

        for name, fn in {
            "_linked_child": linked,
            "_parent": parent,
            "_initiator": initiator,
            "_values": values,
            "_record": record,
        }.items():
            monkeypatch.setattr(ext, name, fn)
        monkeypatch.setattr(ext.tasks, "start_case", start_case)

    def handle(self, **task: Any) -> str:
        base = {
            "id": "t1",
            "activityId": "open_vendor",
            "businessKey": "MX-0007",
            "processInstanceId": "stage-1",
            "retries": None,
        }
        return asyncio.run(ext.handle_start_case(self.ctx, {**base, **task}))  # type: ignore[arg-type]


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    return World(monkeypatch)


def test_a_refetch_after_an_expired_lock_starts_one_child(world: World) -> None:
    assert world.handle() == "started"
    # the lock ran out before the worker could tell the engine; the same task comes back
    assert world.handle() == "resumed"
    assert len(world.starts) == 1
    assert world.starts[0]["start_key"] == "zm-link:t1"
    assert world.starts[0]["check_starter"] is False
    assert world.starts[0]["flow"] == "vendor"
    (first, second) = world.engine.completed
    assert first == second and first[1] == {"open_vendor_child": str(world.children["zm-link:t1"])}
    # a crash between the start and the link: the start key still finds the one child
    world.links.clear()
    world.handle()
    assert len(world.children) == 1


def test_the_initiator_is_the_latest_submitter_else_the_parent_initiator(world: World) -> None:
    world.handle(id="a")
    assert world.starts[-1]["user"] == PARENT.created_by
    world.submitter = uuid.uuid4()
    world.handle(id="b")
    assert world.starts[-1]["user"] == world.submitter


def test_a_refused_start_raises_an_incident_with_the_reason(world: World) -> None:
    world.fail = FormInvalid([FieldError(path="/city", message="Required")])
    assert world.handle() == "refused"
    ((task, message, retries),) = world.engine.failures
    assert (task, retries) == ("t1", 0) and "/city Required" in message
    world.fail = NotFound("No such flow")
    assert world.handle(id="t2") == "refused"
    assert world.engine.failures[-1][1:] == ("No such flow", 0)
    assert world.engine.completed == []
    # a case the step doesn't belong to is refused too
    assert world.handle(id="t3", businessKey="nope") == "refused"


def test_a_transient_error_counts_retries_down(world: World) -> None:
    world.fail = OperatonError("start", 502, None)
    assert world.handle() == "retry"
    assert world.handle(retries=2) == "retry"
    assert world.handle(retries=1) == "retry"
    assert [r for _, _, r in world.engine.failures] == [2, 1, 0]
    world.fail = OSError("no route to db.abc.supabase.co")
    world.handle(retries=3)
    _, message, retries = world.engine.failures[-1]
    assert retries == 2 and "OSError" in message
    assert "supabase" not in message  # client admins read it (#245)


def test_a_message_without_receiver_is_retried_next_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    link = {
        "id": 1,
        "step": "open_vendor",
        "wait": True,
        "parent_instance_id": "stage-1",
        "result": "completed",
        "process_instance_id": "child-1",
    }
    marked: list[int] = []

    class Conn:
        def __init__(self, rows: list[Any]) -> None:
            self.rows = rows

        async def __aenter__(self) -> "Conn":
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def execute(self, statement: Any, params: Any = None) -> Any:
            sql = str(statement)
            if "notified_at = now()" in sql:
                marked.append(params["i"])
            rows = self.rows if sql.lstrip().startswith("select") else []
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))

    engine = Engine()
    db = SimpleNamespace(connect=lambda: Conn([link]), begin=lambda: Conn([]))
    ctx = SimpleNamespace(operaton=engine, db=db, client=SimpleNamespace(slug="pilot"))
    out = asyncio.run(ext.notify_waiting(ctx))  # type: ignore[arg-type]
    assert out == Counter(unreceived=1) and marked == []  # notified_at stays null
    engine.receiver = True  # the stage reached its catch event
    out = asyncio.run(ext.notify_waiting(ctx))  # type: ignore[arg-type]
    assert out == Counter(notified=1) and marked == [1]
    assert engine.sent == [
        ("zm_child_done__open_vendor", "stage-1", {"open_vendor_result": "completed"})
    ]


def test_child_status_maps_to_completed_rejected_withdrawn() -> None:
    assert ext.child_result("ACTIVE", None) is None
    assert ext.child_result("COMPLETED", "completed") == "completed"
    assert ext.child_result("INTERNALLY_TERMINATED", "closed:legal") == "rejected"
    assert ext.child_result("EXTERNALLY_TERMINATED", "open") == "withdrawn"
    assert ext.child_result("EXTERNALLY_TERMINATED", None) == "withdrawn"
    assert ext.child_result("COMPLETED", "withdrawn") == "withdrawn"
    assert ext.child_result("INTERNALLY_TERMINATED", None) is None


# --- the store's statements, the result of a link and the pass ---------------------------------


class Rows:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows

    def scalar_one_or_none(self) -> Any:
        return self.rows[0] if self.rows else None

    def mappings(self) -> "Rows":
        return self

    def one_or_none(self) -> Any:
        return self.rows[0] if self.rows else None

    def all(self) -> list[Any]:
        return self.rows

    def __iter__(self) -> Any:
        return iter(self.rows)


class Db:
    """`connect()` and `begin()`: each statement is kept with its parameters; a select answers
    with `rows`, whatever else with none."""

    def __init__(self, rows: list[Any] | None = None) -> None:
        self.rows = rows or []
        self.statements: list[tuple[str, dict[str, Any]]] = []

    def connect(self) -> "Db":
        return self

    begin = connect

    async def __aenter__(self) -> "Db":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def execute(self, statement: Any, params: Any = None) -> Rows:
        sql = str(statement)
        self.statements.append((sql, params or {}))
        return Rows(self.rows if sql.lstrip().startswith("select") else [])


def _ctx(db: Db, engine: Engine | None = None) -> Any:
    return SimpleNamespace(db=db, operaton=engine or Engine(), client=SimpleNamespace(slug="pilot"))


def test_the_link_lookups_read_the_clients_store() -> None:
    child = uuid.uuid4()
    assert asyncio.run(ext._linked_child(_ctx(Db([child])), "t1")) == child
    assert asyncio.run(ext._linked_child(_ctx(Db()), "t1")) is None
    assert asyncio.run(ext._parent(_ctx(Db()), "MX-1")) is None
    row = {"id": PARENT.id, "created_by": PARENT.created_by, "flow_key": "site", "workflow": {}}
    assert asyncio.run(ext._parent(_ctx(Db([row])), "MX-1")) == ext.Parent(
        PARENT.id, PARENT.created_by, "site", {}
    )


def test_the_initiator_falls_back_to_who_started_the_parent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    latest: list[uuid.UUID | None] = [None]

    async def latest_submitter(conn: Any, case_id: uuid.UUID) -> uuid.UUID | None:
        return latest[0]

    monkeypatch.setattr(ext.tasks, "latest_submitter", latest_submitter)
    assert asyncio.run(ext._initiator(_ctx(Db()), PARENT)) == PARENT.created_by
    latest[0] = uuid.uuid4()
    assert asyncio.run(ext._initiator(_ctx(Db()), PARENT)) == latest[0]


def test_the_start_values_are_the_latest_value_of_each_mapped_field_set_only() -> None:
    assert asyncio.run(ext._values(_ctx(Db()), PARENT, {})) == {}
    db = Db([SimpleNamespace(field="site_name", value="Indiranagar")])
    out = asyncio.run(ext._values(_ctx(db), PARENT, {"vendor_name": "site_name", "city": "city"}))
    assert out == {"vendor_name": "Indiranagar"}  # the unset city is left out
    assert db.statements[0][1]["f"] == ["site_name", "city"]


def test_a_link_is_recorded_once_per_external_task() -> None:
    db = Db()
    child = uuid.uuid4()
    task = {"id": "t1", "processInstanceId": "stage-1"}
    asyncio.run(ext._record(_ctx(db), PARENT, child, "open_vendor", task, True))
    sql, params = db.statements[0]
    assert "on conflict (external_task_id) do nothing" in sql
    assert params["c"] == child and params["t"] == "t1" and params["w"] is True


def test_a_step_is_found_in_the_flow_and_an_unknown_one_is_not() -> None:
    found = ext.find_step(PARENT.workflow, "site", "open_vendor")
    assert found and found["flow"] == "vendor"
    assert ext.find_step(PARENT.workflow, "site", "ghost") is None
    assert ext.find_step(PARENT.workflow, "nope", "open_vendor") is None


def test_a_step_missing_from_the_release_is_refused(world: World) -> None:
    assert world.handle(activityId="ghost") == "refused"
    assert "not in the case's release" in world.engine.failures[-1][1]


def test_a_failure_that_cannot_be_reported_is_logged_not_raised(world: World) -> None:
    async def down(*_: Any, **__: Any) -> None:
        raise OSError("engine down")

    world.engine.external_failure = down  # type: ignore[method-assign]
    world.fail = NotFound("No such flow")
    assert world.handle() == "refused"  # the lock runs out and the task comes back


def test_errors_are_transient_or_refusals() -> None:
    assert ext.transient(OperatonError("start", 502, None))
    assert not ext.transient(OperatonError("start", 400, None))
    assert ext.transient(OSError("x")) and ext.transient(RuntimeError("x"))
    assert not ext.transient(NotFound("x"))
    assert "RuntimeError" in ext.reason(RuntimeError())


def _link(**kw: Any) -> dict[str, Any]:
    return {
        "id": 1,
        "step": "open_vendor",
        "wait": True,
        "parent_instance_id": "stage-1",
        "result": None,
        "process_instance_id": "child-1",
        **kw,
    }


def test_a_child_that_still_runs_is_left_for_the_next_pass() -> None:
    engine = Engine()
    engine.instances["child-1"] = {"state": "ACTIVE"}
    db = Db([_link()])
    assert asyncio.run(ext.notify_waiting(_ctx(db, engine))) == Counter()
    assert [s for s, _ in db.statements if "update" in s] == []


def test_a_waiting_link_records_its_result_then_messages_the_stage() -> None:
    engine = Engine()
    engine.receiver = True
    engine.instances["child-1"] = {"state": "COMPLETED"}
    engine.status["child-1"] = "closed:legal"
    db = Db([_link()])
    out = asyncio.run(ext.notify_waiting(_ctx(db, engine)))
    assert out == Counter(resulted=1, notified=1)
    assert ("update app.case_links set result", {"r": "rejected", "i": 1}) in [
        (s[: len("update app.case_links set result")], p) for s, p in db.statements
    ]
    assert engine.sent == [
        ("zm_child_done__open_vendor", "stage-1", {"open_vendor_result": "rejected"})
    ]


def test_a_link_that_does_not_wait_gets_its_result_and_no_message() -> None:
    engine = Engine()
    engine.receiver = True  # a receiver would take one: none is sent
    engine.instances["child-1"] = {"state": "EXTERNALLY_TERMINATED"}
    db = Db([_link(wait=False)])
    out = asyncio.run(ext.notify_waiting(_ctx(db, engine)))
    assert out == Counter(resulted=1)
    assert engine.sent == []
    updates = [p for s, p in db.statements if s.lstrip().startswith("update")]
    assert updates == [{"r": "withdrawn", "i": 1}]  # no notified_at


def test_the_pending_query_takes_every_unresulted_link_and_the_unsent_waiting_ones() -> None:
    db = Db()
    asyncio.run(ext.notify_waiting(_ctx(db)))
    sql = db.statements[0][0]
    assert "l.result is null or (l.wait and l.notified_at is null)" in sql


def test_a_pass_runs_the_handler_of_each_task_then_the_waiting_links(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handled: list[str] = []

    async def handler(ctx: Any, task: Any) -> str:
        handled.append(task["id"])
        return "started"

    async def notify(ctx: Any) -> Counter[str]:
        return Counter(notified=1)

    class Fetching(Engine):
        async def fetch_and_lock(self, *args: Any) -> list[dict[str, Any]]:
            assert args[1] == list(ext.TOPICS)
            return [
                {"id": "a", "topicName": ext.START_CASE_TOPIC},
                {"id": "b", "topicName": "other-topic"},  # not asked for: left to its lock
            ]

    monkeypatch.setitem(ext.TOPICS, ext.START_CASE_TOPIC, handler)
    monkeypatch.setattr(ext, "notify_waiting", notify)
    out = asyncio.run(ext.run_client(_ctx(Db(), Fetching())))
    assert out == Counter(started=1, notified=1) and handled == ["a"]


def test_run_all_counts_per_client_and_one_failing_does_not_stop_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from .test_reconciler import FakeEngine, FakeResolver

    async def ready(conn: object) -> list[SimpleNamespace]:
        return [SimpleNamespace(slug=s) for s in ("broken", "pilot", "quiet", "down")]

    async def run_client(ctx: SimpleNamespace) -> Counter[str]:
        if ctx.slug == "down":
            raise OSError("engine down")
        return Counter(started=1) if ctx.slug == "pilot" else Counter()

    monkeypatch.setattr(ext, "PlatformRegistry", lambda: SimpleNamespace(engine=FakeEngine))
    monkeypatch.setattr(ext, "Resolver", FakeResolver)
    monkeypatch.setattr(ext, "ready_clients", ready)
    monkeypatch.setattr(ext, "run_client", run_client)
    assert asyncio.run(ext.run_all()) == {
        "broken": Counter(error=1),
        "pilot": Counter(started=1),
        "quiet": Counter(),
        "down": Counter(error=1),
    }
    assert FakeResolver.closed
