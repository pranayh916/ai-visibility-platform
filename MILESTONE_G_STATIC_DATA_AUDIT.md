# Milestone G — Frontend Dynamic-Data Audit

Audit date: 2026-12-11  
Branch: `develop/phase4`  
Base commit: `c57e5a88f271016e5c8040b5be051180cb88c310`

## Scope and method

Reviewed all frontend routes, shared components, API client calls and types under `web/app`, `web/components`, `web/lib`, and `web/types`. Searched for named businesses, industry and location examples, service/product values, competitor names, score literals, seeded observations, fixture/mock/sample references, dashboard constants, and business/tenant request scoping. Inspected the backend calibration loader only to classify its fixture correctly. No backend implementation changes were needed.

The review covered Overview, Business Profiles and Audit Studio, Technical Audit, Share of Answers, Scorecards and public shares, Integrations, Claims, Calibration, Costs, Verification, Reconciliation, Agent Access, Test Lab and run detail, Settings, Fact Vault and detail, Evidence, Findings, Changes, Truth Sources, Truth Monitoring, Monitoring Settings, Drifts and detail, login, and shared navigation/layout.

## Findings by classification

| Finding | Classification | Resolution / status |
|---|---|---|
| Business names, competitors, locations, services, products, production observations, scores, or report results embedded as frontend data | Business-specific hardcoding that must be removed | No named customer or competitor records, production observations, fake report values, or hardcoded scores were found in frontend page/component data. Customer values are rendered from API responses and business profile forms. |
| Industry selector values (bakery, education, restaurant, healthcare, legal, retail, HVAC, plumbing, custom), provider lists, navigation labels, fact categories, and form field labels | Legitimate universal UI configuration | Retained. They describe supported categories and controls; the business form accepts arbitrary custom industry text and does not assign an industry automatically. |
| Product/service/audience/location examples in business-profile creation | Business-specific hardcoding that must be removed (example copy only) | Removed category-specific examples such as baked goods, audience, and neighborhood values. Replaced them with neutral instructions so creating an HVAC, education, bakery, or arbitrary custom profile does not imply prefilled business facts. |
| Audit Studio reporting period initialized to `2026-12` | Mock data incorrectly presented as real data | Removed the fixed month. The period is blank until selected or handled by the backend. |
| Calibration “Load Sample Calibration Set” action and fixture-backed dataset | Static development/test fixture | Retained as an explicit sample action. The backend fixture sets synthetic provenance and marks the dataset as not independently human-reviewed; the page displays provenance, review status, methodology, limitations, and sample size. It is not a live customer observation. |
| GSC fixture/mock connection, mock audit/Test Lab/Share-of-Answers modes | Static development/test fixture | Retained as explicit opt-in mock workflows. Their controls or results identify mock/fixture mode; Share of Answers displays a mock-only warning. Live results remain separately filtered and zero-live-observation states are shown. |
| Audit Studio defaults for mock execution, repeat count, budget, schedule name/frequency, and monitoring thresholds | Legitimate universal UI configuration | These are controls/settings, not business profile data or observations. Execution mode is shown as Mock (Fixture) or Live; persisted monitoring/schedule settings are fetched for the selected business. |
| Business-selected Technical Audit and Scorecards pages loaded the first business silently; Share of Answers reset to the first business when mode/period changed | Business-specific hardcoding / context switching defect | Business IDs already came from the API, but switching/filter effects could show stale or wrong-business results. Updated data clearing, state reload dependencies, no-business selectors, and explicit empty states. See implementation report for remaining race/verification limits. |
| Tenant-wide Claims, Costs, Verification, Reconciliation, Agent Access, Calibration, Integrations status, and Settings | Legitimate tenant-scoped API data | These APIs and screens are tenant-wide by design. Business-scoped routes and business selectors pass a business ID. No API contract mismatch requiring backend changes was found in the reviewed flows. |

## Empty, loading, error, and data provenance review

- Most list/detail pages already expose loading states and API error banners, followed by empty states for no businesses, facts, evidence, findings, truth sources, drift, observations, runs, claims, verification requests, reconciliation records, scorecards, costs, or calibration datasets.
- Live versus mock modes are explicit in Test Lab, Share of Answers, and Audit Studio; Test Lab run history records the backend execution mode. Calibration explicitly identifies sample provenance. Historical scorecards and Share-of-Answers snapshots are labeled as historical.
- Implemented explicit no-business states on Technical Audit, Share of Answers, and Scorecards. Share of Answers now distinguishes no business, no live observations, and no mock observations. Its report reload follows business, mode, and period changes.
- Overview and Costs now show unavailable states after API failure instead of presenting zero metrics or remaining in a loading state.
- Removed static industry-specific examples in the profile form and the fixed `2026-12` period.
- No frontend path contained a hardcoded Theobroma, ABC School, or Buckeye Comfort record. Their compatibility follows from API-backed business profiles and arbitrary custom industry input; production-data E2E across those businesses could not be executed in this sandbox.

## Remaining verification limits

- Vitest cannot start in the current workspace sandbox: esbuild reports `Cannot read directory "../..": Access is denied` while loading `web/vitest.config.ts`. This is consistent with the Milestone F limitation.
- No authenticated multi-business backend session or external provider calls were available for manual live-data checks. Dynamic scoping was checked by tracing API call parameters and business IDs; cross-business data isolation still depends on backend enforcement and requires environment-backed E2E verification.
- Industry and provider options are fixed universal UI choices. A custom industry can be entered in the business form; vertical-specific service semantics remain driven by business profile/API facts, not frontend defaults.
