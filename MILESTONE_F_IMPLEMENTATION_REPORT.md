# Milestone F — Dynamic Agent Read Layer and Test Lab

Date: 2026-12-10
Branch: `develop/phase4`
Base commit: `c57e5a8`

## Summary

Milestone F is implemented in the existing uncommitted project tree. All pre-existing Milestone B–E and partial Milestone F edits were preserved. No migration was added or changed, and no work on Milestone G was started.

## Previously Present Work

- Agent Read strict verification/expiry filtering, evidence provenance, missing/unverified reporting, credentials, tenant/business scoping, access logging, revocation, and rate limiting.
- Test Lab configs, immutable expected-fact snapshots, deterministic mock and live execution paths, provider missing-key failure, Celery task, historical comparison, and result evaluation.
- Partial Milestone F changes for BusinessContext location, Truth Sync alerts, cache invalidation hooks, question generation, and comparison regression flag.

These capabilities were inspected in the repository; historical reports were not treated as current verification.

## Changes Completed

- Agent Read responses include BusinessContext `location_display` and `country`, Truth Sync open drift alerts, source references, and observed values without labeling observed values as verified.
- Active alerts include drift in `change_proposed` state. Reconciliation status changes invalidate the Agent Read cache.
- Fact updates invalidate cached Agent Read responses. Cached response lifetimes end no later than the earliest returned fact expiry.
- Test Lab reads all pages of verified facts for generated questions and run snapshots.
- Added `POST /v1/businesses/{business_id}/test-lab/generate-questions` to derive question prompts and expected keys dynamically from verified fact categories and the selected business profile.
- Run comparison includes `regression_detected`.
- A live config using provider `mock` is rejected to prevent mock output being presented as live. Unconfigured real providers keep the existing explicit failed-run path.
- Test Lab UI no longer starts with a phone/address question or expected keys. It requests generated questions, blocks saving an empty suite, presents backend empty-state messaging, and shows execution mode, evaluator, and snapshot count.
- Updated the Phase 4 integration test and frontend test source for the generated-question flow.

## Files Changed for Milestone F

- `platform/core/agent_layer/read_service.py`
- `platform/core/agent_layer/test_lab.py`
- `platform/api/routers/v1_test_lab.py`
- `platform/core/facts/vault.py`
- `platform/core/truth_sync/monitoring.py`
- `platform/core/truth_sync/reconciliation.py`
- `tests/integration/test_p4_agent_read_and_test_lab.py`
- `web/app/test-lab/page.tsx`
- `web/app/test-lab/runs/[id]/page.tsx`
- `web/lib/api.ts`
- `web/types/api.ts`
- `web/tests/phase4_agent_and_lab.test.tsx`
- `MILESTONE_F_STATIC_DATA_AUDIT.md`
- `MILESTONE_F_IMPLEMENTATION_REPORT.md`
- `PROJECT_HANDOFF_SUMMARY.md`

Other modified/untracked files in the worktree belong to the existing Milestones B–E or earlier partial Milestone F changes and were left in place.

## Verification Actually Run

- Full backend: `python -m pytest -p no:cacheprovider --basetemp='.pytest-tmp' -q` — **73 passed, 4 skipped** (77 collected). Four PostgreSQL RLS tests were skipped because `TEST_POSTGRES_APP_URL` was not configured. Existing warning output includes SQLAlchemy deprecation and ORM test-class collection warnings.
- Focused Phase 4 backend integration test after final service changes — passed.
- Ruff: `.venv` Python `-m ruff check platform tests` — passed.
- Mypy: `.venv` Python `-m mypy platform` — passed (104 source files).
- Frontend type check: `npx tsc --noEmit --incremental false` — passed.
- Frontend lint: `npm run lint` — passed (Next.js reports that `next lint` is deprecated).
- Frontend production build: `npm run build` — passed.
- Frontend Vitest — not run successfully. Vitest/esbuild failed during config startup with `Cannot read directory "../..": Access is denied` and could not resolve its config under the workspace sandbox, including when an alternate in-workspace config was tried. The added frontend test source therefore remains unexecuted.

## Mocking and Provider Verification

- The deterministic Test Lab path is mock execution and is labeled as such.
- The integration test exercises the mock path and the missing-credential live failure path.
- No successful request to OpenAI, Gemini, or Perplexity was run; live provider integration remains unverified.
- No fake verified production facts were added. The integration test uses isolated test data.

## Remaining Limits

- Frontend Vitest tests could not execute due to the sandbox path-read restriction above.
- Live PostgreSQL RLS checks were skipped without `TEST_POSTGRES_APP_URL`.
- External provider success paths were not exercised.
- Milestone G remains pending; this work did not inspect or modify its scope.
