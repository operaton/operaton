"""The sandbox engine (#226) against mocked engine-rest: a deployment never outlives its call, a
refusal comes back as the engine's messages, and a flow reads in plain words."""

import asyncio
import copy
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import respx

from zm_api import publish, releases, sandbox
from zm_api.errors import BadRequest
from zm_api.operaton import OperatonClient, OperatonError
from zm_compiler import compile
from zm_schema import migrate

from .test_operaton_client import PARSE_REFUSAL
from .test_publish_unit import matrix_retail

RULES = Path(__file__).parents[3] / "packages" / "schema" / "tests" / "valid" / "rule_tables.json"

BASE = "http://sandbox.test:8080/engine-rest"
run = asyncio.run


@pytest.fixture
def engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANDBOX_OPERATON_URL", BASE)
    monkeypatch.setenv("SANDBOX_OPERATON_USER", "zm-sandbox")
    monkeypatch.setenv("SANDBOX_OPERATON_PASSWORD", "pw")


def release():  # noqa: ANN201
    return compile(migrate(matrix_retail()), "pilot")


def test_no_sandbox_means_no_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SANDBOX_OPERATON_URL", raising=False)
    assert sandbox.client() is None
    assert run(sandbox.check_release("pilot", release())) == []


@respx.mock
def test_a_release_the_engine_takes_is_deployed_then_deleted(engine: None) -> None:
    respx.get(f"{BASE}/deployment").respond(200, json=[])
    deploy = respx.post(f"{BASE}/deployment/create").respond(200, json={"id": "d-1"})
    delete = respx.delete(f"{BASE}/deployment/d-1").respond(204)
    assert run(sandbox.check_release("pilot", release())) == []
    assert b"sandbox-pilot-" in deploy.calls.last.request.content
    assert delete.calls.last.request.url.params["cascade"] == "true"


@respx.mock
def test_a_refusal_lists_the_engines_messages_and_leaves_nothing(engine: None) -> None:
    respx.get(f"{BASE}/deployment").respond(200, json=[])
    respx.post(f"{BASE}/deployment/create").respond(400, json=PARSE_REFUSAL)
    delete = respx.delete(url__startswith=f"{BASE}/deployment/").respond(204)
    found = run(sandbox.check_release("pilot", release()))
    assert found == publish.engine_messages(PARSE_REFUSAL["details"]) and found
    assert not delete.called  # a refused deploy persists nothing


@respx.mock
def test_the_deployment_goes_even_when_the_call_fails() -> None:
    respx.get(f"{BASE}/deployment").respond(200, json=[])
    respx.post(f"{BASE}/deployment/create").respond(200, json={"id": "d-2"})
    delete = respx.delete(f"{BASE}/deployment/d-2").respond(204)
    op = OperatonClient(BASE, auth=("u", "p"), client="sandbox")

    async def boom() -> None:
        async with sandbox.deployed(op, "pilot", release()):
            raise BadRequest("the script failed")

    with pytest.raises(BadRequest, match="the script failed"):
        run(boom())
    assert delete.called


def test_a_bad_duration_is_refused() -> None:
    assert sandbox._duration("P2DT4H").total_seconds() == 52 * 3600
    for bad in ("2 days", "P", "PT"):
        with pytest.raises(BadRequest, match="duration"):
            sandbox._duration(bad)


def test_explain_reads_decisions_lanes_and_approvals() -> None:
    fields = {"amount": {"label": "Amount"}}
    names = {"bd": "Business development"}
    who = {"department": "bd", "level": 2}
    step = {"id": "t", "name": "Check", "performer": who}
    decision = {
        "key": "size",
        "name": "By size",
        "mode": "first",
        "branches": [
            {
                "label": "Big",
                "when": {"field": "amount", "op": "gt", "value": 10},
                "steps": [{**step, "approval": {"chain": [{"relative": "initiator", "up": 1}]}}],
            }
        ],
        "otherwise": [],
    }
    lanes = {"key": "both", "lanes": [[step], [{**step, "name": "Sign"}]]}
    assert sandbox._items([decision, lanes], fields, names, "") == [
        "- By size (the first that holds):",
        "  - Big, if Amount is more than 10:",
        "    - Check: Business development L2",
        "      then approved by: 1 level above the initiator; not by whoever submitted it",
        "  - Otherwise: go on",
        "- At once, then wait for all:",
        "  - Lane 1:",
        "    - Check: Business development L2",
        "  - Lane 2:",
        "    - Sign: Business development L2",
    ]
    rule = {"initiator_at_least": {"department": "bd", "level": 2}}
    assert sandbox.rule_words(rule, fields, names) == (
        "the initiator is at least Business development L2"
    )


def test_explain_reads_a_for_each_its_order_and_its_early_stop() -> None:
    """Issues 218 and 262."""
    fields = {"stores": {"label": "Stores"}, "site_ok": {"label": "Site OK"}}
    step = {"id": "t", "name": "Visit", "performer": {"department": "bd", "level": 1}}
    each = {"key": "e", "for_each": "stores", "steps": [step]}
    in_order = {**each, "order": "sequential", "until": {"field": "site_ok", "op": "is_true"}}
    at_once = {**each, "until": in_order["until"]}  # refused by semantics, still read plainly
    assert sandbox._items([each, in_order, at_once], fields, {}, "") == [
        "- For each item of Stores, at once, then wait for all:",
        "  - Visit: bd L1",
        "- For each item of Stores, one at a time, in order, stopping once Site OK is ticked:",
        "  - Visit: bd L1",
        "- For each item of Stores, at once, until Site OK is ticked (the items still open end):",
        "  - Visit: bd L1",
    ]


def test_explain_reads_run_if_and_on_reject() -> None:
    """Issue 216: a stage's run_if on its heading; what a reject does, after its approvers."""
    who = {"department": "bd", "level": 1}
    approval = {"chain": [{"approver": who}], "allow_self": True, "on_reject": "end_stage"}
    flow = {
        "key": "f",
        "name": "Vendors",
        "start": {"performers": [who]},
        "stages": [
            {
                "key": "kyc",
                "name": "KYC",
                "department": "bd",
                "tasks": [{"id": "k", "name": "Check", "performer": who, "approval": approval}],
            },
            {
                "key": "fin",
                "name": "Finance",
                "department": "bd",
                "after": ["kyc"],
                "run_if": {"stage": "kyc", "is": "completed"},
                "tasks": [{"id": "f", "name": "Set up", "performer": who}],
            },
        ],
    }
    wf = {"flows": [flow], "org": {"departments": [{"key": "bd", "name": "BD"}]}}
    text = sandbox.explain(wf, "f")
    assert "then approved by: BD L1; a reject ends only this stage" in text
    assert "Stage Finance (BD), after kyc, only if stage kyc was completed (else skipped):" in text
    approval["on_reject"] = {"to": "k"}
    assert "; a reject sends it back to Check" in sandbox.explain(wf, "f")  # named
    # issue 218: an N-of-M step; a stored draft may lack its count (no KeyError)
    approval["chain"] = [{"approver": who, "mode": "at_least", "of": 3, "k": 2}]
    assert "BD L1 (2 of 3, each a different person)" in sandbox.explain(wf, "f")
    approval["chain"] = [{"approver": who, "mode": "at_least", "of": 3}]
    assert "(? of 3, each a different person) (its count is missing)" in sandbox.explain(wf, "f")


def test_explain_reads_a_stages_cleanup() -> None:
    """Issue 247: the steps that undo a stage's work if the case closes after it."""
    who = {"department": "bd", "level": 1}
    refund = {"id": "refund", "name": "Refund deposit", "performer": who}
    stage = {"key": "loi", "name": "LOI", "department": "bd", "cleanup": [refund]}
    stage["tasks"] = [{"id": "sign", "name": "Sign", "performer": who}]
    flow = {"key": "f", "name": "Sites", "start": {"performers": [who]}, "stages": [stage]}
    wf = {"flows": [flow], "org": {"departments": [{"key": "bd", "name": "BD"}]}}
    text = sandbox.explain(wf, "f")
    assert (
        "  If the case closes or is withdrawn after this stage, first clean up:\n"
        "    - Refund deposit: BD L1"
    ) in text


class FakeEngine:
    """Just enough engine for `simulate`: bd_review_draft is open, completing it opens
    bd_site_details; one stage start waits as a job, one timer is due."""

    def __init__(self) -> None:
        self.open = [{"id": "t1", "taskDefinitionKey": "bd_review_draft", "name": "Review"}]
        self.jobs_left = [{"id": "j1"}]
        self.timers = [{"id": "j2", "activityId": "reminder"}]
        self.completed: list[tuple[str, dict]] = []
        self.deleted: list[str] = []
        self.started: dict = {}

    async def deployments_before(self, source, before):  # noqa: ANN001, ANN201
        return []

    async def deploy(self, name, files, *, source):  # noqa: ANN001, ANN201
        return {"id": "d-1"}

    async def delete_deployment(self, deployment_id):  # noqa: ANN001, ANN201
        self.deleted.append(deployment_id)

    async def definitions_in(self, deployment_id):  # noqa: ANN001, ANN201
        return [{"id": "def-main"}]

    async def definition_in(self, deployment_id, key):  # noqa: ANN001, ANN201
        return {"id": "def-main"}

    async def start(self, definition_id, *, business_key, values):  # noqa: ANN001, ANN201
        self.started = {"key": business_key, **values}
        return {"id": "pi-1"}

    async def jobs(self, query):  # noqa: ANN001, ANN201
        if query.get("timers"):
            found, self.timers = self.timers, []
            return found
        found, self.jobs_left = self.jobs_left, []
        return found

    async def execute_job(self, job_id):  # noqa: ANN001, ANN201
        return None

    async def all_tasks(self, query):  # noqa: ANN001, ANN201
        return list(self.open)

    async def identity_links(self, task_id):  # noqa: ANN001, ANN201
        return [{"groupId": "bd__L2", "type": "candidate"}]

    async def complete(self, task_id, values):  # noqa: ANN001, ANN201
        self.completed.append((task_id, dict(values)))
        self.open = [{"id": "t2", "taskDefinitionKey": "bd_site_details", "name": "Details"}]

    async def history_variables(self, ids, names):  # noqa: ANN001, ANN201
        return [
            {"name": "case_status", "value": "open"},
            {"name": "m_bd_qualification", "value": "in progress"},
        ]  # noqa: E501

    async def history_instances(self, key):  # noqa: ANN001, ANN201
        return [{"id": "pi-1"}]

    async def history_activities(self, instance_id, kind):  # noqa: ANN001, ANN201
        if kind != "userTask":
            return []
        a2 = {"id": "a2", "activityId": "x2", "activityName": "Details", "startTime": "2"}
        a1 = {"id": "a1", "activityId": "x1", "activityName": "Review", "startTime": "1"}
        return [a2, a1]


def test_simulate_walks_the_script_and_deletes_the_deployment() -> None:
    draft = matrix_retail()
    workflow = migrate(draft).model_dump(mode="json", by_alias=True, exclude_unset=True)
    fake = FakeEngine()
    script = sandbox.Script(
        start={},
        initiator_groups=["bd__L1"],
        steps=[
            sandbox.ScriptStep(
                task="bd_review_draft", values={}, outcome=None, auto=False, advance=None
            ),
            sandbox.ScriptStep(task=None, values={}, outcome=None, auto=False, advance="P2D"),
        ],
    )
    trace = run(sandbox.simulate(fake, "pilot", workflow, release(), "store_launch", script))  # type: ignore[arg-type]
    assert [(s.task, s.groups, s.outcome) for s in trace.steps] == [
        ("bd_review_draft", ["bd__L2"], sandbox._first_outcome(workflow, "bd_review_draft"))
    ]
    assert fake.completed[0][1]["bd_review_draft_outcome"] == trace.steps[0].outcome
    assert [t.task for t in trace.open_tasks] == ["bd_site_details"]
    assert trace.timers == ["reminder"] and trace.path == ["Review", "Details"]
    assert trace.case_status == "open" and trace.stages == {"bd_qualification": "in progress"}
    assert fake.started["initiator"] == sandbox.INITIATOR and fake.started["key"].startswith("SIM-")
    assert fake.deleted == ["d-1"]


def test_simulate_names_what_is_open_when_the_script_is_wrong() -> None:
    workflow = migrate(matrix_retail()).model_dump(mode="json", by_alias=True, exclude_unset=True)
    fake = FakeEngine()
    wrong = sandbox.ScriptStep(task="nope", values={}, outcome=None, auto=False, advance=None)
    script = sandbox.Script(start={}, initiator_groups=[], steps=[wrong])
    with pytest.raises(BadRequest, match="'nope' isn't open .*bd_review_draft"):
        run(sandbox.simulate(fake, "pilot", workflow, release(), "store_launch", script))  # type: ignore[arg-type]
    assert fake.deleted == ["d-1"]
    with pytest.raises(BadRequest, match="No flow"):
        run(sandbox.simulate(fake, "pilot", workflow, release(), "nope", script))  # type: ignore[arg-type]


def test_auto_runs_every_open_task_on_its_first_button() -> None:
    workflow = migrate(matrix_retail()).model_dump(mode="json", by_alias=True, exclude_unset=True)
    fake = FakeEngine()

    async def complete(task_id, values):  # noqa: ANN001, ANN202
        fake.completed.append((task_id, dict(values)))
        fake.open = []  # the case is done after one

    fake.complete = complete  # type: ignore[method-assign]
    auto = sandbox.ScriptStep(task=None, values={}, outcome=None, auto=True, advance=None)
    script = sandbox.Script(start={}, initiator_groups=[], steps=[auto])
    trace = run(sandbox.simulate(fake, "pilot", workflow, release(), "store_launch", script))  # type: ignore[arg-type]
    assert [s.task for s in trace.steps] == ["bd_review_draft"] and trace.open_tasks == []


# --- a connector's step (#245): the script answers for the other system --------------------------

ERP = {
    "id": "create_vendor",
    "name": "Create vendor",
    "integration": {
        "connector": "http_post",
        "connection": "erp",
        "inputs": {"name": {"field": "site_name"}},
        "outputs": {"code": "vendor_code"},
        "on_error": {"to": "fix"},
    },
}
CONNECTED = {
    "flows": [
        {
            "key": "f",
            "stages": [
                {
                    "key": "s",
                    "department": "d",
                    "name": "S",
                    "tasks": [
                        ERP,
                        {"id": "fix", "name": "Fix it", "performer": {"initiator": True}},
                    ],
                }
            ],
        }
    ],
    "fields": {
        "site_name": {"type": "text", "label": "Site name"},
        "vendor_code": {"type": "text", "label": "Vendor code"},
    },
}


class ErpEngine(FakeEngine):
    """Only the connector's step is open; answering it ends the case."""

    def __init__(self) -> None:
        super().__init__()
        self.open = []
        self.waiting = [{"id": "x1", "activityId": "create_vendor", "topicName": "zm.http_post"}]
        self.answers: list[tuple] = []

    async def fetch_and_lock(self, worker, topics, lock_ms, n, business_key=None):  # noqa: ANN001, ANN201
        assert topics == ["zm.http_post"] and business_key.startswith("SIM-")
        return list(self.waiting)

    async def complete_external(self, task_id, worker, values):  # noqa: ANN001, ANN201
        self.waiting = []
        self.answers.append(("done", values))

    async def external_bpmn_error(self, task_id, worker, code, message):  # noqa: ANN001, ANN201
        self.waiting = []
        self.answers.append(("refused", code))


def connected(step: dict, workflow: dict = CONNECTED) -> tuple[sandbox.Trace, list[tuple]]:
    fake = ErpEngine()
    compiled = SimpleNamespace(
        process_keys={"f": "zm_t__f"}, routing_vars={"create_vendor": ["vendor_code"]}
    )
    script = sandbox.Script(
        start={}, initiator_groups=["d__L1"], steps=[sandbox.ScriptStep.model_validate(step)]
    )

    @asynccontextmanager
    async def deployed(*_: object):  # noqa: ANN202
        yield {"id": "d-1"}

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sandbox, "deployed", deployed)
        trace = run(sandbox.simulate(fake, "t", workflow, compiled, "f", script))  # type: ignore[arg-type]
    return trace, fake.answers


def test_a_script_answers_a_connectors_step_as_the_other_system() -> None:
    trace, answers = connected({"task": "create_vendor", "values": {"vendor_code": "V1"}})
    assert answers == [("done", {"vendor_code": "V1"})]
    assert [(s.name, s.groups, s.outcome) for s in trace.steps] == [("Create vendor", [], None)]
    assert connected({"auto": True})[1] == [("done", {})]
    refused = connected({"task": "create_vendor", "outcome": "refused"})[1]
    assert refused == [("refused", "ZM_http_post_FAILED")]
    still = connected({"advance": "P1D"})[0]
    assert [t.task for t in still.open_tasks] == ["create_vendor"]


def test_only_a_step_with_on_error_can_be_refused() -> None:
    for outcome, workflow in (("approve", CONNECTED), ("refused", copy.deepcopy(CONNECTED))):
        if outcome == "refused":
            del workflow["flows"][0]["stages"][0]["tasks"][0]["integration"]["on_error"]
        with pytest.raises(BadRequest, match="connector's step"):
            connected({"task": "create_vendor", "outcome": outcome}, workflow)


def test_explain_says_what_a_connector_does() -> None:
    items = sandbox._items(
        CONNECTED["flows"][0]["stages"][0]["tasks"][:1],  # type: ignore[index]
        CONNECTED["fields"],  # type: ignore[arg-type]
        {},
        "",
        {"fix": "Fix it"},
    )
    assert items == [
        "- Create vendor: sends data to erp from Site name and fills Vendor code; if it is"
        " refused, goes to Fix it"
    ]


# --- a sandbox outage never blocks Publish -------------------------------------------------------


@respx.mock
def test_an_unreachable_sandbox_fails_open_on_the_publish_path_only(engine: None) -> None:
    respx.get(f"{BASE}/deployment").mock(side_effect=httpx.ConnectError("down"))
    deploy = respx.post(f"{BASE}/deployment/create").mock(side_effect=httpx.ConnectError("down"))
    assert run(sandbox.check_release("pilot", release(), fail_open=True)) == []
    assert deploy.called
    with pytest.raises(OperatonError):  # the agent's check_publish must not call it fine
        run(sandbox.check_release("pilot", release()))


@respx.mock
def test_bad_credentials_and_a_slow_sandbox_fail_open_too(engine: None) -> None:
    respx.get(f"{BASE}/deployment").respond(401, json={"type": "X", "message": "no"})
    respx.post(f"{BASE}/deployment/create").respond(401, json={"type": "X", "message": "no"})
    assert run(sandbox.check_release("pilot", release(), fail_open=True)) == []
    respx.post(f"{BASE}/deployment/create").mock(side_effect=httpx.ReadTimeout("slow"))
    assert run(sandbox.check_release("pilot", release(), fail_open=True)) == []


def test_the_publish_path_uses_a_short_timeout(engine: None) -> None:
    quick, slow = sandbox.client(sandbox.PUBLISH_TIMEOUT), sandbox.client()
    assert quick is not None and slow is not None
    assert (quick.http.timeout.read, slow.http.timeout.read) == (10.0, 30.0)
    run(quick.aclose())
    run(slow.aclose())


@respx.mock
def test_publish_still_deploys_when_the_sandbox_is_unreachable(
    engine: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Route-free: `publish()` with the vault and the client's engine as stand-ins; reaching the
    client engine's deploy is what matters."""
    from .test_publish_unit import _Engine

    respx.get(f"{BASE}/deployment").mock(side_effect=httpx.ConnectError("down"))
    sandbox_deploy = respx.post(f"{BASE}/deployment/create").mock(
        side_effect=httpx.ConnectError("down")
    )

    class Conn:
        async def execute(self, *_: Any) -> None:
            return None

    class Db:
        @asynccontextmanager
        async def begin(self):  # noqa: ANN202
            yield Conn()

    async def draft(*_: Any, **__: Any) -> dict[str, Any]:
        return matrix_retail()

    async def empty(*_: Any) -> Any:
        return []

    async def groups(*_: Any) -> None:
        groups_made.append(True)

    groups_made: list[bool] = []
    monkeypatch.setattr(releases, "get_draft", draft)
    monkeypatch.setattr(releases, "published_fields", empty)
    monkeypatch.setattr(publish.decisions, "load", lambda _conn: asyncio.sleep(0, {}))
    monkeypatch.setattr(publish, "_ensure_groups", groups)
    monkeypatch.setattr(releases, "active_release", lambda _conn: asyncio.sleep(0, None))
    client = type("C", (), {"slug": "pilot", "id": None})()
    stop = OperatonError("deploy", 503, None)  # the client engine's own answer ends the test
    ctx = type("Ctx", (), {"db": Db(), "client": client, "operaton": _Engine(stop)})()
    with pytest.raises(OperatonError) as reached:
        run(publish.publish(ctx, None, None))  # type: ignore[arg-type]
    assert reached.value is stop  # the client engine was asked to deploy
    assert sandbox_deploy.called and groups_made == [True]


# --- orphans -------------------------------------------------------------------------------------


@respx.mock
def test_each_call_first_deletes_old_sandbox_deployments(engine: None) -> None:
    listed = respx.get(f"{BASE}/deployment").respond(200, json=[{"id": "old-1"}, {"id": "old-2"}])
    gone = [respx.delete(f"{BASE}/deployment/{i}").respond(204) for i in ("old-1", "old-2")]
    respx.post(f"{BASE}/deployment/create").respond(200, json={"id": "d-1"})
    own = respx.delete(f"{BASE}/deployment/d-1").respond(204)
    assert run(sandbox.check_release("pilot", release())) == []
    params = listed.calls.last.request.url.params
    assert params["source"] == "zm-sandbox"
    before = datetime.strptime(params["before"], "%Y-%m-%dT%H:%M:%S.000%z")
    age = datetime.now(UTC) - before
    assert timedelta(minutes=14, seconds=50) < age < timedelta(minutes=15, seconds=10)
    assert all(g.calls.last.request.url.params["cascade"] == "true" for g in gone)
    assert own.called


@respx.mock
def test_a_failed_sweep_only_logs(engine: None, caplog: pytest.LogCaptureFixture) -> None:
    respx.get(f"{BASE}/deployment").respond(500, json={"type": "X", "message": "boom"})
    respx.post(f"{BASE}/deployment/create").respond(200, json={"id": "d-1"})
    respx.delete(f"{BASE}/deployment/d-1").respond(204)
    with caplog.at_level("WARNING"):
        assert run(sandbox.check_release("pilot", release())) == []
    assert "couldn't clear old deployments" in caplog.text
    # and a delete that fails midway is no worse
    respx.get(f"{BASE}/deployment").respond(200, json=[{"id": "old-1"}])
    respx.delete(f"{BASE}/deployment/old-1").respond(500, json={"type": "X", "message": "boom"})
    assert run(sandbox.check_release("pilot", release())) == []


# --- simulate: engine errors, offsets, limits ----------------------------------------------------


def one_step_script() -> sandbox.Script:
    return sandbox.Script(start={}, initiator_groups=[], steps=[step_of("bd_review_draft")])


def step_of(task: str) -> sandbox.ScriptStep:
    return sandbox.ScriptStep(task=task)


def test_an_engine_failure_in_a_step_comes_back_with_its_message_and_number() -> None:
    workflow = migrate(matrix_retail()).model_dump(mode="json", by_alias=True, exclude_unset=True)
    fake = FakeEngine()

    async def complete(task_id, values):  # noqa: ANN001, ANN202
        error = OperatonError("complete", 400, "ProcessEngineException", None)
        error.upstream_message = "Unknown property used in expression: ${amount > 5}"
        raise error

    fake.complete = complete  # type: ignore[method-assign]
    with pytest.raises(BadRequest, match=r"step 1: Unknown property used in expression") as e:
        run(sandbox.simulate(fake, "pilot", workflow, release(), "store_launch", one_step_script()))  # type: ignore[arg-type]
    assert e.value.status == 400
    assert fake.deleted == ["d-1"]


def test_a_sandbox_that_doesnt_answer_stays_a_502() -> None:
    workflow = migrate(matrix_retail()).model_dump(mode="json", by_alias=True, exclude_unset=True)
    fake = FakeEngine()

    async def complete(task_id, values):  # noqa: ANN001, ANN202
        raise OperatonError("complete", None, None)

    fake.complete = complete  # type: ignore[method-assign]
    with pytest.raises(OperatonError):
        run(sandbox.simulate(fake, "pilot", workflow, release(), "store_launch", one_step_script()))  # type: ignore[arg-type]
    assert fake.deleted == ["d-1"]


def test_advance_keeps_a_running_offset() -> None:
    workflow = migrate(matrix_retail()).model_dump(mode="json", by_alias=True, exclude_unset=True)
    fake = FakeEngine()
    asked: list[str] = []

    async def jobs(query):  # noqa: ANN001, ANN202
        asked.append(query["dueDates"])
        return []

    fake.jobs = jobs  # type: ignore[method-assign]
    case = sandbox._Case(fake, workflow, release(), "SIM-1")  # type: ignore[arg-type]
    run(case.advance(timedelta(days=1), ["def-main"]))
    run(case.advance(timedelta(days=1), ["def-main"]))
    first, second = (
        datetime.strptime(x.removeprefix("lt_"), "%Y-%m-%dT%H:%M:%S.%f%z") for x in asked
    )
    assert abs((second - first) - timedelta(days=1)) < timedelta(seconds=30)
    assert case.offset == timedelta(days=2)


def test_a_script_is_limited_in_steps_and_time(monkeypatch: pytest.MonkeyPatch) -> None:
    ok = [sandbox.ScriptStep(auto=True)] * sandbox.MAX_STEPS
    sandbox.Script(start={}, initiator_groups=[], steps=ok)
    with pytest.raises(ValueError, match="at most"):
        sandbox.Script(start={}, initiator_groups=[], steps=[*ok, sandbox.ScriptStep(auto=True)])
    workflow = migrate(matrix_retail()).model_dump(mode="json", by_alias=True, exclude_unset=True)
    fake = FakeEngine()
    monkeypatch.setattr(sandbox, "BUDGET_SECONDS", -1.0)
    with pytest.raises(BadRequest, match="budget"):
        run(sandbox.simulate(fake, "pilot", workflow, release(), "store_launch", one_step_script()))  # type: ignore[arg-type]
    assert fake.deleted == ["d-1"]


def test_a_step_is_one_move_and_has_defaults() -> None:
    assert sandbox.ScriptStep(task="t").values == {}
    assert sandbox.ScriptStep(advance="P1D").auto is False
    for bad in (
        {},
        {"task": "t", "auto": True},
        {"auto": True, "advance": "P1D"},
        {"auto": True, "outcome": "approve"},
        {"advance": "P1D", "values": {"a": 1}},
    ):
        with pytest.raises(ValueError, match="exactly one|belong to"):
            sandbox.ScriptStep(**bad)


# --- explain: names, and the document's own version ----------------------------------------------


def test_explain_names_the_steps_and_reads_the_documents_version() -> None:
    fields = {"amount": {"label": "Amount"}}
    names = {"bd": "Business development"}
    who = {"department": "bd", "level": 2}
    steps = {"check": "Check the site", "sign": "Sign off"}
    task = {
        "id": "check",
        "name": "Check the site",
        "performer": who,
        "outcomes": [{"id": "ok", "label": "Fine", "to": "sign"}],
        "route": [{"when": {"outcome": {"task": "check", "is": "ok"}}, "to": "sign"}],
        "approval": {"chain": [{"relative": "initiator", "up": 1}]},
    }
    lines = sandbox._items([task], fields, names, "", steps, 4)
    assert "  [Fine] goes to Sign off" in lines
    assert "  if Check the site chose ok: goes to Sign off" in lines
    assert lines[-1].endswith("; not by whoever submitted it")
    old = sandbox._items([task], fields, names, "", steps, 2)  # before v3 the submitter could
    assert not old[-1].endswith("not by whoever submitted it")
    assert sandbox.rule_words({"outcome": {"task": "sign", "is": "no"}}, fields, names, steps) == (
        "Sign off chose no"
    )


def test_explain_reads_start_case_steps_and_people_from_a_field() -> None:
    """Track B in a lane: a start-case step (#223) has no performer, and a people_from_field
    performer (#251) is one of several people."""
    fields = {"reviewers": {"label": "Reviewers"}}
    open_step = {
        "id": "open_vendor",
        "name": "Open a vendor case",
        "start_case": {"flow": "vendor_onboarding", "map": {}, "wait": True},
    }
    review = {"id": "review", "name": "Review", "performer": {"people_from_field": "reviewers"}}
    lines = sandbox._items([{"key": "side", "lanes": [[open_step], [review]]}], fields, {}, "")
    assert "    - Open a vendor case: opens a vendor_onboarding case, and waits until it ends" in (
        lines
    )
    assert "    - Review: one of the people in Reviewers" in lines


def test_explain_reads_rule_steps_their_approvers_and_conditions() -> None:
    """Issue 228: a rule step, an approval to the group a rule table gives, a rule's output."""
    flow = json.loads(RULES.read_text())
    assert sandbox.explain(flow, "capex").splitlines()[2:] == [
        "  - Pick the approver: looks the case up in rule table approver_matrix",
        "  - Confirm the request: whoever started the case",
        "    then approved by: the level rule table approver_matrix gives; not by whoever"
        " submitted it",
        "  - Big ticket? (the first that holds):",
        "    - Board pack, if rule table approver_matrix gave level management__L2:",
        "      - Prepare the board pack: Management L1",
        "    - Otherwise: go on",
    ]


def test_evaluating_a_rule_table_deploys_finds_its_decision_and_reads_the_row() -> None:
    """Issue 228: the decision of this deployment (others may share its key), evaluated with the
    values as typed variables; no row matched is row null."""
    release = compile(migrate(json.loads(RULES.read_text())), "pilot")
    base = "http://sandbox/engine-rest"
    with respx.mock(base_url=base) as mock:
        mock.get("/deployment").respond(json=[])
        mock.post("/deployment/create").respond(json={"id": "dep-1"})
        decisions = mock.get(
            "/decision-definition",
            params={"deploymentId": "dep-1", "key": "zm_pilot__rule__approver_matrix"},
        ).respond(json=[{"id": "dec-1"}])
        evaluate = mock.post("/decision-definition/dec-1/evaluate")
        evaluate.side_effect = [
            httpx.Response(200, json=[{"level": {"value": "finance__L3"}, "zm_row": {"value": 1}}]),
            httpx.Response(200, json=[]),
        ]
        mock.delete("/deployment/dep-1").respond(204)
        engine = OperatonClient(base, auth=("u", "p"), client="sandbox")
        values = {"region": "north", "category": "it", "amount": 1_200_000}
        got = asyncio.run(sandbox.test_rule(engine, "pilot", release, "approver_matrix", values))
        none = asyncio.run(sandbox.test_rule(engine, "pilot", release, "approver_matrix", {}))
    assert got == {"row": 1, "outputs": {"level": "finance__L3"}}
    assert none == {"row": None, "outputs": {}}
    assert decisions.called
    sent = json.loads(evaluate.calls[0].request.content)["variables"]
    assert sent == {
        "region": {"value": "north", "type": "String"},
        "category": {"value": "it", "type": "String"},
        "amount": {"value": 1_200_000, "type": "Long"},
    }


def test_explain_reads_watch_rules() -> None:
    """Issue 249: a stage's watch under its steps, a flow's at the end."""
    who = {"department": "bd", "level": 1}
    big = {"field": "bud", "op": "gt", "value": 5000000}
    flow = {
        "key": "f",
        "name": "Sites",
        "start": {"performers": [who]},
        "stages": [
            {
                "key": "pe",
                "name": "PE",
                "department": "bd",
                "tasks": [{"id": "b", "name": "Budget", "performer": who}],
                "watch": [
                    {
                        "key": "big",
                        "when": big,
                        "then": {"add_step": {"id": "cfo", "name": "CFO", "performer": who}},
                    }
                ],
            }
        ],
        "watch": [
            {
                "key": "tell",
                "when": big,
                "repeat": True,
                "then": {"notify": [{"to": "initiator", "channel": "email"}]},
            }
        ],
    }
    wf = {
        "flows": [flow],
        "org": {"departments": [{"key": "bd", "name": "BD"}]},
        "fields": {"bud": {"label": "Budget total"}},
    }
    lines = sandbox.explain(wf, "f").splitlines()
    assert lines[-3:] == [
        "  - Watch big: the first time Budget total is more than 5000000 mid-stage, opens at once:",
        "    - CFO: BD L1",
        "- Watch tell: each time Budget total is more than 5000000 mid-stage, notifies the "
        "initiator",
    ]


def test_explain_reads_waits_and_case_controls() -> None:
    """Issue 220: a wait until a date field (by its label) or for a duration, and who may
    withdraw (with a reason) or hold the case."""
    who = {"department": "bd", "level": 1}
    flow = {
        "key": "f",
        "name": "Vendors",
        "start": {"performers": [who]},
        "controls": {
            "withdraw": {"who": [{"initiator": True}], "reason_required": True},
            "hold": {"who": [who]},
        },
        "stages": [
            {
                "key": "kyc",
                "name": "KYC",
                "department": "bd",
                "tasks": [
                    {"id": "w1", "name": "Contract starts", "wait": {"until": "start_on"}},
                    {"id": "w2", "name": "Cooling off", "wait": {"after": "P2D"}},
                    {"id": "k", "name": "Check", "performer": who},
                ],
            }
        ],
    }
    wf = {
        "flows": [flow],
        "fields": {"start_on": {"type": "date", "label": "Start date"}},
        "org": {"departments": [{"key": "bd", "name": "BD"}]},
    }
    text = sandbox.explain(wf, "f")
    assert "- Contract starts: waits until Start date" in text
    assert "- Cooling off: waits for P2D" in text
    assert "A case may be withdrawn by " in text and " with a reason." in text
    assert "A case may be put on hold and resumed by BD L1." in text


def test_explain_reads_a_wait_for_an_event() -> None:
    """Issue 244: a wait for an event, plain or whichever comes first with its timeout."""
    plain = {"id": "s", "name": "Vendor signs", "wait": {"event": "vendor_signed"}}
    raced = {
        "id": "s2",
        "name": "Deposit lands",
        "wait": {"event": "deposit", "timeout": "P14D", "on_timeout": {"to": "k"}},
    }
    remind = {**raced, "wait": {**raced["wait"], "on_timeout": "remind"}}
    lines = sandbox._items([plain, raced, remind], {}, {}, "", {"k": "Check"})
    assert lines == [
        "- Vendor signs: waits for the event vendor_signed from outside",
        "- Deposit lands: waits for the event deposit from outside, whichever comes first: it or"
        " P14D, then goes to Check",
        "- Deposit lands: waits for the event deposit from outside, whichever comes first: it or"
        " P14D, then a follow-up task each time, while it still waits for the event",
    ]
