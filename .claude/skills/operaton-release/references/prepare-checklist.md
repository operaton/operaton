# PREPARE checklist (detailed)

Mirrors the GitHub issue template `.github/ISSUE_TEMPLATE/release_checklist.md`. Run every check; record evidence (the command output or URL) for each. Use the **Haiku** model for the mechanical scans.

Throughout, `BRANCH` = the resolved release branch, `VER` = target version (e.g. `2.1.2`), `MM` = `MAJOR.MINOR` (e.g. `2.1`).

## 1. Branch & version
- [ ] `BRANCH` exists: `git ls-remote --heads origin BRANCH`
- [ ] pom version on branch == `VER-SNAPSHOT`:
  `gh api repos/operaton/operaton/contents/pom.xml?ref=BRANCH -q .content | base64 -d | grep -m1 '<version>'`
  (mismatch → 🔴 blocker)

## 2. Build status (must be green on BRANCH)
```
gh run list --repo operaton/operaton --branch BRANCH --workflow build.yml -L 1
gh run list --repo operaton/operaton --branch BRANCH --workflow integration-build.yml -L 1
gh run list --repo operaton/operaton --branch BRANCH --workflow migration-test.yml -L 1
```
- [ ] `build.yml` latest conclusion = success
- [ ] `integration-build.yml` latest = success
- [ ] `migration-test.yml` latest = success

- [ ] The green runs are for the **current head commit** of `BRANCH` (`headSha` in `gh run list --json headSha`).
  A PR merged by the auto-merge workflow (e.g. a Dependabot group carrying the Spring bump) is pushed with
  `GITHUB_TOKEN`, which does not trigger other workflows — the branch then has no `build.yml` /
  `integration-build.yml` run for its head. Dispatch them:
  `gh workflow run build.yml --repo operaton/operaton --ref BRANCH` (same for `integration-build.yml`).
  A newer dispatch for the same branch cancels an older one ("higher priority waiting request") — watch the newest.

### Troubleshooting

If `integration-build.yml` fails in the `Release` job due to a cache miss, re-trigger the `Documentation` job.

If `integration-build.yml` failed in a subset of integration tests, but the previous scheduled run passed, re-trigger the failing tests.

Transient failures — rerun the failed jobs once (`gh run rerun <id> --repo operaton/operaton --failed`):
- **Maven Central HTTP 429** (`Could not transfer artifact … HTTP Status: 429`), in any workflow: build, integration
  build, release, operaton-docker.
- **Known flaky tests** (timing-dependent; check that the diff since the last green commit cannot explain them):
  - `CompetingMessageCorrelationTest.testConcurrentMixedCorrelationCase2`
  - `ExclusiveJobAcquisitionTest.shouldApplyExclusiveAcquisitionWhenAcquireExclusiveOverProcessHierarchiesIsEnabled`
    (a job group acquired twice)
  - `CdiBeanCaseTaskResolutionTest.testResolveBeanInCmmnCase` on Tomcat (`Cannot resolve identifier 'caseVariableBean'`)

A failure that repeats on rerun is not transient — investigate.

A red required build is a 🔴 blocker.

## 3. Docker images current on Docker Hub
For each repo `operaton`, `wildfly`, `tomcat`, check the SNAPSHOT tag was pushed recently (today/yesterday):
```
curl -s "https://hub.docker.com/v2/repositories/operaton/operaton/tags/SNAPSHOT" | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d["last_updated"])'
```
- [ ] `operaton/operaton:SNAPSHOT` last_updated recent
- [ ] `operaton/wildfly:SNAPSHOT` recent
- [ ] `operaton/tomcat:SNAPSHOT` recent

Stale images (older than the latest green build) → 🟡, note it.

## 4. Dependency / security
- [ ] No open HIGH/CRITICAL Dependabot alerts (legacy webapp deps excepted):
  `gh api repos/operaton/operaton/dependabot/alerts -X GET -f state=open -q '[.[]|select(.security_advisory.severity=="high" or .security_advisory.severity=="critical")]|length'`
  Alerts for test-scoped dependencies are not blocking (not shipped). Check scope on `BRANCH` with all distro profiles:
  `./mvnw -Pdistro,distro-run,distro-tomcat,distro-wildfly,distro-webjar,distro-webjar-neo,distro-starter,h2-in-memory,check-api-compatibility,quarkus-tests,integration-test-operaton-run dependency:list | grep <artifactId>`
  — only `:test` hits → non-blocking, list them.
- [ ] Security advisories handled per `references/security-advisories.md` (steps 1–6):
  - [ ] open (triage/draft) advisories inventoried; affecting ones classified
  - [ ] you must not update the advisory data
  - [ ] approved private-fork PRs merged into `main` via the advisory page (user confirmed); fix SHAs recorded
  - [ ] fixes cherry-picked to `BRANCH` via PR (skip when `BRANCH == main`); PRs merged
  - [ ] `patched_versions` = `VER` on every addressed advisory
  - [ ] no HIGH/CRITICAL advisory with open PRs affecting the line remains unfixed in `BRANCH` (else 🔴)
- [ ] **Latest Spring Boot / Spring Framework patch integrated** (every release type). Operaton usually releases
  the day after Spring's monthly patch releases, so `BRANCH` must carry the newest patch of its Spring Boot and Spring
  Framework lines:
  ```bash
  .devenv/scripts/release/check-spring-versions.py --branch BRANCH
  ```
  It compares `version.spring-boot` / `version.spring` in `pom.xml` with the newest GA patch of the same
  `MAJOR.MINOR` line on Maven Central, lists open PRs against `BRANCH` mentioning Spring, and notes newer minor lines
  (informational; patch releases never take a new Spring minor). Exit code `2` = a newer patch is missing → 🔴
  blocker unless the user explicitly waives it. Fix: merge the Dependabot bump PR on `BRANCH`, or raise one. Spring
  often ships on the day before the release, so the bump may land only on release day — run the check again
  right before PERFORM (see `perform-release.md` → Preconditions).
  A Spring bump is user-facing: list it under *Dependency Upgrades* in the patch section of the release notes.
- [ ] (Milestone/minor only) dependency-updates report sane — flag if Spring/Quarkus/Tomcat/Wildfly need bumping. Heavy; for patches, skip unless asked.

## 5. Label & milestone hygiene
See `references/noteworthy.md`. Produces:
- [ ] Closed issues without milestone reviewed → set milestone where applicable (raise via `gh`).
- [ ] Closed/merged PRs without milestone reviewed → set milestone.
- [ ] Merged PRs in the milestone that look noteworthy but lack the `noteworthy` label → flagged to user (don't auto-label; needs judgement).

## 6. Documentation
See `references/release-notes.md`. Type-dependent:
- **Patch (`PATCH>0`)**: existing release notes for `MM` already exist. Determine whether the bug fixes / changes in this patch need an addition. If yes, raise a PR on `operaton/documentation`.
- **Minor/Milestone (`.0` / `-Mx`)**: release notes must exist per the `ai_release_notes` template. If missing → create draft PR. Missing required `.0` notes = 🔴 blocker.
- [ ] `changelog.tpl` points to the correct `release-notes/MM_` URL.
- [ ] Server versions documented (Spring Boot/Framework, Tomcat, Wildfly, Quarkus) for `.0`.
- [ ] Backports of features or noteworthy bugfixes from other forks documented below _Versions & Compatibility_
- [ ] For milestone releases, add suffix `(DRAFT)` to the title and description until the release is ready.
- [ ] When the upcoming release is a final minor/major, remove the `(DRAFT)` suffix from the title.
- [ ] Add a _Security Vulnerabilities_ section if any CVEs are fixed in this release, with links to advisories and list dependency upgrades that fixed CVEs.

### Database schema
Run the schema check for every release (read-only, GitHub API only):
```bash
.devenv/scripts/release/check-db-schema.py --branch BRANCH --version VER
```
It compares `BRANCH` with the previous final release (highest `vX.Y.Z` tag below `VER`; milestone/RC tags are
ignored, the same rule as `.github/scripts/prepare-deploy.sh`) and prints the schema version
(`operaton.dbscheme.current.version` in `database/pom.xml`) before and after, the changed files in the engine `db`
directory, whether the change is **version-only** (upgrade scripts only insert an `ACT_GE_SCHEMA_LOG` row) or
**structural**, and the commits with their PRs and closed issues. Exit code `2` = schema changed.

- [ ] **Patch (`PATCH>0`)**: no schema change. Release branches take no schema updates — any change is a 🔴 blocker.
- [ ] **Minor/Milestone (`.0` / `-Mx` / `-RCx`)**: if the version changed, the release notes' *Database Schema*
  section states old → new version, version-only vs structural, the upgrade script names, and links the PRs/issues
  from the report (see `references/release-notes.md` → "Database Schema"). A section still saying "no changes" while
  the version moved is a 🔴 blocker for a `.0`; for a milestone, raise the PR and note it 🟡.
- [ ] **Final `.0` with a new schema version**: `operaton-sql-scripts:<schema>` must not be on Maven Central yet
  (`curl -s -o /dev/null -w '%{http_code}' https://repo1.maven.org/maven2/org/operaton/bpm/distro/operaton-sql-scripts/<schema>/`
  → `404`). A `200` means the deploy will fail — 🔴, ask the user.

## 7. Smoke tests
See `references/smoke-tests.md` (hybrid: browser-drive Docker images, guided manual for OS distros).

Perform the smoke tests.

A failing smoke test is a 🔴 blocker.

## 8. Raise PRs
For every fixable gap (release-notes additions, changelog.tpl, dependabot.yml, config), create a branch + PR against the right repo. Never push directly to `main` or a `release/*` branch. Collect every PR URL for the final report.

## 9. Confidence vote
Apply the rubric in SKILL.md. One verdict per release with blocking items, non-blocking items, PRs raised, and remaining manual work.
