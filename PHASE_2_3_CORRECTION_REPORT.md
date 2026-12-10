# Phase 2 & Phase 3 Correction and Verification Report

Date: 2026-12-09
Branch: `dev/phase1` (`398f1fa`)

## 1. Summary of Corrections Applied

1. **Task A — Database Migrations & Live PostgreSQL RLS (`0007`, `0008`):**
   - Backed up `ai_visibility_dev` and `ai_visibility_test` before migration.
   - Applied Alembic migrations `0007_p2_fact_vault` and `0008_p3_truth_sync` to both `ai_visibility_dev` and `ai_visibility_test` via `MIGRATION_DATABASE_URL` (`avp_migrator`).
   - Verified both databases are at `0008_p3_truth_sync (head)`.
   - Verified all live PostgreSQL RLS tests pass under `avp_app` (`NOBYPASSRLS`).

2. **Task B — Phase 2 Background Scheduling (`platform/workers/tasks/fact_tasks.py`):**
   - Registered `"daily-fact-expiration-check"` (`crontab(hour=2, minute=30)`) in `celery_app.conf.beat_schedule`.
   - Implemented `dispatch_fact_expirations` to iterate active tenants under `set_tenant_rls_context`, check for due non-expired `Fact` or `EvidenceRecord` rows, and dispatch `check_fact_expirations_task.delay(...)` with daily idempotency key `fact-expirations:{tenant_id}:{date}`.

3. **Task C — Phase 3 Automated Truth Monitoring (`platform/workers/tasks/truth_sync_tasks.py`):**
   - Registered `"dispatch-due-truth-monitoring"` (`crontab(minute="*/15")`) in `celery_app.conf.beat_schedule`.
   - Implemented `dispatch_due_truth_monitoring` to query active `MonitoringSchedule` rows with `next_run_at <= now` under tenant RLS, skip businesses with an in-flight `JobRun` (`status in ("queued", "running")`) to prevent duplicate concurrent executions, advance `next_run_at`, and dispatch `run_business_truth_sync_task.delay(...)`.

4. **Task D — Safe Visible HTML Fact Extraction (`platform/core/facts/ai_intelligence.py`, `platform/core/truth_sync/monitoring.py`):**
   - Preserved `_extract_candidates_from_html_jsonld()` as highest-priority extractor.
   - Added `extract_candidates_from_html()` to extract high-signal visible HTML elements (`tel:`, `mailto:`, `<address>`, `<link rel="canonical">`, `<h1>`) while stripping `<script>`/`<style>`/`<noscript>`/`<template>` and ignoring unrelated body prose.
   - Updated `check_truth_source()` to use `extract_candidates_from_html()` and tag `FactObservation.extraction_method` as `"deterministic_jsonld"` or `"deterministic_html"` without overwriting verified `Fact` records.

## 2. Verification Status Breakdown

### Completed and Verified
- Alembic migrations `0007_p2_fact_vault` and `0008_p3_truth_sync` applied on `ai_visibility_dev` and `ai_visibility_test`.
- Live PostgreSQL 18 `avp_app` (`NOBYPASSRLS`) RLS & cross-tenant isolation tests (`test_rls_isolation.py`, `test_p2_security_and_rls.py`, `test_p3_security_and_rls.py`).
- Full backend test suite (`pytest -v` with `TEST_POSTGRES_APP_URL`): **70 passed, 0 failed**.
- Backend static analysis: `ruff check platform tests` (**PASSED**), `mypy platform` (**PASSED**, 95 files).
- Frontend checks (`web/`): `npm run lint` (**PASSED**), `npm run typecheck` (**PASSED**), `npm run test` (**16/16 passed**, mocked APIs), `npm run build` (**PASSED**).
- Live Celery worker + Redis/Memurai + PostgreSQL (`ai_visibility_test`) execution of `dispatch_fact_expirations` and `dispatch_due_truth_monitoring` on isolated queue `live_verify` (**PASSED**).

### Partially Completed
- **Notifications (`platform/core/truth_sync/notifications.py`):** Idempotent `OutboxEvent` persistence is implemented and tested, but external email/Slack/webhook delivery workers are not configured.

### Not Completed
- None within Tasks A–D.

### Not Verified
- Live wall-clock Celery Beat scheduling over 15-minute / 24-hour intervals (dispatcher tasks were verified directly and via live worker, not by waiting 15 minutes for Beat).
- Live crawling of external third-party production websites (SSRF and HTTP/304/HTML/JSON-LD behavior verified using controlled mock fetchers and `httpx.MockTransport`).
- Interactive browser E2E run against a freshly restarted local Celery worker + Beat + Uvicorn + Next.js stack (the pre-existing user worker PID 21248 needs a restart to pick up the new Beat tasks).
