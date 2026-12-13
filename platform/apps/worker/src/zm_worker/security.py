"""Security pass (S2-18, #58): rotate a client's Operaton service account, re-check every ready
cloud client's Data API, and move the sealed registry to a new key. Runbook: docs/SECURITY.md.

    zm-worker rotate-service-account <slug> | --all
    zm-worker check-exposure [--quiet]
    zm-worker reseal      (also each ready client's webhook secrets, issue 244)
"""

import argparse
import logging
import os
import sys
import time
from collections.abc import Callable
from typing import Any

import httpx
import psycopg
from cryptography.fernet import InvalidToken

from zm_api import secrets as sealed
from zm_api.context import SERVICE_ACCOUNT
from zm_worker.dsn import libpq
from zm_worker.provision import railway, supabase
from zm_worker.provision.runner import Context, Settings, open_context, password, redact
from zm_worker.vault_migrate import ready_clients

log = logging.getLogger("zm_worker.security")

NEXT = "service_account_password_next"
"""The new password, sealed before the PUT: a retry after a crash finishes with it."""
LOGIN_DELAY = 3.0
"""Operaton's loginDelayBase: a refused sign-in locks the user 3 s (doubling up to 60 s), and
during a lock even the right password is refused."""
UNLOCK_TIMEOUT = 150.0  # the longest lock, twice, and the polls in between


# --- rotate-service-account -------------------------------------------------------------------


def _sign_in(ctx: Context, engine: str, secret: str) -> int | None:
    """A real task query (/engine-rest/engine skips auth): its status, None if unreachable."""
    auth = (SERVICE_ACCOUNT, secret)
    try:
        return ctx.http.get(f"{engine}/task", params={"maxResults": 1}, auth=auth).status_code
    except httpx.TransportError:
        return None


def _until_signed_in(ctx: Context, engine: str, secret: str) -> None:
    """Wait for a 200 with `secret`, through login delays (the API, still signing in with the old
    password, starts them) and an engine that is briefly down (5xx, unreachable)."""
    deadline = ctx.clock() + UNLOCK_TIMEOUT
    while (status := _sign_in(ctx, engine, secret)) != 200:
        if (status is not None and status != 401 and status < 500) or ctx.clock() >= deadline:
            if NEXT in ctx.secrets:  # the resume path: nothing proves the earlier PUT went through
                raise RuntimeError(
                    f"neither the current nor the pending password signs in ({status}); both stay"
                    " sealed: wait a minute and run the rotation again"
                )
            raise RuntimeError(
                f"the engine took the new password and the registry holds it, but a task query"
                f" with it still answers {status}: check {SERVICE_ACCOUNT} on the engine"
            )
        ctx.sleep(LOGIN_DELAY)


def rotate(ctx: Context, engine: str) -> None:
    """A new password for `zm-service` on the client's engine (`engine`: its /engine-rest URL).

    Changing ZM_ADMIN_USER_PASSWORD alone does nothing: Operaton creates the admin user only when
    it is missing (CreateAdminUserConfiguration.java:65), so the user changes its own password
    (PUT /user/{id}/credentials, checked against the caller's password: UserResourceImpl.java:
    102-119). The new password is sealed as pending (NEXT) before the PUT. Once the engine has
    it, it is sealed as the password and, for a cloud client, set as the Railway variable
    (without a redeploy), at once: the API re-reads the registry within a minute, and a rebuilt
    engine database recreates the user with it. Then it proves the new one signs in and the old
    one is refused."""
    cloud = "supabase_ref" in ctx.secrets  # provision-local clients have no Railway service
    if cloud:
        railway._railway(ctx.settings)  # unset Railway settings fail before anything changes
    resuming = NEXT in ctx.secrets  # sealed by an earlier run, whose PUT may have gone through
    old = ctx.secrets["service_account_password"]
    new = ctx.secrets.get(NEXT) or password()
    ctx.seal(**{NEXT: new})
    put = ctx.http.put(
        f"{engine}/user/{SERVICE_ACCOUNT}/credentials",
        json={"password": new, "authenticatedUserPassword": old},
        auth=(SERVICE_ACCOUNT, old),
    )
    if put.status_code == 401 and resuming:
        # the old password is refused: the earlier PUT went through, if the pending one works
        _until_signed_in(ctx, engine, new)
    elif put.status_code != 204:
        if put.status_code < 500:  # refused, so nothing changed (a 5xx may have half-happened)
            ctx.seal(**{NEXT: None})
        if put.status_code == 401:
            raise RuntimeError(
                f"the engine refused the current password (401): it is wrong, or {SERVICE_ACCOUNT}"
                " is in a login delay. Nothing changed; try again in a minute"
            )
        raise RuntimeError(f"PUT /user/{SERVICE_ACCOUNT}/credentials answered {put.status_code}")
    ctx.seal(service_account_password=new, **{NEXT: None})
    if cloud:
        railway.set_variables(ctx, {"ZM_ADMIN_USER_PASSWORD": new})
    _until_signed_in(ctx, engine, new)  # a 200 first: during a login delay a 401 proves nothing
    if (status := _sign_in(ctx, engine, old)) != 401:
        raise RuntimeError(f"the old password still answers {status}, not 401")
    _until_signed_in(ctx, engine, new)  # ends the login delay that refusal started


def rotate_service_accounts(
    platform_dsn: str, slugs: list[str] | None, settings: Settings
) -> list[str]:
    """Rotate each client in `slugs`, or every ready one (None); the slugs that failed. One
    failing doesn't stop the others."""
    failed: list[str] = []
    with (
        psycopg.connect(libpq(platform_dsn), autocommit=True) as conn,
        httpx.Client(timeout=30) as http,
    ):
        rows = conn.execute(
            "select id, slug, operaton_url from platform.clients where status = 'ready'"
            " and (%(all)s or slug = any(%(slugs)s::text[])) order by slug",
            {"all": slugs is None, "slugs": slugs or []},
        ).fetchall()
        for slug in sorted(set(slugs or []) - {row[1] for row in rows}):
            log.error("no ready client with this slug", extra={"client": slug})
            failed.append(slug)
        for client_id, slug, engine in rows:
            secrets: dict[str, Any] = {}
            try:
                if not engine:
                    raise RuntimeError("the registry has no Operaton URL for it")
                # a step that runs or may start (e.g. operaton_service, re-queued by a console
                # Retry) would deploy the password it read before this rotation
                busy = conn.execute(
                    "select step, status from platform.provisioning_steps where client_id = %s"
                    " and status in ('running', 'pending', 'needs_human') order by seq limit 1",
                    (client_id,),
                ).fetchone()
                if busy:
                    raise RuntimeError(f"step {busy[0]} is {busy[1]}: rotate once it is done")
                ctx = open_context(conn, client_id, settings, http, http)
                secrets = ctx.secrets  # the same dict rotate() seals into: redacts old and new
                rotate(ctx, engine.rstrip("/"))
            except Exception as exc:
                message = redact(str(exc) or type(exc).__name__, secrets)
                log.error("rotation failed: %s", message, extra={"client": slug})
                failed.append(slug)
            else:
                log.info("service account rotated", extra={"client": slug})
    return failed


# --- check-exposure ---------------------------------------------------------------------------


def check_exposure(
    conn: psycopg.Connection,
    mgmt: httpx.Client,
    http: httpx.Client,
    sleep: Callable[[float], None] = time.sleep,
    quiet: bool = False,
) -> list[str]:
    """`data_api_off`'s probes again for every ready cloud client; the slugs that failed. An
    exposed client's `data_api_off` step is marked failed, so the owner console shows it, and its
    Retry runs the step (switch off, probe) again. Needs no sealed secret: only the plain
    supabase_ref column and the Management API. `quiet` (public CI logs: the fork is public)
    logs only the counts; the details stay in provisioning_steps."""
    if quiet:  # httpx logs each request's URL at INFO: a project ref, the probe that answered
        logging.getLogger("httpx").setLevel(logging.WARNING)
    rows = conn.execute(
        "select id, slug, supabase_ref from platform.clients"
        " where status = 'ready' and supabase_ref is not null order by slug"
    ).fetchall()
    failed: list[str] = []
    for client_id, slug, ref in rows:
        try:
            problem = supabase.exposure(mgmt, http, ref, sleep)
        except Exception as exc:  # unknown isn't exposed: logged and failed, the step untouched
            if not quiet:
                log.error("exposure check couldn't run: %s", exc, extra={"client": slug})
            failed.append(slug)
            continue
        if problem is None:
            if not quiet:
                log.info("data API off", extra={"client": slug})
            continue
        error = f"{problem}. Dashboard → project {ref} → Integrations → Data API → off, then Retry"
        if not quiet:
            log.error("data API exposed: %s", error, extra={"client": slug})
        conn.execute(
            "update platform.provisioning_steps set status = 'failed', last_error = %s,"
            " updated_at = now() where client_id = %s and step = 'data_api_off'",
            (error[:1000], client_id),
        )
        failed.append(slug)
    log.info("exposure check: %d of %d client(s) failed", len(failed), len(rows))
    return failed


# --- reseal -----------------------------------------------------------------------------------


def reseal(conn: psycopg.Connection) -> list[str]:
    """Re-encrypt every client's secrets with SECRETS_ENCRYPTION_KEY, in one transaction that
    locks the rows (a provisioning step sealing meanwhile waits); the slugs whose secrets open
    with neither key, which are left as they are."""
    failed: list[str] = []
    with conn.transaction():
        rows = conn.execute(
            "select id, slug, secrets from platform.clients where secrets is not null for update"
        ).fetchall()
        for client_id, slug, box in rows:
            try:
                fresh = sealed.rotate(bytes(box))
            except InvalidToken:
                log.error("secrets open with neither key", extra={"client": slug})
                failed.append(slug)
                continue
            conn.execute(
                "update platform.clients set secrets = %s where id = %s", (fresh, client_id)
            )
    log.info("resealed %d of %d client(s)", len(rows) - len(failed), len(rows))
    return failed


def reseal_events(
    clients: list[tuple[str, bytes | None]], connect: Callable[[str], Any] | None = None
) -> list[str]:
    """Every ready client's webhook secrets (`app.event_secrets`, issue 244) and connections
    (`app.connections`, #245) in its own vault, moved the same way, one transaction a client; the
    slugs whose vault can't be reached or whose secrets open with neither key (left as they
    are)."""
    connect = connect or (lambda dsn: psycopg.connect(libpq(dsn), autocommit=True))
    failed: list[str] = []
    for slug, box in clients:
        try:
            dsn = (sealed.unseal(box) if box else {}).get("zm_api_dsn")
            if not dsn:
                continue  # no vault in the registry
            with connect(dsn) as conn, conn.transaction():
                for table, name in (("event_secrets", "event_key"), ("connections", "key")):
                    rows = conn.execute(
                        f"select {name}, sealed from app.{table} for update"
                    ).fetchall()
                    for key, secret in rows:
                        conn.execute(
                            f"update app.{table} set sealed = %s where {name} = %s",
                            (sealed.rotate(bytes(secret)), key),
                        )
        except Exception as exc:  # only its type: a connection error names the host and role
            log.error(
                "event and connection secrets not resealed (%s)",
                type(exc).__name__,
                extra={"client": slug},
            )
            failed.append(slug)
    return failed


# --- commands ---------------------------------------------------------------------------------


def _need(parser: argparse.ArgumentParser, *names: str) -> None:
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        parser.error(f"set {', '.join(missing)}")


def cli(command: str, argv: list[str]) -> None:
    """`zm-worker <command> …` for the three commands above; exits 1 when any client failed."""
    parser = argparse.ArgumentParser(prog=f"zm-worker {command}")
    if command == "rotate-service-account":
        target = parser.add_mutually_exclusive_group(required=True)
        target.add_argument("slug", nargs="?", help="the client to rotate")
        target.add_argument("--all", action="store_true", help="every ready client")
        args = parser.parse_args(argv)
        _need(parser, "PLATFORM_DATABASE_URL", "SECRETS_ENCRYPTION_KEY")
        failed = rotate_service_accounts(
            os.environ["PLATFORM_DATABASE_URL"],
            None if args.all else [args.slug],
            Settings.railway_from_env(),  # a local client needs none of them
        )
    elif command == "check-exposure":
        parser.add_argument(
            "--quiet", action="store_true", help="log only the counts (public CI logs)"
        )
        args = parser.parse_args(argv)
        _need(parser, "PLATFORM_DATABASE_URL", "SUPABASE_ACCESS_TOKEN")
        token = os.environ["SUPABASE_ACCESS_TOKEN"]
        try:
            with (
                psycopg.connect(
                    libpq(os.environ["PLATFORM_DATABASE_URL"]), autocommit=True
                ) as conn,
                httpx.Client(
                    base_url=supabase.API, headers={"Authorization": f"Bearer {token}"}, timeout=30
                ) as mgmt,
                httpx.Client(timeout=30) as http,
            ):
                failed = check_exposure(conn, mgmt, http, quiet=args.quiet)
        except Exception as exc:
            if not args.quiet:
                raise
            # a database error names the host and the role: only its type in a public log
            log.error("exposure check couldn't run (%s)", type(exc).__name__)
            sys.exit(1)
    else:  # reseal
        parser.parse_args(argv)
        _need(parser, "PLATFORM_DATABASE_URL", "SECRETS_ENCRYPTION_KEY")
        with psycopg.connect(libpq(os.environ["PLATFORM_DATABASE_URL"]), autocommit=True) as conn:
            failed = reseal(conn)
        failed += reseal_events(ready_clients(os.environ["PLATFORM_DATABASE_URL"]))
    if failed:
        sys.exit(1)
