# Milestone B Implementation Report — Business Profile & Context Engine

Date: 2026-12-10
Branch: `develop/phase4` (`c57e5a8`)

## 1. Root Cause Summary
1. `web/app/businesses/page.tsx` defaulted new business creation to `tradeCategory="hvac"`, `city="Dayton"`, `stateCode="OH"`, and restricted the `<select>` to only `HVAC` and `Plumbing`.
2. `platform/core/audits/panels.py` silently substituted `business.city or "Dayton"`, `business.state or "OH"`, and caught `FileNotFoundError` from `load_trade_template()` to silently fall back to `load_trade_template("hvac")`.

## 2. Files Created & Modified
- **Created:**
  - `platform/core/entities/context.py` (`BusinessContext`, `build_business_context`, `load_business_context`)
  - `migrations/versions/0011_p4_business_profile_context.py` (adds `country`, `branches`, `products`, `services`, `target_audience`, `service_areas`, `profile_version` to `businesses`)
  - `tests/integration/test_milestone_b_business_context.py`
  - `web/tests/milestone_b_businesses.test.tsx`
  - `MILESTONE_B_DATABASE_BASELINE.md`
  - `MILESTONE_B_IMPLEMENTATION_REPORT.md`
- **Modified:**
  - `platform/core/entities/models.py`, `platform/core/entities/service.py`, `platform/api/schemas.py`, `platform/api/routers/businesses.py` (profile fields, `profile_version` increment on update, Agent Read cache invalidation)
  - `platform/core/audits/panels.py` (removed `"Dayton"`, `"OH"`, and `"hvac"` fallbacks; added `_generate_dynamic_industry_prompts(ctx)`)
  - `web/app/businesses/page.tsx`, `web/types/api.ts` (removed HVAC/Dayton/OH defaults, added multi-industry + custom industry + international location + branches/products/services/target_audience/service_areas + full profile editing)
  - `PROJECT_HANDOFF_SUMMARY.md`

## 3. Existing Development Records Corrected (`ai_visibility_dev`)
- `Theobroma` (`71645f62-a650-41c1-8d32-20fb426cffd8`): updated via `update_business()` to `trade_category='bakery'`, `city='Pune'`, `state='Maharashtra'`, `country='India'`, `products=['Brownies', 'Cakes', 'Pastries', 'Cookies']`, `services=['Bakery Cafe', 'Custom Cakes', 'Online Delivery']`, `profile_version=2`.
- `ABC School` (`e03c6450-9070-4391-a919-0e141e591419`): updated via `update_business()` to `trade_category='education'`, `city='Pune'`, `state='Maharashtra'`, `country='India'`, `services=['K-12 Education', 'Admissions', 'Academic Programs']`, `profile_version=2`.
- All historical audits, observations, and frozen prompt panels remain preserved untouched.

## 4. Verification Results
- `alembic current`: `0011_p4_biz_profile_ctx (head)` on both `ai_visibility_dev` and `ai_visibility_test`.
- Backend `pytest -v` (with `TEST_POSTGRES_APP_URL`): **74 passed, 0 failed**.
- `ruff check platform tests`: **PASSED**.
- `mypy platform`: **PASSED** (`104` source files).
- Frontend (`web/`): `npm run lint`, `npm run typecheck`, `npm run test` (**9 files, 19 tests passed**), `npm run build` — verify latest status below.

## 5. Remaining Limitations (Addressed in Milestones C–G)
- `claim_extractor.py` still uses `_KNOWN_SERVICES` HVAC list and HVAC-biased competitor suffixes (Milestone C).
- `share_of_answers.py` still mixes `mock` and `live` audit runs when computing Share-of-Answers (Milestone C).
- `web/app/integrations/page.tsx` still pre-fills HVAC sample CSV/queries (Milestone C / G).
