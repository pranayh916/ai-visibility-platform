# Milestone G — Frontend Dynamic-Data Audit Implementation

Date: 2026-12-11  
Branch: `develop/phase4`  
Base commit: `c57e5a88f271016e5c8040b5be051180cb88c310`

## Summary

Completed the frontend static-data audit across all application routes, shared components, API integrations, and frontend types. The detailed inventory and classifications are in `MILESTONE_G_STATIC_DATA_AUDIT.md`.

No hardcoded customer names, competitor records, production scores, reports, locations, or observations were found in frontend page/component data. Existing business-specific results are fetched by tenant and/or business ID. Industry/provider choices are universal UI configuration; custom industry input remains supported. Sample and mock workflows remain clearly designated and are not represented as live observations.

## Changes

- Removed bakery/product, example neighborhood, and vertical-specific audience/service examples from business profile inputs. Replaced them with neutral field instructions.
- Removed the fixed `2026-12` reporting-period initial value from Audit Studio.
- Updated Share of Answers to keep its selected business when execution mode or period changes, reload the report when business/mode/period changes, clear old report data during selection/loading, and ignore stale responses. Added distinct empty states for no business, no live observations, and no mock observations.
- Updated Scorecards and Technical Audit to clear dependent content on business selection, ignore stale business-scoped responses, and display explicit no-business states. Scorecards also clears related share-link state on selection changes.
- Updated Overview and Costs failure states so API failures appear as unavailable instead of looking like zero-valued telemetry or indefinite loading.
- Preserved UI copy that identifies mock Test Lab, mock Share of Answers, fixture GSC connection, and calibration sample data. The sample calibration view continues to show provenance, human-review status, methodology, limitations, and sample counts.
- No backend changes, new fixtures, scores, observations, or tests were added.

## API/context review

Business-scoped pages pass the route or selected `business_id` to the API client: Business Audit Studio, Technical Audit, Share of Answers, Scorecards, Integrations business data, Test Lab, Fact Vault, Evidence, Findings, Changes, Truth Sources, Truth Monitoring, Monitoring Settings, and Drifts. Tenant-wide pages (Claims, Costs, Verification, Reconciliation, Agent Access, Calibration, Integration status, and Settings) use tenant-scoped APIs. No frontend/backend contract mismatch requiring backend changes was found in the paths reviewed.

The first business remains the initial selection on selector-based pages; the UI visibly shows the selected business and exposes the selector. Cross-business response state is cleared and stale async results are guarded on the pages changed here.

## Verification actually run

- `npm run lint` — **passed**, no ESLint warnings/errors. Next.js prints its existing `next lint` deprecation notice.
- `npm run typecheck` — **passed** (`tsc --noEmit`) when run after the production build completed. An overlapping typecheck/build invocation briefly failed because `.next/types` was being regenerated; the sequential rerun passed.
- `npm test -- --run` — **could not start**. Vitest/esbuild reports `Cannot read directory "../..": Access is denied` and cannot resolve `web/vitest.config.ts` under this workspace sandbox. No frontend test cases executed.
- `npm run build` — first attempt compiled but failed during page-data collection with `Invariant: no direct app page entry found for /_not-found`; the final sequential rerun passed compilation, lint/type validation, static page generation (18/18), and build trace collection. All routes were listed in the successful build output.
- No authenticated live multi-business environment was available to test populated/loading/error transitions or verify cross-business data isolation end-to-end. Static API tracing and type/lint/build checks do not substitute for those live checks.

## Limitations and next action

The frontend Vitest startup restriction and the Next.js build page-data invariant are recorded above. Three-business E2E verification and live provider calls remain unverified. Milestone H has not started and requires explicit approval.
