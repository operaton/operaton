# Security (S2-18, #58)

Where every secret lives, who reads it, and how to rotate it, plus the recurring Data API check and the backup drill. **Do all of this before any real client data.** Secrets are typed into dashboards by a person, never into git, issues, PRs or chat. Test and production share nothing (`docs/ENVIRONMENTS.md`): every secret below exists once per environment.

## Where every secret lives

### Railway (`zm-platform`, per environment)
| Variable | Service | Read by | Rotate |
|---|---|---|---|
| `SECRETS_ENCRYPTION_KEY` | api, worker | api: opens a client's registry row (vault DSN, service account, Storage key); worker: provisioning, reconciler, invites, `vault-migrate --ready`, `compat-live`, rotation, `reseal` | [Sealing key](#sealing-key-secrets_encryption_key). Keep a copy in the password manager: losing it loses every client's secrets |
| `SECRETS_ENCRYPTION_KEY_PREVIOUS` | api, worker | the same, only during a key rotation | removed at the end of one |
| `JWT_SECRET` | api | api: signs and checks access tokens | `openssl rand -hex 32`, set it, redeploy api: everyone signs in again |
| `PLATFORM_DATABASE_URL` | api, worker | the control plane (registry, owners, provisioning queue) | follow-up (Supabase database passwords are out of scope here) |
| `SUPABASE_ACCESS_TOKEN` | worker | provisioning, deprovisioning, `check-exposure`, `history-size` (disk size only, `GET /v1/projects/{ref}/config/disk/util`) | supabase.com → Account → Access Tokens: create, set, then revoke the old one. Test and production share the org token (D16) |
| `SUPABASE_PLATFORM_SERVICE_ROLE_KEY` | listed in `.env.example` | no code reads it | delete it wherever it is set; a follow-up if something starts needing it |
| `RAILWAY_API_TOKEN` | worker | provisioning, rotation's variable update | Railway → Project → Settings → Tokens: create, set, delete the old one. A project token works in its own environment only |
| `ANTHROPIC_API_KEY` | api | the agent loop | console.anthropic.com → API keys: create, set, revoke |
| `RESEND_API_KEY` | worker | invite emails, `email` connector steps (#245) | resend.com → API Keys: create, set, revoke |
| `DB_PASSWORD`, `ZM_ADMIN_USER_PASSWORD` | each `operaton-<slug>` | the client's engine | copies of the sealed `zm_engine_password` and `service_account_password`, set by the worker (rotation below) |

### Sealed registry (`platform.clients.secrets`, Fernet JSON per client)
| Key | What | Read by |
|---|---|---|
| `db_password` | the client project's `postgres` password (cloud) | worker: vault migrations |
| `zm_api_password`, `zm_engine_password` | the vault roles' passwords (cloud) | worker: vault migrations (they reset the roles to these), `operaton_service` (`DB_PASSWORD`) |
| `zm_api_dsn` | the API's DSN into the vault | api, worker (seed draft, reconciler, invites, `compat-live`) |
| `service_role_key` | the client project's secret key | api: Storage; worker: the bucket step |
| `service_account_password` | Operaton `zm-service` | api: every engine call; worker: `operaton_health`, reconciler |
| `service_account_password_next` | a rotation's new password, only while one is unfinished | `rotate-service-account` |
| `supabase_ref`, `pooler_host`, `project_name`, `storage_url`, `storage_public_url`, `deploy_pending` | not secrets, kept readable in errors | worker, api |

Each client's vault also seals each **webhook secret** (`app.event_secrets`, issue 244): `reseal` moves them too, client by client, after the registry (a client whose vault it can't reach or whose secret neither key opens is named, and the command exits 1). One that no longer opens shows as "Not set" in the console, and its webhook refuses deliveries (401) until the owner sets it again.

It also seals each **connection** (`app.connections`, #245): the URL and secret an `http_post` step sends with, named by the workflow and set only in the owner console. `reseal` moves them with the webhook secrets. One that no longer opens shows as "Not set up", and its steps wait under Needs attention until the owner sets it again. To rotate one, use **Replace** in the console, then change the secret on the other side: a request sent in between is refused and can be retried.

Each client's vault also seals each **unsent invite token** (`app.invites.sealed`) until the worker emails it. `reseal` doesn't touch them: one sealed under a key that is gone is counted `unsent`, and the person is invited again.

### Vercel and GitHub
- **Vercel** (`zm-web`, `zm-console`): only `VITE_*`, which reach the browser by design (`VITE_API_BASE_URL`, `VITE_WEB_URL`, `VITE_SENTRY_DSN`). No secrets.
- **GitHub**: repo secret `SONAR_TOKEN` (CI). Environment `zm-test` (the exposure check below): `PLATFORM_DATABASE_URL`, `SUPABASE_ACCESS_TOKEN`.

### Logs
The API's and the worker's JSON log formatters mask any URL password (`postgresql://user:***@host`) and any sealed box (`gAAAAA…`) as their last step (`zm_api.secrets.scrub`), and provisioning redacts every sealed value from `last_error` (`runner.redact`). Tests: `apps/api/tests/test_secrets.py`, `apps/worker/tests/test_rotate.py`.

## Operaton service account (`zm-service`)
Changing `ZM_ADMIN_USER_PASSWORD` alone rotates nothing: Operaton creates the admin user only when it is missing (`CreateAdminUserConfiguration.java:65`). The user changes its own password instead.

```bash
# test first, then production; from inside the worker service, which reaches operaton-<slug>.railway.internal
railway ssh --service worker --environment test
python -m zm_worker rotate-service-account <slug>     # or --all: every ready client
```
What it does, per client (`zm_worker/security.py`). It only takes `ready` clients, a named slug included, and refuses one with a provisioning step running (a re-queued `operaton_service` would deploy the password it read before):
1. Seals a new password as `service_account_password_next` before anything else, so a retry after a crash finishes with it.
2. `PUT /engine-rest/user/zm-service/credentials {password, authenticatedUserPassword: <old>}` as `zm-service` (`UserResourceImpl.java:102-119` checks the old password against the caller).
3. As soon as the engine has it: seals it as `service_account_password`, and for cloud clients sets `ZM_ADMIN_USER_PASSWORD` on `operaton-<slug>` with `skipDeploys` (no redeploy; a rebuilt engine database recreates the user with it). Local clients (`provision-local`) have no Railway service and skip that.
4. Proves it: waits for a 200 with the new password, then checks right away that the old one gets 401. During a login delay every password gets 401, so only a 401 straight after a 200 means anything.

A PUT refused with 401 means nothing changed. On a first run that is final: the sealed password is wrong or `zm-service` is in a login delay, and the command fails at once instead of probing a password the engine never saw (each refused probe lengthens the lockout, for the API too). Only a run that finds a pending password from an earlier run waits up to 150 s for it, because that run's PUT may have gone through.

Seals from different writers (a provisioning step, a rotation) merge into the client's row under a row lock, so neither reverts the other's keys (`runner.open_context`).

**Expect up to about two minutes of failed engine calls** for that client: the API re-reads the registry every 60 s, and each sign-in with the old password meanwhile starts Operaton's login delay (3 s, doubling up to 60 s), during which even the new password is refused. The command waits delays and brief engine outages (5xx) out. Run it at a quiet time. It exits 1 if any client failed; run it again.

Locally the stack's `.env` keeps the old password, so a later `provision-local` of that client fails its sign-in probe until the engine's database is recreated.

## Data API exposure check
Provisioning turns each client project's Data API off and probes it once (`data_api_off`). `zm-worker check-exposure` repeats those probes for every **ready cloud client**: the PostgREST config must still expose no schema, and the anon key must read nothing (the root, a table in `app`, one in `operaton`). It reads only the plain `supabase_ref` column and the Management API, so it needs no sealing key. It reads the anon key without `reveal=true` (only if that answer masks it does it ask again with it), so no secret key's value passes through it. On a failure it logs the client, marks that client's `data_api_off` step `failed` with the click path (the owner console shows it), and exits 1. A check that can't run (Management API down) also exits 1, but marks nothing.

`--quiet` logs only the counts ("exposure check: 1 of 3 client(s) failed"), no slug, project ref or URL, and turns off httpx's request log lines. A database error is shown by its type only. The GitHub workflow uses it because this fork is **public**, so anyone can read its Actions logs. The details stay in each failed client's `data_api_off` step. Run it without `--quiet` (on Railway, or locally) to see them.

**Fix an exposed client:** Supabase Dashboard → the client's project → Integrations → Data API → off. Then **Retry** in the owner console: it re-runs `data_api_off` (switch off, probe). The client stays `ready` throughout.

### Where it runs
- **Test, daily and on demand:** `.github/workflows/zm-exposure-check.yml` (03:17 UTC; Actions → Z-Matrix exposure check → Run workflow), with `--quiet`. It skips with a notice until its secrets exist. HUMAN setup:
  1. On the test control plane (`zm-platform-test`, SQL editor), a role that can read three columns and mark a step, and nothing else:
     ```sql
     create role zm_exposure_check login password '<generate>';
     grant usage on schema platform to zm_exposure_check;
     grant select (id, slug, status, supabase_ref) on platform.clients to zm_exposure_check;
     grant select (client_id, step), update (status, last_error, updated_at)
       on platform.provisioning_steps to zm_exposure_check;
     ```
     If row level security is on for those tables, add a `select`/`update` policy for the role too.
  2. GitHub → Settings → Environments → `zm-test` (created by the first run, or New environment) → Deployment branches: Selected → `main` → Environment secrets:
     - `PLATFORM_DATABASE_URL` = `postgresql://zm_exposure_check.<test platform ref>:<password>@<session pooler host>:5432/postgres`
     - `SUPABASE_ACCESS_TOKEN` = a Management API token. Supabase has no project-scoped token, so this one reaches the whole org, production included (D16). Prefer a token of a separate org member with the narrowest role that can still read API keys and the PostgREST config (UNVERIFIED which role that is). It doesn't need "API Key Secrets: Read" unless the plain key list masks the anon key. If that isn't acceptable, leave the secret unset and the job stays a no-op.
- **Production, daily: HUMAN, not done yet.** A Railway cron service from the worker image, with the worker's variables:
  Railway → zm-platform → production → New → GitHub Repo → this repo, branch `release`, root `platform`, Dockerfile `apps/worker/Dockerfile` → Settings → Deploy → Custom Start Command `python -m zm_worker check-exposure` (no `--quiet`: Railway's logs are private), Cron Schedule `17 3 * * *` → Variables: reference the worker's `PLATFORM_DATABASE_URL` and `SUPABASE_ACCESS_TOKEN`. Then move it into `.railway/railway.ts` once its cron setting is confirmed there. A failed run shows as a failed deployment in Railway and as `data_api_off` failed in the console.
- **On demand, anywhere with the two variables:** `uv run zm-worker check-exposure`.

## Sealing key (`SECRETS_ENCRYPTION_KEY`)
`zm_api.secrets` seals with `SECRETS_ENCRYPTION_KEY` and opens with it or `SECRETS_ENCRYPTION_KEY_PREVIOUS` (`MultiFernet`). Four steps, so that no service ever meets a row it can't open, even while api and worker deploy at different moments:
1. Generate a key (`uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`), store it in the password manager. On **api and worker**, set `SECRETS_ENCRYPTION_KEY_PREVIOUS` = the **new** key. Deploy both. (Everything still seals with the old key; both keys open.)
2. On both: `SECRETS_ENCRYPTION_KEY` = new, `SECRETS_ENCRYPTION_KEY_PREVIOUS` = old. Deploy both.
3. `railway ssh --service worker` → `python -m zm_worker reseal`: every registry row re-encrypted with the new key in one transaction. It exits 1 and names any row neither key opens; don't go on until it exits 0.
4. On both: delete `SECRETS_ENCRYPTION_KEY_PREVIOUS`. Deploy. Keep the old key in the password manager until production has run a week on the new one.

## Backups and point-in-time recovery: HUMAN
1. **Enable PITR** on each client project, and on `zm-platform`: Supabase Dashboard → project → Database → Backups → Point in time (a billed add-on; it may need a larger compute size first). Record the retention chosen.
2. **Drill:** restore one client project to a point in time into a **scratch project** (Database → Backups → restore to a new project), never over the live one. Check rows in `app.releases`, `app.cases`, `app.submissions` and `operaton.act_ru_task` against the source at that time. Delete the scratch project afterwards.
3. Record the result here:

| | Value |
|---|---|
| Date, by | TBD |
| Project | TBD |
| Restore point (timestamp) | TBD |
| Rows checked (table: count, matches?) | TBD |
| Time taken (start → scratch project usable) = RTO | TBD |
| Data loss window = RPO | TBD |
| Notes | TBD |

## Still open (HUMAN, #58)
- Run `rotate-service-account` on test, then production.
- The exposure check's secrets on GitHub, and the production Railway cron.
- PITR on every project, and the restore drill above.
