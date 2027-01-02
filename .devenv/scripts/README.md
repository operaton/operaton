# Scripts

This directory contains scripts that are used to automate various tasks. 
The scripts are intended to be run from the root of the repository.

# Directory `build`

This directory contains scripts that are used to build the project.

## `build.sh`

Use this script to perform the build of the project.

The script has the following options:

- `--profile=<PROFILE>` - The build profile to use. Valid values: `fast`, `normal` (default), `max`. This will activate a different amount of Maven profiles.
- `--extra-maven-profiles=<PROFILES>` - Comma-separated list of additional Maven profiles to activate on top of those selected by `--profile`.
- `--reports` - Execute Reporting plugins to generate update reports, code statistics.
- `--skip-tests` - Skip the test execution.
- `--skip-engine-tests` - Skip engine tests (appends `-Dtest.excludes=org/operaton/bpm/engine`). Useful when no engine-related files changed. Note: this also excludes tests in `org.operaton.bpm.engine.*` packages of other modules (engine-cdi, engine-rest, …).
- `--webapps-only` - Shortcut for `--changed-modules=webapps/assembly`. Useful when only the legacy webapps frontend/backend changed.
- `--webapps-neo-only` - Shortcut for `--changed-modules=webapps-neo`. Useful when only the new webapps (`webapps-neo/frontend`, `webapps-neo/assembly`) changed. `webapps-neo` itself is the module that builds the neo frontend, so `-amd` covers `webapps-neo/assembly`, `distro/webjar-neo` and the neo starters.
- `--changed-modules=<dir,dir,...>` - Affected-modules build. Runs up to three Maven passes:
  1. `install -pl <relevant test-jar producers> -am -DskipTests [-Dskip.frontend.build=true]` — only if any are relevant to this change. A few modules (`spin/core`, `engine-cdi`, …) attach a test-jar that is a real compile-time dependency elsewhere; `maven.test.skip` (step 2) makes the jar plugin skip packaging it entirely (not even an empty jar), so these are built for real first (tests compiled and packaged, only *execution* skipped, hence `-DskipTests` here and not `maven.test.skip`) and installed before anything can rely on a missing artifact. Narrowed via `prepare_build.py --list-test-jar-producers=<dirs>` to producers whose test-jar is actually reachable from the affected closure — e.g. a `clients/java/client`-only change needs none of them, so this step is skipped entirely.
  2. `clean install -Dmaven.test.skip=true [-Dskip.frontend.build=true]` (whole reactor) — compiles and installs every module without running or even compiling/packaging tests. Builds every module on purpose: CI runs on fresh checkouts, and a `-pl … -am -amd` reactor is not self-contained (the dependents pulled in by `-amd` need dependencies that are not in the reactor).
  3. `verify -pl <dirs> -amd` — run tests only in the changed modules and their dependents.

  Steps 1–2 also drop the `check-api-compatibility` Maven profile (which binds the `clirr-maven-plugin` API-compatibility check in ~17 public-API modules) — neither step runs any tests or represents a real verification of the change, so the check is pure overhead there. Step 3 keeps it, since that's the pass that actually verifies the changed modules.

  `-Dskip.frontend.build=true` (skip the webapps npm build) is added to steps 1–2 only when `prepare_build.py --needs-real-frontend=<dirs>` says the affected closure cannot observe the built frontend — computed from the same pom dependency graph, checking whether `webapps/assembly`, `distro/webjar`, `webapps-neo` or `distro/webjar-neo` (or anything depending on them, e.g. `spring-boot-starter/starter-webapp`, which boots a real server and asserts a served page) is reachable. When it is reachable, the flag is omitted and the real frontend is built.

  The build-time saving comes from skipping compilation, packaging, and execution of unaffected test suites, not from compiling fewer modules. Use `--profile=normal` (the default) or `max` with affected builds; `fast` omits modules that other modules depend on (e.g. `distro-webjar`), so it cannot build the whole reactor.
- `--affected-by=<git-ref>` - Like `--changed-modules`, but derives the changed modules from `git diff` against the merge-base with `<git-ref>` (e.g. `--affected-by=origin/main`), using the same classification as the CI prepare job (`.github/actions/prepare-build/prepare_build.py`). Classification rules:
  - Files that cannot change the build (`*.md` outside `src/`, `.claude/`, `docs/`, `.gitignore`, `jreleaser.yml`, workflows other than `pr-build.yml`, `.devenv/scripts/{maintenance,release,smoketest,tools}/`, …) are ignored. If nothing else changed, tests are skipped entirely.
  - A `pom.xml` whose diff only changes property values (e.g. `<version.nodejs>`) narrows to the modules referencing those properties: a reference inside a `pluginManagement` plugin configuration counts for the modules binding that plugin, any other reference (pom or filtered resource) for the module containing it. A Node.js bump therefore only rebuilds and tests the frontend modules.
  - Any other `pom.xml` change of a leaf module (one without `<modules>`) narrows to that module.
  - A renamed or moved file counts under both its old and its new path, so the module it left is tested too.
  - Falls back to a full build whenever a change cannot be safely mapped to modules: other pom changes, `parent/`, `bom/`, `database/`, `qa/`, `.github/`, `.devenv/`, root-level files, or a property referenced in one of them (e.g. `version.jackson` in `bom/internal-dependencies`).

Any further arguments will be passed to the Maven build. 

### Examples

To build the project with the `fast` profile and skip the tests, you can run:

```bash
build.sh --profile=fast --skip-tests
```

Build the project with the `normal` profile and generate reports:
```bash
build.sh --reports
```

Build the project with the `max` profile and execute just a specific test:
```bash
build.sh --profile=max -Dsurefire.includes="**/MyTest*"
```

Build the project with the `normal` profile and additional Maven profiles:
```bash
build.sh --extra-maven-profiles=distro-wildfly,integration-test-operaton-run
```

## `build-and-run-integration-tests.sh`

Use this script to perform various integration tests. 
The script will build the project and run the integration tests.

The script has the following options:

- `--testsuite=<TESTSUITE>` - The test suite to run. Valid values: `engine` (default), `webapps`.
- `--distro=<TESTSUITE>` - The application distribution to perform the test on. Valid values: `tomcat` (default), `wildfly`.
- `--db=<DATABASE>` - The database to use. Valid values: `h2` (default), `postgresql` `postgresql-xa` `mysql` `mariadb`, `oracle` `db2` `sqlserver`.
- `--no-build` - Skip the build step.
- `--no-test` - Skip the test step.

Example:

```bash
./build/build-and-run-integration-tests.sh --testsuite=engine --distro=wildfly --db=h2
```

## `build-and-run-database-update-tests.sh`

Use this script to perform database upgrade tests.

The script has the following options:

- `--db=<DATABASE>` - The database to use. Valid values: `h2` (default), `postgresql` `postgresql-xa` `mysql` `mariadb`, `oracle` `db2` `sqlserver`.
- `--no-build` - Skip the build step.
- `--no-test` - Skip the test step.

Example:

```bash
./build/build-and-run-database-update-tests.sh --db=h2
```

## `check-api-compatibility.sh`

This script checks the API compatibility of the main Java modules against a previous version using the Maven Clirr plugin.

**Usage:**
```bash
.devenv/scripts/build/check-api-compatibility.sh [--comparison-version <version>] [--help]
```

**Options:** 
- `--comparison-version <version>` Sets the Clirr comparison version (overrides the default).</version>
- `--help` Shows help and exits.


**Example:**
```bash
.devenv/scripts/build/check-api-compatibility.sh --comparison-version 7.24.0
``` 

Results are available under `target/reports/clirr/` and in the `target/reports/clirr/clirr.md` file.

## `rest-api-doc.sh`

This script prepares REST API documentation from the OpenAPI specification using [redocly](https://redocly.com/).
The output is an HTML file and the OpenAPI specification located at `target/rest-api/<VERSION>`.

The version is extracted from the OpenAPI specification file.

The script checks if the OpenAPI specification exists and generates it using Maven if necessary.

**Usage:**
```bash
.devenv/scripts/build/rest-api-doc.sh
```

**Options:** 
none

**Requirements:**

`jq` must be installed.  

# Directory `smoketest`

Automated smoke tests against the Operaton Docker SNAPSHOT images. Used during release preparation (PREPARE phase) and post-release verification (PERFORM phase).

Each image runs on a dedicated port to avoid conflicts with locally-running Operaton instances or other services on 8080:

| Image | Port |
|-------|------|
| `operaton/operaton` | 18080 |
| `operaton/wildfly` | 18081 |
| `operaton/tomcat` | 18082 |

**Requirements:** `docker`, `node` (playwright is installed automatically on first run into `/tmp`)

## `smoke-all.sh`

Run smoke tests against all three SNAPSHOT images sequentially.

```bash
.devenv/scripts/smoketest/smoke-all.sh
# Specific tag:
.devenv/scripts/smoketest/smoke-all.sh --tag=2.1.2
```

## `smoke-test.sh`

Run the smoke test for a single image.

**Options:**
- `--image=operaton|wildfly|tomcat` — which image to test (default: `operaton`)
- `--tag=TAG` — Docker tag to pull (default: `SNAPSHOT`)
- `--port=PORT` — override the default port
- `--keep` — leave the container running after the test

```bash
.devenv/scripts/smoketest/smoke-test.sh --image=operaton
.devenv/scripts/smoketest/smoke-test.sh --image=wildfly --tag=2.1.2
```

## `browser-flows.mjs`

Node.js/Playwright script that drives the Tasklist and Cockpit browser flows. Called automatically by `smoke-test.sh`. Can also be run directly:

```bash
node .devenv/scripts/smoketest/browser-flows.mjs http://localhost:18080 /tmp/screenshots
```

Screenshots are saved to `.devenv/scripts/smoketest/screenshots/<image>/` during automated runs.

# Directory `maintenance`

## `code-cleanup.sh`

Use this script to perform code cleanup tasks:

- `imports`: orders imports and removes unused imports with [Spotless](https://github.com/diffplug/spotless)
  (configured in the root `pom.xml`). By default only files changed since `origin/main` are processed.
- `code`, `tests`: apply the OpenRewrite recipes `org.operaton.recipe.CodeCleanup` and
  `org.operaton.recipe.TestsCleanup` defined in `rewrite.yml`.

Execute this script from the root of the repository:

```bash
.devenv/scripts/maintenance/code-cleanup.sh
```

### Options

- `--cleanups=LIST`  
  Comma-separated list of cleanups to run. Valid values: `imports`, `code`, `tests`.  
  If not specified, all cleanups are run.
- `--ratchet-from=REF`  
  Git ref for the `imports` cleanup. Only files changed since `REF` are processed (default: `origin/main`).
  Use `NONE` to process all files.
- `--help`  
  Show usage and exit.

### Examples

Run all cleanups (imports, code, tests):

```bash
.devenv/scripts/maintenance/code-cleanup.sh
```

Run only imports and code cleanups:

```bash
.devenv/scripts/maintenance/code-cleanup.sh --cleanups=imports,code
```

Order the imports of the files changed in the working tree only:

```bash
.devenv/scripts/maintenance/code-cleanup.sh --cleanups=imports --ratchet-from=HEAD
```

Show help:

```bash
.devenv/scripts/maintenance/code-cleanup.sh --help
```

If an invalid cleanup value is specified, the script prints an error and exits.

## `update-nodejs-version.sh`

Updates the Node.js and npm versions used by the build. The versions are maintained as the properties `version.nodejs` and
`version.npm` in `parent/pom.xml`, from where the frontend-maven-plugin picks them up. The script sets them to the latest Node.js
LTS release and to the npm version bundled with that release. If the Node.js major version changes, `.node-version` in the
repository root, which `.github/workflows/build.yml` and `.github/workflows/pr-build.yml` read, is updated as well.

The script is run by the [Update Node.js](../../.github/workflows/update-nodejs.yml) workflow, but can also be executed manually
from the root of the repository:

```bash
.devenv/scripts/maintenance/update-nodejs-version.sh
```

### Options

- `--pin-major`  
  Stay on the Node.js major version that is currently configured. Used for maintenance branches, which must not jump to a new
  LTS line.
- `--index-url=URL`  
  Override the Node.js release index (default: `https://nodejs.org/dist/index.json`). Only used for testing; `file://` URLs are
  supported.

When `$GITHUB_OUTPUT` is set, the script writes the outputs `changed`, `major_changed`, `node_version` and `npm_version`.

## `init-database-version.py` — Database Version Maintenance

This script automates the process of initializing and updating the database version across all supported databases and related files.

### Usage
```bash
.devenv/scripts/maintenance/init-database-version.py [OPTIONS]
```

#### Options:

- `--new-version <version>`: Specify the new database version (semantic versioning: `major.minor.patch`). If omitted, the script proposes the next minor version.
- `--database <db1,db2,...>`: Comma-separated list of databases to update. If omitted, all supported databases are selected.
- `--previous-artifact-version <version>`: Operaton release delivering the previous database schema version (`operaton.dbscheme.previous.artifactVersion`). If omitted, the latest final release of `operaton-engine` on Maven Central is used.
- `-y, --assume-yes`: Run non-interactively, accepting all default answers.

**Example: Perform interactive update**

```bash
.devenv/scripts/maintenance/init-database-version.py
```

**Example: Perform non-interactive update to the next minor version for all databases**

```bash
.devenv/scripts/maintenance/init-database-version.py -y
```

**Example: Non-interactive update to a specific version for selected databases**

```bash
python3 .devenv/scripts/maintenance/init-database-version.py --new-version 7.25.0 --database postgres,mysql -y
```

### What it does:

- Reads and updates the current and previous database version in database/pom.xml.
- Sets the previous artifact version in database/pom.xml to the latest Operaton release, which still uses the outgoing schema version. If the release tag exists locally, the script warns when its schema version differs.
- Updates SQL and Liquibase changelog files for the selected databases.
- Creates new upgrade scripts and test fixtures for the new version. The new test fixture uses the project version from the root pom.xml as engine version; the release replaces it with the released version.
- Updates references in QA and test modules.

### Notes
- Always run this script from the repository root.
- Review and commit the changes after running the script.

# Directory `release`

Helpers for the post-release announcement phase (the ANNOUNCE action of the `operaton-release` skill). They prepare and list only — they never publish or delete.

## `list-merged-branches.sh`

List the branches of merged PRs in a release milestone, with links, so a human can review and delete them. Read-only; never deletes.

```bash
.devenv/scripts/release/list-merged-branches.sh "<MILESTONE>" [--repo OWNER/REPO]
```

## `update-website.py`

Bump the `#changelog` card in operaton.org `index.html` and scaffold a blog post under `_posts/` from the most recent release post. Edits a local operaton.org checkout; does not commit, push, or open a PR.

```bash
.devenv/scripts/release/update-website.py --version 2.1.2 --summary "..." [--repo PATH]
```

When several releases ship the same day, pass the highest version; the single changelog card always shows the highest. See `.devenv/scripts/release/README.md` for details.
