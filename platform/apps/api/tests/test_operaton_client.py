"""OperatonClient (#21) against the REST shapes verified at Operaton v2.1.5, mocked with respx."""

import asyncio
import json
import logging

import httpx
import pytest
import respx

from zm_api.errors import NotFound
from zm_api.operaton import OperatonClient, OperatonError, variables

BASE = "http://operaton.test:8080/engine-rest"
run = asyncio.run


@pytest.fixture
def op() -> OperatonClient:
    return OperatonClient(BASE, auth=("zm-service", "pw"), client="pilot-local")


def sent(route: respx.Route) -> httpx.Request:
    return route.calls.last.request


def body(route: respx.Route) -> dict:
    return json.loads(sent(route).content)


@respx.mock
def test_start_by_key_sends_typed_variables_and_business_key(op: OperatonClient) -> None:
    route = respx.post(f"{BASE}/process-definition/key/zm_pilot__store_launch/start").respond(
        200, json={"id": "pi-1", "businessKey": "MX-0001"}
    )
    out = run(
        op.start_by_key(
            "zm_pilot__store_launch", business_key="MX-0001", values={"initiator": "u1"}
        )
    )
    assert out["id"] == "pi-1"
    assert body(route) == {
        "businessKey": "MX-0001",
        "variables": {"initiator": {"value": "u1", "type": "String"}},
    }
    assert sent(route).headers["accept"] == "application/json"


def test_variables_are_typed_and_objects_refused() -> None:
    assert variables({"s": "x", "b": True, "i": 3, "f": 2.5, "n": None}) == {
        "s": {"value": "x", "type": "String"},
        "b": {"value": True, "type": "Boolean"},
        "i": {"value": 3, "type": "Long"},
        "f": {"value": 2.5, "type": "Double"},
        "n": {"value": None, "type": "Null"},
    }
    with pytest.raises(TypeError, match="D5"):
        variables({"doc": {"key": "k"}})


@respx.mock
def test_list_tasks_posts_the_query_with_paging(op: OperatonClient) -> None:
    route = respx.post(f"{BASE}/task").respond(200, json=[{"id": "t1"}])
    query = {"candidateGroups": ["legal__L1"], "processInstanceBusinessKey": "MX-0001"}
    assert run(op.list_tasks(query, max_results=50)) == [{"id": "t1"}]
    assert sent(route).url.params["firstResult"] == "0"
    assert sent(route).url.params["maxResults"] == "50"
    assert body(route) == query


@respx.mock
def test_all_tasks_pages_until_a_short_page(op: OperatonClient) -> None:
    """An inbox shows the whole queue (#30): 5 tasks over pages of 2."""
    tasks = [{"id": f"t{i}"} for i in range(5)]

    def page(request: httpx.Request) -> httpx.Response:
        first, size = int(request.url.params["firstResult"]), int(request.url.params["maxResults"])
        return httpx.Response(200, json=tasks[first : first + size])

    route = respx.post(f"{BASE}/task").mock(side_effect=page)
    query = {"candidateGroups": ["legal__L2"], "includeAssignedTasks": True}
    assert run(op.all_tasks(query, page=2)) == tasks
    assert [c.request.url.params["firstResult"] for c in route.calls] == ["0", "2", "4"]
    assert all(json.loads(c.request.content) == query for c in route.calls)


@respx.mock
def test_task_claim_complete_and_history(op: OperatonClient) -> None:
    respx.get(f"{BASE}/task/t1").respond(200, json={"id": "t1", "formKey": "zm:legal_dd_checklist"})
    claim = respx.post(f"{BASE}/task/t1/claim").respond(204)
    complete = respx.post(f"{BASE}/task/t1/complete").respond(204)
    history = respx.get(f"{BASE}/history/task", params={"taskId": "t1"}).respond(
        200, json=[{"id": "t1"}]
    )

    async def flow():
        task = await op.get_task("t1")
        await op.claim("t1", "u1")
        await op.complete("t1", {"legal_dd_checklist_outcome": "done"})
        return task, await op.history_task("t1")

    task, hist = run(flow())
    assert task["formKey"] == "zm:legal_dd_checklist"
    assert body(claim) == {"userId": "u1"}
    assert body(complete) == {
        "variables": {"legal_dd_checklist_outcome": {"value": "done", "type": "String"}}
    }
    assert hist == [{"id": "t1"}] and history.called


@respx.mock
def test_working_day_due_dates_jobs_and_tasks(op: OperatonClient) -> None:
    """Issue 257: timer jobs paged, a job definition read, a job's and a task's due date set."""
    from datetime import UTC, datetime

    pages = respx.get(f"{BASE}/job").mock(
        side_effect=[
            httpx.Response(200, json=[{"id": "j1"}, {"id": "j2"}]),
            httpx.Response(200, json=[{"id": "j3"}]),
        ]
    )
    respx.get(f"{BASE}/job-definition/d1").respond(200, json={"activityId": "a"})
    job = respx.put(f"{BASE}/job/j1/duedate").respond(204)
    respx.get(f"{BASE}/task/t1").respond(200, json={"id": "t1", "name": "Check", "due": None})
    task = respx.put(f"{BASE}/task/t1").respond(204)
    at = datetime(2026, 12, 15, 11, 30, tzinfo=UTC)

    async def flow():
        jobs = await op.all_jobs({"timers": "true"}, page=2)
        definition = await op.job_definition("d1")
        await op.set_job_due("j1", at)
        await op.set_task_due("t1", at)
        return jobs, definition

    jobs, definition = run(flow())
    assert [j["id"] for j in jobs] == ["j1", "j2", "j3"] and definition == {"activityId": "a"}
    assert sent(pages).url.params["firstResult"] == "2"
    assert body(job) == {"duedate": "2026-12-15T11:30:00.000+0000", "cascade": False}
    assert body(task)["due"] == "2026-12-15T11:30:00.000+0000" and body(task)["name"] == "Check"


@respx.mock
def test_identity_calls(op: OperatonClient) -> None:
    group = respx.post(f"{BASE}/group/create").respond(204)
    user = respx.post(f"{BASE}/user/create").respond(204)
    add = respx.put(f"{BASE}/group/legal__L2/members/0b4c").respond(204)
    remove = respx.delete(f"{BASE}/group/legal__L2/members/0b4c").respond(204)

    async def flow():
        await op.create_group("legal__L2", "Legal L2")
        await op.create_user(
            "0b4c", first_name="Priya", last_name="Rao", email="p@example.com", password="x" * 32
        )
        await op.add_member("legal__L2", "0b4c")
        await op.remove_member("legal__L2", "0b4c")

    run(flow())
    assert body(group) == {"id": "legal__L2", "name": "Legal L2", "type": "zm"}
    assert body(user) == {
        "profile": {
            "id": "0b4c",
            "firstName": "Priya",
            "lastName": "Rao",
            "email": "p@example.com",
        },
        "credentials": {"password": "x" * 32},
    }
    assert add.called and remove.called


@respx.mock
def test_ids_are_escaped_in_paths(op: OperatonClient) -> None:
    route = respx.get(url__regex=r".*/task/a%2Fb$").respond(200, json={})
    run(op.get_task("a/b"))
    assert route.called


@respx.mock
def test_deploy_sends_one_named_part_per_resource(op: OperatonClient) -> None:
    route = respx.post(f"{BASE}/deployment/create").respond(
        200, json={"id": "d1", "deployedProcessDefinitions": {"p:1": {"key": "p"}}}
    )
    out = run(
        op.deploy("zm_pilot", {"main.bpmn": b"<definitions/>", "legal.bpmn": b"<definitions/>"})
    )
    assert out["id"] == "d1"
    content = sent(route).content.decode()
    for part in (
        "deployment-name",
        "deployment-source",
        "enable-duplicate-filtering",
        "deploy-changed-only",
    ):
        assert f'name="{part}"' in content
    # every resource is redeployed when one changed (deployment-bound call activities, #23)
    assert 'name="deploy-changed-only"\r\n\r\nfalse' in content
    assert 'name="main.bpmn"; filename="main.bpmn"' in content
    assert 'name="legal.bpmn"; filename="legal.bpmn"' in content


@respx.mock
def test_deploy_changed_only_can_be_switched_on(op: OperatonClient) -> None:
    route = respx.post(f"{BASE}/deployment/create").respond(200, json={"id": "d1"})
    run(op.deploy("zm_pilot", {"main.bpmn": b"<definitions/>"}, changed_only=True))
    assert 'name="deploy-changed-only"\r\n\r\ntrue' in sent(route).content.decode()


@respx.mock
def test_process_definition_by_id_and_group_rename(op: OperatonClient) -> None:
    by_id = respx.get(url__regex=r".*/process-definition/zm_p%3A1%3Aabc$").respond(
        200, json={"id": "zm_p:1:abc", "deploymentId": "d1"}
    )
    rename = respx.put(f"{BASE}/group/legal__L1").respond(204)
    assert run(op.process_definition_by_id("zm_p:1:abc"))["deploymentId"] == "d1"
    run(op.update_group("legal__L1", "Legal L1 · Counsel"))
    assert by_id.called
    assert body(rename) == {"id": "legal__L1", "name": "Legal L1 · Counsel", "type": "zm"}


@respx.mock
def test_process_definition_by_key(op: OperatonClient) -> None:
    respx.get(f"{BASE}/process-definition/key/p").respond(200, json={"key": "p", "version": 3})
    assert run(op.process_definition("p"))["version"] == 3


@respx.mock
def test_404_is_not_found_and_500_keeps_the_engine_type(op: OperatonClient) -> None:
    respx.get(f"{BASE}/task/gone").respond(
        404, json={"type": "InvalidRequestException", "message": "No task"}
    )
    respx.post(f"{BASE}/task/t1/claim").respond(
        500, json={"type": "TaskAlreadyClaimedException", "message": "claimed by u2", "code": None}
    )

    async def flow():
        with pytest.raises(NotFound):
            await op.get_task("gone")
        with pytest.raises(OperatonError) as info:
            await op.claim("t1", "u1")
        return info.value

    err = run(flow())
    assert (err.status, err.upstream_status, err.upstream_type) == (
        502,
        500,
        "TaskAlreadyClaimedException",
    )
    assert "claimed by" not in (err.detail or "")


@respx.mock
def test_rejected_service_credentials_are_502_with_upstream_401(op: OperatonClient) -> None:
    respx.get(f"{BASE}/process-definition/key/p").respond(401)

    async def flow():
        with pytest.raises(OperatonError) as info:
            await op.process_definition("p")
        return info.value

    err = run(flow())
    assert (err.status, err.upstream_status) == (502, 401)


@respx.mock
def test_unreachable_engine_is_502_without_status(op: OperatonClient) -> None:
    respx.get(f"{BASE}/task/t1").mock(side_effect=httpx.ConnectError("refused"))

    async def flow():
        with pytest.raises(OperatonError) as info:
            await op.get_task("t1")
        return info.value

    err = run(flow())
    assert err.upstream_status is None and err.status == 502


@respx.mock
def test_every_call_logs_op_status_and_latency(
    op: OperatonClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="zm_api.operaton")
    respx.get(f"{BASE}/task/t1").respond(200, json={})
    respx.get(f"{BASE}/task/t2").respond(
        500, json={"type": "ProcessEngineException", "message": "db down"}
    )

    async def flow():
        await op.get_task("t1")
        with pytest.raises(OperatonError):
            await op.get_task("t2")

    run(flow())
    records = [r for r in caplog.records if r.name == "zm_api.operaton"]
    assert [(r.op, r.status, r.client, r.levelname) for r in records] == [
        ("get_task", 200, "pilot-local", "INFO"),
        ("get_task", 500, "pilot-local", "WARNING"),
    ]
    assert all(isinstance(r.ms, float) for r in records)
    assert records[1].error == "ProcessEngineException: db down"


# Bodies as operaton/operaton:2.1.5 answered them for ids that don't exist (probed 2026-10-20).
CLAIM_UNKNOWN = {
    "type": "NullValueException",
    "message": "Cannot find task with id nope-123: task is null",
    "code": 0,
}
COMPLETE_UNKNOWN = {
    "type": "RestException",
    "message": "Cannot complete task nope-123: Cannot find task with id nope-123: task is null",
    "code": 0,
}
MEMBER_UNKNOWN = {
    "type": "NullValueException",
    "message": "No user found with id 'nouser'.: user is null",
    "code": 0,
}
BAD_VALUE = {
    "type": "InvalidRequestException",
    "message": "Cannot convert value 'abc' of type 'Integer' to java type java.lang.Integer",
    "code": None,
}


@respx.mock
def test_unknown_task_on_claim_and_complete_is_404_not_502(op: OperatonClient) -> None:
    respx.post(f"{BASE}/task/nope-123/claim").respond(500, json=CLAIM_UNKNOWN)
    respx.post(f"{BASE}/task/nope-123/complete").respond(500, json=COMPLETE_UNKNOWN)
    respx.put(f"{BASE}/group/legal__L1/members/nouser").respond(500, json=MEMBER_UNKNOWN)

    async def flow():
        with pytest.raises(NotFound):
            await op.claim("nope-123", "u1")
        with pytest.raises(NotFound):
            await op.complete("nope-123", {})
        with pytest.raises(NotFound):
            await op.add_member("legal__L1", "nouser")

    run(flow())


@respx.mock
def test_rejected_values_are_400_keeping_the_engine_type(op: OperatonClient) -> None:
    respx.post(f"{BASE}/process-definition/key/p/start").respond(400, json=BAD_VALUE)

    async def flow():
        with pytest.raises(OperatonError) as info:
            await op.start_by_key("p")
        return info.value

    err = run(flow())
    assert (err.status, err.upstream_status, err.upstream_type) == (
        400,
        400,
        "InvalidRequestException",
    )
    assert "Integer" not in (err.detail or "")


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(500, json=["not", "an", "object"]),
        httpx.Response(500, text="plain text"),
        httpx.Response(200, text="<html>not json</html>"),
    ],
    ids=["list-error-body", "text-error-body", "non-json-success"],
)
@respx.mock
def test_odd_answers_are_502_not_crashes(op: OperatonClient, answer: httpx.Response) -> None:
    respx.get(f"{BASE}/task/t1").mock(return_value=answer)

    async def flow():
        with pytest.raises(OperatonError) as info:
            await op.get_task("t1")
        return info.value

    assert run(flow()).status == 502


@respx.mock
def test_empty_success_is_none(op: OperatonClient) -> None:
    respx.post(f"{BASE}/task/t1/claim").respond(204)
    assert run(op.claim("t1", "u1")) is None


PARSE_REFUSAL = {
    "type": "ParseException",
    "message": "ENGINE-09005 Could not parse BPMN process.",
    "details": {
        "zm_pilot__store_launch__legal.bpmn": {
            "errors": [
                {
                    "message": "Exclusive Gateway 'ma_note_gw' has only one outgoing sequence flow"
                    " ('f3'). This is not allowed to have a condition.",
                    "line": 4,
                    "column": 1,
                    "mainElementId": "ma_note_gw",
                    "elementIds": ["ma_note_gw"],
                }
            ],
            "warnings": [],
        }
    },
}


@respx.mock
def test_a_refused_deployment_keeps_the_engines_parse_report(op: OperatonClient) -> None:
    respx.get(f"{BASE}/deployment").respond(200, json=[])
    respx.post(f"{BASE}/deployment/create").respond(400, json=PARSE_REFUSAL)
    with pytest.raises(OperatonError) as err:
        run(op.deploy("pilot-release", {"a.bpmn": b"<x/>"}))
    assert err.value.status == 400
    assert err.value.details == PARSE_REFUSAL["details"]


@respx.mock
def test_a_delete_racing_the_job_executor_is_retried(op: OperatonClient) -> None:
    """#261: a stage start runs as a job, so deleting a just-started instance can hit an
    optimistic lock; the delete tries again instead of leaving an orphan."""
    locked = httpx.Response(500, json={"type": "OptimisticLockingException", "message": "x"})
    route = respx.delete(f"{BASE}/process-instance/pi-1").mock(
        side_effect=[locked, locked, httpx.Response(204)]
    )
    run(op.delete_process_instance("pi-1"))
    assert route.call_count == 3
    other = httpx.Response(500, json={"type": "ProcessEngineException", "message": "x"})
    respx.delete(f"{BASE}/process-instance/pi-2").mock(return_value=other)
    with pytest.raises(OperatonError):
        run(op.delete_process_instance("pi-2"))


@respx.mock
def test_a_lost_lock_on_complete_is_known_by_its_code(op: OperatonClient) -> None:
    """Issue 218: task complete wraps the lock in a RestException; only `code` 1 says so."""
    wrapped = {"type": "RestException", "message": "updated by another transaction", "code": 1}
    respx.post(f"{BASE}/task/t-1/complete").respond(500, json=wrapped)
    with pytest.raises(OperatonError) as err:
        run(op.complete("t-1", {}))
    assert err.value.upstream_type == "RestException" and err.value.locked
    respx.post(f"{BASE}/task/t-2/complete").respond(500, json={"type": "RestException", "code": 0})
    with pytest.raises(OperatonError) as other:
        run(op.complete("t-2", {}))
    assert not other.value.locked


@respx.mock
def test_modify_and_restart_send_the_instructions(op: OperatonClient) -> None:
    modify = respx.post(f"{BASE}/process-instance/pi-1/modification").respond(204)
    restart = respx.post(f"{BASE}/process-definition/def-1/restart").respond(204)
    cancel = {"type": "cancel", "activityInstanceId": "call_legal:1"}
    start = {"type": "startBeforeActivity", "activityId": "call_design"}

    async def go() -> None:
        await op.modify("pi-1", [cancel, start], "why")
        await op.restart("def-1", ["pi-1"], [start])

    run(go())
    assert body(modify) == {
        "skipCustomListeners": False,
        "skipIoMappings": False,
        "instructions": [cancel, start],
        "annotation": "why",
    }
    assert body(restart) == {
        "processInstanceIds": ["pi-1"],
        "instructions": [start],
        "initialVariables": False,
        "skipCustomListeners": False,
        "skipIoMappings": False,
        "withoutBusinessKey": False,
    }


@respx.mock
def test_history_detail_asks_for_variable_updates_of_one_instance(op: OperatonClient) -> None:
    route = respx.get(f"{BASE}/history/detail").respond(200, json=[{"variableName": "rent"}])
    assert run(op.history_detail("pi-1", "rent")) == [{"variableName": "rent"}]
    assert dict(sent(route).url.params) == {
        "variableUpdates": "true",
        "processInstanceId": "pi-1",
        "variableName": "rent",
        "deserializeValues": "false",
        "sortBy": "time",
        "sortOrder": "asc",
    }
    run(op.history_detail("pi-1"))
    assert "variableName" not in sent(route).url.params


@respx.mock
def test_claim_unclaim_delegate_resolve_paths(op: OperatonClient) -> None:
    """#232: the four task calls, at the engine-rest paths of Operaton v2.2.2 (TaskResource); a
    resolve sends no variables (only routing variables reach Operaton)."""
    calls = {
        name: respx.post(f"{BASE}/task/t%201/{name}").mock(return_value=httpx.Response(204))
        for name in ("claim", "unclaim", "delegate", "resolve")
    }

    async def go() -> None:
        await op.claim("t 1", "u1")
        await op.unclaim("t 1")
        await op.delegate("t 1", "u2")
        await op.resolve("t 1")

    run(go())
    sent = {name: call.calls[0].request.content for name, call in calls.items()}
    assert json.loads(sent["claim"]) == {"userId": "u1"}
    assert sent["unclaim"] == b""
    assert json.loads(sent["delegate"]) == {"userId": "u2"}
    assert json.loads(sent["resolve"]) == {"variables": {}}


@respx.mock
def test_fetch_and_lock_asks_for_each_topic_with_the_lock_duration(op: OperatonClient) -> None:
    route = respx.post(f"{BASE}/external-task/fetchAndLock").respond(
        200, json=[{"id": "t1", "topicName": "zm-start-case"}]
    )
    out = run(op.fetch_and_lock("w1", ["zm-start-case", "other"], 300_000, 10))
    assert out == [{"id": "t1", "topicName": "zm-start-case"}]
    assert body(route) == {
        "workerId": "w1",
        "maxTasks": 10,
        "topics": [
            {"topicName": "zm-start-case", "lockDuration": 300_000},
            {"topicName": "other", "lockDuration": 300_000},
        ],
    }


@respx.mock
def test_complete_external_sets_typed_variables_on_the_instance(op: OperatonClient) -> None:
    route = respx.post(f"{BASE}/external-task/t%2F1/complete").respond(204)
    run(op.complete_external("t/1", "w1", {"open_vendor_child": "c-1"}))
    assert body(route) == {
        "workerId": "w1",
        "variables": {"open_vendor_child": {"value": "c-1", "type": "String"}},
    }


@respx.mock
def test_external_failure_carries_a_capped_message_and_the_retries_left(
    op: OperatonClient,
) -> None:
    route = respx.post(f"{BASE}/external-task/t1/failure").respond(204)
    run(op.external_failure("t1", "w1", "x" * 900, 2, 60_000))
    assert body(route) == {
        "workerId": "w1",
        "errorMessage": "x" * 500,
        "retries": 2,
        "retryTimeout": 60_000,
    }
    with pytest.raises(OperatonError):
        respx.post(f"{BASE}/external-task/t1/failure").respond(500, json={"type": "X"})
        run(op.external_failure("t1", "w1", "m", 0, 1))


@respx.mock
def test_correlate_is_false_when_nothing_waits_and_raises_on_other_errors(
    op: OperatonClient,
) -> None:
    route = respx.post(f"{BASE}/message").respond(204)
    assert run(op.correlate("zm_child_done__s", "pi-1", {"s_result": "completed"})) is True
    assert body(route) == {
        "messageName": "zm_child_done__s",
        "processInstanceId": "pi-1",
        "processVariables": {"s_result": {"value": "completed", "type": "String"}},
    }
    route.respond(400, json={"type": "MismatchingMessageCorrelationException", "message": "no"})
    assert run(op.correlate("m", "pi-1", {})) is False
    route.respond(500, json={"type": "ProcessEngineException", "message": "boom"})
    with pytest.raises(OperatonError):
        run(op.correlate("m", "pi-1", {}))


@respx.mock
def test_history_instance_reads_the_state_of_one_instance(op: OperatonClient) -> None:
    respx.get(f"{BASE}/history/process-instance/pi-1").respond(200, json={"state": "COMPLETED"})
    assert run(op.history_instance("pi-1")) == {"state": "COMPLETED"}


@respx.mock
def test_set_follow_up_puts_the_whole_task_back(op: OperatonClient) -> None:
    """#250: `PUT /task/{id}` replaces every field `TaskDto.updateTask` reads (Operaton v2.2.2), so
    the task is read first and sent back with only `followUp` changed."""
    from datetime import UTC, datetime

    held = {
        "id": "t1",
        "name": "Check",
        "description": "d",
        "assignee": "u1",
        "owner": "u2",
        "delegationState": "RESOLVED",
        "due": "2026-10-20T09:00:00.000+0000",
        "followUpDate": None,
        "followUp": None,
        "priority": 75,
        "parentTaskId": None,
        "caseInstanceId": None,
        "tenantId": None,
        "formKey": "zm:t1",  # read-only: never sent back
        "created": "2026-10-18T09:00:00.000+0000",
    }
    respx.get(f"{BASE}/task/t1").respond(200, json=held)
    put = respx.put(f"{BASE}/task/t1").mock(return_value=httpx.Response(204))
    run(op.set_follow_up("t1", datetime(2026, 11, 1, 8, 30, tzinfo=UTC)))
    assert body(put) == {
        "name": "Check",
        "description": "d",
        "assignee": "u1",
        "owner": "u2",
        "delegationState": "RESOLVED",
        "due": "2026-10-20T09:00:00.000+0000",
        "followUp": "2026-11-01T08:30:00.000+0000",
        "priority": 75,
        "parentTaskId": None,
        "caseInstanceId": None,
        "tenantId": None,
    }
    run(op.set_follow_up("t1", None))
    assert body(put)["followUp"] is None
