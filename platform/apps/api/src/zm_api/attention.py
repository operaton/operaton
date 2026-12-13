"""Needs attention (#245, #261): the cases a failed step holds up, for the client's admins and us.

Work the engine runs on its own (a stage's start, a rule step, a timer, the worker's steps) is tried
again a few times, then becomes an *incident*, and the case waits with no task for anyone. This
lists them by case, with Retry: the failed job or external task gets one more try at once, so it
either goes on or is back in the list. A connector's step (#245) also has Do it by hand: a client
admin enters what it would have filled (the vendor code the ERP gave), saved as their submission,
and the case goes on.

An incident in a stage's process is copied to the case's main process (`IncidentEntity
.createRecursiveIncidents`), without its message or job: only the root one is listed.
"""

import logging
import re
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, JsonValue

from zm_api import connections, hooks, tasks
from zm_api.cases_routes import ReceivableField
from zm_api.context import ClientContext, ClientCtx, client_context, owner_router
from zm_api.drafts import OwnedClient
from zm_api.errors import Conflict
from zm_api.operaton import OperatonError, time_of
from zm_api.people import client_admin
from zm_schema.blocks import stage_steps, steps_in

_log = logging.getLogger("zm_api.attention")

JOB, EXTERNAL = "failedJob", "failedExternalTask"


class AttentionItem(BaseModel):
    model_config = ConfigDict(use_attribute_docstrings=True)

    id: str
    case_code: str
    flow: str | None
    """Null when the process has no case recorded (its start failed half-way): the owner's only."""
    stage: str | None
    """The stage's name."""
    step: str | None
    """The step's name; null when the stage itself couldn't start."""
    since: datetime
    message: str | None
    """Why. Null for a client admin when the reason is the engine's own, which can carry
    internals; the worker's reasons are written for people."""
    by_hand: list[ReceivableField] | None = None
    """A connector's step: the fields a client admin fills to do it by hand (none: they only say
    it is done). Null: it can only be retried."""


def where(
    workflow: Mapping[str, Any], flow_key: str, process_key: str, activity: str
) -> tuple[str | None, str | None]:
    """The names of the stage and the step an incident's activity belongs to."""
    stages = (tasks._flow(workflow, flow_key) or {"stages": []})["stages"]
    names = {s["key"]: s["name"] for s in stages}
    if activity.startswith("call_"):
        key = activity.removeprefix("call_")
        return names.get(key, key), None
    # a step's own elements: its approval steps, a wait's event, timeout and follow-up
    step = re.split(r"__(?:appr_|event$|timeout$|remind$)", activity)[0]
    for s in stages:
        for i in steps_in(stage_steps(s)):
            if i.get("id") == step:
                return s["name"], i.get("name") or step
    *_, before, last = ["", *process_key.split("__")]  # `<flow>__<stage>`, or `…__cleanup`
    if last == "cleanup":
        return names.get(before), "Cleanup"
    return names.get(last), activity


async def items(ctx: ClientContext, *, engine_messages: bool) -> list[AttentionItem]:
    """Every case held up by a failure, the longest wait first."""
    found = await ctx.operaton.root_incidents()
    if not found:
        return []
    instances = {
        i["id"]: i
        for i in await ctx.operaton.process_instances(
            sorted({str(i["processInstanceId"]) for i in found if i.get("processInstanceId")})
        )
    }
    codes = {str(i["businessKey"]) for i in instances.values() if i.get("businessKey")}
    async with ctx.db.connect() as conn:
        cases = await tasks._cases_by_code(conn, codes)
        workflows = await tasks._workflows(conn, [c.release_version for c in cases.values()])
    out = []
    for i in found:
        instance = instances.get(str(i.get("processInstanceId")))
        if instance is None:  # it ended between the two reads
            continue
        case, activity = cases.get(str(instance.get("businessKey"))), str(i.get("activityId") or "")
        if case is None and not engine_messages:
            continue
        stage, step = (
            (None, activity)
            if case is None
            else where(
                workflows[case.release_version],
                case.flow,
                str(instance.get("definitionKey") or ""),
                activity,
            )
        )
        external = i.get("incidentType") == EXTERNAL
        shown = engine_messages or external
        out.append(
            AttentionItem(
                id=i["id"],
                case_code=case.code if case else str(instance.get("businessKey") or ""),
                flow=case.flow if case else None,
                stage=stage,
                step=step,
                since=time_of(i["incidentTimestamp"]),
                message=(i.get("incidentMessage") or None) if shown else None,
                by_hand=by_hand(workflows[case.release_version], case.flow, activity)
                if case and external and not engine_messages
                else None,
            )
        )
    return sorted(out, key=lambda a: a.since)


def by_hand(workflow: Mapping[str, Any], flow: str, step: str) -> list[ReceivableField] | None:
    """The fields a person fills instead of the connector; None when the step isn't a connector's,
    or it writes a document (Retry writes it; there is no upload here)."""
    it = connections.integration_of(workflow, flow, step)
    defs = workflow.get("fields", {})
    keys = list(it.get("outputs", {}).values()) if it else []
    if it is None or any(defs.get(k, {}).get("type") == "document" for k in keys):
        return None
    return [ReceivableField(**hooks.field_input(defs, k)) for k in keys]


LOCK_MS = 60_000


async def do_by_hand(
    ctx: ClientContext, incident_id: str, uid: UUID, values: Mapping[str, Any]
) -> None:
    """Save `values` as the person's submission for the step, then complete it. 404: no such
    incident; 409: it isn't a connector's step, its case is on hold, or a try is running now."""
    incident = await ctx.operaton.incident(incident_id)
    work = incident.get("configuration")
    if not work or incident.get("incidentType") != EXTERNAL:
        raise Conflict("This can't be done by hand")
    task = await ctx.operaton.external_task(work)
    step, code = str(task.get("activityId")), str(task.get("businessKey"))
    async with ctx.db.connect() as conn:
        case = (await tasks._cases_by_code(conn, [code])).get(code)
        if case is None:
            raise Conflict("This can't be done by hand")
        workflow = (await tasks._workflows(conn, [case.release_version]))[case.release_version]
        held = await hooks._held(conn, case.id)
    fields = by_hand(workflow, case.flow, step)
    it = connections.integration_of(workflow, case.flow, step)
    if fields is None or it is None:
        raise Conflict("This can't be done by hand")
    if held:
        raise Conflict(hooks.HELD)
    checked = hooks.check_fields(workflow, [f.key for f in fields], values, required=True)
    worker = f"by-hand-{uid}"
    try:
        await ctx.operaton.lock_external(work, worker, LOCK_MS)  # no try can run meanwhile
    except OperatonError as e:
        if e.upstream_status == 400:
            raise Conflict("The step is being tried again now; wait a moment") from None
        raise
    run = connections.Run(checked, connections.BY_HAND, None)
    engine = await connections.save_run(ctx, case, step, it, work, uid, run)
    await ctx.operaton.complete_external(work, worker, engine)
    _log.info("step %s of %s done by hand by %s", step, code, uid)


async def retry(ctx: ClientContext, incident_id: str, by: str) -> None:
    """One more try, now. 404: no such incident (it was retried already, or the case ended)."""
    incident = await ctx.operaton.incident(incident_id)
    kind, work = incident.get("incidentType"), incident.get("configuration")
    if not work or kind not in (JOB, EXTERNAL):  # a main process's copy, or an engine plugin's
        raise Conflict("This can't be retried from here")
    if kind == JOB:
        await ctx.operaton.retry_job(work)
    else:
        await ctx.operaton.retry_external(work)
    _log.info("incident %s retried by %s", incident_id, by, extra={"client": ctx.client.slug})


routes = APIRouter(
    prefix="/app/admin", tags=["app"], dependencies=[Depends(client_context), Depends(client_admin)]
)


@routes.get("/attention")
async def get_attention(ctx: ClientCtx) -> list[AttentionItem]:
    """The cases a failed step holds up, the longest wait first. Client admins only."""
    return await items(ctx, engine_messages=False)


@routes.post("/attention/{incident}/retry", status_code=204)
async def post_retry(
    incident: str, ctx: ClientCtx, uid: Annotated[UUID, Depends(client_admin)]
) -> None:
    """Try the failed step again, once, now. Still failing, it is back in the list."""
    await retry(ctx, incident, f"client admin {uid}")


class ByHandIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, JsonValue] = {}
    """Every field of the item's `by_hand`."""


@routes.post("/attention/{incident}/by-hand", status_code=204)
async def post_by_hand(
    incident: str, body: ByHandIn, ctx: ClientCtx, uid: Annotated[UUID, Depends(client_admin)]
) -> None:
    """Do a connector's failed step by hand: what it would have filled, as your submission."""
    await do_by_hand(ctx, incident, uid, body.values)


owner_routes = owner_router()


@owner_routes.get("/clients/{client_id}/attention")
async def owner_attention(client_id: UUID, ctx: OwnedClient) -> list[AttentionItem]:
    """The client's cases a failed step holds up, with the engine's message."""
    return await items(ctx, engine_messages=True)


@owner_routes.post("/clients/{client_id}/attention/{incident}/retry", status_code=204)
async def owner_retry(client_id: UUID, incident: str, ctx: OwnedClient) -> None:
    """Try the failed step again, once, now."""
    await retry(ctx, incident, "the owner")
