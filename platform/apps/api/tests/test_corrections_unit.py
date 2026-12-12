"""#260 without the stack: who may correct a value, the value's rules, the engine variables and
what is written, against a fake database and a fake engine."""

import asyncio
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

from zm_api import cases, corrections, field_history, lookups, tasks
from zm_api.errors import FieldError, Forbidden, FormInvalid, NotFound, UnprocessableContent

CASE = tasks.Case(
    id=uuid.uuid4(),
    code="MX-0001",
    flow="f",
    release_version=1,
    process_instance_id="pi-1",
    created_at=None,  # type: ignore[arg-type]
)
ASHA = uuid.uuid4()


def _form(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "schema": {
            "type": "object",
            "properties": props,
            "required": required,
            "additionalProperties": False,
        },
        "layout": [],
    }


def workflow(correct_by: Any = None) -> dict[str, Any]:
    flow: dict[str, Any] = {
        "key": "f",
        "stages": [
            {
                "key": "legal",
                "name": "Legal",
                "department": "legal",
                "tasks": [
                    {
                        "id": "t1",
                        "performer": {"role": "r"},
                        "route": [{"when": "rent > 100000", "to": "t1", "label": "x"}],
                    },
                    {
                        "parallel": [
                            {
                                "id": "t2",
                                "performer": {"role": "r"},
                                "skip_if": {"initiator_at_least": {}},
                            }
                        ]
                    },
                    {"id": "t4", "performer": {"from_field": "owner"}},
                ],
            },
            {
                "key": "bd",
                "name": "BD",
                "department": "bd",
                "tasks": [{"id": "t3", "performer": {"role": "r"}}],
            },
        ],
    }
    if correct_by is not None:
        flow["correct_by"] = correct_by
    return {
        "flows": [flow],
        "fields": {
            "rent": {"type": "number", "label": "Rent"},
            "double": {"type": "computed", "label": "Double"},
            "photo": {"type": "document", "label": "Photo"},
            "name": {"type": "text", "label": "Name"},
            "owner": {"type": "user", "label": "Owner"},
            "vendor": {
                "type": "lookup",
                "label": "Vendor",
                "source": {"list": "vendors"},
                "show": ["name"],
                "fills": [{"from": "gstin", "to": "name"}],
            },
        },
    }


FORMS = {
    "t1": _form(
        {
            "name": {"type": "string", "x-zm-type": "text"},
            "photo": {"type": "object", "x-zm-type": "document"},
        },
        ["name"],
    ),
    "start:f": _form(
        {
            "rent": {"type": "number", "x-zm-type": "number", "minimum": 0},
            "owner": {"type": "string", "x-zm-type": "user"},
            "double": {"type": "number", "x-zm-type": "computed", "x-zm-formula": "rent * 2"},
            "vendor": {
                "type": "object",
                "x-zm-type": "lookup",
                "properties": {"source": {}, "id": {"type": "string"}, "label": {}},
                "required": ["id"],
            },
        },
        ["rent"],
    ),
}


class Result:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows

    def __iter__(self) -> Any:
        return iter(self.rows)

    def one(self) -> Any:
        return self.rows[0]

    def scalar_one(self) -> Any:
        return self.rows[0]

    def scalar_one_or_none(self) -> Any:
        return self.rows[0] if self.rows else None


class FakeConn:
    def __init__(self, db: "FakeDb") -> None:
        self.db = db

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> Result:
        sql = str(stmt)
        if "is_client_admin" in sql:
            return Result([self.db.admin])
        if "from app.releases" in sql:
            return Result(
                [
                    SimpleNamespace(
                        workflow=self.db.workflow,
                        forms=FORMS,
                        routing_vars={"t1": ["rent", "double"], "t3": []},
                    )
                ]
            )
        if "distinct on" in sql:
            return Result([SimpleNamespace(field=k, value=v) for k, v in self.db.values.items()])
        if "for update" in sql:
            self.db.locked = True
            return Result([])
        if "limit 1" in sql:
            return _Rows([self.db.fresh.get(params["f"], self.db.values.get(params["f"]))])
        if "insert into app.case_values" in sql:
            if self.db.fail_write:
                raise RuntimeError("write failed")
            self.db.writes.append(("value", params))
            return Result([])
        if "insert into app.value_corrections" in sql:
            self.db.writes.append(("correction", params))
            return Result([7])
        raise AssertionError(sql)


class FakeDb:
    def __init__(self, values: dict[str, Any], wf: dict[str, Any], admin: bool = False) -> None:
        self.values, self.workflow, self.admin = values, wf, admin
        self.writes: list[tuple[str, Any]] = []
        self.fail_write = False
        self.locked = False
        self.fresh: dict[str, Any] = {}
        """What another correction wrote since this one read (field → value)."""

    @asynccontextmanager
    async def connect(self) -> Any:
        yield FakeConn(self)

    begin = connect


class Engine:
    def __init__(self, fail_on: int | None = None) -> None:
        self.vars: dict[tuple[str, str], Any] = {
            ("pi-1", "rent"): 120000,
            ("pi-1", "double"): 240000,
            ("pi-2", "rent"): 120000,
            ("pi-2", "double"): 240000,
        }
        self.calls: list[tuple[str, dict]] = []
        self.fail_on, self.n = fail_on, 0
        self.queries: list[dict] = []

    async def find_instances(self, query: dict) -> list[dict]:
        self.queries.append(query)
        return [{"id": "pi-1"}, {"id": "pi-2"}]

    async def variable(self, instance: str, name: str) -> Any:
        return self.vars.get((instance, name))

    async def set_variables(self, instance: str, values: dict) -> None:
        self.n += 1
        if self.fail_on == self.n:
            raise RuntimeError("engine down")
        self.calls.append((instance, dict(values)))
        for k, v in values.items():
            self.vars[(instance, k)] = v

    async def history_variables(self, ids: list[str], names: list[str], **_: Any) -> list[dict]:
        return [{"processInstanceId": ids[0], "name": "case_status", "value": "open"}]

    async def activity_instances(self, pid: str) -> dict:
        return {"childActivityInstances": []}

    async def history_activities(self, pid: str) -> list[dict]:
        return [
            {
                "id": "a1",
                "activityId": "call_legal",
                "startTime": "2026-10-18T09:00:00.000+0000",
                "endTime": "2026-10-18T10:00:00.000+0000",
            }
        ]


def world(
    monkeypatch: pytest.MonkeyPatch,
    *,
    correct_by: Any = None,
    admin: bool = True,
    levels: dict[str, int] | None = None,
    roles: frozenset[str] = frozenset(),
    hidden: set[str] | None = None,
    visible: bool = True,
    found: bool = True,
    engine: Engine | None = None,
    people: set[str] | None = None,
) -> Any:
    db = FakeDb({"rent": 120000, "double": 240000, "name": "A"}, workflow(correct_by), admin)

    async def by_code(conn: Any, codes: Any) -> dict:
        return {"MX-0001": CASE} if found else {}

    async def person(conn: Any, uid: Any) -> Any:
        return SimpleNamespace(levels=levels or {}, roles=roles)

    async def is_visible(*_: Any) -> bool:
        return visible

    async def hidden_for(*_: Any) -> set[str]:
        return hidden or set()

    async def instances(conn: Any, case: Any) -> list[str]:
        return ["pi-1"]

    async def people_for(ctx: Any, flow: Any, form: Any) -> dict[str, set[str]]:
        return {f: people or set() for f in tasks.user_fields(form)}

    monkeypatch.setattr(tasks, "people_for", people_for)
    monkeypatch.setattr(tasks, "_cases_by_code", by_code)
    monkeypatch.setattr(tasks, "person", person)
    monkeypatch.setattr(cases, "visible", is_visible)
    monkeypatch.setattr(cases, "instances", instances)
    monkeypatch.setattr(field_history, "hidden_for", hidden_for)
    return SimpleNamespace(db=db, operaton=engine or Engine())


def run(ctx: Any, field: str, value: Any, reason: str = "typo in LOI", kind: Any = "client") -> Any:
    body = corrections.CorrectionIn(value=value, reason=reason)
    return asyncio.run(corrections.correct(ctx, ASHA, kind, "MX-0001", field, body))


def test_rent_corrected_keeps_the_old_value_and_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = world(monkeypatch)
    out = run(ctx, "rent", 12000)
    assert (out.id, out.field, out.old, out.new) == (7, "rent", 120000, 12000)
    kinds = [(k, p) for k, p in ctx.db.writes]
    assert kinds[0][0] == "correction"
    assert kinds[0][1] | {} == {
        "c": CASE.id,
        "f": "rent",
        "o": 120000,
        "n": 12000,
        "r": "typo in LOI",
        "u": ASHA,
        "k": "client",
    }
    # the field and the computed one reading it: each a row tied to the correction
    rows = {p["f"]: (p["v"], p["x"]) for k, p in kinds[1:]}
    assert rows == {"rent": (12000, 7), "double": (24000, 7)}
    assert ctx.db.writes and all("submission" not in str(p) for _, p in kinds)


def test_a_user_not_in_correct_by_is_403(monkeypatch: pytest.MonkeyPatch) -> None:
    by = [{"department": "bd", "level": 2}, {"role": "cfo"}]
    for levels, roles in (({"bd": 1}, frozenset()), ({"legal": 3}, frozenset({"coo"}))):
        ctx = world(monkeypatch, correct_by=by, admin=True, levels=levels, roles=roles)
        with pytest.raises(Forbidden) as refused:
            run(ctx, "rent", 1)
        assert refused.value.status == 403
        assert ctx.db.writes == []
    for levels, roles in (({"bd": 2}, frozenset()), ({}, frozenset({"cfo"}))):  # a level, a role
        ctx = world(monkeypatch, correct_by=by, admin=False, levels=levels, roles=roles)
        assert run(ctx, "rent", 1).new == 1


def test_default_policy_is_client_admins_only(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = workflow()
    assert corrections.may_correct(doc, "f", {"management": 9}, frozenset(), True)
    assert not corrections.may_correct(doc, "f", {"management": 9}, frozenset({"cfo"}), False)
    ctx = world(monkeypatch, admin=False, levels={"management": 1})
    with pytest.raises(Forbidden):
        run(ctx, "rent", 1)
    # a platform owner is always allowed, with no membership
    ctx = world(monkeypatch, admin=False)
    assert run(ctx, "rent", 1, kind="owner").field == "rent"
    # an out of scope or unknown case is 404 before any 403
    for kw in ({"visible": False}, {"found": False}):
        with pytest.raises(NotFound):
            run(world(monkeypatch, admin=False, **kw), "rent", 1)


def test_routing_field_sets_every_active_instance_and_warns_when_its_branch_ran(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = Engine()
    ctx = world(monkeypatch, engine=engine)
    run(ctx, "rent", 12000)
    assert engine.queries == [{"businessKey": "MX-0001"}]
    assert engine.vars[("pi-1", "rent")] == engine.vars[("pi-2", "rent")] == 12000
    assert engine.vars[("pi-1", "double")] == engine.vars[("pi-2", "double")] == 24000
    # the preview: the Legal stage is done and a route of its reads rent
    out = asyncio.run(corrections.preview(ctx, ASHA, "client", "MX-0001", "rent", 12000))
    assert out.routing and out.already_ran == ["Legal"]
    assert out.warning == (
        "The case already went to Legal based on the old value. Use Repair to move it."
    )
    # a field no rule reads isn't routing: nothing for the engine, no warning
    engine = Engine()
    ctx = world(monkeypatch, engine=engine)
    run(ctx, "name", "B")
    assert engine.calls == [] and ctx.db.writes[0][1]["f"] == "name"
    quiet = asyncio.run(corrections.preview(ctx, ASHA, "client", "MX-0001", "name", "B"))
    assert (quiet.routing, quiet.already_ran, quiet.warning) == (False, [], None)


def test_a_routing_field_whose_branch_has_not_run_warns_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = world(monkeypatch)

    async def none(pid: str) -> list[dict]:
        return []

    ctx.operaton.history_activities = none
    out = asyncio.run(corrections.preview(ctx, ASHA, "client", "MX-0001", "rent", 5))
    assert (out.routing, out.already_ran, out.warning) == (True, [], None)


def test_a_value_failing_its_rules_is_422_at_value(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = world(monkeypatch)
    for bad in (-5, "lots", None):
        with pytest.raises(UnprocessableContent) as refused:
            run(ctx, "rent", bad)
        assert refused.value.status == 422
        assert [e.path for e in refused.value.errors] == ["/value"]
    with pytest.raises(UnprocessableContent) as same:
        run(ctx, "rent", 120000)
    assert same.value.detail == "No change"
    assert ctx.db.writes == [] and ctx.operaton.calls == []


def test_a_document_or_computed_or_unknown_field_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = world(monkeypatch)
    with pytest.raises(UnprocessableContent) as doc:
        run(ctx, "photo", {})
    assert doc.value.detail == "Documents are replaced through their slot"
    with pytest.raises(UnprocessableContent):
        run(ctx, "double", 1)
    with pytest.raises(NotFound):
        run(ctx, "nope", 1)
    ctx.db.workflow["fields"]["orphan"] = {"type": "text", "label": "On no form"}
    with pytest.raises(NotFound):
        run(ctx, "orphan", "x")


def test_an_engine_or_write_failure_leaves_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    # the engine fails after the first instance took its variables: they are put back
    engine = Engine(fail_on=3)
    ctx = world(monkeypatch, engine=engine)
    with pytest.raises(RuntimeError):
        run(ctx, "rent", 12000)
    assert ctx.db.writes == []
    assert engine.vars[("pi-1", "rent")] == 120000 and engine.vars[("pi-1", "double")] == 240000
    # the write fails after the engine took everything
    engine = Engine()
    ctx = world(monkeypatch, engine=engine)
    ctx.db.fail_write = True
    with pytest.raises(RuntimeError):
        run(ctx, "rent", 12000)
    assert all(v in (120000, 240000) for v in engine.vars.values())
    assert engine.vars[("pi-2", "rent")] == 120000
    # a restore that itself fails is logged, not raised over the cause
    engine = Engine()
    ctx = world(monkeypatch, engine=engine)
    ctx.db.fail_write = True
    original = engine.set_variables

    async def flaky(instance: str, values: dict) -> None:
        if values.get("rent") == 120000:
            raise OSError("gone")
        await original(instance, values)

    engine.set_variables = flaky  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="write failed"):
        run(ctx, "rent", 12000)


def test_a_hidden_field_is_403(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = world(monkeypatch, hidden={"rent"}, levels={"bd": 1})
    with pytest.raises(Forbidden) as refused:
        run(ctx, "rent", 1)
    assert refused.value.status == 403 and ctx.db.writes == []
    # an owner sees every field
    assert run(world(monkeypatch, hidden={"rent"}), "rent", 1, kind="owner").new == 1


def test_a_value_query_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    assert corrections.parse_value('{"a": [1]}') == {"a": [1]}
    with pytest.raises(UnprocessableContent) as refused:
        corrections.parse_value("{nope")
    assert [e.path for e in refused.value.errors] == ["/value"]


def test_the_routes_pass_the_actor_kind_and_a_parsed_value(monkeypatch: pytest.MonkeyPatch) -> None:
    from zm_api import cases_routes, migration

    seen: list[tuple[Any, ...]] = []

    async def fake_preview(*a: Any) -> str:
        seen.append(("preview", *a))
        return "p"

    async def fake_correct(*a: Any) -> str:
        seen.append(("correct", *a))
        return "c"

    monkeypatch.setattr(corrections, "preview", fake_preview)
    monkeypatch.setattr(corrections, "correct", fake_correct)
    ctx: Any = object()
    body = corrections.CorrectionIn(value=3, reason="r")
    owner: Any = SimpleNamespace(owner_id=ASHA)
    cid = uuid.uuid4()

    async def go() -> list[Any]:
        return [
            await cases_routes.preview_correction("MX", "rent", ctx, ASHA, "[1]"),
            await cases_routes.post_correction("MX", "rent", body, ctx, ASHA),
            await migration.get_correction_preview(cid, "MX", "rent", ctx, owner, '"x"'),
            await migration.post_correction(cid, "MX", "rent", body, ctx, owner),
        ]

    assert asyncio.run(go()) == ["p", "c", "p", "c"]
    assert seen == [
        ("preview", ctx, ASHA, "client", "MX", "rent", [1]),
        ("correct", ctx, ASHA, "client", "MX", "rent", body),
        ("preview", ctx, ASHA, "owner", "MX", "rent", "x"),
        ("correct", ctx, ASHA, "owner", "MX", "rent", body),
    ]


class _Rows(list):
    def one(self) -> Any:
        return self[0]

    def all(self) -> list:
        return list(self)

    def one_or_none(self) -> Any:
        return self[0] if self else None

    def scalar_one_or_none(self) -> Any:
        return self[0] if self else None


def test_the_case_detail_carries_can_correct_and_the_corrected_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime

    wf = workflow()
    wf["org"] = {"departments": [{"key": "management", "levels": [{"n": 1}]}]}
    wf["flows"][0] |= {"name": "Flow", "case_label": "Site", "start": {"form": "s"}}
    for st in wf["flows"][0]["stages"]:
        st["name"] = st["key"]
    at = datetime(2026, 10, 18, 9, tzinfo=UTC)
    fixes = [
        SimpleNamespace(
            field="rent",
            old=1,
            new=2,
            reason="typo",
            by_user=ASHA,
            by_kind="client",
            at=at,
            by_name="Asha",
        ),
        SimpleNamespace(
            field="rent",
            old=2,
            new=3,
            reason="again",
            by_user=ASHA,
            by_kind="owner",
            at=at,
            by_name=None,
        ),
        SimpleNamespace(
            field="secret",
            old=1,
            new=2,
            reason="r",
            by_user=ASHA,
            by_kind="client",
            at=at,
            by_name="Asha",
        ),
    ]
    answers = {
        "is_client_admin": [True],
        "value_corrections": fixes,
        "case_repairs": [],
        "case_stage_imports": [],
        "case_controls": [],
        "case_escalations": [],
        "case_broadcasts": [],
        "from app.submissions": [],
        "task_reassignments": [],
        "from app.cases c": [SimpleNamespace(created_by=ASHA, name="Asha")],
        "active and version": [],
    }

    class Conn:
        async def execute(self, stmt: Any, params: Any = None) -> _Rows:
            sql = str(stmt)
            if "from app.releases where version" in sql:
                return _Rows([SimpleNamespace(workflow=wf, forms={}, active=True)])
            return _Rows(next(v for k, v in answers.items() if k in sql))

    class Db:
        @asynccontextmanager
        async def connect(self) -> Any:
            yield Conn()

    async def noop_tasks(*_: Any, **__: Any) -> list:
        return []

    async def person(conn: Any, uid: Any) -> Any:
        return SimpleNamespace(levels={}, roles=frozenset())

    async def by_code(conn: Any, codes: Any) -> dict:
        return {"MX-0001": CASE}

    async def viewer(*_: Any) -> Any:
        return SimpleNamespace(admits=lambda code: True)

    async def values(conn: Any, ids: Any) -> dict:
        return {}

    async def names(conn: Any, ids: Any) -> dict:
        return {}

    async def counts(ctx: Any, codes: Any) -> dict:
        return {}

    async def instances(conn: Any, case: Any) -> list[str]:
        return ["pi-1"]

    monkeypatch.setattr(tasks, "list_tasks", noop_tasks)
    monkeypatch.setattr(tasks, "person", person)

    monkeypatch.setattr(tasks, "_cases_by_code", by_code)
    monkeypatch.setattr(tasks, "names_of", names)
    monkeypatch.setattr(cases, "viewer", viewer)
    monkeypatch.setattr(cases, "_start_values", values)
    monkeypatch.setattr(cases, "_task_counts", counts)
    monkeypatch.setattr(cases, "instances", instances)
    monkeypatch.setattr(tasks, "hidden_fields", lambda w, levels: {"secret"})

    async def no_links(conn: Any, case_id: Any) -> tuple[None, list]:
        return None, []  # linked cases (issue 223): none

    monkeypatch.setattr(cases, "case_links", no_links)

    async def no_auto(conn: Any, case_id: Any, workflow: Any) -> tuple[None, None, list]:
        return None, None, []  # started automatically (issue 246): no

    monkeypatch.setattr(cases, "auto_links", no_auto)
    ctx: Any = SimpleNamespace(db=Db(), operaton=Engine())
    detail = asyncio.run(cases.get_case(ctx, ASHA, "MX-0001"))
    assert detail.can_correct is True and detail.can_repair is False
    fixed = [e for e in detail.events if e.kind == "corrected"]
    assert [(e.field, e.label, e.old, e.new, e.reason, e.by_name) for e in fixed] == [
        ("rent", "Rent", 1, 2, "typo", "Asha"),
        ("rent", "Rent", 2, 3, "again", "Owner"),
        ("secret", "secret", None, None, "r", "Asha"),  # hidden from the viewer: no values
    ]


def test_a_user_field_goes_through_the_people_check(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = world(monkeypatch, people={"u-member"})
    for bad in ("u-outsider", ""):  # a non-member; empty, though it assigns a later step
        with pytest.raises(UnprocessableContent) as refused:
            run(ctx, "owner", bad)
        assert [e.path for e in refused.value.errors] == ["/value"]
    assert ctx.db.writes == []
    assert run(ctx, "owner", "u-member").new == "u-member"


def test_a_suspended_instance_gets_the_variable_too(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = Engine()
    run(world(monkeypatch, engine=engine), "rent", 12000)
    assert all("active" not in q for q in engine.queries)


def test_the_case_row_is_locked_and_a_value_changed_meanwhile_is_409(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zm_api.errors import Conflict

    ctx = world(monkeypatch)
    run(ctx, "rent", 12000)
    assert ctx.db.locked  # the case row is locked before the value is re-read
    # another correction landed between the read and the write: roll the engine back
    engine = Engine()
    ctx = world(monkeypatch, engine=engine)
    ctx.db.fresh["rent"] = 99
    with pytest.raises(Conflict) as stale:
        run(ctx, "rent", 12000)
    assert stale.value.status == 409
    assert stale.value.detail == "The value changed meanwhile; reload"
    assert ctx.db.writes == []
    assert engine.vars[("pi-1", "rent")] == engine.vars[("pi-2", "rent")] == 120000
    assert engine.vars[("pi-1", "double")] == 240000


def test_a_corrected_date_moves_the_wait_timers_that_read_it() -> None:
    """Issue 220 review: a wait the case reached made its timer from the old date."""
    flows = [
        {
            "stages": [
                {"tasks": [{"id": "w1", "name": "W", "wait": {"until": "start"}}]},
                {"tasks": [{"id": "s", "start_case": {"flow": "v"}, "wait": True}]},
                {"tasks": [{"id": "w2", "name": "W", "wait": {"after": "P1D"}}]},
            ]
        }
    ]
    sub = {"setup": {"stages": [{"tasks": [{"id": "w3", "wait": {"until": "start"}}]}]}}
    assert corrections.waits_on(flows, "start") == {"w1"}
    assert corrections.waits_on(sub, "start") == {"w3"}
    moved: list[str] = []
    queries: list[dict] = []

    class Jobs:
        async def find_instances(self, query: dict) -> list[dict]:
            return [{"id": "pi-1"}]

        async def jobs(self, query: dict) -> list[dict]:
            queries.append(query)
            return [{"id": f"job-{query['activityId']}"}]

        async def recalculate_due(self, job_id: str) -> None:
            moved.append(job_id)

    ctx: Any = SimpleNamespace(operaton=Jobs())
    asyncio.run(corrections._move_waits(ctx, {"flows": flows, "subflows": sub}, "start", "MX-1"))
    assert moved == ["job-w1", "job-w3"]
    assert queries[0] == {"processInstanceId": "pi-1", "activityId": "w1", "timers": "true"}
    asyncio.run(corrections._move_waits(ctx, {"flows": flows}, "rent", "MX-1"))
    assert moved == ["job-w1", "job-w3"]  # no wait reads rent


def test_a_corrected_pick_is_checked_against_its_source_as_at_submit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S3-56 review: a correction runs `lookups.apply` like a submit: a pick the source doesn't
    offer is 422 at `value`, a forged label is replaced by the source's, and no fills are copied
    (a correction changes one field)."""
    calls: list[tuple[Any, ...]] = []

    async def apply(ctx: Any, wf: Any, props: Any, values: Any, case_id: Any = None) -> Any:
        calls.append((set(props), values, case_id))
        if values["vendor"]["id"] != "v1":
            raise FormInvalid([FieldError(path="/vendor", message="Pick one from the list")])
        return {"vendor": {"source": "list:vendors", "id": "v1", "label": "Acme"}}

    monkeypatch.setattr(lookups, "apply", apply)
    ctx = world(monkeypatch)
    with pytest.raises(UnprocessableContent) as refused:
        run(ctx, "vendor", {"id": "v9", "label": "anything"})
    assert [(e.path, e.message) for e in refused.value.errors] == [
        ("/value", "Pick one from the list")
    ]
    assert ctx.db.writes == []
    out = run(ctx, "vendor", {"id": "v1", "label": "forged"})
    assert out.new == {"source": "list:vendors", "id": "v1", "label": "Acme"}
    assert calls[-1] == ({"vendor"}, {"vendor": {"id": "v1", "label": "forged"}}, CASE.id)
    assert {p["f"] for k, p in ctx.db.writes[1:]} == {"vendor"}  # `name`, its fill, untouched
