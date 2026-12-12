# Milestone E Implementation Report — Phase 3 Dynamic Truth Sync and Drift Detection

Generated: 2026-12-10T18:15:00+05:30

## 1. Root Cause Summary
Phase 3 (`platform/core/truth_sync/` and Phase 3 frontend pages) previously had three static/regional limitations identified in `MILESTONE_E_STATIC_DATA_AUDIT.md`:
1. `ai_truth_check.py` used a US-only 10-digit phone regex and hardcoded `business_hours` / `emergency_service` `"24/7"` + `"primary_phone"` lookups without loading `BusinessContext` or supporting international phone formats / email checks.
2. `scoring.py` only weighted the 6 legacy fact categories (`contact`, `location`, `identity`, `products_services`, `policies`, `additional`), omitting Milestone D categories (`opening_hours`, `pricing`, `products`, `services`, `service_areas`, `credentials`).
3. `monitoring.py` did not enrich snapshot evidence metadata with `BusinessContext`, and `web/app/businesses/[id]/truth-sources/page.tsx` used `placeholder="https://example.com"`.

## 2. Files Changed
1. `MILESTONE_E_STATIC_DATA_AUDIT.md` (new): Step 1 audit of Phase 3 backend and frontend files.
2. `platform/core/truth_sync/scoring.py`:
   - Expanded `CUSTOMER_FACING_KEYS` (`opening_hours`, `school_hours`, `store_hours`, `address`, `phone`, `email`) and added `CUSTOMER_FACING_CATEGORIES` (`contact`, `location`, `opening_hours`, `pricing`).
   - Expanded `CATEGORY_IMPORTANCE` to cover all 12 standard categories (`contact`, `location`, `identity`, `opening_hours`, `pricing`, `products`, `services`, `products_services`, `service_areas`, `credentials`, `policies`, `additional`).
3. `platform/core/truth_sync/ai_truth_check.py`:
   - Loaded `BusinessContext` via `load_business_context()` and included `biz_ctx.name` in source references.
   - Replaced US-only `PHONE_RE` with an international + US phone pattern and `_phones_conflict()` supporting E.164 / multi-segment numbers (`+91-20-...`, `(937) 555-0100`, etc.).
   - Dynamically resolved verified operating hours (`opening_hours`, `business_hours`, `school_hours`, `store_hours`, `emergency_service`), phone facts (`primary_phone`, `phone`, or `contact` phone keys), and email facts (`primary_email`, `email`, or `contact` email keys), adding email mismatch drift detection.
4. `platform/core/truth_sync/monitoring.py`:
   - Loaded `BusinessContext` in `check_truth_source()` and recorded `business_name`, `trade_category`, and `country` in snapshot `EvidenceRecord.metadata_json` while preserving verified `Fact` records and never treating failed fetches (`failed_fetch`, `blocked_ssrf`) as `missing_info` drift.
5. `web/app/businesses/[id]/truth-sources/page.tsx`:
   - Replaced `placeholder="https://example.com"` with `placeholder="https://your-business-domain"`.
6. `tests/integration/test_milestone_e_dynamic_truth_sync.py` (new):
   - Tests 3 distinct businesses (`Theobroma` bakery in Pune, `ABC School` education in Pune, `Buckeye Comfort HVAC` in Dayton), verifying HTTP 503 `failed_fetch` does not create `missing_info` drift, `value_drift` detection preserves verified facts until human reconciliation, international phone (`+91-20-...`) + email AI answer drift detection, and cross-tenant isolation.
7. `web/tests/milestone_e_dynamic_truth_sync.test.tsx` (new):
   - Verifies industry-neutral URL placeholder and live Truth Sources rendering.

## 3. Verification Results
- **Backend `pytest -v`** (with `TEST_POSTGRES_APP_URL` set for live PostgreSQL RLS): **77 passed, 0 failed**
- **`ruff check platform tests`**: **PASSED**
- **`mypy platform`**: **PASSED** (`104` source files)
- **Celery Beat & Tasks check**: Verified `beat_schedule` includes `'daily-fact-expiration-check'` and `'dispatch-due-truth-monitoring'`, and all `fact_tasks` / `truth_sync_tasks` are registered on `celery_app`.
- **Frontend `npm run lint`**: **PASSED**
- **Frontend `npm run typecheck`**: **PASSED**
- **Frontend `npm run test`**: **12 test files passed, 24 tests passed**

## 4. Remaining Limitations
- `run_ai_answer_truth_check` uses deterministic regex/keyword extraction on `ExtractedClaim` records; live LLM-backed semantic contradiction checks require live provider credentials.
- Stopped before **Milestone F (Phase 4 Dynamic Agent Read & Test Lab)** pending user approval.
