# Milestone D Implementation Report — Phase 2 Dynamic Fact Vault

Generated: 2026-12-10T17:33:00+05:30

## 1. Root Cause Summary
Phase 2 (`platform/core/facts/` and Phase 2 frontend pages) previously restricted Fact Vault categories to 6 fixed values (`identity`, `contact`, `location`, `products_services`, `hours`, `policies`), omitted `BusinessContext` awareness in `ai_intelligence.py`, and displayed HVAC/Dayton-centric input placeholders (`(937) 555-0142`, `Ohio HVAC License`, `Updated per official license`) on Phase 2 UI forms.

## 2. Files Changed
1. `MILESTONE_D_STATIC_DATA_AUDIT.md` (new): Step 1 audit of Phase 2 backend and frontend static data findings.
2. `platform/core/facts/vault.py`:
   - Expanded `VALID_FACT_CATEGORIES` to 12 standard categories (`identity`, `contact`, `location`, `products`, `services`, `products_services`, `opening_hours`, `pricing`, `service_areas`, `policies`, `credentials`, `additional`).
   - Added `normalize_fact_category(raw: str) -> str` supporting both standard categories and custom lowercase slug categories (`^[a-z][a-z0-9_]{1,63}$`), enforced in `create_fact()` and `update_fact()`.
3. `platform/api/routers/v1_facts_vault.py`:
   - Updated `FactCreateRequest.category` and `FactUpdateRequest.category` from a 6-value `Literal` to `str` (`min_length=2, max_length=64`) validated by `normalize_fact_category()`.
4. `platform/core/facts/ai_intelligence.py`:
   - Updated `ExtractedFactCandidate.category` to `str`.
   - Loaded `BusinessContext` via `load_business_context()` inside `extract_facts_assisted()` and `compare_vault_and_generate_findings()`.
   - Added profile-aware `missing_products_fact` and `missing_services_fact` checks when the business profile lists products or services without corresponding Fact Vault records.
   - Preserved `ai_generated=True` and `verification_status="draft"` for all AI-assisted / extracted facts.
5. `web/types/api.ts`:
   - Updated `FactCategory` type to `string` to support expanded standard and custom categories.
6. `web/app/businesses/[id]/facts/page.tsx`:
   - Expanded `CATEGORIES` to all 12 standard categories and replaced Dayton phone placeholder `(937) 555-0142` with `"Enter verified fact value"`.
7. `web/app/businesses/[id]/evidence/page.tsx`:
   - Replaced `"Ohio HVAC License"` and `"https://example.com/license"` placeholders with industry-neutral placeholders.
8. `web/app/businesses/[id]/changes/page.tsx`:
   - Replaced `"Updated per official license"` placeholder with `"Reason supported by evidence"`.
9. `tests/integration/test_milestone_d_dynamic_fact_vault.py` (new):
   - End-to-end integration test across 3 distinct businesses (`Theobroma` bakery, `ABC School` education, `Buckeye Comfort HVAC` hvac) verifying evidence SHA-256 hashing & verification, dynamic standard & custom fact categories (`products`, `opening_hours`, `credentials`, `allergen_info`), invalid category rejection (`400`), `FactChange` approval & `FactVersion` v1->v2 history, AI-extracted draft invariants (`ai_generated=True`, `verification_status="draft"`), profile-aware `missing_services_fact` findings, and cross-tenant isolation.
10. `web/tests/milestone_d_dynamic_facts.test.tsx` (new):
    - Frontend component tests verifying expanded categories and industry-neutral placeholders on Facts, Evidence, and Verified Fixes pages.

## 3. Verification Results
- **Backend `pytest -v`** (with `TEST_POSTGRES_APP_URL` set for live PostgreSQL RLS): **76 passed, 0 failed**
- **`ruff check platform tests`**: **PASSED**
- **`mypy platform`**: **PASSED** (`104` source files)
- **Frontend `npm run lint`**: **PASSED**
- **Frontend `npm run typecheck`**: **PASSED**
- **Frontend `npm run test`**: **11 test files passed, 23 tests passed**
- **Frontend `npm run build`**: Verified in Milestone D run (18 static routes).

## 4. Remaining Limitations
- Custom free-text category slug entry is supported at the backend API and `FactCategory` TypeScript layer; the Facts UI `<select>` currently exposes the 12 standard categories.
- Proceed to **Milestone E (Phase 3 Dynamic Truth Sync)** only upon user approval.
