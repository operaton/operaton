"""External tasks of the stage processes (#223): the worker runs the steps the engine can't.

A start-case step is an external task on the topic `zm-start-case`. For each ready client a pass
locks the open tasks of the known topics and hands each to its handler (`TOPICS`, so a later topic
is one entry), then tells the stages waiting for a case they opened that it has ended.

`handle_start_case` opens the child case through the API's own start path, in process
(`zm_api.tasks.start_case`), with a start key made from the task id: a task fetched again after a
crash or an expired lock finds its child instead of opening another. A refused start (a flow that
is gone, a required value missing) is an incident carrying the reason; an engine or database
failure counts retries down. The client comes from the context, never from the task.

A waiting step's child is polled, not listened for: its `case_status` is already set by the end
events (`completed`, `closed:*`); an instance ended from outside is `withdrawn`. The result goes to
the stage as a message; one the engine refuses (the stage hasn't reached its catch event yet) stays
unsent in `app.case_links.notified_at`, so the table is the outbox. Needs PLATFORM_DATABASE_URL and
SECRETS_ENCRYPTION_KEY, like the reconciler.
"""

import asyncio
import logging
import os
import socket
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from zm_api import connections, hooks, tasks
from zm_api.context import ClientContext, PlatformRegistry, Resolver
from zm_api.errors import ApiError, ServiceUnavailable
from zm_api.operaton import OperatonError
from zm_api.registry import ready_clients
from zm_compiler.compile import (
    START_CASE_TOPIC,
    child_done_message,
    connector_error,
    connector_topic,
)
from zm_schema.blocks import steps_in
from zm_worker import connectors
from zm_worker.connectors import Busy, DataRefused, Refused

log = logging.getLogger("zm_worker.external_tasks")

WORKER_ID = f"zm-worker-{socket.gethostname()}-{os.getpid()}"
LOCK_MS = 300_000
"""How long a fetched task stays ours; after a crash it comes back once this has passed."""
MAX_TASKS = 10
"""Tasks one client's pass takes."""
RETRIES = 3
RETRY_TIMEOUT_MS = 60_000
CONNECTOR_WAITS_MS = {2: 60_000, 1: 600_000}
"""#245: a connector's tries left -> how long until the next one: 1 minute, then 10."""
LINK_KEY = "zm-link:"


@dataclass(frozen=True)
class Parent:
    id: UUID
    created_by: UUID
    flow: str
    workflow: dict[str, Any]


def transient(e: Exception) -> bool:
    """An engine or database failure, which another try may get past; any other `ApiError` is the
    request refused (400 from the engine, an unknown flow, a missing value)."""
    if isinstance(e, OperatonError):
        return e.upstream_status != 400
    return isinstance(e, ServiceUnavailable | SQLAlchemyError | OSError) or not isinstance(
        e, ApiError
    )


def reason(e: Exception) -> str:
    """What the incident says, which client admins read (#245): an `ApiError`'s or `Refused`'s own
    words. Any other error's text can carry SQL or a host name, so only its type; the log has it."""
    if not isinstance(e, ApiError | Refused | Busy):
        return f"Something went wrong on our side ({type(e).__name__})"
    detail = str(e.args[0]) if e.args and e.args[0] else type(e).__name__
    errors = getattr(e, "errors", None)
    if errors:
        detail += ": " + "; ".join(f"{x.path} {x.message}" for x in errors)
    return detail


def find_step(workflow: Mapping[str, Any], flow_key: str, step_id: str) -> dict[str, Any] | None:
    """The `start_case` of the step in the flow's stages (sub-flow stages included)."""
    flow = tasks._flow(workflow, flow_key)
    for stage in flow["stages"] if flow else []:
        for item in steps_in(stage["tasks"]):  # in a block too (#215)
            if item.get("id") == step_id and "start_case" in item:
                return dict(item["start_case"])
    return None


def child_result(state: str | None, status: str | None) -> str | None:
    """How a child case ended, from its process instance's state and `case_status`; None while
    it runs (or ended in no way the case's own end events record)."""
    if state == "ACTIVE" or state is None:
        return None
    if status in ("completed", "withdrawn"):  # withdrawn: its withdraw event (issue 220)
        return status
    if status is not None and status.startswith("closed:"):
        return "rejected"
    return "withdrawn" if state == "EXTERNALLY_TERMINATED" else None


# --- the client's database ---------------------------------------------------------------------


async def _linked_child(ctx: ClientContext, task_id: str) -> UUID | None:
    async with ctx.db.connect() as conn:
        return (
            await conn.execute(
                text("select child_case_id from app.case_links where external_task_id = :t"),
                {"t": task_id},
            )
        ).scalar_one_or_none()


async def _parent(ctx: ClientContext, code: str) -> Parent | None:
    """The case a stage process belongs to: its business key is the case code."""
    async with ctx.db.connect() as conn:
        row = (
            (
                await conn.execute(
                    text(
                        "select c.id, c.created_by, c.flow_key, r.workflow from app.cases c"
                        " join app.releases r on r.version = c.release_version where c.code = :c"
                    ),
                    {"c": code},
                )
            )
            .mappings()
            .one_or_none()
        )
    return (
        None
        if row is None
        else Parent(row["id"], row["created_by"], row["flow_key"], row["workflow"])
    )


async def _initiator(ctx: ClientContext, parent: Parent) -> UUID:
    """The user of the parent's latest submission; none yet: whoever started the parent."""
    async with ctx.db.connect() as conn:
        return await tasks.latest_submitter(conn, parent.id) or parent.created_by


async def _values(ctx: ClientContext, parent: Parent, mapping: Mapping[str, str]) -> dict[str, Any]:
    """The child's start values: each mapped parent field's latest value, those set only."""
    if not mapping:
        return {}
    async with ctx.db.connect() as conn:
        have = await tasks.latest_values(conn, parent.id, list(mapping.values()))
    return {child: have[src] for child, src in mapping.items() if have.get(src) is not None}


async def _record(
    ctx: ClientContext, parent: Parent, child: UUID, step: str, task: Mapping[str, Any], wait: bool
) -> None:
    async with ctx.db.begin() as conn:
        await conn.execute(
            text(
                "insert into app.case_links (parent_case_id, child_case_id, step,"
                " parent_instance_id, external_task_id, wait)"
                " values (:p, :c, :s, :i, :t, :w) on conflict (external_task_id) do nothing"
            ),
            {
                "p": parent.id,
                "c": child,
                "s": step,
                "i": task["processInstanceId"],
                "t": task["id"],
                "w": wait,
            },
        )


# --- the start-case step -----------------------------------------------------------------------


async def handle_start_case(ctx: ClientContext, task: Mapping[str, Any]) -> str:
    """Open the child case of a start-case step and complete the task with its id. Returns what
    happened: `started`, `resumed` (already linked: only completed), `refused` or `retry`."""
    step = str(task["activityId"])
    try:
        child = await _linked_child(ctx, task["id"])
        outcome = "resumed"
        if child is None:
            outcome = "started"
            parent = await _parent(ctx, str(task.get("businessKey") or ""))
            if parent is None:
                raise Refused("The case this step belongs to was not found")
            spec = find_step(parent.workflow, parent.flow, step)
            if spec is None:
                raise Refused(f"The step '{step}' is not in the case's release")
            case, _ = await tasks.start_case(
                ctx,
                await _initiator(ctx, parent),
                spec["flow"],
                await _values(ctx, parent, spec.get("map") or {}),
                start_key=f"{LINK_KEY}{task['id']}",
                check_starter=False,  # the flow's author wired the step: that is the permission
            )
            child = case.id
            await _record(ctx, parent, child, step, task, bool(spec.get("wait")))
        await ctx.operaton.complete_external(task["id"], WORKER_ID, {f"{step}_child": str(child)})
        return outcome
    except Exception as e:
        return await _failed(ctx, task, e)


async def _failed(
    ctx: ClientContext, task: Mapping[str, Any], e: Exception, waits: Mapping[int, int] = {}
) -> str:
    """Report a step's error: an incident at once when it can't run as written (`refused`), else
    another try (`retry`) until none is left; `waits`: tries left -> how long until the next."""
    if isinstance(e, Refused) or (isinstance(e, ApiError) and not transient(e)):
        await _fail(ctx, task, reason(e), 0)
        return "refused"
    log.warning("step %s failed: %r", task["activityId"], e, extra={"client": ctx.client.slug})
    left = max((RETRIES if task.get("retries") is None else int(task["retries"])) - 1, 0)
    await _fail(ctx, task, reason(e), left, waits.get(left, RETRY_TIMEOUT_MS))
    return "retry"


async def _fail(
    ctx: ClientContext,
    task: Mapping[str, Any],
    message: str,
    retries: int,
    wait_ms: int = RETRY_TIMEOUT_MS,
) -> None:
    """Report the failure; retries 0 is an incident with `message`, the lock given back at once so
    Retry and Do it by hand need not wait for it. If even that fails the lock runs out and the
    task comes back."""
    try:
        await ctx.operaton.external_failure(
            task["id"], WORKER_ID, message, retries, wait_ms if retries else 0
        )
    except Exception:
        log.exception("could not report a failure of task %s", task["id"])


# --- a connector's step (#245) -----------------------------------------------------------------


async def handle_connector(ctx: ClientContext, task: Mapping[str, Any]) -> str:
    """Run the step's connector, save its values as the client's system user, then complete the
    task with the few a rule reads (D5). They are saved first and once per task, so a run repeated
    after a crash only completes. Returns `ran`, `resumed` (an earlier try had saved it),
    `sent_back` (to the step's `on_error`), `refused` (an incident) or `retry`."""
    try:
        step, run = await connectors.load(ctx, task)
        it = step.integration
        outcome = "resumed"
        if run is None:
            outcome = "ran"
            try:
                found = await connectors.CONNECTORS[it["connector"]](step)
                keys = list(it.get("outputs", {}).values())
                found = hooks.check_fields(step.workflow, keys, found, required=True)
                run = connections.Run(found, connections.DONE, None)
            except DataRefused as e:
                if it.get("on_error") is None:
                    raise Refused(str(e)) from e
                run = connections.Run({}, connections.REFUSED, str(e))
        engine = await connections.save_run(
            ctx, step.case, step.id, it, task["id"], step.system, run
        )
        if run.outcome == connections.REFUSED:
            code = connector_error(it["connector"])
            await ctx.operaton.external_bpmn_error(task["id"], WORKER_ID, code, run.comment or "")
            return "sent_back"
        await ctx.operaton.complete_external(task["id"], WORKER_ID, engine)
        return outcome
    except Exception as e:
        return await _failed(ctx, task, e, CONNECTOR_WAITS_MS)


TOPICS: dict[str, Callable[[ClientContext, Mapping[str, Any]], Awaitable[str]]] = {
    START_CASE_TOPIC: handle_start_case,
    **{connector_topic(c): handle_connector for c in connectors.CONNECTORS},
}


# --- waiting steps -----------------------------------------------------------------------------


async def notify_waiting(ctx: ClientContext) -> Counter[str]:
    """Record how each linked child ended (waiting or not: the header shows it), then message
    the stage waiting for it, for the links that wait."""
    out: Counter[str] = Counter()
    async with ctx.db.connect() as conn:
        pending = (
            (
                await conn.execute(
                    text(
                        "select l.id, l.step, l.wait, l.parent_instance_id, l.result,"
                        " c.process_instance_id"
                        " from app.case_links l join app.cases c on c.id = l.child_case_id"
                        " where l.result is null or (l.wait and l.notified_at is null)"
                        " order by l.id"
                    )
                )
            )
            .mappings()
            .all()
        )
    for link in pending:
        result = link["result"]
        if result is None:
            state = (await ctx.operaton.history_instance(link["process_instance_id"])).get("state")
            status = None
            if state not in (None, "ACTIVE"):
                found = await ctx.operaton.history_variables(
                    [link["process_instance_id"]], ["case_status"], max_results=2
                )
                status = next(
                    (v.get("value") for v in found if v.get("name") == "case_status"), None
                )
            result = child_result(state, status)
            if result is None:
                continue
            async with ctx.db.begin() as conn:
                await conn.execute(
                    text("update app.case_links set result = :r where id = :i and result is null"),
                    {"r": result, "i": link["id"]},
                )
            out["resulted"] += 1
        if not link["wait"]:  # nothing waits for it: the result is all there is to do
            continue
        step = link["step"]
        sent = await ctx.operaton.correlate(
            child_done_message(step), link["parent_instance_id"], {f"{step}_result": result}
        )
        if not sent:  # no receiver yet: the next pass tries again
            out["unreceived"] += 1
            continue
        async with ctx.db.begin() as conn:
            await conn.execute(
                text("update app.case_links set notified_at = now() where id = :i"),
                {"i": link["id"]},
            )
        out["notified"] += 1
    return out


# --- the pass ----------------------------------------------------------------------------------


async def run_client(ctx: ClientContext) -> Counter[str]:
    out: Counter[str] = Counter()
    fetched = await ctx.operaton.fetch_and_lock(WORKER_ID, list(TOPICS), LOCK_MS, MAX_TASKS)
    for task in fetched:
        handler = TOPICS.get(task.get("topicName", ""))
        if handler is None:  # a topic we didn't ask for: leave it to its lock
            continue
        out[await handler(ctx, task)] += 1
    out += await notify_waiting(ctx)
    return out


async def run_all() -> dict[str, Counter[str]]:
    """Client slug → counts (`started`, `ran`, `resumed`, `sent_back`, `refused`, `retry`,
    `resulted`, `notified`, `unreceived`, or `error`). One client failing is logged and doesn't stop
    the others."""
    registry = PlatformRegistry()
    resolver = Resolver(registry)
    out: dict[str, Counter[str]] = {}
    try:
        async with registry.engine().connect() as conn:
            rows = await ready_clients(conn)
        for row in rows:
            with sentry_sdk.isolation_scope() as scope:
                scope.set_tag("client", row.slug)
                try:
                    out[row.slug] = await run_client(await resolver.context(row))
                except Exception:
                    log.exception("external tasks failed", extra={"client": row.slug})
                    out[row.slug] = Counter(error=1)
                    continue
                if out[row.slug]:
                    log.info("external tasks %s", dict(out[row.slug]), extra={"client": row.slug})
    finally:
        await resolver.aclose()
    return out


def run_once() -> dict[str, Counter[str]]:
    return asyncio.run(run_all())
