# Milestone D — Phase 2 Static Data & Context Audit

Date: 2026-12-10
Branch: `develop/phase4` (`c57e5a8`)

## Findings

| # | File & Line | Finding | Classification | Required Fix |
|---|---|---|---|---|
| 1 | `platform/core/facts/vault.py:18-27, 96, 190` | `VALID_FACT_CATEGORIES` restricts facts to 6 hardcoded categories (`identity`, `contact`, `location`, `products_services`, `policies`, `additional`) | **E / Restrictive** | Support standard categories (`identity`, `location`, `contact`, `products`, `services`, `products_services`, `opening_hours`, `pricing`, `service_areas`, `policies`, `credentials`, `additional`) plus validated custom category slugs (`^[a-z][a-z0-9_]{1,63}$`) |
| 2 | `platform/api/routers/v1_facts_vault.py:55, 73` | `FactCreateRequest` and `FactUpdateRequest` use `Literal[...]` locking out `products`, `services`, `opening_hours`, `pricing`, `service_areas`, `credentials`, and custom categories | **E / Restrictive** | Replace `Literal[...]` with validated `str` (`min_length=2, max_length=64`) using `normalize_fact_category()` |
| 3 | `platform/core/facts/ai_intelligence.py:34, 208, 396` | `ExtractedFactCandidate` uses 6-value `Literal`; `extract_facts_assisted` does not pass `BusinessContext` (`name`, `trade_category`, `location`, `products`, `services`) to AI prompt; `compare_vault_and_generate_findings` ignores business profile offerings | **A / Gap** | Load `BusinessContext` in `extract_facts_assisted` & `compare_vault_and_generate_findings`; support all dynamic categories |
| 4 | `web/app/businesses/[id]/evidence/page.tsx:177, 190` | Hardcoded HVAC placeholder `"Ohio HVAC License"` and `"https://example.com/license"` | **A / F** | Replace with industry-neutral placeholders |
| 5 | `web/app/businesses/[id]/facts/page.tsx:15, 222` | Restricted 6-category dropdown and Dayton `(937) 555-0142` phone placeholder | **A / E** | Expand category list + custom category input + neutral placeholder |
| 6 | `platform/core/facts/{vault,verification,changes}.py` & `evidence/service.py` | Fact lifecycle (`draft`→`pending_verification`→`verified`/`rejected`/`needs_review`/`expired`/`disputed`), immutable `FactVersion`, SHA-256 evidence storage, RBAC, and PostgreSQL RLS | **D (Verified Real)** | Already real and DB-backed; preserve and test across 3 businesses |
