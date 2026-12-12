"""The submission reconciler (#26): one pass over every ready client.

For each client it finishes task submissions stuck between Operaton and the client's database
(`zm_api.tasks.reconcile`), mirrors again the people changes Operaton missed
(`zm_api.users.resync`), emails its pending invites (S2-23, `zm_worker.invites`) and due-soon
reminders (#219, `zm_worker.reminders`) after the working-day deadlines (issue 257,
`zm_worker.working_days`), notifications from the engine's history and the outbox
(#231, `zm_worker.notify`), then records a move of running cases Operaton
finished (#66, `zm_api.migration.settle`). One
client failing (vault or engine down) is logged and doesn't stop the others. Needs
PLATFORM_DATABASE_URL and SECRETS_ENCRYPTION_KEY, like the API.
"""

import asyncio
import logging
from collections import Counter

import sentry_sdk

from zm_api import migration, tasks, users
from zm_api.context import PlatformRegistry, Resolver
from zm_api.registry import ready_clients
from zm_worker import invites, notify, reminders, working_days

log = logging.getLogger("zm_worker.reconcile")


async def reconcile_all(older_than: float = 120.0) -> dict[str, Counter[str]]:
    """Client slug → counts of what happened (`committed`, `failed`, `skipped`, `error`, people
    `mirrored` or `mirror_failed`, and the invites `sent` or not sent)."""
    registry = PlatformRegistry()
    resolver = Resolver(registry)
    mail = invites.client()
    out: dict[str, Counter[str]] = {}
    try:
        async with registry.engine().connect() as conn:
            rows = await ready_clients(conn)
        for row in rows:
            # one Sentry isolation scope per client: its breadcrumbs stay out of the others' (#60)
            with sentry_sdk.isolation_scope() as scope:
                scope.set_tag("client", row.slug)
                try:
                    ctx = await resolver.context(row)
                    out[row.slug] = await tasks.reconcile(ctx, older_than=older_than)
                    out[row.slug] += await users.resync(ctx, older_than=older_than)
                    if mail is not None:
                        out[row.slug] += await invites.send(ctx, mail)
                    # issue 257: working-day deadlines first, so reminders read the real due
                    out[row.slug] += await working_days.adjust(ctx)
                    # due_soon events are emitted every pass; the reminder email only with mail
                    out[row.slug] += await reminders.send(ctx, mail)
                    # issue 256: a held task's holder's manager, when its escalation is due
                    out[row.slug] += await reminders.escalate_to_managers(ctx)
                    # the bell fills without mail; mail rows wait until there is a sender (#231)
                    out[row.slug] += await notify.send(ctx, mail)
                    await migration.settle(ctx)
                except Exception:
                    log.exception("reconcile failed", extra={"client": row.slug})
                    out[row.slug] = Counter(error=1)
                    continue
                if out[row.slug]:
                    log.info("reconciled %s", dict(out[row.slug]), extra={"client": row.slug})
    finally:
        await resolver.aclose()  # also disposes the platform pool
        if mail is not None:
            await mail.aclose()
    return out


def run_once(older_than: float = 120.0) -> dict[str, Counter[str]]:
    return asyncio.run(reconcile_all(older_than))
