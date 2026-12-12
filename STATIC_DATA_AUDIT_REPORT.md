# Static Data & Business-Context Audit Report (Milestone A)

Date: 2026-12-10
Branch: `develop/phase4` (`c57e5a8`)
Scope: Phases 0–4 (Backend, Database, CLI, Fixtures, and Next.js Frontend)

---

## 1. Executive Summary of Root Causes

Inspection of the codebase and live `ai_visibility_dev` database revealed **why** businesses like `Theobroma` (Pune, Maharashtra) and `ABC School` (Pune) exhibited `hvac` trade classification, `OH` state, HVAC prompts, and `40/240` Share-of-Answers numbers:

1. **Hardcoded UI Form Defaults & Restricted Trade Dropdown (`web/app/businesses/page.tsx`):**
   - `tradeCategory` defaults to `"hvac"`, `city` defaults to `"Dayton"`, `stateCode` defaults to `"OH"`, and the trade `<select>` only offers `HVAC` and `Plumbing`.
   - As a result, `ai_visibility_dev` currently stores `Theobroma` with `trade_category='hvac'` and `ABC School` with `trade_category='hvac'`, `state='OH'`.
2. **Silent Backend Fallbacks to HVAC & Dayton, OH (`platform/core/audits/panels.py`):**
   - Lines 70–71 silently substitute `business.city or "Dayton"` and `business.state or "OH"`.
   - Lines 75–78 catch `FileNotFoundError` from `load_trade_template(trade)` and **silently fall back to `load_trade_template("hvac")`**, generating HVAC prompts for any non-HVAC/non-plumbing business.
3. **HVAC/Plumbing-Only Claim Extraction & Technical Keywords (`claim_extractor.py`, `technical_auditor.py`):**
   - `_KNOWN_SERVICES` and `_COMPETITOR_CANDIDATE` in `claim_extractor.py` only recognize HVAC/plumbing services and suffixes (`HVAC|Heating|Cooling|...`).
   - `IMPORTANT_PAGE_KEYWORDS` in `technical_auditor.py` includes `"hvac"` and `"plumbing"` globally.
4. **Share-of-Answers `5.0% / 0.0% / 40/240 / 100 failed / 100 not_configured`:**
   - **Classification D (Database-derived real data), NOT hardcoded:** In `ai_visibility_dev`, `Theobroma` has 2 completed `mock` audits (`20 + 20 = 40` probes) and 1 failed `live` audit (`200` probes: `100 failed`, `100 not_configured`), totaling `240` observations (`40/240`).
   - **Root-cause gap:** `compute_and_store_share_of_answers()` mixes `mock` audit observations with `live` observations in the same metric without filtering/separating `execution_mode`, and persists `0/0` reports instead of returning an explicit empty-observation state.
5. **Hardcoded HVAC Samples in Frontend Form State (`web/app/integrations/page.tsx`):**
   - Pre-populates `queryInput`, `excludingRegex`, and `csvText` with HVAC/furnace/Dayton sample data on page load.

---

## 2. Detailed Findings Table

| # | File & Line | Phase / Feature | Current Behaviour | Data Source | Class | Risk | Required Correction |
|---|---|---|---|---|---|---|---|
| 1 | `web/app/businesses/page.tsx:17-20, 124-125` | P0 Businesses UI | Defaults `tradeCategory="hvac"`, `city="Dayton"`, `stateCode="OH"`; `<select>` only has HVAC & Plumbing | Hardcoded React state & `<option>` list | **A** | **HIGH** | Empty initial city/state, support multi-industry categories (`bakery`, `education`, `restaurant`, `healthcare`, `legal`, `retail`, `hvac`, `plumbing`, custom) + rich business profile fields |
| 2 | `platform/core/audits/panels.py:70-78` | P1-04 Prompt Panel Builder | Falls back to `"Dayton"`, `"OH"` if missing, and silently falls back to `hvac_v1.json` for unknown trades | Hardcoded string fallback & `hvac_v1.json` | **A** | **CRITICAL** | Remove `"Dayton"`/`"OH"`/`"hvac"` fallbacks; require or dynamically generate industry- & location-aware prompts using business profile (`name`, `trade_category`, `city`, `state`, `services`, `products`) |
| 3 | `platform/core/audits/claim_extractor.py:32-52` | P1-06 Claim Extractor | `_KNOWN_SERVICES` has 12 HVAC/plumbing terms; `_COMPETITOR_CANDIDATE` only matches HVAC/plumbing suffixes | Hardcoded tuple & regex | **A** | **HIGH** | Match business-profile services/products dynamically and generalize competitor extraction across industries |
| 4 | `platform/core/audits/technical_auditor.py:32` | P1-08 Technical Auditor | `IMPORTANT_PAGE_KEYWORDS` includes `"hvac"`, `"plumbing"` for every business | Hardcoded tuple | **A** | **LOW** | Keep generic page keywords (`faq`, `service`, `pricing`, `about`, `contact`, `menu`, `admissions`, `products`) and append business-specific keywords |
| 5 | `web/app/integrations/page.tsx:23-26, 38-43` | P1-02 / P1-03 Integrations UI | Pre-fills `queryInput`, `excludingRegex`, and `csvText` with HVAC/furnace CSV & queries | Hardcoded frontend constants | **A / F** | **MEDIUM** | Start inputs empty (or derive `excludingRegex` from selected business name), move sample CSV to an explicit "Insert Example Format" button |
| 6 | `platform/core/audits/share_of_answers.py:109-168` | P1-09 Share-of-Answers | Aggregates all `AuditRun`s (mixing `mock` and `live`) and stores reports even when `eligible_observations == 0` | PostgreSQL `ai_observations` + `audit_runs` | **D** | **HIGH** | Filter/distinguish `live` vs `mock` execution mode; show explicit empty-state message when `eligible_observations == 0` |
| 7 | `web/app/share-of-answers/page.tsx:122-169` | P1-09 SoA Dashboard | Shows `N/A (0/0)` or mixed mock+live counts; no `execution_mode` or `reporting_period` filter | API `/v1/share-of-answers` | **D** | **MEDIUM** | Add reporting-period / mode filter and display `"No AI observations available for this business and reporting period. Run AI probes to generate data."` when empty |
| 8 | `platform/cli/pilot_audit.py:266-267, 411-412` | P0 CLI Pilot Audit | Defaults `--city Dayton --state OH` | Hardcoded CLI defaults | **E** | **LOW** | Require `--city` and `--state` or default to `None` with explicit prompt rendering |
| 9 | `web/app/businesses/[id]/page.tsx:22` | P1-04 Audit Studio UI | Defaults `reportingPeriod` to `"2026-12"` | Hardcoded string | **E** | **LOW** | Default to current `YYYY-MM` dynamically (`new Date().toISOString().slice(0, 7)`) |
| 10 | `platform/core/audits/scheduler.py:177-193` | P1-05 Mock Probe Mode | `_mock_provider_response` returns deterministic mock string when `execution_mode="mock"` | Explicit mock mode | **C** | **LOW** | Already gated behind `execution_mode="mock"`; label clearly in UI/SoA and never mix into live metrics |
| 11 | `platform/core/integrations/gsc.py:132-153` | P1-01 GSC Mock Mode | `connect_gsc_mock` creates `mock_connected` connection when explicitly requested | Explicit mock mode | **C** | **LOW** | Keep isolated behind explicit `mode="mock"` and clear UI badge |
| 12 | `platform/core/agent_layer/test_lab.py:312-317` | P4 Test Lab Mock Mode | `_run_mock_agent` runs only when `execution_mode="mock"` | Explicit mock mode | **C** | **LOW** | Already labeled `cost_basis="mock"`; preserve strict separation from `live` |
| 13 | `ai_visibility_dev` DB (`businesses`, `prompt_panels`) | Local Dev Data | `Theobroma` & `ABC School` have `trade_category='hvac'`, `ABC School` has `state='OH'`, and panels have `trade_category='hvac'` | Previously created dev rows | **B** | **HIGH** | In Milestone B/C, update business profiles (`Theobroma` -> `bakery`, `ABC School` -> `education`, `Pune, Maharashtra`) while preserving frozen panels/history |

### Classification Legend
- **A:** Hardcoded production data / silent fallback
- **B:** Seeded / existing dev database records
- **C:** Explicit mocked mode (must stay isolated from live metrics)
- **D:** Database-derived real data
- **E:** Static but valid configuration
- **F:** Empty-state or instructional examples

---

## 3. Recommended Next Step (Milestone B)
Proceed to **Milestone B: Business Profile and Context Engine**:
1. Extend `Business` model (via forward Alembic migration `0011`) with rich profile fields (`country`, `branches`, `products`, `services`, `target_audience`, `service_areas`, `profile_version`) and clean `update_business` propagation/cache invalidation.
2. Correct the existing `Theobroma` (`bakery`, `Pune`, `Maharashtra`) and `ABC School` (`education`, `Pune`, `Maharashtra`) business rows in `ai_visibility_dev` while preserving all historical audits and frozen panels.
