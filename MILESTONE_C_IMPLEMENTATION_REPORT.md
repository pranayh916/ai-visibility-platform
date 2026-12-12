# Milestone C Implementation Report — Phase 1 Dynamic Audit Engine

Date: 2026-12-10
Branch: `develop/phase4` (`c57e5a8`)

## 1. Files Created & Modified
- **Created:**
  - `tests/integration/test_milestone_c_dynamic_audit.py`
  - `web/tests/milestone_c_dynamic_soa.test.tsx`
  - `MILESTONE_C_IMPLEMENTATION_REPORT.md`
- **Modified:**
  - `platform/core/audits/claim_extractor.py` — replaced global HVAC/plumbing-only assumptions with business-context-aware extraction (`services`, `products`, `industry` from `BusinessContext`), generalized RE2 competitor matching across industries + list items, and added multi-currency/generic commercial & factual cues.
  - `platform/core/audits/technical_auditor.py` — removed `"hvac"` and `"plumbing"` from `IMPORTANT_PAGE_KEYWORDS`, dynamically loaded business `trade_category`, `services`, and `products` keywords from `BusinessContext`.
  - `platform/core/audits/share_of_answers.py` — separated `execution_mode` (`live` default vs explicit `mock`), added `provider` filtering, and tagged `methodology` with `[MODE: LIVE]` / `[MODE: MOCK]`.
  - `platform/api/routers/v1_technical_soa.py` — added `execution_mode` and `provider` parameters to `POST /v1/share-of-answers` and `execution_mode` filter to `GET /v1/share-of-answers`.
  - `web/app/share-of-answers/page.tsx`, `web/lib/api.ts`, `web/types/api.ts` — added `Execution Mode` (`Live Observations Only` vs `Mock Testing View`), `AI Provider`, and `Reporting Period` controls, visible `MOCK TESTING VIEW` banner, and explicit empty-state message (`"No live AI observations are available for this business and reporting period. Run a live audit to generate this report."`).
  - `web/app/integrations/page.tsx` — removed pre-filled HVAC queries, furnace CSV, and HVAC excludingRegex; added explicit `"Insert CSV Format Example"` button.
  - `PROJECT_HANDOFF_SUMMARY.md`

## 2. Static Values Removed & Dynamic Sources
- Removed global `"hvac"`/`"plumbing"` keyword bias in `technical_auditor.py` and `claim_extractor.py` -> replaced with `BusinessContext` (`trade_category`, `services`, `products`).
- Removed mixed `mock` + `live` aggregation in `share_of_answers.py` -> defaults to `execution_mode="live"`.
- Removed pre-filled HVAC/furnace inputs in `web/app/integrations/page.tsx`.

## 3. Verification Results
- Backend `pytest -v` (with `TEST_POSTGRES_APP_URL`): **75 passed, 0 failed** (includes `test_milestone_c_three_industries_claims_technical_and_soa_mode_separation` and all live PostgreSQL 18 RLS tests).
- `ruff check platform tests`: **PASSED**.
- `mypy platform`: **PASSED** (`104` source files).
- Frontend (`web/`): `npm run lint` (**PASSED**), `npm run typecheck` (**PASSED**), `npm run test` (**10 files, 21 tests passed**), `npm run build` (**PASSED**).

## 4. Remaining Limitations
- Live external AI provider calls (OpenAI, Gemini, Perplexity) were not executed in automated tests (`MockTransport` and mock mode used; no live provider credits consumed).
- Remaining Milestones D–H (Fact Vault dynamic polish, Truth Sync polish, Agent Read/Test Lab polish, remaining frontend pages, full 3-business E2E report) remain to be completed next.
