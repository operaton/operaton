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

from zm_api import attention, connections, hooks, tasks
from zm_api.errors import Conflict, FormInvalid, NotFound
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
                        {
                            "id": "create_vendor",
                            "name": "Create vendor",
                            "integration": {
                                "connector": "http_post",
                                "outputs": {"code": "vendor_code", "city": "city"},
                            },
                        },
                        {
                            "id": "loi",
                            "name": "Write the LOI",
                            "integration": {"connector": "pdf_letter", "outputs": {"file": "loi"}},
                        },
                    ],
                },
            ],
        }
    ],
    "fields": {
        "vendor_code": {"type": "text", "label": "Vendor code"},
        "city": {"type": "select", "label": "City", "options": [{"id": "pnq", "label": "Pune"}]},
        "loi": {"type": "document", "label": "LOI"},
    },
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
        self.posts: list[tuple[str, Any]] = []
        self.step, self.trying = "create_vendor", False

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
        if path == "external-task/ext-1":
            task = {"id": "ext-1", "activityId": self.step, "businessKey": "MX-0002"}
            return httpx.Response(200, json=task)
        if path.startswith("external-task/"):
            self.posts.append((path.rpartition("/")[2], json.loads(request.content)))
            if self.trying:
                return httpx.Response(400, json={"type": "x", "message": "locked"})
            return httpx.Response(204)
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


# --- "Do it by hand" (#245) ----------------------------------------------------------------------

ASHA = uuid.uuid4()
CONNECTOR = {"incidentType": "failedExternalTask", "configuration": "ext-1"}


def by_hand(engine: Engine, monkeypatch: pytest.MonkeyPatch, held: bool = False) -> Any:
    """`do_by_hand` of the engine's one incident; what it saved is in `.saved`."""
    c = ctx(engine, monkeypatch)
    c.saved = []

    async def save_run(
        ctx: Any, case: Any, step: str, it: Any, task: str, by: Any, run: Any
    ) -> Any:
        assert [p for p, _ in engine.posts] == ["lock"]  # no try can run while it is saved
        c.saved.append((case.code, step, task, by, run))
        return {"vendor_code": run.values["vendor_code"]}

    async def is_held(conn: Any, case_id: Any) -> bool:
        return held

    monkeypatch.setattr(connections, "save_run", save_run)
    monkeypatch.setattr(hooks, "_held", is_held)
    c.do = lambda **values: asyncio.run(attention.do_by_hand(c, "i1", ASHA, values))
    return c


def test_only_a_client_admin_is_asked_for_what_the_connector_would_have_filled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    steps = ["create_vendor", "loi", "open_vendor"]
    c = ctx(
        Engine([incident(s, "legal-2", s, f"0{n}:00", **CONNECTOR) for n, s in enumerate(steps)]),
        monkeypatch,
    )
    asked, letter, start = listed(c, owner=False)
    assert asked.step == "Create vendor" and asked.by_hand is not None
    assert [f.model_dump() for f in asked.by_hand] == [
        {"key": "vendor_code", "label": "Vendor code", "type": "text", "options": []},
        {
            "key": "city",
            "label": "City",
            "type": "select",
            "options": [{"value": "pnq", "label": "Pune"}],
        },
    ]
    assert letter.by_hand is None and start.by_hand is None  # a file, and not a connector's
    assert all(i.by_hand is None for i in listed(c, owner=True))


def test_by_hand_saves_the_persons_values_then_moves_the_case_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = Engine([incident("i1", "legal-2", "create_vendor", "08:00", **CONNECTOR)])
    c = by_hand(engine, monkeypatch)
    c.do(vendor_code="V-77", city="pnq")
    run = connections.Run({"vendor_code": "V-77", "city": "pnq"}, "by_hand", None)
    assert c.saved == [("MX-0002", "create_vendor", "ext-1", ASHA, run)]
    (_, lock), (done, body) = engine.posts
    assert done == "complete" and body["workerId"] == lock["workerId"]
    assert body["variables"]["vendor_code"]["value"] == "V-77"


@pytest.mark.parametrize(
    ("change", "values", "error"),
    [
        ({}, {"vendor_code": "V-77"}, FormInvalid),  # every field it fills
        ({}, {"vendor_code": "V-77", "city": "goa"}, FormInvalid),
        ({}, {"vendor_code": "V-77", "city": "pnq", "rent": 1}, FormInvalid),
        ({"step": "loi"}, {}, Conflict),
        ({"step": "open_vendor"}, {}, Conflict),
        ({"trying": True}, {"vendor_code": "V-77", "city": "pnq"}, Conflict),
        ({"held": True}, {"vendor_code": "V-77", "city": "pnq"}, Conflict),
    ],
)
def test_by_hand_refuses_and_saves_nothing(
    monkeypatch: pytest.MonkeyPatch, change: dict[str, Any], values: dict[str, Any], error: Any
) -> None:
    engine = Engine([incident("i1", "legal-2", "create_vendor", "08:00", **CONNECTOR)])
    engine.step, engine.trying = change.get("step", engine.step), change.get("trying", False)
    c = by_hand(engine, monkeypatch, held=change.get("held", False))
    with pytest.raises(error):
        c.do(**values)
    assert c.saved == [] and not any(p == "complete" for p, _ in engine.posts)
