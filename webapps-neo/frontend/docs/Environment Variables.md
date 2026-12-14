# Environment Variables

We use Vite as a build tool: https://vite.dev/guide/env-and-mode

## Where configuration comes from

The `VITE_*` variables below are baked into the bundle at build time, so they
only configure the **development server**. A deployed build reads its settings at
startup from `config.json` on its own origin, which means the same bundle can be
reconfigured without rebuilding it:

| Deployment | `config.json` comes from | Configured with |
| --- | --- | --- |
| Embedded in Operaton (Run) | Served by the backend | `operaton.bpm.webapp.neo.*`, i.e. `OPERATON_BPM_RUN_*` environment variables — see `distro/run/assembly/resources/default.yml` |
| Standalone Docker image | A static file rewritten by the container entrypoint | `DOCKER_RUN_PLACEHOLDER_*` environment variables — see `Docker Build.md` |
| `npm run dev` | Not served; falls back to `VITE_*` | `.env.development.local` |

The document looks like this — everything except `authMode` is optional:

```json
{
  "backends": [{ "name": "Operaton", "url": "" }],
  "authMode": "basic",
  "oauth": { "flow": "session", "login": "/oauth2/authorization/operaton", "logout": "/logout" },
  "pluginsUrl": "/plugins/plugins.json",
  "user": { "id": "demo" }
}
```

`authMode` is `basic` (username and password against the REST API) or `oauth2`.
Embedded, the backend decides: it defaults to `basic` and switches to `oauth2`
by itself once Spring Security OAuth2 client registrations are configured, which
is what happens when you integrate an identity provider such as
[operaton-keycloak](https://github.com/operaton/operaton-keycloak). Override it
with `operaton.bpm.webapp.neo.auth-mode`.

`oauth.flow` selects who performs the handshake. `session` means the server does
it and the app rides the resulting session cookie — the embedded case. `pkce`
means the browser talks to the identity provider directly, which is what the
standalone image does, and then `authority`, `clientId` and `redirectUri` are
required. When using `pkce`, `userIdClaim` defines the claim name for user id extraction
(leaving it undefined uses `preferred_username` with `sub` as fallback).

`user` is present only when the caller already has a session, letting the app
skip the login screen on reload.

## Serving the app from a sub-path

The bundle emits only relative URLs and learns its own prefix from the
`<base href>` in `index.html`, which the deployment writes on the way out. It is
therefore never baked into the build:

| Deployment | Configured with |
| --- | --- |
| Embedded in Operaton (Run) | `operaton.bpm.webapp.neo.application-path`, rewritten per request by `SpaIndexTransformer` (the servlet context path is added automatically) |
| Standalone Docker image | `DOCKER_RUN_PLACEHOLDER_APPLICATION_PATH`, substituted into `index.html` and `nginx.conf` by `env.sh` |
| `npm run dev` | Not supported; the dev server always serves the root |

Empty (the default) is the server root, and leaves both files byte-identical to
the build output. `app-neo`, `/app-neo` and `/app-neo/` all mean the same thing.

## Overview on our Env Vars

### VITE_BACKEND

A list of possible backends a user can switch between when using the
application.
The data is a JSON list with objects consisting of a `name` and `url` string. If you use Camunda 7 (C7) as a backend, you need to additionally set `c7_mode` to true.

```JSON
[
  {
    "name": "Operaton Local Dev",
    "url": "http://localhost:8080"
  },
  {
    "name": "C7 Prod",
    "url": "https://processes.example.com",
    "c7_mode": true
  }
]
```

The URL string has the following structure:  
`{http|https}` + `://` + `{your.domain}` + `{port|_}`

E.g.:

- `http://localhost:8080`
- `https://operaton.example.com`

The resulting entry in the `.env`-files can look like the following

```properties
# .env.development
VITE_BACKEND=[{"name": "Dev Operaton", "url": "http://localhost:8084"}, {"name": "Dev c7", "url": "http://localhost:8088", "c7_mode": true}]
```

> **Important**: This config works with the `docker-compose.yaml` setup and is also
> already set in `.env.development`. You can use the `.env.development.local` file
> to change this config to you preferences. For IntelliJ users this is also provided
> as run configuration.

### VITE_ENGINE

Name of the process engine the web apps talk to. Defaults to `default`. Requests go
to `{applicationPath}/api/engine/engine/{engine}`, served by the webapp itself, so
the session cookie authenticates them.

```properties
# .env
VITE_ENGINE=default
```

### VITE_PLUGINS_URL

URL of the runtime plugin manifest — a JSON array of remote plugin packages the
app loads at boot. Optional; defaults to `/plugins/plugins.json` when unset.

```properties
# .env
VITE_PLUGINS_URL=/plugins/plugins.json
```

Note that the manifest is only fetched when `VITE_REMOTE_PLUGINS_ENABLED=true`.

### VITE_REMOTE_PLUGINS_ENABLED

Whether to load remote plugins at all. Defaults to `false`: remote plugins run with
the full privileges of the app, so a deployment has to opt in. Bundled plugins are
unaffected.

```properties
# .env
VITE_REMOTE_PLUGINS_ENABLED=true
```

### VITE_REMOTE_PLUGINS_ALLOW_ORIGINS

Comma-separated origins a remote plugin may be loaded from, in addition to the
origin the webapp itself is served from. Only consulted when remote plugins are
enabled; a package from any other origin is skipped.

```properties
# .env
VITE_REMOTE_PLUGINS_ALLOW_ORIGINS=https://plugins.example.com
```

See [Plugin System.md](Plugin%20System.md) for the manifest shape and the full
plugin mechanism.

### VITE_METRICS_ENABLED

Whether to show the bundled **Engine Metrics** page. Defaults to `false`: the
page ships with the app but stays off in the standard delivery. Set it to `true`
to add a **Metrics** entry to the main navigation. The runtime equivalent in
`config.json` is `"metricsEnabled": true`.

```properties
# .env
VITE_METRICS_ENABLED=true
```
