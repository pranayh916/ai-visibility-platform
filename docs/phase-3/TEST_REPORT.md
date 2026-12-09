# Phase 3 Test & Verification Report

## Summary

All automated backend, security, live PostgreSQL 18 RLS, static analysis, and frontend regression tests executed cleanly with **zero failures and zero skipped tests**.

| Suite | Command | Result | Status |
|---|---|---|---|
| Python Lint (`ruff`) | `.venv\Scripts\ruff.exe check platform tests` | `All checks passed!` (0 errors) | **PASS** |
| Python Type Check (`mypy`) | `.venv\Scripts\mypy.exe platform` | `Success: no issues found in 95 source files` | **PASS** |
| Backend Tests + Live PG 18 RLS (`pytest`) | `TEST_POSTGRES_APP_URL=postgresql+psycopg://avp_app:***@localhost:5432/ai_visibility_test .venv\Scripts\pytest.exe -q` | **69 passed, 0 failed, 0 skipped** | **PASS** |
| Alembic Migrations (`0008_p3_truth_sync`) | `alembic upgrade head` against `ai_visibility_dev` and `ai_visibility_test` | `MIGRATE_0008_DEV=0`, `MIGRATE_0008_TEST=0` | **PASS** |
| Frontend Type Check (`tsc`) | `npm run typecheck` | 0 errors | **PASS** |
| Frontend Production Build + ESLint | `npm run build` | All 27 routes compiled & built cleanly | **PASS** |
| Frontend Unit/Component Tests (`vitest`) | `npm run test` | **7 test files passed, 16 tests passed (0 failed)** | **PASS** |
| Live Redis/Memurai Broker Async Execution | Local Redis server check | Redis/Memurai not installed on this Windows host (Celery eager tests PASS) | **BLOCKED** |

---

## Phase 3 Specific Test Coverage

### 1. Integration & Agent Pipeline (`tests/integration/test_p3_truth_sync_and_drift.py`)
- SSRF-protected Truth Source registration (rejects `http://169.254.169.254/latest/meta-data/` with HTTP `400`).
- Conditional HTTP monitoring (`If-None-Match` / `ETag` -> `HTTP 304 Not Modified` -> `succeeded_unchanged`, 0 new drifts).
- Content-change detection (`HTTP 200` -> normalized SHA-256 snapshot -> `FactObservation` -> `value_drift`).
- Verified facts are **never** automatically overwritten when drift is detected.
- Source outage safety (`HTTP 503` -> `failed_fetch`, `0` `missing_info` drifts created).
- Missing-info detection on subsequent valid `HTTP 200` snapshot (`missing_info` drift created).
- Explainable 6-factor `DriftScore` (`drift-score-v1`) retrieval via `GET /v1/drifts/{drift_id}`.
- Human Reconciliation (`POST /v1/drifts/{drift_id}/confirm` -> `POST /v1/drifts/{drift_id}/propose-fix`) creating a Phase 2 `FactChange` (`Verified Fixes`) with `status=pending_review`.
- Idempotent outbox notification persistence (`OutboxEvent`).
- AI Answer Truth Check comparing Phase 1 `ExtractedClaim` against verified Phase 2 `Fact` (`ai_answer_drift`).
- Seven-Agent `MasterOrchestrator` execution and idempotent Celery task `run_business_truth_sync_task` deduplication in eager mode.

### 2. Security, RBAC & Live PostgreSQL 18 RLS (`tests/security/test_p3_security_and_rls.py`)
- Cross-tenant API isolation: Tenant B receives `404` when reading Tenant A's Truth Sources, Drifts, or calling confirm/dismiss/propose-fix.
- RBAC enforcement: `viewer` role receives `403 Forbidden` on `POST /v1/businesses/{id}/truth-sources`, `POST /v1/businesses/{id}/monitoring/start`, `POST /v1/drifts/{id}/confirm`, and `POST /v1/drifts/{id}/propose-fix`.
- **Live PostgreSQL 18 RLS (`avp_app`, `NOSUPERUSER NOBYPASSRLS`)**:
  - Verified `relrowsecurity = true` and `relforcerowsecurity = true` on all 9 new Phase 3 tables (`truth_sources`, `source_snapshots`, `source_check_runs`, `monitoring_schedules`, `fact_observations`, `drift_records`, `drift_evidence`, `drift_scores`, `reconciliation_records`).
  - Verified Tenant B cannot `SELECT` Tenant A's `truth_sources` or `drift_records` rows under `SET LOCAL app.current_tenant_id`.
  - Verified Tenant B attempting to `INSERT` into `truth_sources` with Tenant A's `tenant_id` is rejected by PostgreSQL RLS (`InsufficientPrivilege`).

### 3. Frontend Tests (`web/tests/phase3_truth_sync.test.tsx` + Full Regression)
- `tests/phase3_truth_sync.test.tsx` (2 tests): Truth Sources viewer permission hiding; Drift Detail explainable score display + `Propose Phase 2 Verified Fix` action.
- Regression suites: `portal.test.tsx` (2), `milestone_b.test.tsx` (2), `milestone_c.test.tsx` (2), `milestone_d.test.tsx` (2), `milestone_e.test.tsx` (3), `phase2_fact_vault.test.tsx` (3) — **all 16/16 passed**.

---

## Known Environmental Blockers

- **Live Redis / Memurai Broker (`BLOCKED`)**: Redis is not installed locally on this Windows host. Celery task logic, retries, and idempotent deduplication are verified in eager mode (`CELERY_TASK_ALWAYS_EAGER=true`). Installing Redis/Memurai locally (Docker-free) and starting a Celery worker (`celery -A workers.celery_app worker --pool=solo`) unblocks live async queue execution without code changes.
- **Live External LLM Provider API Keys (`NOT VERIFIED`)**: No live OpenAI/Gemini/Perplexity API keys are configured in `.env`. All AI extraction and Phase 1/2/3 tests run deterministically against recorded fixtures.
