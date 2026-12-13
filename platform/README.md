# Z-Matrix platform

Our code on top of the Operaton fork. Conventions: [AGENTS.md](AGENTS.md) · product rules: [docs/PRODUCT.md](docs/PRODUCT.md) · blueprint: [docs/BLUEPRINT.md](docs/BLUEPRINT.md) · fork deltas: [docs/FORK.md](docs/FORK.md).

## Prerequisites
- [uv](https://docs.astral.sh/uv/) (Python 3.12 is picked from `.python-version`)
- Node ≥ 22.12 with corepack (`corepack enable`; pnpm's version comes from `package.json`)
- Docker (Docker Desktop on macOS)
- [Supabase CLI](https://supabase.com/docs/guides/local-development/cli/getting-started) — optional: the scripts fall back to `npx supabase`

## Local stack
```bash
cp .env.example .env        # optional for now; never commit .env
scripts/dev-up.sh           # Supabase CLI vault, then docker compose
uv run pytest -m integration
uv run pytest -m isolation  # the two local clients can't reach each other (#31)
scripts/e2e.sh              # the browser end-to-end suite on both clients (#57)
docker compose down && supabase --workdir infra stop   # data volumes are kept; add -v to drop them
```

| Service | URL / port | What |
|---|---|---|
| Supabase CLI (`infra/supabase`, project `zm-local-pilot`) | Postgres `:54322`, API and Storage `:54321` | pilot client vault (`pilot-local`) and its bucket (Files below) |
| `api` | http://localhost:8000/healthz | FastAPI platform API |
| `worker` | — | worker loop (JSON logs) |
| `operaton-pilot` | http://localhost:8080/engine-rest | pilot engine, DB = Supabase CLI Postgres, schema `operaton`. Our image (`infra/operaton`): REST only, service account `zm-service` / `zm-local-only`, `/health` open |
| `operaton-iso` | http://localhost:8081/engine-rest | isolation client engine (`qsr-local`), DB = `pg-iso`. Its own service password, `zm-iso-local-only` (#31) |
| `pg-platform` | Postgres `:5433` | control plane stand-in |
| `pg-iso` | Postgres `:5434` | isolation client vault; roles `zm_api` / `zm_engine` with their own passwords (`ZM_ISO_*`, #31) |

A port already taken on your machine? Move it with `API_PORT`, `OPERATON_PILOT_PORT`, `OPERATON_ISO_PORT`, `PG_PLATFORM_PORT` or `PG_ISO_PORT` (for example `OPERATON_PILOT_PORT=8090 scripts/dev-up.sh`); the integration tests read the same variables.

## Local run for testers (#187)
Try the client app and the owner console in a browser, on this machine:
```bash
scripts/dev-up.sh              # vaults and engines (once per boot)
scripts/local-run.sh           # first run sets up pilot-local, then runs the API, app and console
scripts/reset-local.sh         # no cases left; the next code is MX-0001 again (asks first)
```
- **Ports:** `API_PORT`, `WEB_PORT`, `CONSOLE_PORT` (defaults 8000, 5173, 5174). The API's CORS and both apps' `VITE_*` URLs follow them. An engine moved with `OPERATON_PILOT_PORT` is followed too; pass the same value to both scripts.
- **Setup** (first run, or `--setup`; safe to repeat):
  - fills `JWT_SECRET` and `SECRETS_ENCRYPTION_KEY` in `.env` when they are empty;
  - migrates the control plane and syncs templates;
  - registers pilot-local with the Supabase CLI's Storage;
  - publishes its draft if it has no release yet (`zm-api drafts publish --if-none`);
  - creates the owner `owner@local.demo` (`LOCAL_OWNER_EMAIL`) and seeds `demo-users.json`. That file holds L1 and L2 of every department, plus a second L1 wherever there are two levels.
- **Sign-ins:** new passwords go to `.local-credentials` (gitignored, mode 600), never to the terminal, each the moment it exists, so a setup that fails halfway keeps them; it ends with `# setup complete`, and a run without that line sets up again. The workspace code is `PILOT-LOCAL`.
- **The API runs on the host.** `provision-local` seals `localhost` URLs that compose's `api` container can't reach, so the script stops that container. Use `localhost` (not `127.0.0.1`) in the browser: the refresh cookie is `SameSite=Strict` and `Secure`. Chrome and Firefox keep it on `http://localhost`; Safari doesn't, so sign-in there doesn't survive a reload.
- **Reset** finds the engine as `local-run.sh` does (`OPERATON_PILOT_PORT`, then `.env`'s `OPERATON_URL`), checks the vault answers before touching anything, names the engine in its prompt, and deletes every process instance in the client's engine, running and finished, and the vault's cases, `app.files` rows and case-code counters. Releases, users and the draft stay. `scripts/reset-local.sh qsr-local` resets the isolation client. It refuses any host but this machine.
- **Scripts without a terminal:** `zm-api owners create --email … --password-stdin` reads the password from stdin's first line.

## Checks (what CI runs)
```bash
uv sync --all-packages
uv run ruff check . && uv run ruff format --check .
uv run pytest                      # unit; integration tests are marked and skipped by default
uv run zm-schema export --check && uv run zm-api openapi --check   # committed generated files are current
uv run zm-compat --fixtures        # every template and synthetic release still compiles and draws (#31)

pnpm install
pnpm typecheck && pnpm lint && pnpm test
pnpm --filter @zm/web dev       # previews: components at http://localhost:5173/dev/ui, blocks at /dev/layouts
```

## Platform API (`apps/api`)
- **Which client:** only the JWT claim `client` (a registry slug) decides it, never the path or body. `ClientCtx` gives a route that client's database (`zm_api` role, pool 5), its Operaton (`OperatonClient`, as the `zm-service` account) and its bucket. Registry rows are cached for 60 s; the per-client engines and clients are created lazily and closed when evicted. `OwnerCtx` (owner console) has no client resources. Put `/app/*` routes on `client_router()` and `/owner/*` routes on `owner_router()`, so each needs its token even without a Ctx parameter.
- **Errors:** everything is RFC 9457 `application/problem+json` `{type, title, status, detail, request_id, errors, code}` (`errors`: per-field `{path, message}` by JSON Pointer on 422, else null; `code`: why, where the status alone is ambiguous, else null, #185: `preview` on a 403 for being a preview (a read-only token, a route outside the preview), `storage_not_configured`, `storage_failed`, `too_many_pending`). `Problem` is every route's `default` response in the OpenAPI document, so the TS client types errors from it. Another client's ids are 404, never 403. From Operaton: 404 or "Cannot find … with id" → 404, 400 → 400, anything else → 502; Operaton's own message goes to the log only.
- **Logs:** one JSON line per request that reaches the app (CORS, the outermost middleware, answers preflights itself) (`client`, `request_id`, `method`, `route`, `status`, `ms`) plus one per Operaton call (`op`, `status`, `ms`). `X-Request-Id` is echoed or generated. Level from `LOG_LEVEL`.
- **Sentry (#60):** off until `SENTRY_DSN_API` is set (api and worker). An unhandled crash (`CrashGuard`) and every ERROR log line become an event tagged `client` and `request_id` (the worker isolates each provisioning step, tagged `client` and `step` and grouped by step, and each reconciled client); `environment` from `ENVIRONMENT`, release from `RAILWAY_GIT_COMMIT_SHA`. Request bodies, cookies, `Authorization`, stack-frame locals and trace headers to other services are never sent, and every string in an event is cleared of DSN passwords, tokens and sealed secrets. The web apps: `VITE_SENTRY_DSN`, loaded after the app (a failed load turns reporting off), errors only, root error boundary, tagged with the signed-in client; preview (`#<token>`, #42) and invite (`/invite/<token>`) tokens are scrubbed from URLs and breadcrumbs.
- **TS client:** after an API change, run `uv run zm-api openapi` (writes `packages/api-client/openapi.json`), then `pnpm --filter @zm/api-client gen`. CI fails if either is stale. Apps use `createApiClient(import.meta.env.VITE_API_BASE_URL, getToken)`.

## Sign-in (#22)
- **Client app:** `/` asks for the workspace code (`POST /auth/workspace` → the client's name and look; 10/min/IP), `/login` for email and password (`POST /auth/login`), then `/app`. **Owner console:** `/login` (`POST /owner/auth/login`).
- **Tokens:**
  - The access token (JWT, `JWT_ACCESS_TTL_MIN`) lives in memory only.
  - The refresh token is an httpOnly, Secure, `SameSite=Strict` cookie on `/auth` (or `/owner/auth`), `JWT_REFRESH_TTL_DAYS`. Each `POST …/refresh` rotates it; presenting a spent one again revokes the whole session. `POST …/logout` revokes it.
  - Every failed sign-in gets the same 401. A valid token on the other surface (owner on `/app`, client user on `/owner`) gets 403.
- **Same site required.** Browsers only send a `SameSite=Strict` cookie when the app and the API are on the same site. Locally, `localhost:5173` and `localhost:8000` are. Deployed, `*.vercel.app` and Railway's generated domain are not. So production uses subdomains of one site (#182): `platform.retailexpansion.in` and `console.retailexpansion.in` on Vercel, `api.retailexpansion.in` on Railway (URLs and variables: `docs/ENVIRONMENTS.md`). The other way, rewriting `/api/*` on Vercel to the Railway API with `VITE_API_BASE_URL=/api`, isn't used.
- **People:**
  ```bash
  uv run zm-api owners create --email you@example.com --name "You"   # asks for the password; deployed: `railway run`
  uv run zm-api users seed --client pilot-local packages/templates/matrix-retail/demo-users.json
  ```
  `users seed` reads a file under the current directory only, and prints each new user's generated password once (existing users keep theirs). It then mirrors every user into the client's Operaton: same uuid, an unusable password, and exactly the `<dept>__L<n>` groups of their memberships (`zm_api.users.sync_user`, D6). Client users live in the client's own database (`app.users`, `app.memberships`, `app.refresh_tokens`, migration `0002_users.sql`); owners in `platform.owners`.
- **Invites (S2-23):** the owner invites a client's admin (`POST /owner/clients/{id}/client-admin`); the admin manages people at `/app/admin/people` (`/app/admin/users`: invite, department + level from the active release's org, deactivate). Each change is mirrored into Operaton at once (if that fails, the reconciler mirrors the person again: `app.users.unsynced_since`, `0008_users_unsynced.sql`), and requests read memberships from the database, so a new level applies on the next request. The client's last active client admin can't be deactivated (409). The worker's reconciler pass emails each invite through Resend: `CLIENT_APP_BASE_URL/invite/<slug>.<token>`, one-time, 7 days, and `POST /auth/invite/accept` sets the password and signs the person in. Inviting someone who never accepted again (the people page's Resend invite) replaces their invite with a new link; the old one stops working. Memberships left out of the request (always, on the owner's route) stay as they were. Only the token's hash stays in `app.invites` (`0006_people.sql`): the sealed token is dropped once emailed or expired. Until `RESEND_API_KEY`, `EMAIL_FROM` and `CLIENT_APP_BASE_URL` are set, invites wait unsent. Either way the response that creates or renews an invite carries the link once (`invite_path`, `invite_expires_at`, `Cache-Control: no-store`, #169), and only to the inviter: the console's "Invite client admin" and the People page show it with a copy button. No GET returns it.
- **Change requests (S2-24a):** the client admin asks for a change at `/app/admin/change-requests`: add fields to a form, add a document type, rename a field, make a field required or optional, or add a choice to a select field. `POST /app/admin/change-requests` takes a typed payload per `kind` (`zm_api.change_requests.Payload`). Its forms and fields must exist in the active release (else 422), new field types come from `zm_schema`'s field catalogue, only select and multi_select fields take options (and need them), and a payload is at most 16,000 characters of JSON. A repeat with the same `Idempotency-Key` header (per client) returns the first request; the same key with a different request is 409. `GET …/targets` lists both for the form, and `GET /app/admin/change-requests[/{id}]` gives the client's own requests with their status and review note (another client's are 404), newest first, `limit` (default 100, at most 500) and `offset` at a time. Each is read as stored, so a request sent under older rules still lists. Requests live in the control plane, `platform.change_requests` (Alembic `0002`), as `submitted` until we review them in the owner console (S2-24b).
- **Reviewing them (S2-24b, #46; `zm_api.cr_review`, console "Change requests"):**
  - **Queue:** `GET /owner/change-requests` lists every client's requests, newest first, filtered by `status` and `client_id`. Each has its client and a one-line `summary`.
  - **Detail:** `GET /owner/change-requests/{id}` adds the versioning-impact dry run (`impact`) and `linked_changes`.
    - The dry run applies the request to a copy of the client's draft and checks it the way publish does (schema, then S2-25's versioning rules), with a note on what it does to running and new sites.
    - `linked_changes` counts the edits in the draft linked to the request; undone ones don't count.
  - **Apply with agent:** the console opens the client's dock, and `POST …/agent/conversations {mode, change_request_id}` starts a conversation for the request. The request goes `in_review`.
    - The conversation keeps a snapshot of the request (vault migration `0010`), and every turn's draft-state system message repeats it to the agent.
    - Each edit the agent makes is logged with `change_request_id`. Nothing is applied without the agent's tools and the owner's turn.
  - **Decide:**
    - `POST …/reject {note}` (from `submitted` or `in_review`) sets the note the client admin sees. It leaves the draft alone; undo any applied edits in the dock.
    - `POST …/approve {note?}` needs the request `in_review`, with at least one linked edit in the draft (else 409).
  - **Ship:** a request ships in the first release that carries its edits (`app.releases.last_change_id`, `0011_release_last_change.sql`): `shipped`, with `shipped_in_version`. Publishing ships every approved request a release carries (`publish.py` → `cr_review.carried` → `cr_review.ship`), also on a retried publish; approving a request whose edits are already published ships it at once, in that release. The client app shows "Shipped in vN".
  - **The agent and the client's words:** the request reaches the agent as JSON in a `<client_request>` block marked as untrusted data (`cr_review.describe`); only the owner's messages instruct it.

## Deploy: Vercel (`zm-web`, `zm-console`)
There are two projects in the Vercel **Pro** team (D18); Hobby is non-commercial only. They are static Vite builds, so a later move to AWS is S3 + CloudFront. Build settings live in each app's `vercel.json`:
- **Install and build** run at the pnpm workspace root `platform/` (`cd ../.. && corepack pnpm …`), because the lockfile lives there. `corepack` (bundled with Node 22 and 24, Vercel's build runtimes) runs the pnpm pinned in `platform/package.json` (`packageManager`). Vercel's own Corepack switch only reads `packageManager` from the project root (`apps/<app>`), so it isn't used.
- **`ignoreCommand`** skips the build unless `platform/` changed, so Operaton-only commits don't build.
- **SPA fallback:** every path rewrites to `/index.html`, so deep links like `/app/legal` load the app.

| Project | Root directory | Env vars (Production + Preview) |
|---|---|---|
| `zm-web` | `platform/apps/web` | `VITE_API_BASE_URL=https://<railway-api-domain>`; optional `VITE_SENTRY_DSN` (#60) |
| `zm-console` | `platform/apps/console` | same |

Setup:
1. HUMAN: create or upgrade the Vercel team to **Pro**: Dashboard → Settings → Billing, starting with the Pro trial. Use one Developer seat; collaborators join as free Viewer seats.
2. HUMAN: install the Vercel GitHub app on the fork: vercel.com → Add New → Project → Import `retail_expansion_platform`. Then run `vercel login`.
3. Create both projects from the repo with the root directories above (keep "Include files outside the root directory" on), and set the env vars. Preview deployments on PRs are on by default.
   - Vercel's "Skip deployments when there are no changes to the root directory or its dependencies" detects workspaces from a lockfile at the repo root. Ours is in `platform/`, so after the first deploys, check that a change in `platform/packages/**` still builds both apps. If it doesn't, turn that setting off; `ignoreCommand` already skips non-`platform/` commits.
4. Add both production domains to `CORS_ALLOWED_ORIGINS` on the Railway `api` (comma-separated; see "Deploy: Railway" in #13).
5. Check:
   - `curl -X OPTIONS https://<api>/healthz -H "Origin: https://<zm-web domain>" -H "Access-Control-Request-Method: GET"` returns `access-control-allow-origin`;
   - `https://<zm-web domain>/app/legal` serves the app.

## `workflow.json` schema
One `workflow.json` per client: org, flows, fields, forms, apps, KPIs. The Pydantic models in `packages/schema/src/zm_schema/models.py` are the source of truth (#16); cross-reference rules live in `semantics.py`.
```bash
uv run zm-schema validate path/to/workflow.json   # path: message per problem, exit 1 if any (files under the current dir only)
uv run zm-schema export                           # after a model change: regenerate workflow.schema.json
pnpm --filter @zm/schema gen                      # …then the TS types in packages/schema/ts/
```
CI fails if either generated file is stale. In Python, use `zm_schema.validate(doc)` to get every error as `{path, message}`, or `zm_schema.migrate(doc)` to get a `WorkflowV1` model. A breaking change bumps `CURRENT_VERSION` and registers a step in `zm_schema.versioning.MIGRATIONS`. Broken examples live in `packages/schema/tests/broken/`; regenerate them with `uv run python packages/schema/tests/make_broken.py`.

## Compiler
`zm_compiler.compile(WorkflowV1, client_slug) -> Release` (#19) is pure and deterministic: the same document gives byte-identical output. A `Release` holds:
- the BPMN: one main process `zm_<slug>__<flow>` per flow and one process per stage, all for a single Operaton deployment;
- per form key, a JSON Schema 2020-12 form with `x-zm-type`, `x-zm-options` and `x-zm-layout`;
- the `apps` UI config, unchanged;
- the candidate groups `<dept>__L<n>`;
- the routing variables per task (D5);
- the process keys.

Golden files live in `packages/compiler/tests/golden/`, and the shared form fixtures in `packages/schema/tests/fixtures/*.schema.json`. After an intended change, regenerate both with `ZM_UPDATE_GOLDEN=1 uv run pytest packages/compiler`. `pytest -m integration packages/compiler` deploys both templates to the local `operaton-pilot` and runs cases to `closed:legal` and `completed`.

## Forms
`@zm/forms` (#28) renders a compiled form: `<ZmForm schema layout values? readOnly? caseLabel? caseData? onSubmit files?>`.
- Sections become fieldsets; each row is a Mantine `Grid` with `span={{ base: 12, sm: n }}`, so phones get one column.
- Fields by `x-zm-type`: `text`, `textarea`, `number`, `currency` (₹, lakh grouping), `date` (native), `select`, `yes_no` (Yes/No radios). `user` is a picker (#171). `document` is a `FileSlot` that uploads through `files` (Files below). #53: `checklist` (Yes / No / N/A per item, its value `{item: "yes"|"no"|"na"}`), `line_items` (rows of a label and an amount with their total; a new list starts from the field's `template_rows`, or from the case's value of its `seed_from` field, which task detail sends as `prefill`) and `computed` (read-only, its `formula` worked out live). Any other type shows "Not available in the app yet", a read-only input showing any stored value, a required asterisk and errors (a failed submit focuses the first field with one); the API refuses a required one placed on a form (#172). Stored values show as text (a document's or user's name, an address, a date range, line items, lists), never raw JSON.
- The outcome becomes buttons (the first is primary, `reject` is red) with the comment field above them. `caseData` fills the read-only "<case_label> data" panel for `x-zm-show`.
- Ajv 2020 (`ajv`, `formErrors`, both exported) checks the values first. `onSubmit` gets them without unanswered fields and can resolve with the API's 422 errors (`[{path, message}]`) to show them under their fields.

The API checks the same schema with `zm_schema.submission_errors(schema, values)`, which returns the same JSON Pointer paths. `packages/schema/tests/fixtures/*.cases.json` hold the shared cases, run by both vitest and pytest. Preview: `pnpm --filter @zm/web dev`, then open `/dev/ui`.

## Starter templates
`packages/templates/<key>/workflow.json` holds the starter `workflow.json` documents. It's a data folder, not a code package:
- `matrix-retail`: the pilot client, converted from the prototype (#18);
- `qsr`: a small template for the local isolation client.

A template is only a starting point (D14). Provisioning copies it into a new client's draft once, and later template changes never reach existing clients.
```bash
uv run zm-schema validate packages/templates/matrix-retail/workflow.json
PLATFORM_DATABASE_URL=… uv run zm-api templates sync   # validate + upsert into platform.templates (key, version)
```
`matrix-retail/demo-users.json` lists the demo accounts (emails only; passwords are generated at seed time). `matrix-retail/optional-fields.json` is its optional catalogue (S2-25): fields and document types (`state`, `district`, `gst_no`, `landlord_pan`, `gst_certificate`) that a draft can take as they are when a client asks for them.

## Draft and change log (#33)
Every edit of a client's draft goes through `zm_api.drafts.apply_change(ctx, author, tool, patch, summary, conversation_id?, change_request_id?, draft_sha256?)`. It applies an RFC 6902 patch to a copy, checks the result with `zm_schema.validate`, and writes the draft and an `app.draft_changes` row (patch, inverse, author, `after_sha256` of the draft it left) in one transaction. A change that brings in problems the draft didn't have writes nothing and comes back as a 422 listing them with `workflow.json` paths; problems the draft already had (say, restored by an undo) don't block it. With `draft_sha256` (the sha256 of the draft the caller read, which `drafts.read` gives), a draft changed since is a 409. `app.draft_changes` is insert-only: a trigger refuses updates and deletes, and `zm_api` has no grant for them. Undo applies the inverse of the newest change not yet undone, as a new row, and restores that exact earlier state without validating it again. It answers 409 when the draft was written outside the log since that change (`zm-api seed-draft`, SQL), because the inverse was made for another document.

**Field versioning (#35, S2-25):** once a release is live, every change is also checked against the fields of every published release, by key (`zm_api.versioning`), so making an older release active again doesn't free the fields a newer one added. A field, document type or select option may be added, a label may change, and a field may be hidden (`remove_field` sets `hidden: true`) or made required. A select option may be removed and a document field's rules changed: a stored value keeps its raw option id, a site keeps its own release's forms, and document rules apply to new uploads. A published field can't be deleted, and a type change is refused (checked against the newest release that has the field), except to a type that stores values the same way (text ↔ textarea; number ↔ currency ↔ percent), which waits for the owner's migration decision (#66, below). `GET /validate` and publish report the same problems, and an undo that would bring one in is a 409. Publish stamps the new release's workflow: `since: vN` on the fields it adds and `required_from_version: vN` on those it makes required; release 1 is the baseline and carries neither. A site keeps its own release's forms, so a field made required in vN binds only sites started on vN or later, even after the site is moved to a newer release (`tasks.binding`, by `app.cases.started_version`), unless the owner decided it binds running sites too.

**Migration decisions (#66):** the owner decides in the console's Publish dialog, never the agent; the choices live in `app.field_decisions` (vault migration 0018), outside the draft, and publish clears them once a new release carries them. `GET …/draft/decisions` lists what the draft asks for (`versioning.needed`):
- a compatible type change (`kind: type`): publish and `/validate` refuse it until the owner confirms it (`keep_values`; stored values are kept as entered). Confirming covers that one change (from, to): retyping the field again asks again.
- a field the draft makes required (`kind: required`): `new_cases` (the default, also without a decision) stamps `required_from_version`; `running_cases` leaves it unstamped, so it binds every site, moved ones included.

`PUT …/draft/decisions/{field}/{kind}` records one; a decision the draft doesn't ask for is a 409.

Owner endpoints under `/owner/clients/{id}/draft`: `GET` (the draft), `GET /changes` (newest first, without the inverses), `POST /undo`, `GET /diff` (stages, tasks, fields, blocks, theme and accent against the active release), `GET /validate`, and `PATCH /theme {theme?, accent?}`.

## Agent tools (#36, #39)
`zm_api.agent.tools` holds the agent's tools v1 (blueprint §10). Read: `get_overview` (also the pages without their blocks, and the menu, listed first so a cut overview still names them), `get_task`, `get_form`, `list_field_types` (zm_schema's types, each flagged with whether @zm/forms draws it), `list_templates`, `load_template` (only while the draft is still an unchanged template). Org: `add_department`, `update_department`, `set_levels`. Flow: `add_stage`, `set_after`, `add_task`, `update_task`, `move_task`, `remove_task`, `set_outcomes`, `set_approval_chain`, `add_document_slot`. Forms: `add_field`, `update_field` (never the key or type), `remove_field` (sets the field's `hidden`), `arrange_form`. UI (#39), from `packages/zm-blocks/catalogue.json`: `list_layouts`, `list_blocks` (names, versions, description, and `goes_in`: each layout's regions that take the block, as validation reads them), `get_block_manifest` (the newest version, with its props schema and `goes_in`), `get_page` (one page whole: each region's blocks in order, with their props), `set_page` (adds a page or sets its layout, department and flow; its blocks stay), `place_block` (at an index or the region's end), `update_block` (all its props), `remove_block`, `set_nav` (the whole menu). The draft's validation checks them against the manifests: the region exists in the layout and takes the block (`allowed_blocks`, `max`), the props fit the block's schema, a `case` page has a flow and no other `case` page has that flow, the menu names existing pages and no `case` page, and a draft with pages has a menu (the shell opens on its first page). No tool sets the theme preset or accent (D19). Checks: `validate_draft`, `diff_vs_live`.

`definitions()` gives them as Messages API tools: no extra properties, every property required (null only where it means "none", such as a task with no form), and no client parameter. The 22 edits are `strict: true` but for `place_block` and `update_block`, whose free-form `props` a strict schema can't hold, and the reads and checks aren't, which keeps a request inside Anthropic's [schema complexity limits](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) (at most 20 strict tools, 16 union and 24 optional parameters in total; a test counts them, and today it is 20, 13 and 0). `update_task` and `update_field` set every value, so a form, shown fields or options can be cleared. `call(ctx, author, name, args, conversation_id?)` runs one for the console's client: an edit builds its RFC 6902 patch from the locked draft (`apply_change` also takes a function of the draft) and is logged under the tool's name, with undo. It answers `{ok, summary, errors?}`, plus `data` for a read; `summary` is the change chip, and a done edit adds its log row's `change_id`. `get_overview`, `get_task`, `get_form`, `get_page` and every done edit also answer the draft's `draft_sha256`; each edit takes the one it last got and is refused while the draft has changed since, so it never overwrites a person's edit it hasn't read. A result's `data` is cut at 40,000 characters of JSON and its `errors` at 50, flagged `truncated`. A cut read returns no `draft_sha256`. There is no HTTP route: the agent loop (#38) calls them.

**For the loop and the prompt:**
- **Edits must run one at a time.** Two edits sent in one turn carry the same `draft_sha256`, so every one after the first would be refused as stale. The agent loop runs a reply's edits in order, each on the sha the edit before it answered.
- **A problem the draft already had doesn't block an edit, even one that moves stages or tasks.** Problems are counted by kind, with list positions stripped from their paths and messages. An edit is refused only if it raises the count of some kind.
- **A truncated read returns no `draft_sha256`.** Read the parts with `get_task`, `get_form` or `get_page` before editing.
- **The strict budget is full (20 of 20 tools).** A new strict tool means making another one non-strict.

## Agent loop (#38)
`zm_api.agent.loop` runs the owner console's conversation with the client's agent (`AGENT_MODEL`, default `claude-opus-5-5`, Anthropic Python SDK). `POST /owner/clients/{id}/agent/conversations` `{mode}` starts one: `configure` (effort `high`) or `edit` (effort `medium`). `POST …/conversations/{cid}/messages` `{text}` runs one turn as server-sent events: `text_delta {text}`, `retry {}` (drop the text this call has streamed so far: its reply couldn't be read and is asked again), `tool_call {name}`, `change {change_id, summary}` (the change log row and its chip), `refusal {category}`, `error {message}`, then always `done {usage}`. An API error the request itself caused (a 4xx but 429) says `The request was refused: <reason>`; other API failures say to try again, and any other failure still ends with `error` and `done`. A conversation answers only the owner who started it (anyone else gets 404). One turn runs at a time per conversation: a message sent while one runs is a 409 and calls nothing (a session advisory lock in the vault, taken before the conversation is read and held until the stream ends). Each API process runs at most 4 turns at once per client (its vault pool has 5 connections and each turn holds one); past that a message is a 409 too.
- **A turn** appends the owner's message and a `{"role": "system"}` message with a short overview of the draft and whether it changed since the model's last read, then calls the model until it stops calling tools. The message never holds the draft's `draft_sha256`: an edit names the one the model's own latest read or edit returned, so it can't overwrite a person's edit it hasn't read. Each reply's tool calls run through `tools.call` in order, and all their results go back in one user message (a failure, an exception included, as `is_error`). Thinking is adaptive (never off), `tool_choice` is `auto`, each tool has `eager_input_streaming` (`tools.call` validates every input), and a refused call falls back server-side (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`). A refusal the whole chain makes, or a reply cut at `max_tokens`, applies nothing.
- **Caching:** the tools (sorted, `cache_control` on the last) and the system block (rules, field types, the layout manifests, the block manifests without their region keys since each layout's `allowed_blocks` says where a block goes, templates; no ids or times) only change with a release, and top-level `cache_control` caches the history. Each call's usage (input, cache writes and reads, output, whether a fallback ran) is logged as `agent call`.
- **History** is in the client's vault, `app.agent_conversations` and `app.agent_messages` (`0009_agent_conversations.sql`), insert-only (triggers refuse update, delete and truncate, and zm_api has no update or delete grant). Replies are stored and sent back unchanged, thinking blocks included, in a `json` column (jsonb would reorder a tool call's input); only the `fallback` marker blocks are left out, which the API ignores. A reply is stored together with the messages it answers and its tool results, so the stored history always replays. A refused or cut call, and one that didn't finish (an unreadable reply asked again, an API error, the console going away mid-reply or while its tools run), keeps only its usage (a stopped one also why: `stop_reason`, and a refusal's `category`). The owner's message (and its draft state) is stored when the turn starts, so it reads back however the turn ends; a message no stored reply answers is left out of every later call, so a refused request isn't sent again. The read-back flags such a message `unanswered` (but for a refused one, and the running turn's), and the dock offers "Send again" for it.
- **Budget:** `AGENT_MAX_TOKENS_PER_CONVERSATION` (default 200,000) caps the tokens a conversation's calls read fresh or wrote (input, cache writes, output; cache reads don't count). `count_tokens` sizes each call first; a call that could pass the budget if nothing were cached and its reply ran to `max_tokens` (64,000) isn't made, and the turn ends with an `error`.
- **Tests** use a fake client with recorded response shapes (`apps/api/tests/agent/test_loop.py`). `uv run pytest -m live` runs one smoke test against the real API with `ANTHROPIC_API_KEY`, by hand only; CI never calls it.
- **The dock (#41)** is the client page's Configure tab in the owner console (`apps/console/src/agent/`). It reads the stream with `fetch` (EventSource can't POST) and types the events by hand (`stream.ts`), since server-sent events aren't in the OpenAPI document. `GET …/agent/conversations` lists the calling owner's conversations, newest first (at most 100); `GET …/conversations/{cid}` reads one back as `{entries, usage, running}`: the owner's and the agent's texts, each done edit's chip `{change_id, summary}` from the stored tool results, refusals, the conversation's usage sums, and whether a turn is running in it (its advisory lock as `pg_locks` shows it, read without taking it; another owner's is a 404). What wasn't stored isn't there: a call's text that didn't finish, and errors. A dropped stream can't be resumed: the turn stops between its tool runs, before the reply and their results are stored (the reply keeps only its usage, which the budget counts), but keeps its done edits, so their chips come from the change log (`conversation_id`), placed before the first row stored after them. The dock keeps the turn locked (Send, Publish) and reads the conversation back, 1 s, 2 s, 4 s… up to 30 s apart and also while offline, until `running` is false, then shows that (a 4xx but 408 and 429, such as an expired session or a 404, stops it: the dock unlocks and shows the error); chips are keyed by `change_id`, so none repeats. A message whose POST fails before a stream starts says it wasn't sent and stays in the box. A chip opens its change's patch from `GET …/draft/changes`; Undo is `POST …/draft/undo` and adds an "Undone" chip (its patch is the revert), or shows the 409. Publish is disabled while `GET …/draft/validate` runs, fails (it says so) or reports a problem (it shows the first), and while a turn runs, as is the Overview tab's Publish (the dock stays mounted there, so the turn goes on; a turn in another tab or another owner's isn't seen); otherwise it opens the Publish dialog (#43, under "Publish"). Preview waits for #42.

## Agent eval (#48)
`uv run zm-agent-eval` (`zm_api.agent_eval`) runs the owner requests in `apps/api/tests/agent_eval/cases/NN-<slug>.yaml` (32: org, flow, approvals, forms, UI, template settling, change requests, limits) against a local client, and grades each resulting draft. Two drivers:
- **`--driver dock`** (the default, and CI): the dock's own agent loop (`agent.loop`, S2-05) in this process, on the client's registered vault: the same prompt, tools, model (`AGENT_MODEL`), effort per mode, caching and budget, with `ANTHROPIC_API_KEY`. Each case is a new conversation in the case's `mode`, owned by the eval's fixed owner id; its cost is the loop's usage at the model's list prices (`PRICES` in `agent_eval.py`).
- **`--driver claude-code`**: Claude Code on your own Claude plan (`claude -p`) through the local API's `/mcp`, resuming one session per case. Built-in tools, settings, plugins and other MCP servers are off, so Claude can change nothing but the draft; its cost is what Claude Code reports.
- **A case** resets the client's draft to a template or a fixture (SQL in the vault, so the vault must be on this machine), sends its turns, then checks the draft, the change log since the reset and the last reply. The check syntax is in `agent_eval.py`'s docstring. The draft is put back as it was when the run ends.
- **Result:** the pass rate, the cost and tokens, and each case's reason for failing, printed, written to `agent-eval-report.md` and, in a GitHub job, appended to the job summary (`$GITHUB_STEP_SUMMARY`). It exits 1 below 90%, or when a case listed in `tests/agent_eval/baseline.json` fails twice in a row (it runs once more first: the model varies), naming it. `--update-baseline` lists this run's passing cases there; commit it after a run you trust.
- **CI:** `.github/workflows/zm-agent-eval.yml` runs the dock driver on PRs touching `apps/api/src/zm_api/agent/**` and on manual dispatch, on a local stack (Supabase CLI vault, `pg-platform`, `operaton-pilot`, pilot-local registered as `scripts/e2e.sh` does). It needs the repository Actions secret `ANTHROPIC_API_KEY`; without it the job skips with a notice.

```bash
scripts/local-run.sh --setup                                      # pilot-local registered, draft seeded
ANTHROPIC_API_KEY=… uv run zm-agent-eval  # all of them; --only 01 26 for some; --client
# or, on a Claude plan, with the API on :8000:
export ZM_EVAL_TOKEN=$(uv run zm-api owners token --email owner@local.demo --name eval)
uv run zm-agent-eval --driver claude-code
```

## MCP (#179)
`/mcp` gives an outside assistant (Claude Code, Claude Desktop, the MCP Inspector) the agent's draft tools: MCP Streamable HTTP (official `mcp` SDK, stateless, JSON answers), `zm_api.mcp_endpoint`. Platform owners only, with a personal access token: `Authorization: Bearer zmpat_…`. Only its sha256 is stored (`platform.owner_tokens`, Alembic `0004`); a revoked token, an inactive owner and any other bearer (a client or owner sign-in JWT) are 401 before any tool runs.
- **Tools:** `list_clients`, then every tool in `agent.tools` (see "Agent tools") with one more required argument, `client_id`, then `preview_link` (the client's owner-console page, `CONSOLE_BASE_URL`, where a person previews and publishes). There is no publish tool. A call runs through `tools.call` as the dock's do, with the same validation, refusals (`is_error`, with the same problems) and undo; each token may send 120 requests a minute (then 429), `/mcp` answers POST only, and a token's last use is recorded at most once a minute; its change log row's `tool` is `mcp:<tool>`, its author the owner. A client that isn't ready or doesn't exist is a tool error.
- **Resources** (read-only): `zm://field-types`, `zm://layouts`, `zm://blocks`, `zm://templates/<key>`.
- **Instructions:** `prompts/configure.md` from "Read before you edit." on (its method and limits: read first, confirm removals, never publish), after a line on `client_id`.

**Tokens (#181):** the console's **AI assistants** page makes one (shown once, with the connection steps filled in), lists yours (name, created, last used) and revokes them: `GET/POST/DELETE /owner/tokens`, each owner's own (another owner's is a 404; create answers `Cache-Control: no-store`; at most 20 live tokens each, then a 409; creating and revoking are logged with the token's id, never the token). On a client's Configure tab, edits made over MCP show under **Via assistant**; each opens its patch, and Undo last change reverts them like any other. The list catches up when the tab regains focus (React Query's refetch on focus), with no polling.

Connect locally (API on `API_PORT`, default 8000):
```bash
uv run zm-api owners token --email you@example.com --name "Claude Code"   # or the AI assistants page; prints zmpat_… once
uv run zm-api owners token --email you@example.com --list                 # id, name, last used
uv run zm-api owners token --email you@example.com --revoke 3f2a          # by id or id prefix
claude mcp add --transport http zmatrix http://localhost:8000/mcp --header "Authorization: Bearer zmpat_…"
```
Claude Desktop: a server with `"command": "npx", "args": ["mcp-remote", "http://localhost:8000/mcp", "--header", "Authorization:${ZM_TOKEN}"], "env": {"ZM_TOKEN": "Bearer zmpat_…"}`. That keeps the token out of process arguments, where `ps` would show it. Inspector: `npx @modelcontextprotocol/inspector`, transport Streamable HTTP, URL `http://localhost:8000/mcp`, the same header. claude.ai and ChatGPT connectors need OAuth (#180).

## Publish
A client's draft `workflow.json` (`app.drafts` in its vault) becomes a release on its own Operaton (#23):
```bash
uv run zm-api drafts seed --client <slug> --template matrix-retail   # until provisioning seeds drafts (S2-02b)
curl -X POST -H "Authorization: Bearer <owner token>" $API_BASE_URL/owner/clients/<client id>/publish
```
`zm_api.publish.publish()` does the following:
1. Compiles the draft.
2. Creates any missing `<dept>__L<n>` groups.
3. Deploys every BPMN resource plus `zm-release.json` as `<slug>-release`, with duplicate filtering and `deploy-changed-only=false`. An unchanged draft gives back the same deployment and no new version. Any change, even a form label, redeploys every resource as the next version.
4. Records `app.releases` vN (forms, ui, routing vars, process keys) and the `platform.releases` index row.

Running cases keep their version: `release_for_task()` resolves a task's forms through its process definition's deployment, case pages use the case's `release_version`, and nav, home and new cases use the active release (`apps/api/tests/test_publish_flow.py` walks v1 → v2 through the API).

**The console's Publish dialog (#43)** shows, before the confirm:
- what changes against the live release (`GET …/draft/diff`);
- the note "Running sites stay on their release; new sites start on vN";
- the problems from `GET …/draft/validate`, S2-25's versioning rules included. Publish stays disabled while there are any. If the check itself fails, the dialog says so and leaves it to publish, which checks again.

A failed publish keeps the dialog open with the API's error, and the active release stays as it was. With migration decisions to make (#66), the dialog asks them above the problems: a checkbox per type change (Publish stays disabled until it is confirmed) and "New sites only / Running sites too" per newly required field.

**Moving running sites (#66, blueprint §11):** by default a running site finishes on its own release. Once there is more than one release, the client's overview has a **Running sites** section (`zm_api.migration`):
1. `GET …/migration` is the impact screen: each older release's running cases, with their stages and open steps, and whether each moves cleanly to the active release. Operaton builds and validates a plan per process (`/migration/generate`, `/migration/validate`): the flow's main process and each stage's. Operaton only checks a plan against the two definitions, so the API checks each case itself: every activity it is in now (from `GET /process-instance/{id}/activity-instances`, the main process and each running stage) needs an instruction, or the case can't move ("Stage X isn't in v2", "Step Y isn't in v2"). Fields the active release requires of the case that it has no value for are listed as notes.
2. The owner picks cases that move cleanly and confirms. `POST …/migration {from_version, codes}` checks them again under a per-client lock (409 if one no longer moves or another move is running) and starts one `/migration/executeAsync` batch per pair of definitions, the running stages first, then the main processes. A called stage is a process instance of its own, which migrating its caller doesn't move; once the main process is on the new definition, the stages it calls next come from the new release (`calledElementBinding="deployment"`). Open tasks keep their ids and assignees.
3. `GET …/migration/moves` (polled by the console while a move runs) asks Operaton how far each batch is (`/batch/statistics`, then `/history/batch/{id}` once Operaton removed it). Once none runs, each case's main process says which release it runs now, and `app.cases.release_version` follows; a batch with jobs Operaton gave up on ends the move as `failed`, with the cases that did move recorded.

There is no undo: to go back, publish the old configuration again and move the sites to it. `apps/api/tests/test_migration.py` walks it on the stack: v2 retypes and requires fields, the owner decides, publishes, and moves a v1 site, whose open step then shows v2's form.

**Live-release gate (#43, D14):** `python -m zm_worker compat-live` runs in the api's pre-deploy, after the vault migrations. It validates and compiles every ready client's active release with the new build's schema and `catalogue.json` (`zm_compiler.compat.check_document`), reading it as the client's `zm_api` role. Any problem, or a vault it can't read, prints `FAIL client <slug> v<N> · <path>: <message>` and exits 1, so Railway keeps the running version. Client configs never leave production.

## Owner dashboard (#47)
`GET /owner/clients/overview` gives, per client, counts and status only, never a name, an email or a form value (a test walks the response schema's keys):
- the provisioning status;
- once the client is ready: its users by status (`app.users`), cases in progress per flow of the active release (Operaton `GET /process-instance/count?processDefinitionKey=<main process>`), the active release's version and time, and its health: Operaton Run's `GET /health` beside `/engine-rest` and `select 1` on the vault, each with its time in ms.

Every client is probed at once, the vault and then the engine each within 3 s, with its own short-lived vault connection and Operaton client, so the resolver's cached ones are never evicted under other requests. Any error while opening or probing, a client that is down, or a ready client without its secrets or Operaton URL turns only its own card red and is logged as a warning under `zm_api.clients`. The answer is kept 60 s per API process, so the probes cost about one extra connection per client a minute, and the console's cards on the clients list refetch it every 15 s.

## Warehouse relay (#50)
Facts for reporting and cross-client benchmarks (blueprint §12), copied out of each client's vault without names, emails, free text, field values or file keys.
- **The contract, per client** (`infra/supabase/client/migrations/0017_warehouse_facts.sql`): `app.wh_v1_cases(since)` (case, flow, release, started, ended, end state `completed`/`closed`, the open stages) and `app.wh_v1_tasks(since)` (task, step, stage, the stage's department, the level from its candidate group, created, ended, duration, the committed outcome, and `send_back_count`: earlier runs of the same step in the same stage of the case). Each returns the rows changed after `since`. They are functions, not views, because a view on `operaton.act_hi_*` can't be created before Operaton first starts, and provisioning migrates the vault before that. Only `zm_api` may call them. A column change is a new `wh_v2_*`.
- **The warehouse** (platform project, Alembic `0003`): `wh.cases`, `wh.tasks` (the same columns plus `client_id`) and `wh.watermarks`. A row in `wh.benchmark_consent` (none = no) puts a client in `wh.v_benchmarks_cases` and `wh.v_benchmarks_tasks` (`security_invoker` views). Consent is its own table, not a column on `platform.clients`: the running release reads that table with `select *` while preDeploy migrates. (`registry.from_row` now ignores unknown columns, so the next one is safe too.) A deleted case stays in `wh`; there is no read-only role yet.
- **The relay** (`zm_worker.relay`, in its own worker thread so it never holds up the reconciler): hourly, and as a full pass on start and every 24th pass. For each ready client and function it reads, as `zm_api` and read-only with a 120 s statement timeout, the rows changed since the watermark (less 10 minutes, so a late commit isn't skipped). A full pass reads every row, which catches one put behind the watermark by a lagging clock. In one short platform transaction it upserts only rows whose values changed and moves the watermark forward. One client failing is logged and the others go on.
- **Tests:** `uv run pytest -m integration apps/worker/tests/test_relay.py` writes two cases' Operaton history into the pilot vault, as the engine would. It checks the copy, that a second run copies nothing, the watermark, the full pass, a column allowlist, and the benchmark opt-in. Unit tests keep client migration numbers unique and the Alembic history to one head (`apps/api/tests/test_migrations.py`).

## KPIs (S3-41)
- **Stage facts** (`infra/supabase/client/migrations/0028_warehouse_stages.sql`): `app.wh_v2_stages(since)`, one row per run of a stage in a case (case, flow, release, stage, run number, started, ended, end state `completed`/`rejected`/`skipped`/`moved`/`closed`, null while running), from the `call_<stage>` and `skip_<stage>` activity history across the case's main instances, sub-flow stages included. Not relayed yet.
- **A KPI** (`workflow.json` `kpis`) is a type and stage milestones, never SQL: `count` (cases reaching `to`), `duration` (`from` start to `to` end, median or mean), `open`, `overdue` (past a stage's `sla_days`) and `stage_duration` (per stage too); `per: month | week` adds a series, `compare: previous_period` the value over the period before, `visible_to` who gets it. The agent sets them with `add_kpi`, `update_kpi`, `remove_kpi`; a kpi_strip tile `{kind: "kpi", kpi}` shows one. Whose cases they count is the client's `kpi_scope` (the agent's `set_kpi_scope`, or the console's KPIs panel): `viewer` (absent: each person's own cases, as their case list), `client` (every case) or `switchable` (the strip shows Mine / Department / All); a KPI's own `scope` pins it.
- **`GET /app/kpis?keys=&range=12m&scope=`** (`zm_api.kpis`): per visible KPI `{value, previous, unit, series, stages, scope, scopes}`, computed from the facts in the API (ids, times and states only). `scope` is `mine`, `department` or `client`, as `kpi_scope` allows (403 otherwise). Only the client's unscoped facts are kept (5 minutes, per client); each user's cut is made per request. Months and weeks are Asia/Kolkata's (`tz=` overrides); `previous` covers the same part of the period before. Under a preview token: the draft's KPIs over made-up history (`preview.kpi_facts`), through the same `kpis.compute`.
- **Default pack:** both templates ship five KPIs (launched per month, LOI to launch, open, overdue, days per stage) and a home hero showing four. Overdue stays 0 until stages have `sla_days`.
- **Tests:** `apps/api/tests/test_kpis.py` (seeded fact rows), `-m integration apps/api/tests/test_kpis_integration.py` (the function on the pilot vault).

## Cases and tasks (#26)
The client app works cases and tasks through `/app` (a client user's token; `zm_api.tasks`):

| Endpoint | What it does |
|---|---|
| `POST /app/cases {flow, values}` | Starts a case of any flow on the active release. The user must hold one of the flow's start groups. The values are checked against `start:<flow>`. The code (`MX-0001`) is the Operaton business key. With an `Idempotency-Key` header (#184; the start form sends one per opened form and keeps it across retries), the same user sending it again with the same values gets the case the first request started, 200 instead of 201, and nothing starts twice; the same key with other values is 409. Requests with one key run one at a time (an advisory lock held until the first one's case is committed), so a retry sent while a slow first request still runs waits for it instead of starting a second process. The key is looked up before validation, because the first request already claimed the form's uploads. Two requests racing with one key both start a process instance; the unique `(created_by, start_key)` (`0013_case_start_key.sql`) lets one case in, and the other deletes its instance and returns that case (its code number is skipped). The same key for another flow is 409. |
| `GET /app/tasks?scope=mine\|team&flow=&case=` | `mine` is the user's tasks plus their groups' unclaimed ones. `team` (level 2 and up) is every task of their departments. |
| `GET /app/tasks/{id}` | The task, its case, its form `{schema, layout}` minus the sections hidden below the user's level, and its `show` values. |
| `POST /app/tasks/{id}/submit {values, outcome?, comment?, reason?}` | Needs an `Idempotency-Key` header. Repeating a key returns the first result. `reason` (#52) is a rejection's reason id: required with `reject` when the approval lists `reject_reasons`, one of them, and refused (422 on `/reason`) anywhere else. It is stored in `app.submissions.reason` (`0016_submission_reason.sql`); there is no decisions table (S3-D5). |
| `GET /app/tasks/{id}/assignee/candidates`, `POST /app/tasks/{id}/assignee {user_id}` | Reassign (#186). An open step assigned from a person field (`performer: {from_field}`) can be handed to someone else that field could pick (`pickable_department`). The new assignee is checked again on POST: anyone else is 422. Only a level-2 member of the step's stage department may do it (403); a step not assigned from a field is 409; a step the user can't see is 404. Under a per-case lock, inside one database transaction that commits only after the engine took every change, the API sets the field on every running instance of the case (the root and each stage, so a parallel stage ending later can't restore the old person), hands over with `POST /task/{id}/assignee` every open step the field assigns that the step's holder holds, records the new value in `app.case_values`, and logs the move, from the step's holder, in `app.task_reassignments` (`0015_task_reassignments.sql`). A field hidden from the caller is 403. A failure part-way is finished by sending it again; a repeat of a finished one changes nothing. The case's activity shows `reassigned` with who did it, and from and to whom only to users who may see the field. On the case page, that level 2 sees the stage's field-assigned open steps with `can_reassign` and a Reassign dialog. |

**Where values go:** only routing variables reach Operaton (D5). A case starts with every routing variable of its flow set to `null`, so a rule always has a value to read. Each submission then sends only the routing values it contains, which leaves earlier values in place. A list or object, or a string over 4000 characters, is sent as `null`. Every value a person enters is stored in `app.submissions` and `app.case_values`.

A form that shows a `user` field assigning a later step must fill it. Fields hidden from a user's level are also kept out of their `show`.

**Submission lifecycle:** a submission is `pending`, then `completed` (Operaton took it), then `committed` (its values are written). Each task has at most one live submission. A submission is `failed` when Operaton answered with its own error, which it sends after rolling back:
- rejected values or a failing rule: the task is unclaimed again;
- the task is gone;
- someone else claimed it, which gives 409.

A timeout, an unreachable engine or a non-JSON answer gives 503, and the submission stays `pending` for the reconciler. A start with no clear answer looks the case up by its code before giving up.

**Reconciler:** the worker (`zm-worker`, or by hand with `zm-worker reconcile`) runs it every minute on every ready client. It settles submissions left `pending`/`completed` for more than 2 minutes:
- a `completed` one gets its values written;
- a `pending` one whose task completed is committed from Operaton's history, without completing it again;
- a `pending` one whose task is still open, and isn't held by someone else, gets one more completion attempt; if the task is still open after that, it is `failed`.

One bad row doesn't stop the pass. The worker needs `PLATFORM_DATABASE_URL` and `SECRETS_ENCRYPTION_KEY`, like the API.

**Provisioning (S2-02a/b):** the worker runs the client steps that the owner console queued in `platform.provisioning_steps` (`zm_worker/provision/`), in `seq` order. It does this in its own thread, every `WORKER_TICK_SECONDS`, so a step that waits minutes never holds up the reconciler. It claims each step with `FOR UPDATE SKIP LOCKED`. Steps 1–5 build the client's Supabase project `<SUPABASE_PROJECT_PREFIX><slug>`:
1. `supabase_project`: create the project, or find the one this client created before, then wait for `ACTIVE_HEALTHY`. A same-named project the client didn't create is never adopted; the step goes `needs_human` instead;
2. `vault_migrations`: apply `infra/supabase/client` through the session pooler;
3. `data_api_off`: expose no schema, then probe with the anon key;
4. `bucket`: create the private bucket `files`, with a 100 MB file size limit (the schema's `max_mb` ceiling; a project whose own limit is lower keeps that one);
5. `registry`: write `supabase_ref` and `bucket`.

Steps 6–8 start its Operaton on Railway:

6. `operaton_service`: find or create `operaton-<slug>` from `OPERATON_IMAGE`, with no public domain. It sets `DB_*` (session pooler, TLS), `ZM_ADMIN_USER_*` and `PORT`, and redeploys only when the image or a variable changed, or when an earlier deploy didn't go through. It never moves a client back to an older image than the one it runs (`<version>-zm.<run>` tags compared), so an engine upgraded by hand ahead of `OPERATON_IMAGE` stays upgraded.
7. `operaton_health`: wait for `/health` on `operaton-<slug>.railway.internal:8080`, then check that the service account's task query gets 200 and an unauthenticated one 401. It writes `operaton_url`. On a 10-minute timeout, `last_error` holds the newest deployment log lines.
8. `seed_draft`: copy the client's template from `platform.templates` into `app.drafts`, unless a draft exists; the client is then `ready`.

Each step is idempotent, and every generated secret is sealed into `clients.secrets` before it is used. A failing step is retried with backoff (0 s, 10 s, 30 s, 70 s, 150 s), and after 5 failures it is `failed` with `last_error`. A step left `running` by a killed worker is picked up again after a 2-minute lease. A worker whose lease ran out can't overwrite the new owner's result. On shutdown, a waiting step is handed back without using an attempt. Secret values are redacted from `last_error` and the logs. `needs_human` keeps the click path in `last_error`, and the step re-checks every minute. Provisioning stays off until `SUPABASE_ACCESS_TOKEN`, `SUPABASE_ORG_ID` (the org slug) and `SUPABASE_PROJECT_PREFIX` are set too. The prefix has no default, so a test or dev worker can't reach production's `zm-` projects. Steps 6–8 also need `RAILWAY_API_TOKEN` and `OPERATON_IMAGE`; Railway provides the project and environment ids.

For test clients only, `zm-worker deprovision <slug> --yes` deletes `operaton-<slug>` and the Supabase project, marks the client `suspended`, and takes its unfinished steps out of the queue; the worker never claims a suspended client's steps. Nothing calls it automatically.

Security (#58): `zm-worker rotate-service-account <slug> | --all` rotates a client's Operaton service account, `zm-worker check-exposure` re-runs `data_api_off`'s probes for every ready cloud client (an exposed one's step turns `failed`), and `zm-worker reseal` moves the registry to a new `SECRETS_ENCRYPTION_KEY`. Where every secret lives and the runbooks: [docs/SECURITY.md](docs/SECURITY.md).

Engine history size (S3-60, #259): in its own thread (so it never holds up the reconciler), the worker checks hourly for ready clients without a reading in the last day and measures each (`zm_worker/history_size.py`; by hand: `zm-worker history-size [--client <slug>]`). Read-only as zm_api in the client's vault, it records in `platform.engine_history`: the `operaton` schema's and the database's size, every `act_hi_*` table's size and rows (Postgres's statistics, not a full count; the 5 largest kept), the rows added in 30 days (one count per table, bounded by its time column so Operaton's time index answers it where there is one) and the 30-day growth estimated from them, and for a cloud client the project's disk from the Management API (with `SUPABASE_ACCESS_TOKEN`). Sizes and counts only. The owner console's client page shows "Engine history: 1.2 GB, +80 MB/month" and warns, naming the client, once 70% of its disk is used (the disk's used bytes from the Management API, WAL and all; without them, the database alone). History byte arrays in `act_ge_bytearray` count in the `operaton` schema's size, not in "Engine history". It changes no history level, time-to-live or cleanup: that decision (amending D7) waits for a month of readings.

### Cases read API (#91)
| Endpoint | What it returns |
|---|---|
| `GET /app/cases?flow=&status=open\|completed\|closed` | Every case (newest first, up to 500; when more match, the response has `X-Truncated: true`): `{code, flow, title, status, stages[{key, name, department, state, started_at, ended_at}], fields, open_tasks, my_tasks, created_at, release_version}`; a started stage has `started_at` (when its `m_<stage>` was first set), and only closed cases have `ended_at` (the detail always has both). |
| `GET /app/cases/{code}` | The same, plus stage times, the start form's `sections` as the user sees them, the open `tasks` they can see (`can_act`), the `history` of committed decisions, and `events`, its activity oldest first (#94): `created`, each stage's `stage_started` and `stage_done` or `stage_closed`, and each `submitted` task, with `stage`, `task`, `by` and `at` but never a value. Another client's code is 404. The sections follow the start form of the newer of the active release and the case's own `release_version` (after a rollback, the case's own), filled with the values the case recorded on its release. A renamed field shows its new label, and a removed field still shows a value the case has; a value whose field that form no longer places comes last, in the section `_other`. A field the case's release didn't have has no value and `since: N`, which the shell shows as "added in vN". |

**Stage states** come from Operaton's history of the main process: `case_status` and one `m_<stage>` per stage, set by the compiler. The list makes one variable request for all cases. A closed case also reads its call activities' history, so a stage the close cancelled shows `closed`, not `done`. Field values follow level masking; everyone in the client sees every case (scope rules: #56).

**Department overview (#94):** a `standard` page's `hero` takes `kpi_strip`: 2 to 4 tiles (`open_cases`, `in_stage`, `awaiting_me`, `overdue`, `done`, each optionally narrowed to a `stage`) counted in the browser from `GET /app/cases`. Past its 500 cases, the tiles show "N+" (at least N) and `case_table` says it shows the newest 500; exact counts come with #55. Picking a tile puts `?kpi=` in the URL, and the page's `case_table` then shows exactly the cases it counts. An optional `stages[].sla_days` in `workflow.json` makes a case `overdue` once it has spent more whole days in that stage, shown as a pill in `case_table`. The sidebar shows the user's open tasks per department page (`GET /app/tasks?scope=mine`, one request; a dot when collapsed), and the `case` page's Activity tab is `case_activity`, drawn from `events`.

## Approvals (#52, S2-11)
- **Schema:** `approval.send_back_to` is one task of the stage (default: the approved task), compiled to the outcome `send_back` as before, or several, each compiled to its own outcome `send_back__<task>` and gateway flow, labelled "Send back to <name>" (S3-D6). `approval.reject_reasons: [{id, label}]` needs `allow_reject`. Validation checks every target (a task of the stage, before or after the approved one; a later one skips the rest of the chain), refuses one listed twice or too long for its outcome id (53 characters), and duplicate reason ids. A release published before this keeps its `send_back`.
- **Task detail** of an approval step has `approval`: `chain` (each approver's `status` in the current round, `approved`, `pending`, `sent_back` or `rejected`, with who and when; the approved task submitted again starts a new round, as soon as the engine took it, before the reconciler commits it), `reasons` and `send_back_targets`. Preview shows it with every approver pending.
- **Case history** items carry `outcome_label` ("Send back to Due diligence") and `reason` with `reason_label`.
- **Web:** `ZmForm` with `approval` draws the outcomes as the ApprovalBar (`@zm/forms`): Approve; Send back, or Send back ▾ listing each target; Reject, or Reject ▾ with reason chips when there are reasons. The comment stays the form's own field, required to reject or send back. `case_tasks` shows the chain's progress above an approval step ("Legal L2 approved · Legal L3 pending") and Outcome and Reason columns in the decision history.
- **Agent:** `set_approval_chain` takes `send_back_to` as a list (`[]` = the task itself, one = that task, several = the approver's choice) and `reject_reasons`.

## Access rules (#56)
- **`visible_to`** on a nav item, a page or a form section is a list of entries: `"*"` (everyone), `"<dept>"` (that department, any level) or `"<dept>:<n>"` (that department at level n or above). `zm_schema.audience.admits` decides; a malformed entry never widens access, and validation refuses an unknown department or level. Pages and sections without one behave as before; a nav item always has one.
- **Nav and pages** (`GET /app/ui`, `ui.visible_ui`): a nav item is sent when it admits the user and its page does; a page is sent when it admits the user (its own `visible_to`, if any) and a nav item the user can see points at it or none points at it at all (the `case` page).
- **Sections:** one whose `visible_to` excludes the user drops out of task forms, start forms, the case's values and the files they may list, exactly as `hidden_below_level` does (`tasks._hidden`). Preview applies the same rules to the preview role. Validation refuses a section that would hide a required field from someone who fills its form (each level a step's performer covers, every level of a picked person's department, the starters for a start form), since the step would then complete without it.
- **Running cases follow the newest rules:** a field the active release hides from the user is hidden on cases and tasks of older releases too (`tasks.hidden_now`: the case's own release's rules plus the active one's), in the case list and page, the form of a task they only read, its `show`, and its files. Whoever must do an open step still fills every field its own release asks of them. Both `visible_to` and `hidden_below_level` work this way.
- **Case pages** can't take `visible_to`: the shell opens any case on a default page, so who sees a case is its scope (the second part of #56). A page rule hides the screen, not the data its blocks read.
- **Agent:** `set_page` with `visible_to: null` removes a page's rule (send the current one to keep it); an empty list is refused rather than read as "everyone".
- **Agent:** `arrange_form`, `set_page` and `set_nav` take the same entries.
- **Case scope** (`Level.scope`, `zm_api.scope`): `own` covers cases the user started, submitted a step in (a refused submission doesn't count), or has an open task in (their inbox, their groups' unclaimed tasks included, so such a case leaves `own` once a colleague claims it). `department` adds every case that has reached one of their departments: a stage there has started, or a step there was committed. One rule (`cases.viewer`) serves the list, the case page, files and tasks. `all` (the default) is every case.
  - Someone in several departments gets the widest scope of their levels, but department reach only in the departments where their level has it (Legal L1 `own` who is Ops L2 `department` reaches Ops cases, not Legal ones). A level the ladder no longer has counts as `own`. A client admin sees all. Someone with no membership sees only their own, but only once a level restricts scope: a release that sets no scope keeps v1's "everyone sees every case". The rules come from the active release's org; a department key renamed between releases stops matching older cases' stages.
  - `GET /app/cases`: both restricted scopes are a list of codes filtered in SQL, under the 500-row cap; `department` finds the cases that reached it with one history request per 500 cases, for its departments' stage markers only. `GET /app/cases/{code}`, `GET /app/cases/{code}/files`, file downloads, and a task the user may only read answer **404** (checked in `tasks.open_task`, so every task route has it) for a case outside the scope, like an unknown code, so its decisions and comments aren't readable either.
  - A lead whose scope is `own` sees team tasks only on their own cases.
  - The agent sets scope per level with `set_levels` (`{name, scope}` per level; a null scope keeps the level's own, so a rename never drops a restriction, and is never wider than the scope that level number had, since memberships hold numbers: only a scope sent explicitly widens anyone's).
  - Matrix Retail: Legal L1 is `own` and Legal L2 `department`, as the blueprint's Legal example; every other level is `all`.
  - Preview applies the role's scope to its made-up cases: `own` keeps those it has a task in, `department` those that reached its department.

## Line items and computed fields (#53)
- **Schema:** `FieldDef.template_rows` and `seed_from` (line_items only; `seed_from` names another line_items field), `formula` (computed only): numbers, number / currency / percent / computed fields, `sum(<line_items field>)`, `count(<line_items field>)` (#214), `+ - * /` and parentheses. Nothing else is a formula: it's data the agent writes, never code. Validation parses it, checks every name it reads, that each is placed on every form the computed field is placed on, and that computed fields don't read each other in a loop. A computed field without a formula (as before) has no value.
- **One grammar, twice:** `zm_schema.formula` (the API) and `@zm/forms` `formula.ts` (the form) are held to the same cases, `packages/schema/tests/fixtures/formula_cases.json`. Both use IEEE double arithmetic in the formula's order and neither rounds (the form shows 2 places), so the value shown is the value stored.
- **The API's value is the stored one:** start and submit compute every computed field of the form (`tasks.with_computed`), after the fields they read, and ignore any value sent for one. One that can't be computed yet (an input empty, a division by zero) is left out.
- **Compiled:** `x-zm-template-rows`, `x-zm-seed-from` and `x-zm-formula` on the field's JSON Schema; a computed field is `readOnly`.
- **Agent:** `add_field` and `update_field` take `template_rows`, `seed_from` and `formula` (`""` = none).

## Blocks batch 2 (#53)
| Block | Regions | What |
|---|---|---|
| `stage_pipeline` | main, aside | A flow's stages in order, each with its open cases now, then the completed ones, from the request `case_table` makes. |
| `flow_map` | main, overview | The flow's stages as boxes with arrows from the stages each waits for (`after`; parallel stages share a column), drawn with `@xyflow/react` 12.12.1. On a department page each box counts its open cases; on a case page it says the case's state there. A visually hidden list says the same for screen readers; the map itself is `aria-hidden`. |
| `document_checklist` | documents | The case's document slots (`UiFlow.document_fields`: the document fields of the flow's start form and steps the user may see, in flow order; `fields` picks and orders them), each uploaded (latest file, version, who, when, Download) or missing. Without Storage every slot is missing, and it says why. |

`GET /app/ui` stages carry `after`, and flows carry `document_fields`.

## Files (#51)
A `document` field is a slot with its own rule (`x-zm-document`: `accept` extensions, `max_mb` ≤ 100, `keep_versions`). Files go straight from the browser into the client's private bucket `files`; `app.files` (vault migration `0012`) keeps each object's key, size and sha256, never a URL.

| Endpoint | What it does |
|---|---|
| `POST /app/files/upload {task_id \| flow, field, name, size_bytes}` | The user must be able to submit that task (as for submit) or start that flow, and `field` must be a document field of that form as they see it. The extension and size must fit the rule. Records a `pending` row and answers `{file_id, upload_url, key, expires_at}`: PUT the file to `upload_url`. |
| `POST /app/files/{id}/confirm` | Streams the object back without holding it in memory, checks its size is the one announced, hashes it, and checks that a PDF, JPG or PNG starts like one and is stored as its own type, never e.g. `text/html` (other types by name only, S3-D2). A file that fails is deleted and `rejected` (422 with the reason). One that passes is `confirmed` and answers the form's value `{key, sha256, name}`. A confirm sent before the file has arrived is 409 and the upload stays pending. Only the uploader can confirm; repeating a confirm answers the same value. |
| `GET /app/files/{id}/download?attachment=` | A signed URL that works for 60 s, for anyone who can see the case and the field. Only a PDF, PNG or JPG is ever served inline (the preview); everything else always downloads. An upload nothing has committed yet (no version) is its uploader's only. |
| `GET /app/cases/{code}/files?field=` | The case's committed files by field, newest version first; `keep_versions: false` lists only the latest (older ones are kept, S3-D1). Fields hidden from the user's level are left out; asking for one is 404. |

- **Keys:** `cases/<case code>/<task>/<field>/<uuid>-<safe name>`; a start form's are `start/<flow>/<user id>/<field>/<uuid>-<safe name>` until `POST /app/cases` claims them in the case's transaction (S3-D3). Keys never move.
- **Submit and start** take a document value only if it is a confirmed upload of that case, task and field (start: the user's own, unclaimed); anything else is 422 on the field.
- **Versions** come when the value is committed: the submission's commit (or the reconciler's), or `POST /app/cases` claiming its start uploads (version 1). An upload confirmed but replaced before the submit, or never submitted, gets no version and lists nowhere.
- **Without Storage** (qsr-local, D11) the routes answer 503 with `code: storage_not_configured` and the slot says uploads aren't available; a preview token gets 403 with `code: preview` (the routes aren't in `PREVIEW_ROUTES`) and the slot says uploads are off. The slot decides by `code`, never the status alone: any other 403 or 503 shows the API's own message and keeps the picker for a retry (#185). Another client's file id is 404.
- **Pending uploads:** at most 20 started per user within an upload URL's guaranteed lifetime, 60 s (409, `code: too_many_pending`), so failed PUTs on a bad network free their places a minute later, counted on the partial index `files_pending` (`0014_files_pending.sql`). A signing that fails deletes its pending row at once, so it never counts. Signed uploads never upsert: a second PUT to the same URL is refused and the first file stays.
- **Storage** is Supabase's REST API (`zm_api.storage`, httpx) with the project's sealed service key, at `https://<ref>.supabase.co`, or the sealed `storage_url` locally. Logs carry `op`, `status` and `ms`, never a service key or a signed URL. The bucket's 100 MB limit is a backstop; the API holds each slot to its own rule.
- **Cleanup (#178):** after the reconciler, the worker removes what nothing will ever reference, right after it starts and then once a day, on each ready client with Storage (`zm_worker/storage_cleanup.py`; by hand: `zm-worker cleanup-storage [--client <slug>]`). A pass that fails is tried again a minute later. It deletes uploads that no submit or start committed (no version) and that are more than a day old: pending, rejected, and confirmed but never claimed. An upload that a live submission still holds stays, because its commit versions it. Each goes row first, then object. The delete holds the advisory lock `tasks.FILES_LOCK` exclusively. A submit holds the same lock shared while it records its submission, and checks first that its uploads are still there: if the cleanup removed one after validation, the submit answers 409 before Operaton completes the task. The cleanup then deletes objects under `cases/` and `start/` that are more than a day old and match no `app.files` key, for example a deleted case's files. It skips this step, with a log line, when another ready client uses the same bucket (same Storage URL or service key): provision-local gives every local client but qsr-local the Supabase CLI's bucket `files`. A committed version is never touched (S3-D1). Running it again is safe, and it logs counts per client and op, never keys. A form left open for more than a day with an unsubmitted upload has to upload the file again.
- **`FileSlot`** (`@zm/forms`): an optional field's file has **Remove**, which clears the value (submit sends none; stored versions stay, S3-D1). A failed submit focuses the slot's button, or the slot itself when it can't upload. Its copy of `STORED_TYPES` is checked against the API's by `test_stored_types.py`. Pick or drop a file; the rule is checked in the browser first, then the upload shows and announces its progress, and the slot confirms it into the form. It lists the case's versions with download and preview: PDF in an `<iframe>`, images in an `<img>`, both from a local Blob typed as the file's own type, so the browser renders only a PDF or an image and the preview outlives the 60 s URL. (An iframe `sandbox` would block Chrome's PDF viewer.) A failed PUT to Storage is an upload error that can be retried, never "uploads are off". `case_tasks` passes the callbacks (`fileApi` in `@zm/blocks`).

**Locally,** pilot-local uses the Supabase CLI's Storage. Register it with Storage before you start the stack's API:
```bash
export LOCAL_STORAGE_URL=http://127.0.0.1:54321
export LOCAL_STORAGE_SERVICE_KEY=$(supabase --workdir infra status -o env | sed -n 's/^SERVICE_ROLE_KEY="\(.*\)"$/\1/p')
export LOCAL_STORAGE_CONTAINER_URL=http://host.docker.internal:54321   # the compose api reaches the host by this name
uv run zm-worker provision-local pilot-local --dsn postgresql://postgres:postgres@localhost:54322/postgres --operaton-url http://localhost:8080/engine-rest
```
This creates the private bucket and seals the URLs and the key. The browser uses `LOCAL_STORAGE_URL`, and the API uses `LOCAL_STORAGE_CONTAINER_URL` when it is set. The CLI stack's own upload limit is 50 MiB (`[storage] file_size_limit` in `infra/supabase/config.toml`), below the bucket's 100 MB backstop: the bucket keeps the stack's limit, so a 50–100 MB file a rule allows fails at the upload here. `pytest -m integration` needs `LOCAL_STORAGE_SERVICE_KEY` too (CI reads it from `supabase status`).

## Isolation and compatibility (#31)
**Two local clients**, each with its own vault, engine and credentials (`ZM_ISO_*` for qsr-local):
- `pilot-local`: Matrix Retail, on the Supabase CLI vault and operaton-pilot;
- `qsr-local`: QSR, on pg-iso and operaton-iso.

`zm-worker provision-local <slug> --dsn <vault superuser DSN> --operaton-url <engine>/engine-rest` registers a client on local resources. It runs the provisioning steps minus the cloud calls: migrations, the registry row, seed-draft. `pytest -m isolation` (`tests/isolation/`, CI job `zm-isolation`) does this for both clients, publishes v1, and checks:
1. the other client's task ids, cases and UI are out of reach;
2. a forged token is refused;
3. each engine holds only its own client's processes;
4. database credentials don't work across vaults;
5. a user can't sign in with the other client's workspace code;
6. a client token can't use the owner console;
7. a service account can't use the other client's engine.

A broken resolver must trip check 1 (the negative control).

**`zm-compat --fixtures`** validates and compiles every template and every synthetic release in `tests/compat/`. Validation checks each page, and the theme preset and accent, against `packages/zm-blocks/catalogue.json`, so a template can place only blocks that are built and pick only a preset and accent the shell has. That file is generated from the shell's registry and `@zm/ui`'s theme: when a manifest, preset or accent changes, `pnpm vitest run -u packages/zm-blocks/src/catalogue.test.ts` rewrites it, and `pnpm test` fails while it is stale.

## Browser end-to-end suite (#57)
`scripts/e2e.sh` (CI job `zm-e2e`) drives the client app in Chromium with Playwright (`e2e/`, package `@zm/e2e`), one case per local client. It is the browser port of the prototype's `matrix.py check` (S1-17):
- `qsr-local` (`e2e/tests/qsr.spec.ts`): a store from start to finish. BD L1 starts it and fills the brief, BD L2 approves the site, then Legal and Design run in parallel. Legal L1 fills the licences and Legal L2 then L3 approve; Design L1 submits the layout and L2 approves. Last, Budget L1 estimates capex and L2 approves.
- `pilot-local` (`e2e/tests/pilot.spec.ts`): a site through BD (L1, L2), Legal (L1, L2, including a licence left pending, which sends the step back), Finance (BD L1, BD L2, Management L1) and into Design. There, L2 allocates an executive by name, the executive uploads the recce, and L2 approves it.

Every step is done by the person whose role it is, signed in through the landing page and login form. Before each step, that person's **My work** lists the task, and the inbox of people of the other departments (or another level, where the step is one level's) has nothing of the case: both the table and `GET /app/tasks?scope=mine`. On `pilot-local`, whose Legal levels restrict scope (#56), Legal L1 and L2 opening the new site's URL before it reaches Legal get the API's 404 and "Couldn't load this site", and `GET /app/tasks/{id}` of its BD task is 404 for them too. Each department's sidebar holds its own pages and not another's, whose URL shows "Page not found".

`scripts/e2e.sh` refuses any stack but this machine's. Its setup is idempotent and resets nothing:
1. migrates the control plane;
2. syncs the templates;
3. registers both clients (`provision-local`, which keeps a client's Storage);
4. publishes a client only when it has no release;
5. gives the suite's own users (`<client>.<role>@e2e.test`, `scripts/e2e_users.py`) fresh passwords in `e2e/.auth/users.json` (gitignored, mode 600).

A third project, `look`, is the live half of the design QA (#59). In light and dark it checks My work, a list, a case with its task open, the owner console's agent dock (as the suite's own owner, `owner@e2e.test`) and the preview the dock opens. It uses axe in the browser and fails on any serious finding.

**Design QA of the dev previews** (`pnpm --filter @zm/e2e design`, CI web job) needs no stack. It runs `/dev/ui` and `/dev/layouts` in every preset × light/dark × accent: axe's WCAG AA rules, colour contrast included, and no sideways scroll on a phone. The sign-off and its findings are in `docs/design-qa.md`.

Each run starts new cases. The pilot's site stops in Design and stays open, so local databases collect one open `E2E Indiranagar` per run; they only show in the e2e users' and admins' lists. Playwright then starts the API on this host (`E2E_API_PORT`, default 8010), the client app's dev server (`E2E_WEB_PORT`, default 5190) and the owner console's (`E2E_CONSOLE_PORT`, default 5191), apart from `local-run.sh`'s ports. Its arguments pass through: `scripts/e2e.sh --project qsr`, `--headed`, `--debug`. Engines moved off 8080/8081 are named as for dev-up: `OPERATON_PILOT_PORT=8090 OPERATON_ISO_PORT=8091 scripts/e2e.sh`. Once per machine, install Chromium: `pnpm --filter @zm/e2e exec playwright install chromium`.

## Layout
```
apps/api            FastAPI platform API              (Python, uv workspace)
apps/worker         provisioning + reconciler loop    (Python)
apps/web            client app                        (Vite + React)
apps/console        owner console                     (Vite + React)
packages/compiler   workflow.json → BPMN + specs      (Python)
packages/schema     workflow.json schema v1           (Python)
packages/templates  starter workflow.json documents (data)
packages/zm-ui, zm-forms, zm-blocks, api-client   (TypeScript; zm-ui = Mantine theme + extras)
infra/supabase      Supabase CLI project (local pilot vault)
infra/compose       init scripts for docker-compose.yml
tests/integration   smoke tests for the local stack
```

## Deploy: Railway (`api`, `worker`)
Project `zm-platform`, environments `test` (tracks `main`) and `production` (tracks `release`), region `asia-southeast1-eqsg3a` (D2, D16; `docs/ENVIRONMENTS.md`). The two services are defined in **`.railway/railway.ts`**, using Railway Infrastructure as Code. Config as code (`railway.json`) is deprecated, and new services can't opt in to it.

What the file sets for each service:
- **Source:** the GitHub repo, branch `main` in `test` and `release` in `production` (`ctx.isEnvironment("production")`), with root directory `platform`. Apply the file once per environment (`npx @railway/cli environment <name>`, then `config plan` / `config apply`; production only from a clean `origin/release` checkout). The Dockerfiles use `platform/` as their build context, the same as compose, and `dockerfilePath` is relative to it.
- **Watch patterns:** repo-absolute, so only `platform/apps/<svc>/**`, `platform/packages/**`, `pyproject.toml` and `uv.lock` (plus `infra/supabase/**` for the worker and `infra/supabase/client/**` for the api) trigger a deploy. Operaton-only merges deploy nothing.
- **Deploy:** one replica in `asia-southeast1-eqsg3a`; restart on failure is Railway's default, so the file doesn't set it.
- **api only:** healthcheck `/healthz`. The api listens on `$PORT`, injected by Railway. Pre-deploy runs the control-plane migrations (`alembic -c apps/api/alembic.ini -x db=platform upgrade head`, S1-04), then every ready cloud client's vault migrations (`python -m zm_worker vault-migrate --ready`), so a new version never serves a vault without the columns it reads, then the live-release gate (`python -m zm_worker compat-live`, #43). A failed step stops the deploy and the running version stays. Clients registered by `provision-local` are skipped: `scripts/dev-up.sh` migrates local vaults. Like provisioning, it also sets each vault's `zm_engine` and `zm_api` passwords to the registry's, so every api deploy reverts a role password changed only in the vault: rotate them through the registry.
- **Variables:** `LOG_LEVEL`, plus `WORKER_TICK_SECONDS` and `RAILWAY_REGION` for the worker.
  - Secrets, and values that come from other systems, are `preserve()`: Railway keeps the value set in the dashboard. That covers `RAILWAY_API_TOKEN` and `SUPABASE_ACCESS_TOKEN` (worker), and `CORS_ALLOWED_ORIGINS` (api, set with #14). Paste secrets into the Railway dashboard only, never into git, issues or chat.
  - Railway provides `RAILWAY_PROJECT_ID`, `RAILWAY_ENVIRONMENT_ID` and `PORT` at runtime.

Private networking is on by default, so the worker reaches `operaton-<slug>.railway.internal:8080`. The per-client Operaton services are created by the worker through the Railway API (S2-02b), not by this file.

Setup, run from `platform/`:
1. HUMAN: pick a plan (Hobby or higher) under railway.com → Settings → Plans, then run `npx @railway/cli login`.
2. `corepack pnpm install`, because the CLI evaluates `.railway/railway.ts`, which imports `railway/iac` from `node_modules`. Then run `npx @railway/cli link` and choose project `zm-platform`, environment `production`.
3. `npx @railway/cli config plan`. This is read-only; review the diff.
   - Railway matches services **by name**. A service it auto-created when the repo was connected (for example `retail_expansion_platform`) shows up as **destroy**, with `api` as **create**. Rename that service to `api` first, or delete it, so the plan has no destroy line.
   - Check that the `preserve()` variables plan cleanly before their values exist.
4. `npx @railway/cli config apply`. It confirms before changing anything.
5. `npx @railway/cli domain --service api`. Generated domains aren't part of IaC.
6. HUMAN: Project → Settings → Tokens → create token `zm-worker`, then set it as `RAILWAY_API_TOKEN` on `worker` in the dashboard. The worker sends a project token as `Project-Access-Token`, and it only works in its own environment. If `serviceCreate` refuses it, use a workspace token instead and set `RAILWAY_API_TOKEN_TYPE=bearer`.

Later changes: edit `.railway/railway.ts` in a PR, then run `config plan` and `config apply` after merge. Run `config plan --detailed-exit-code` to check for drift.

The file is the named partial `platform` (#25): it owns only `api` and `worker`, so `config apply` leaves the worker's `operaton-<slug>` services alone. A whole-project file deletes every service it doesn't declare. `railway config partials list` shows who owns what.

### Operaton upgrades (#67)
The engine image is `infra/operaton`: the official image pinned by digest, plus `default.yml` and `upgrade.sql`. Operaton's `schema-update` only creates missing tables, so `upgrade.sql` applies Operaton's upgrade scripts on every engine start, before the engine serves. Each step runs only on a vault at that step's starting version, so restarts and vaults created by a newer engine are left alone, as is a vault the engine hasn't created yet. Local engines upgrade on their next `scripts/dev-up.sh` (compose rebuilds the image). Cloud engines go one client at a time (blueprint §07), on `test` first:
1. After the merge, `zm-operaton-image.yml` publishes `ghcr.io/adityashandilya555/zm-operaton:<version>-zm.<run>`; take the tag from that run.
2. For one client: Railway → zm-platform → the environment → `operaton-<slug>` → Settings → Source image → the new tag → Deploy. Railway keeps the old engine serving until `/health` answers. Re-running that client's provisioning keeps the newer image (step 6 above).
3. Check it: `/health` reports the new `version`, `GET /engine-rest/schema/log` lists the new schema version, a case moves in the client app, and `python -m zm_worker compat-live` passes. Then the next client.
4. Rollback, if a check fails: set that service's source image back to the tag it ran before and Deploy. That is safe only when the upgrade's steps changed no tables (true for 2.1.5 → 2.2.2); an upgrade with schema changes needs its own rollback plan in its PR. If `OPERATON_IMAGE` already names the new tag, set it back too, or the next re-provision moves the client forward again.
5. When every client runs it, set `OPERATON_IMAGE` in `.railway/railway.ts` (and `.env.example`) to the new tag, so new clients start on it, and apply it per environment (`config apply`).
