"""The sandbox engine (#226) for real, on compose's operaton-sandbox: simulations at once never
meet, and none leaves a deployment behind."""

import asyncio
import dataclasses
import os
from types import SimpleNamespace

import httpx
import pytest

from zm_api import sandbox
from zm_api.agent import tools
from zm_api.operaton import OperatonError
from zm_compiler import compile
from zm_schema import migrate

from .test_publish_unit import matrix_retail

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def engine(monkeypatch: pytest.MonkeyPatch) -> None:
    port = os.environ.get("OPERATON_SANDBOX_PORT", "8082")
    monkeypatch.setenv("SANDBOX_OPERATON_URL", f"http://localhost:{port}/engine-rest")
    monkeypatch.setenv("SANDBOX_OPERATON_USER", "zm-sandbox")
    monkeypatch.setenv(
        "SANDBOX_OPERATON_PASSWORD",
        os.environ.get("ZM_SANDBOX_ADMIN_USER_PASSWORD", "zm-sandbox-local-only"),
    )


def step(task: str | None = None, *, auto: bool = False) -> sandbox.ScriptStep:
    return sandbox.ScriptStep(task=task, values={}, outcome=None, auto=auto, advance=None)


async def two_at_once() -> tuple[sandbox.Trace, sandbox.Trace]:
    draft = matrix_retail()
    workflow = migrate(draft).model_dump(mode="json", by_alias=True, exclude_unset=True)
    release = compile(migrate(draft), "pilot")
    junior = sandbox.Script(start={}, initiator_groups=["bd__L1"], steps=[step("bd_review_draft")])
    senior = sandbox.Script(start={}, initiator_groups=["bd__L2"], steps=[])

    async def one(script: sandbox.Script) -> sandbox.Trace:
        engine = sandbox.client()
        assert engine is not None
        try:
            return await sandbox.simulate(
                engine, "pilot", workflow, release, "store_launch", script
            )
        finally:
            await engine.aclose()

    a, b = await asyncio.gather(one(junior), one(senior))
    return a, b


def test_simulations_at_once_stay_apart_and_leave_nothing() -> None:
    junior, senior = asyncio.run(two_at_once())
    # an L1 initiator's draft is reviewed by L2, then they fill the details
    assert [(s.task, s.groups) for s in junior.steps] == [("bd_review_draft", ["bd__L2"])]
    assert [t.task for t in junior.open_tasks] == ["bd_site_details"]
    # an L2 initiator skips the review: their case never saw the other's task
    assert senior.steps == [] and [t.task for t in senior.open_tasks] == ["bd_site_details"]
    assert "Review site draft" in junior.path and "Review site draft" not in senior.path
    found = sandbox.settings.sandbox_operaton()
    assert found is not None
    url, auth = found
    left = httpx.get(f"{url}/deployment", params={"source": sandbox.SOURCE}, auth=auth)
    assert left.json() == []


def test_check_release_takes_the_template() -> None:
    release = compile(migrate(matrix_retail()), "pilot")
    assert asyncio.run(sandbox.check_release("pilot", release)) == []


# One conditional flow out of an exclusive gateway: the engine refuses it (ENGINE-09005), as it
# did the one-button tasks before issue 213. The compiler no longer emits it, so the release
# is spoiled by hand.
REFUSED = b"""<?xml version="1.0" encoding="UTF-8"?>
<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"
    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
    targetNamespace="http://zm.test/refused">
  <process id="zm_pilot__store_launch__legal" isExecutable="true">
    <startEvent id="s"/>
    <sequenceFlow id="f1" sourceRef="s" targetRef="ma_note_gw"/>
    <exclusiveGateway id="ma_note_gw"/>
    <sequenceFlow id="f3" sourceRef="ma_note_gw" targetRef="e">
      <conditionExpression xsi:type="tFormalExpression">${true}</conditionExpression>
    </sequenceFlow>
    <endEvent id="e"/>
  </process>
</definitions>
"""


def refused_release() -> object:
    """The compiled release with a legal.bpmn the engine will not parse."""
    good = compile(migrate(matrix_retail()), "pilot")
    return dataclasses.replace(good, bpmn={"zm_pilot__store_launch__legal.bpmn": REFUSED})


def deployments_left() -> list:
    found = sandbox.settings.sandbox_operaton()
    assert found is not None
    url, auth = found
    return httpx.get(f"{url}/deployment", params={"source": sandbox.SOURCE}, auth=auth).json()


def test_b10_check_publish_names_the_refused_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    """The engine's own refusal (ENGINE-09005) reaches the agent with the element it names."""

    async def compiled(_ctx: object) -> tuple[dict, object]:
        return {}, refused_release()

    monkeypatch.setattr(tools, "_compiled", compiled)
    ctx = SimpleNamespace(client=SimpleNamespace(slug="pilot"))
    result = asyncio.run(tools.check_publish(ctx, tools.NoArgs()))  # type: ignore[arg-type]
    assert result["ok"] is False and result["summary"] == "The process engine refused the draft"
    (found,) = result["engine"]
    assert found["resource"] == "zm_pilot__store_launch__legal.bpmn"
    assert "ma_note_gw" in found["elements"]  # the engine also names its flow (f3)
    assert "only one outgoing sequence flow" in found["message"]

    # the same refusal's headline is the engine's ENGINE-09005
    async def raw() -> OperatonError:
        engine = sandbox.client()
        assert engine is not None
        try:
            await engine.deploy("sandbox-b10", {"x.bpmn": REFUSED}, source=sandbox.SOURCE)
        except OperatonError as e:
            return e
        finally:
            await engine.aclose()
        raise AssertionError("the engine took a gateway with one conditional flow")

    assert "ENGINE-09005" in (asyncio.run(raw()).upstream_message or "")
    assert deployments_left() == []  # a refused deploy persists nothing


def in_order() -> dict:
    """Issue 262: BD picks three stores; Legal visits them one at a time and stops at the first
    whose `site_ok` is yes, then reviews."""
    legal = {"department": "legal", "level": 1, "or_above": True}
    visit = {"id": "visit", "name": "Visit", "performer": legal, "form": "visit"}
    return {
        "schema_version": 4,
        "org": {
            "departments": [
                {"key": d, "name": d.upper(), "levels": [{"n": 1, "name": "Exec"}]}
                for d in ("bd", "legal")
            ]
        },
        "flows": [
            {
                "key": "store_launch",
                "name": "Store launch",
                "case_label": "Site",
                "case_code": {"pattern": "T-{seq:3}"},
                "start": {"performers": [{"department": "bd", "level": 1}], "form": "start"},
                "stages": [
                    {
                        "key": "legal",
                        "name": "Legal",
                        "department": "legal",
                        "tasks": [
                            {
                                "key": "each_store",
                                "for_each": "stores",
                                "order": "sequential",
                                "until": {"field": "site_ok", "op": "is_true"},
                                "steps": [visit],
                            },
                            {"id": "review", "name": "Review", "performer": legal},
                        ],
                    }
                ],
            }
        ],
        "fields": {
            "stores": {
                "type": "multi_select",
                "label": "Stores",
                "options": [{"id": f"s{i}", "label": f"Store {i}"} for i in (1, 2, 3)],
            },
            "site_ok": {"type": "yes_no", "label": "Site OK"},
        },
        "forms": {
            "start": {"sections": [{"key": "s", "title": "S", "rows": [[{"field": "stores"}]]}]},
            "visit": {"sections": [{"key": "v", "title": "V", "rows": [[{"field": "site_ok"}]]}]},
        },
    }


def test_a_simulated_sequential_for_each_stops_early() -> None:
    """Issue 262: the second store's yes ends the loop; the third is never visited."""
    model = migrate(in_order())
    workflow = model.model_dump(mode="json", by_alias=True, exclude_unset=True)
    release = compile(model, "pilot")

    def visit(ok: bool) -> sandbox.ScriptStep:
        return sandbox.ScriptStep(task="visit", values={"site_ok": ok}, outcome=None, auto=False)

    script = sandbox.Script(
        start={"stores": ["s1", "s2", "s3"]},
        initiator_groups=["bd__L1"],
        steps=[visit(False), visit(True)],
    )

    async def run() -> sandbox.Trace:
        engine = sandbox.client()
        assert engine is not None
        try:
            return await sandbox.simulate(
                engine, "pilot", workflow, release, "store_launch", script
            )
        finally:
            await engine.aclose()

    trace = asyncio.run(run())
    assert [s.task for s in trace.steps] == ["visit", "visit"]
    assert [t.task for t in trace.open_tasks] == ["review"]
    assert deployments_left() == []


def test_a_script_answers_a_connectors_step_for_the_other_system() -> None:
    """#245: no worker runs on the sandbox. Refused, the case goes to `on_error`; then it works,
    and the code it gave skips the step that asks for it."""
    from .test_connectors_integration import WORKFLOW

    model = migrate(WORKFLOW)
    workflow = model.model_dump(mode="json", by_alias=True, exclude_unset=True)
    release = compile(model, "pilot")

    def move(task: str, outcome: str | None = None, **values: str) -> sandbox.ScriptStep:
        return sandbox.ScriptStep(task=task, values=values, outcome=outcome, auto=False)

    gst = move("gst", gstin="27AAPFU0939F1ZV")
    steps = [gst, move("create_vendor", "refused"), gst]
    steps += [move("create_vendor", vendor_code="V-1"), move("letter")]
    script = sandbox.Script(start={"name": "Phoenix"}, initiator_groups=[], steps=steps)

    async def run() -> sandbox.Trace:
        engine = sandbox.client()
        assert engine is not None
        try:
            return await sandbox.simulate(engine, "pilot", workflow, release, "vendor", script)
        finally:
            await engine.aclose()

    trace = asyncio.run(run())
    assert [(s.task, s.outcome) for s in trace.steps] == [
        ("gst", None),
        ("create_vendor", "refused"),
        ("gst", None),
        ("create_vendor", None),
        ("letter", None),
    ]
    assert [t.task for t in trace.open_tasks] == ["confirm"]
    assert "Create vendor" in trace.path and deployments_left() == []
