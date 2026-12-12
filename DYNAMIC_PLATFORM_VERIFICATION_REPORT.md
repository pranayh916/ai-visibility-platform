# AI Visibility Platform — Milestone H Verification Report

Date: 2026-12-11  
Branch: `develop/phase4`  
Commit: `c57e5a88f271016e5c8040b5be051180cb88c310`  
Scope: Milestone H verification of the existing Milestone A–G implementation. No implementation code, persistent business profiles, verified facts, or migrations were changed.

## Overall result

**Milestone H acceptance criteria are not fully met.** The backend and frontend static checks passed, and the isolated backend integration scenarios cover the three named business contexts plus a custom industry. However, there are no business records in the current development database, live PostgreSQL RLS tests were skipped, no authenticated browser E2E was available, Vitest could not start in the sandbox, and no live external provider request was made. The platform is **not verified as production-ready** by this run.

## Environment inspected

| Item | Actual observation |
|---|---|
| Git branch / commit | `develop/phase4` / `c57e5a88f271016e5c8040b5be051180cb88c310` |
| Working tree | Already dirty with uncommitted Milestone B–G changes and reports. Preserved. No commit or push performed. |
| Development database | Read-only connections through both `DATABASE_URL` and `MIGRATION_DATABASE_URL` reached `ai_visibility_dev`; current schema revision is `0011_p4_biz_profile_ctx`; both connections returned **zero business rows**. |
| Requested persistent profiles | Theobroma, ABC School, and Buckeye Comfort HVAC were **not present**. This contradicts older Milestone B report state, which recorded profiles at that time. No persistent data was recreated or changed. |
| Test database | `TEST_POSTGRES_APP_URL` is absent from the process environment and `.env`; database-backed PostgreSQL RLS tests could not run. |
| API | `GET /health` returned `ok`; `GET /health/ready` returned `ready`. Local API port 8000 was reachable. |
| PostgreSQL / Redis | Local PostgreSQL service/port 5432 and Redis/Memurai port 6379 were reachable. Redis `PING` returned `True`. |
| Celery | One worker responded to ping and advertised the Truth Sync, fact-expiry, and Test Lab tasks. Four Beat schedule entries load when all schedule modules are imported. **No Celery Beat process was running**, so periodic dispatch was not observed. |
| Provider and application secrets | Provider key names were configured in the local `.env`; values were not read or printed. `TEST_POSTGRES_APP_URL` and `TOKEN_ENCRYPTION_KEY` were absent. Network access is restricted in this environment, so no external provider request was attempted. |
| Browser | No browser automation tool or authenticated browser session was available. |

## Scenario results

Statuses distinguish automated isolated integration checks from live database or browser checks. The named businesses in these tests are synthetic test fixtures; they are not evidence that matching persistent production or development records exist.

| Scenario | Business / data | Exact command or procedure | Expected result | Actual result and evidence | Status |
|---|---|---|---|---|---|
| Persistent business profile inspection | `ai_visibility_dev` | Read-only SQLAlchemy connection using `DATABASE_URL` and then `MIGRATION_DATABASE_URL`; select current database, Alembic revision, and business profile fields | Confirm actual profiles before using them; do not mutate existing records | Database `ai_visibility_dev`, revision `0011_p4_biz_profile_ctx`, zero rows on both connections. No profile was changed. | **Not tested** (profiles absent) |
| Profile creation, listing, all profile fields, update/version, custom industry | Isolated Theobroma (bakery), ABC School (education), Buckeye Comfort HVAC, and `montessori_preschool` profile | Inline Python `TestClient` procedure against a temporary SQLite database: create four profiles; list and compare name, industry, city, state, country, branches, products, services, target audience, service areas; patch Theobroma and assert version 2 | API returns submitted profile values, lists only the tenant's businesses, accepts custom industry, and increments profile version on update | **Passed**: 4 profiles, 10 profile fields checked, list match, update to Mumbai/Croissants with version 2; SQLite temporary directory removed automatically. The first script invocation failed before the test because `platform` was not on `sys.path`; the corrected invocation passed. | **Pass** |
| BusinessContext, international location, dynamic prompt panels, frozen panel version, cross-tenant context | Theobroma, ABC School, Buckeye Comfort HVAC, plus missing-location custom studio | `pytest -p no:cacheprovider --basetemp='.pytest-tmp-milestone-h-focused' -v tests/integration/test_milestone_b_business_context.py ...` (six-file focused command listed below) | Context is business-specific, missing location stays missing, custom industry has no HVAC fallback, profile edit increments version, old frozen panel remains stable, tenant cannot load another tenant's context | `test_milestone_b_business_context.py` passed in the six-test focused run. | **Pass** (isolated SQLite) |
| Phase 1 audit workflow: prompts, mock GSC sync/audit, claims, technical audit, SoA, scorecard/PDF, public link, costs | Synthetic Dayton HVAC in `test_p1_milestone_f_e2e.py`; multi-industry cases in Milestone C | Full backend suite plus focused test `tests/integration/test_milestone_c_dynamic_audit.py` and `tests/integration/test_p1_milestone_f_e2e.py` | Business context drives prompts and claim/technical checks; mock remains mock; generated PDF is valid; public share revokes; costs aggregate | Tests passed. F3 exercised fixture GSC sync, 20-prompt mock audit, claims/adjudication, controlled HTTP technical audit, SoA, scorecard/PDF, share-link revoke (`410` afterward), and cost budget aggregation. These are fixture/mock integrations, not live provider data. | **Pass** (mock/fixture) |
| Live provider adapters and missing credentials | No persistent business required for missing-key path | Full backend suite; `tests/integration/test_p4_agent_read_and_test_lab.py`; no external call | Missing credentials fail without fabricating an answer; actual provider success requires a real provider response | Missing-key failure path passed and returned no answer text. Provider entries exist in local configuration, but no external request was made under restricted network access. | Missing-key: **Pass**; live success: **Not tested** |
| Fact Vault, evidence hash, verification lifecycle, custom category, fact change/version, AI draft state, tenant access | Theobroma, ABC School, Buckeye Comfort HVAC | Full backend suite plus focused `tests/integration/test_milestone_d_dynamic_fact_vault.py` | Evidence hash is correct; standard/custom categories work; facts require review; changes preserve versions; AI-derived facts remain drafts; tenant boundary is enforced | Tests passed, including SHA-256 assertion, `allergen_info` custom category, verification, FactChange apply/version history, AI facts remaining draft, profile-derived service finding, and cross-tenant denial. | **Pass** (isolated SQLite) |
| Truth Sync: blocked URL, changed/unchanged/failed source, drift, reconciliation, immutable verified fact, Celery task idempotency | Synthetic plumbing business plus three-industry Milestone E test | Full backend suite; `tests/integration/test_p3_truth_sync_and_drift.py`; focused `tests/integration/test_milestone_e_dynamic_truth_sync.py` | SSRF target is blocked; ETag 304 is unchanged; 503 is failed without false missing-info drift; changed content creates drift but does not overwrite verified facts; reconciliation and task retry are safe | Tests passed using `httpx.MockTransport` and isolated databases. No real external website was fetched. The full suite also ran SSRF/security checks. | **Pass** (controlled fixtures) |
| Agent Read credential, scope, verification/expiry, provenance, alerts, rate limit, cache/task behavior | Synthetic Agent Plumbing business, verified/draft/expired facts | Full backend suite plus focused `tests/integration/test_p4_agent_read_and_test_lab.py` | Plaintext key shown once and hash stored; only eligible facts exposed; other-business access denied; invalid/revoked key denied; rate limit enforced | Tests passed: hash differs from plaintext, draft and expired facts excluded, evidence refs/location/alert shown, other-business and invalid/revoked credentials denied, 4th read rate-limited. Cross-tenant security coverage also ran in the suite. | **Pass** (isolated SQLite) |
| Test Lab: dynamic questions, snapshot evaluation, mock/live guard, missing credential, compare/regression, Celery task | Same synthetic Agent Plumbing business | Full backend suite plus focused `tests/integration/test_p4_agent_read_and_test_lab.py` | Questions reflect verified facts; deterministic mock is labeled; live mock-provider config rejected; unconfigured live run fails; historical runs persist; task is idempotent | Tests passed: generated question included business/fact; mock run scored; live+mock config returned `400`; missing-key live run failed with `agent_response_text=null`; comparison had no regression for identical runs; Celery task completed and deduplicated on retry. No real provider answer was tested. | **Pass** (mock); live: **Not tested** |
| Backend complete suite | Isolated per-test SQLite fixtures | `.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp='.pytest-tmp-milestone-h' -q` | No failing tests; report environment-bound skips | Exit code `0`; no failing tests. Four PostgreSQL RLS tests were explicitly skipped because `TEST_POSTGRES_APP_URL` is unset. Pytest emitted existing SQLAlchemy/Starlette deprecation and ORM collection warnings. | **Pass with 4 skips** |
| Focused multi-milestone integrations | Named three-business fixtures and custom profile | `.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp='.pytest-tmp-milestone-h-focused' -v tests/integration/test_milestone_b_business_context.py tests/integration/test_milestone_c_dynamic_audit.py tests/integration/test_milestone_d_dynamic_fact_vault.py tests/integration/test_milestone_e_dynamic_truth_sync.py tests/integration/test_p1_milestone_f_e2e.py tests/integration/test_p4_agent_read_and_test_lab.py` | All selected scenarios pass in isolated data | **6 passed**, 20 warnings, 21.17 seconds. | **Pass** |
| Cross-tenant service/API authorization and business-level Agent Read authorization | Synthetic tenants/businesses | Full suite, including `tests/security/test_p1_milestone_f_security.py`, `test_p2_security_and_rls.py`, `test_p3_security_and_rls.py`, `test_p4_security_and_rls.py`, and integration isolation cases | Tenant A cannot access Tenant B data; an Agent credential scoped to one business cannot read another business | Service/API isolation cases completed without failures; Agent Read cross-business denial passed. Four live PostgreSQL RLS checks did not run. | API/service: **Pass**; database RLS: **Blocked** |
| Migration and PostgreSQL RLS | Development DB only | Read-only query to `alembic_version`; full pytest suite | Current head is applied; app-role RLS checks execute against a dedicated test database | Development DB reports `0011_p4_biz_profile_ctx`. No dedicated test DB URL was configured; four PostgreSQL RLS tests skipped. No migration was run. | Schema: **Pass**; RLS: **Blocked** |
| API/database/cache health | Local services | `GET http://127.0.0.1:8000/health`; `GET .../health/ready`; Redis client `PING`; local port/service inspection | API/database/cache respond | API returned `ok` and `ready`; PostgreSQL and Redis ports reachable; Redis `PING=True`. | **Pass** |
| Celery worker, tasks, Beat schedule | Local broker/worker | Import all task modules; inspect local registry, `celery inspect ping`, and `celery inspect registered` | Required tasks registered and worker responds; Beat schedule loads | 20 tasks registered locally, 4 Beat schedule entries; one worker responded and advertised Truth Sync, fact-expiry, and Test Lab tasks. No Celery Beat process was running, so periodic dispatch was not exercised. | Registration/worker: **Pass**; Beat process: **Not running** |
| Ruff and Mypy | Current working tree | `.\.venv\Scripts\python.exe -m ruff check platform tests`; `.\.venv\Scripts\python.exe -m mypy platform` | No lint/type errors | Ruff: `All checks passed!`; Mypy: `Success: no issues found in 104 source files`. | **Pass** |
| Frontend lint, typecheck, production build | Current frontend working tree | In `web/`: `npm run lint`, `npm run typecheck`, `npm run build` | No lint/type/build errors and every route builds | Lint passed with only Next.js `next lint` deprecation notice. Typecheck passed. Build passed; compilation and type validation succeeded, 18/18 static pages generated, all application routes listed. | **Pass** |
| Frontend Vitest | Current frontend working tree | `npm run test -- --run`; retry `npm run test -- --run --root .` | Test files execute and report results | Both attempts failed before test collection: esbuild says `Cannot read directory "../..": Access is denied` and cannot resolve `web/vitest.config.ts`. The explicit-root retry did not change the failure. No frontend test cases ran. | **Blocked** |
| Browser frontend E2E and populated/loading/empty/error UI states | No authenticated browser session; dev DB has no businesses | No browser automation tool/session was available; code/static checks only | Exercise login, switching and every listed frontend route against API data | Not performed. Frontend unit tests also could not start. Existing UI state code and API parameters were inspected in Milestone G, but that is not E2E verification. | **Blocked / not tested** |
| Live external provider success | No business records; external network restricted | No real request sent to OpenAI, Gemini, or Perplexity | Receive a real provider response and verify returned provider/model/usage/citations | Not attempted; no live success is claimed. | **Not tested** |

## Key commands and evidence

The focused command above ran six integration tests and returned `6 passed`. The full backend command exited successfully and named the four skipped tests:

- `tests/security/test_p2_security_and_rls.py::test_phase2_live_postgresql_rls_with_avp_app`
- `tests/security/test_p3_security_and_rls.py::test_phase3_live_postgresql_rls_with_avp_app`
- `tests/security/test_p4_security_and_rls.py::test_phase4_live_postgresql_rls_with_avp_app`
- `tests/tenant_isolation/test_rls_isolation.py::test_postgresql_rls_enforced_for_app_role`

All integration fixtures ran against temporary SQLite databases (`tests/conftest.py`); test profiles and observations were synthetic. The current development PostgreSQL database was queried read-only. No provider secrets or connection-string values were included in output or this report.

## Acceptance criteria assessment

- **Automated backend checks:** executed; no failures observed. Four database RLS tests skipped.
- **Three business contexts plus custom industry:** verified in isolated backend fixtures, not in the persistent development database.
- **Business/tenant access controls:** service/API checks passed; PostgreSQL row-level enforcement remains unverified in this environment.
- **Core Phase 1–4 integration workflows:** existing integration tests passed, using mock or controlled HTTP fixtures where applicable.
- **Mock/live distinction:** mock execution and missing-live-credential failures were exercised. Successful live provider responses remain unverified.
- **Frontend:** lint, typecheck, and production build passed. Vitest startup and authenticated browser E2E remain blocked.
- **Current application data:** no persistent business profiles exist in `ai_visibility_dev`; a real multi-business UI session could not be verified.

Because PostgreSQL RLS, live provider success, and actual browser E2E remain unverified, **Milestone H is not fully accepted as complete**. No production-readiness claim is made. Re-run the blocked checks when an isolated PostgreSQL test URL, permitted provider egress, and authenticated browser automation/session are available. Do not populate `ai_visibility_dev` to work around these limits.

## Milestone H — Final Verification Gap Closure (2026-12-11)

This follow-up investigated the four requested gaps. No product code, database contents, credentials, or tests were changed. Existing uncommitted work was preserved; no commit or push was made.

### Gap 1 — PostgreSQL RLS

The four skipped tests are gated on `TEST_POSTGRES_APP_URL` and use SQLAlchemy sessions to create and commit tenant-scoped records. The tests assert that the connected `current_user` has both `rolsuper = false` and `rolbypassrls = false`; they do not clean up their committed records. Therefore the URL must point to a disposable isolated database, and the login must be a NOBYPASSRLS application role. Existing scripts/migrations provide `avp_app` as a NOBYPASSRLS role and apply/force RLS policies; migrations must be applied to the isolated database before these tests.

Read-only inspection found `ai_visibility_dev` at revision `0011_p4_biz_profile_ctx`, with roles `avp_app` and `avp_migrator` both NOBYPASSRLS and without superuser/CREATEDB/CREATEROLE privileges. A catalog check found 53 public tables with RLS enabled, all 53 forced, and no enabled table lacking a policy. `ai_visibility_test` is also unsuitable: it is already populated (152 visible tenant rows and 87 users), and the tests commit without cleanup. The database catalog also contains `infusion_audit`; read-only inspection found no `alembic_version` table, zero public base tables, owner `meshkor`, no CREATE privilege for `avp_migrator`, and CONNECT available to `avp_app`. It is not identified as a disposable AVP test database, so it was not migrated or used. A read-only connection as `postgres` failed for lack of usable admin authentication; the available migration role cannot create a database. No test was pointed at or migration run against any existing database.

Exact prerequisite: a DBA/admin must provide or create a **new disposable PostgreSQL database** isolated from development/test data, grant the migration role the needed schema/migration ownership, run migrations through `0011_p4_biz_profile_ctx`, and ensure `avp_app` can connect with NOBYPASSRLS. Configure `TEST_POSTGRES_APP_URL` to that app-role connection string in the test process. `TEST_POSTGRES_APP_URL` is absent from both the process and `.env`; the only other empty database found is owned by another role and is not authorized/identified for AVP test use. The four tests were not run; this gap remains blocked.

### Gap 2 — Vitest/esbuild path denial

Inspected `web/vitest.config.ts`, `web/package.json`, `web/tests/setup.ts`, and the installed tool versions. The config uses Vitest's default config loading, React plugin, jsdom, `./tests/setup.ts`, and an `@` alias rooted at the web directory. Vite 5.4.21's config loader calls esbuild `build()` to bundle the config, using `process.cwd()` as `absWorkingDir`; the config imports `@vitejs/plugin-react`, which brings package resolution into that esbuild step. The exact dependency-resolution probe that attempts the denied parent read was not exposed by esbuild's abbreviated error, so the precise package/path triggering it cannot be established from the available trace. The attempted parent path resolves outside the permitted repository workspace. Setup only imports `@testing-library/jest-dom/vitest`. Installed versions are Node `v22.20.0`, Vitest `2.1.9`, Vite `5.4.21`, and esbuild `0.21.5`. The frontend package has `test: vitest run`; all test files remain present.

Commands and actual results:

- From `web/`, `npm run test -- --run` — startup failed before collection: `Cannot read directory "../..": Access is denied`; esbuild also could not resolve `web/vitest.config.ts`.
- From `web/`, `npm run test -- --run --root .` — same startup failure; explicit test root did not alter config bundling.
- From `web/`, `npm run test -- --pool=forks` — same startup failure before collection; changing the worker pool does not avoid esbuild config loading.

No tests were removed, skipped, or weakened. Vitest 2.1.9's CLI does not expose Vite's later config-loader alternatives; explicit root and fork-pool retries left the same bundled-config failure. A config workaround that bypasses the React plugin could change TSX handling, so it was not used as an unvalidated test workaround. No safe config/execution option available within the current workspace boundary was established. Frontend Vitest remains blocked; zero frontend test cases ran.

### Gap 3 — Authenticated browser E2E

The available tool catalog returned no browser, Playwright, computer-use, or E2E automation tool. The repository's frontend package has no Playwright, Puppeteer, or Selenium dependency, and no browser executable is available on PATH. There is no authenticated browser session or browser fixture. No isolated business records were created, and no UI route or state was represented as E2E-tested. The requested switching, Audit Studio, Share of Answers, Scorecards, Fact Vault, Truth Sync, Agent Read, Test Lab, and populated/loading/empty/error state flows remain unverified in a browser.

Exact prerequisite: provide a dedicated test environment with a reachable API and disposable database, plus an authenticated browser automation runner/session and test credentials. Create the three named businesses and optional custom-industry fixture only inside that isolated environment. No records were added to `ai_visibility_dev` or `ai_visibility_test`.

### Gap 4 — Live AI provider

Credential availability was checked as booleans only; no secret values were read or printed. `GEMINI_API_KEY` is non-empty in the local `.env`; OpenAI and Perplexity keys are empty, and no provider keys are present in the current process environment. This environment has restricted outbound network access. Because permitted provider egress is not available, no request was made and no provider/model response can be reported. Live provider verification remains blocked; the configured Gemini key alone is not evidence of a successful provider call.

### Remaining acceptance status

- PostgreSQL RLS against an isolated database: **Blocked** (admin-created disposable DB and app-role URL required).
- Frontend Vitest: **Blocked** (esbuild config startup cannot access parent path under workspace permissions; no tests collected).
- Authenticated browser E2E: **Blocked** (no automation runner, browser executable, authenticated session, or dedicated test environment).
- Successful live AI provider request: **Blocked** (outbound provider access restricted; no call made).

No blocked item is counted as passed. No production-readiness claim is made. No new development work is authorized by this verification closure.

## Milestone H — Vitest and Browser E2E Preparation (2026-12-11)

### Starting state and safety

At start, branch was `develop/phase4`, HEAD was `c57e5a88f271016e5c8040b5be051180cb88c310`, and the working tree contained the existing uncommitted Milestone B–G frontend/backend changes and reports listed by `git status --short`. Those changes were preserved. No production or test database was accessed or changed during this preparation pass. No secret values were read or printed. No commit or push was made.

### Vitest

- Inspected `web/package.json`, `web/vitest.config.ts`, `web/next.config.ts`, `web/tsconfig.json`, `web/tests/setup.ts`, and all 12 frontend test files. Vitest config imports `@vitejs/plugin-react`, sets jsdom and the existing setup file, and defines the `@` alias. TypeScript uses `jsx: preserve` and the same alias.
- Installed versions: Node `v22.20.0`, npm `11.10.0`, Vitest `2.1.9`, Vite `5.4.21`, esbuild `0.21.5`, Next.js `15.5.29`.
- Reproduction experiment: wrote a temporary `web/vitest.loader-probe.config.mjs` containing only `export default {}`, ran `npm run test -- --run --config vitest.loader-probe.config.mjs`, then removed the temporary file. It failed before collection with the same `Cannot read directory "../..": Access is denied` and could not resolve the temporary config. Thus the project config contents and React plugin are not necessary to reproduce the failure. The exact internal filesystem probe is not shown in esbuild's emitted error/trace; evidence points to the workspace boundary because `../..` from `web/` resolves outside the permitted repository, but the specific internal resolver call remains undetermined.
- The installed Vitest/Vite versions expose no supported config loader option that bypasses Vite 5's esbuild config bundling. Changing React JSX handling or test discovery would alter test behavior/coverage, so neither was attempted. No dependency changes were made.
- Exact required command: from `web/`, `npm run test -- --run` — exit code **1**, failed during config startup with the same parent path denial. **0 files collected; 0 passed, 0 failed, 0 skipped.** No existing tests were changed.
- Status: **Blocked** by workspace filesystem access; no frontend test suite execution is claimed.

### Browser E2E

- Architecture inspection found Next.js `15.5.29` App Router. Existing routes are `/` (Overview), `/businesses/[businessId]` (business audit workspace/Audit Studio), `/share-of-answers`, `/scorecards`, `/technical`, `/businesses/[businessId]/facts`, `/businesses/[businessId]/truth-monitoring`, `/agent-access`, `/test-lab`, and `/costs`.
- Authentication is cookie-based (`avp_session`) with `credentials: "include"` in the API client. `/login` requests `/api/auth/login`; OIDC mode redirects to the configured identity provider, while the explicitly labeled local development adapter invokes the callback with a fixed local code. There is no username/password form and no invalid-password flow to test. The local adapter is allowed only when OIDC is disabled and app environment is development/test. Tenant switching is available in `DashboardShell`; business switching is page-specific via business selectors. Protected page content is gated in the client shell rather than server middleware.
- Tool availability: neither `@playwright/test`, Playwright, Puppeteer, nor Selenium is installed. Chrome and Edge executables are present. `npm ls @playwright/test playwright playwright-core --depth=1` reports no installed runner.
- Compatibility check: Node `v22.20.0` and npm `11.10.0` meet current Playwright package requirements; the smallest suitable runner addition is `@playwright/test@1.65.2`, plus a `playwright.config.ts`, an `e2e/` setup/spec, and a `test:e2e` script. Playwright's official installation guide documents installing the test runner as a development dependency, and the current package metadata lists Node 20+ support. [Playwright installation](https://playwright.dev/docs/intro) [@playwright/test package](https://www.npmjs.com/package/@playwright/test)
- Attempted `npm install --save-dev @playwright/test@1.65.2 --ignore-scripts` from `web/`. It stalled without output and was manually interrupted; `package.json`, `package-lock.json`, and `node_modules` remain unchanged. No browser binaries or global configuration were installed or changed.
- Suite implementation/execution: **none**. No runnable Playwright suite was added because the runner could not be installed in this environment. No browser E2E test ran. Reproducible suite preparation remains blocked on package-registry access or an approved environment with the runner installed.
- Safe suite design for that environment: require explicit `E2E_BASE_URL`, `E2E_API_BASE_URL`, an `E2E_DATABASE_NAME` matching an AVP-owned disposable test naming convention, and explicit opt-in for database mutation; reject `ai_visibility_dev`, `ai_visibility_test`, and `infusion_audit`; require API `/health` to report `environment=test` and `/health/ready` to succeed before fixture setup. Test authentication only through a dedicated test-mode API/local adapter or authorized OIDC test IdP. Seed Theobroma (bakery), ABC School (education), Buckeye Comfort HVAC (HVAC), and a custom-industry business only in that disposable environment. This runner-side name check is a guard, not proof of the API's actual database target; the environment owner must configure and attest the API's database URL.
- Planned route coverage: the ten routes listed above. Planned cases include unauthenticated redirect/sign-in-required behavior, supported local test login/logout, profile-specific selection and switching, stale-response behavior, empty/populated/error display, and clear mock/live status. Invalid username/password and external OIDC success cannot be exercised without an identity provider and supported credentials. These are plans only, not implemented or passed tests.

### Regression checks and remaining blockers

No application or test source code changed, so previously passing backend, lint, typecheck, and build checks were not rerun. The required Vitest command was rerun and remains blocked as recorded above. Backend regression counts remain the prior reported **73 passed, 4 skipped**; focused integrations remain **6 passed**. The four PostgreSQL RLS checks, authenticated browser E2E, and live provider success remain blocked by their previously documented prerequisites. Milestone H is **not accepted as complete**; no production-readiness claim is made. Milestone I was not started.
