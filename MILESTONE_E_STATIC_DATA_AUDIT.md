# Milestone E — Phase 3 Static Data Audit

Generated: 2026-12-10T18:03:00+05:30

## Scope Inspected
- `platform/core/truth_sync/` (`registry.py`, `monitoring.py`, `scoring.py`, `reconciliation.py`, `ai_truth_check.py`, `agents.py`, `notifications.py`, `models.py`)
- `platform/api/routers/v1_truth_sync.py`
- `platform/workers/tasks/truth_sync_tasks.py`
- `web/app/businesses/[id]/truth-sources/page.tsx`, `truth-monitoring/page.tsx`, `monitoring-settings/page.tsx`, `drifts/page.tsx`, `web/app/drifts/[id]/page.tsx`, `web/app/reconciliation/page.tsx`

## Findings

| # | File & Line | Finding | Classification | Required Fix |
|---|---|---|---|---|
| 1 | `platform/core/truth_sync/ai_truth_check.py:17,64-120` | `PHONE_RE` only matches US 10-digit `(XXX) XXX-XXXX` numbers; misses international phone formats (`+91-20-...`). Also hardcodes `emergency_service`/`business_hours` `"24/7"` check without loading `BusinessContext` or checking general `opening_hours` / `location` / `contact` facts. | Static regional & industry assumption | Load `BusinessContext`, support international E.164 / multi-segment phone matching, check `opening_hours` + `business_hours` + `location` (city/address) + `primary_email` dynamically across verified facts. |
| 2 | `platform/core/truth_sync/scoring.py:16-35,59-61` | `CATEGORY_IMPORTANCE` only lists 6 legacy categories (`contact`, `location`, `identity`, `products_services`, `policies`, `additional`), omitting `products`, `services`, `opening_hours`, `pricing`, `service_areas`, `credentials`. `CUSTOMER_FACING_KEYS` omits `opening_hours` and category-level customer impact. | Incomplete static mapping | Add all 12 standard categories to `CATEGORY_IMPORTANCE` and check customer-facing categories (`contact`, `location`, `opening_hours`, `pricing`) alongside keys. |
| 3 | `platform/core/truth_sync/monitoring.py:284` | `extract_candidates_from_html(raw_html)` runs without passing `BusinessContext` metadata; `check_truth_source` already preserves verified facts and avoids turning failed fetches into `missing_info`. | Missing context enrichment | Load `BusinessContext` in `check_truth_source()` and record business context summary in snapshot/audit metadata without altering verified facts. |
| 4 | `web/app/businesses/[id]/truth-sources/page.tsx:163` | Uses `placeholder="https://example.com"` in source URL input. | Minor placeholder | Replace with `"https://your-business-domain"`. |

## Verified Already Dynamic
- `monitoring.py` uses `SecureWebsiteFetcher` (SSRF-safe, `robots.txt`), conditional HTTP (`ETag`, `Last-Modified`, `304`), records `failed_fetch` / `blocked_ssrf` on errors without generating `missing_info` drift, and never auto-overwrites verified `Fact` records.
- `reconciliation.py` routes drift fixes through Phase 2 `propose_change()` requiring human approval.
- `truth_sync_tasks.py` and `monitoring_schedules` are database-driven via Celery Beat.
- Phase 3 frontend pages load live data from `/v1/businesses/{id}/truth-*` and `/v1/drifts/*` with loading, error, and empty states.
