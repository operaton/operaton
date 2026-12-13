"""Needs attention (#245, #261) against a fake engine: what is listed, for whom, and Retry. The
engine's own half (a failed start, its incident, the retry) is in test_cases_integration.py."""

import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from zm_api import attention, tasks
from zm_api.errors import Conflict, NotFound
from zm_api.operaton import OperatonClient

WORKFLOW = {
    "flows": [
        {
            "key": "launch",
            "stages": [
                {"key": "bd", "name": "BD", "tasks": [{"id": "bd_task", "name": "Find a site"}]},
                {
                    "key": "legal",
                    "name": "Legal",
                    "tasks": [
                        {"lanes": [[{"id": "pick", "name": "Pick the approver", "rule": "r"}]]},
                        {"id": "signed", "name": "Vendor signs", "wait": {"event": "e"}},
                        {"id": "open_vendor", "name": "Open the vendor", "start_case": {}},
                    ],
                },
            ],
        }
    ]
}


def case(code: str, instance: str) -> tasks.Case:
    return tasks.Case(
        id=uuid.uuid4(),
        code=code,
        flow="launch",
        release_version=1,
        process_instance_id=instance,
        created_at=None,  # type: ignore[arg-type]
    )


def incident(id: str, instance: str, activity: str, at: str, **more: Any) -> dict[str, Any]:
    return {
        "id": id,
        "rootCauseIncidentId": id,
        "processInstanceId": instance,
        "activityId": activity,
        "incidentType": "failedJob",
        "configuration": f"job-{id}",
        "incidentMessage": "Cannot resolve identifier 'fix_me'",
        "incidentTimestamp": f"2026-12-13T{at}:00.000+0000",
        **more,
    }


INSTANCES = [
    {"id": "main-1", "businessKey": "MX-0001", "definitionKey": "zm_acme__launch"},
    {"id": "legal-2", "businessKey": "MX-0002", "definitionKey": "zm_acme__launch__legal"},
    {"id": "lost", "businessKey": "start-9", "definitionKey": "zm_acme__launch"},
]


class Engine:
    """Operaton over HTTP, through the real client."""

    def __init__(self, incidents: list[dict[str, Any]]) -> None:
        self.incidents = incidents
        self.puts: list[tuple[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/engine-rest/")
        if request.method == "PUT":
            self.puts.append((path, json.loads(request.content)))
            return httpx.Response(204)
        if path == "incident":
            first, most = (int(request.url.params[k]) for k in ("firstResult", "maxResults"))
            return httpx.Response(200, json=self.incidents[first : first + most])
        if path.startswith("incident/"):
            found = next((i for i in self.incidents if path.endswith(i["id"])), None)
            return httpx.Response(200 if found else 404, json=found or {"message": "none"})
        ids = json.loads(request.content)["processInstanceIds"]
        return httpx.Response(200, json=[i for i in INSTANCES if i["id"] in ids])


def ctx(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Any:
    known = {c.code: c for c in (case("MX-0001", "main-1"), case("MX-0002", "main-2"))}

    async def by_code(conn: Any, codes: Any) -> dict[str, tasks.Case]:
        return {c: known[c] for c in codes if c in known}

    async def workflows(conn: Any, versions: Any) -> dict[int, Any]:
        return {v: WORKFLOW for v in versions}

    monkeypatch.setattr(tasks, "_cases_by_code", by_code)
    monkeypatch.setattr(tasks, "_workflows", workflows)

    @asynccontextmanager
    async def connect() -> Any:
        yield None

    operaton = OperatonClient("http://engine/engine-rest", auth=("u", "p"), client="acme")
    operaton.http = httpx.AsyncClient(
        base_url="http://engine/engine-rest/", transport=httpx.MockTransport(engine)
    )
    return SimpleNamespace(
        db=SimpleNamespace(connect=connect), operaton=operaton, client=SimpleNamespace(slug="acme")
    )


def listed(c: Any, *, owner: bool) -> list[attention.AttentionItem]:
    return asyncio.run(attention.items(c, engine_messages=owner))


def test_each_failure_is_listed_once_with_its_case_stage_and_step_longest_wait_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = Engine(
        [
            incident("i1", "legal-2", "pick", "09:30"),
            incident("i2", "main-2", "call_legal", "09:30", rootCauseIncidentId="i1"),  # its copy
            incident("i3", "main-1", "call_legal", "08:00"),
        ]
    )
    found = listed(ctx(engine, monkeypatch), owner=True)
    assert [(i.id, i.case_code, i.flow, i.stage, i.step) for i in found] == [
        ("i3", "MX-0001", "launch", "Legal", None),  # the stage itself couldn't start
        ("i1", "MX-0002", "launch", "Legal", "Pick the approver"),
    ]
    assert found[0].message == "Cannot resolve identifier 'fix_me'"


def test_a_client_admin_reads_the_workers_reason_but_not_the_engines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    external = {"incidentType": "failedExternalTask", "incidentMessage": "No such flow"}
    engine = Engine(
        [
            incident("i1", "legal-2", "pick", "08:00"),
            incident("i2", "legal-2", "open_vendor", "09:00", **external),
        ]
    )
    found = listed(ctx(engine, monkeypatch), owner=False)
    assert [(i.step, i.message) for i in found] == [
        ("Pick the approver", None),
        ("Open the vendor", "No such flow"),
    ]


def test_a_process_with_no_case_shows_to_the_owner_only(monkeypatch: pytest.MonkeyPatch) -> None:
    c = ctx(Engine([incident("i1", "lost", "call_bd", "08:00")]), monkeypatch)
    ((code, flow, step),) = [(i.case_code, i.flow, i.step) for i in listed(c, owner=True)]
    assert (code, flow, step) == ("start-9", None, "call_bd")
    assert listed(c, owner=False) == []


def test_every_page_of_incidents_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    many = [incident(f"i{n}", "main-1", "call_legal", "08:00") for n in range(201)]
    assert len(listed(ctx(Engine(many), monkeypatch), owner=True)) == 201


@pytest.mark.parametrize(
    ("activity", "key", "names"),
    [
        ("signed__timeout", "zm_acme__launch__legal", ("Legal", "Vendor signs")),
        ("bd_task__appr_bd_L2", "zm_acme__launch__bd", ("BD", "Find a site")),
        ("start", "zm_acme__launch__legal__cleanup", ("Legal", "Cleanup")),
        ("join_x", "zm_acme__launch__legal", ("Legal", "join_x")),
        ("join_x", "", (None, "join_x")),
    ],
)
def test_an_elements_id_names_its_stage_and_step(
    activity: str, key: str, names: tuple[str | None, str | None]
) -> None:
    assert attention.where(WORKFLOW, "launch", key, activity) == names


def test_retry_gives_the_failed_work_one_more_try_now(monkeypatch: pytest.MonkeyPatch) -> None:
    external = {"incidentType": "failedExternalTask", "configuration": "ext-1"}
    engine = Engine(
        [
            incident("i1", "main-1", "call_legal", "08:00"),
            incident("i2", "legal-2", "open_vendor", "08:00", **external),
            incident("copy", "main-2", "call_legal", "08:00", configuration=None),
        ]
    )
    c = ctx(engine, monkeypatch)
    asyncio.run(attention.retry(c, "i1", "the owner"))
    asyncio.run(attention.retry(c, "i2", "the owner"))
    assert engine.puts == [
        # no due date: the last failure had moved it a minute on
        ("job/job-i1/retries", {"retries": 1, "dueDate": None}),
        ("external-task/ext-1/retries", {"retries": 1}),
    ]
    with pytest.raises(NotFound):  # retried already, or the case ended
        asyncio.run(attention.retry(c, "gone", "the owner"))
    with pytest.raises(Conflict):
        asyncio.run(attention.retry(c, "copy", "the owner"))
    assert len(engine.puts) == 2
