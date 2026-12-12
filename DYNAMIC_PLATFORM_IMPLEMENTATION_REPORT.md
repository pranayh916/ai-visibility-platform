# AI Visibility Platform — Implementation Report (Milestones A–G)

Date: 2026-12-11  
Repository branch: `develop/phase4`  
Repository commit: `c57e5a88f271016e5c8040b5be051180cb88c310`

## Purpose and status

This report consolidates the implementation recorded in the Milestone A–G audit and implementation reports. It describes the current uncommitted project tree; it is not a claim that the platform is production-ready. Milestone H verification and its limitations are recorded separately in `DYNAMIC_PLATFORM_VERIFICATION_REPORT.md`.

No implementation code was changed as part of Milestone H. The existing uncommitted Milestone B–G work was preserved. No database profile, verified fact, migration, or production observation was created or modified during verification.

## Architecture and implemented functionality

### Milestone A — Static Data Audit

`STATIC_DATA_AUDIT_REPORT.md` catalogued static business assumptions across backend and frontend code, including regional and HVAC defaults. The later milestones address those findings by sourcing business-specific values from business profiles, facts, audit observations, or explicitly labeled fixtures.

### Milestone B — Business Profile and Context Engine

- Business profiles store industry/category, website, city, state, country, branches, products, services, target audience, service areas, and a profile version.
- `BusinessContext` loads normalized business-specific context for downstream audit and truth workflows. Missing fields remain missing; the audit engine does not silently substitute a sample location or HVAC profile.
- Migration `0011_p4_business_profile_context.py` adds the profile fields. Profile updates increment the profile version.
- The Businesses UI supports predefined universal categories and arbitrary custom-industry entry without an industry default.

### Milestone C — Phase 1 Dynamic Audit Engine

- Prompt panels use the selected business context and retain frozen prompt versions.
- Claim extraction and technical audit keywords incorporate the business's products, services, and industry context.
- Integrations support Google Search Console OAuth/fixture workflows and CSV classification/import.
- Share of Answers filters by explicit live or mock execution mode, provider, and reporting period. Mock metrics are identified separately from live observations.
- Scorecards, PDF exports, public share links, and cost telemetry are based on recorded audit and integration data.

### Milestone D — Phase 2 Fact Vault

- The Fact Vault supports twelve standard categories plus normalized custom category slugs.
- Evidence records include SHA-256 content hashes and verification state. Facts support draft, verification, expiry, version history, and evidence links.
- Human review is required to verify facts. AI-extracted facts remain drafts and are labeled `ai_generated`.
- FactChange proposals have review and apply steps and preserve prior versions.

### Milestone E — Phase 3 Truth Sync and Drift Detection

- Business-scoped truth sources are fetched through an SSRF-safe fetcher with HTML/JSON-LD extraction and conditional HTTP metadata.
- Successful changed snapshots may create drift records; unchanged, failed, and blocked fetches are represented distinctly.
- Drift priorities include category-aware scoring and customer-facing factors. Human reconciliation and verified fact updates are separate operations; source observations do not silently overwrite verified facts.
- International phone and email mismatch checks use business context and verified facts.

### Milestone F — Phase 4 Agent Read and Test Lab

- Agent credentials are issued as one-time plaintext and stored as hashes. Reads enforce tenant/business scope, rate limits, revocation, fact verification/expiry eligibility, and evidence provenance.
- Agent Read includes location/country context and active Truth Sync alerts while keeping observations distinct from verified facts.
- Test Lab questions and expected keys are generated from the selected business's verified facts. Run snapshots are historical; deterministic mock and live execution are distinguished. Missing live credentials fail without a fabricated answer, and a mock provider is rejected for live mode.
- Run evaluation, comparison, regression indicators, and Celery task handling are implemented.

### Milestone G — Frontend Dynamic-Data Audit

- Frontend pages use tenant/business-scoped API data rather than embedded customer records or fixed scores.
- Business profile placeholders and a fixed reporting period were made neutral/blank. Business switching clears dependent data and guards selected pages against stale responses.
- Empty, unavailable, live, mock, sample, and historical states are identified in relevant pages.
- The detailed route-by-route audit and classifications are in `MILESTONE_G_STATIC_DATA_AUDIT.md`.

## Data and execution boundaries

- Development/test fixtures are synthetic and must remain distinguishable from live provider observations and verified facts.
- The backend test suite uses per-test temporary SQLite databases for the integration fixtures. Those tests do not establish that current persistent development data exists.
- During Milestone H, `ai_visibility_dev` was observed at `0011_p4_biz_profile_ctx` with zero business rows through both the application and migration database connections. Older Milestone B documentation records business profiles in that database at an earlier time; those records were absent at this verification date. No replacement profiles were inserted.

## Source reports

See `STATIC_DATA_AUDIT_REPORT.md` and `MILESTONE_B_IMPLEMENTATION_REPORT.md` through `MILESTONE_G_IMPLEMENTATION_REPORT.md` for detailed changes, file lists, and milestone-specific verification.
