# Phase 3 Gap Analysis — Truth Sync & Drift Detection

## 1. Repository & Phase 2 Verification Results
- **Phase 0**: Complete (Docker-free monorepo, PostgreSQL 18, `avp_migrator` + `avp_app` `NOBYPASSRLS`, OIDC/dev auth, RBAC, Outbox + Celery, `ObjectStorage`, AI connectors, `SecureWebsiteFetcher`).
- **Phase 1**: Complete (GSC, RE2 labels, AI clicks, frozen panels, AI probing, `ExtractedClaim`, calibration, technical audit, share-of-answers, scorecards, share links, cost meter).
- **Phase 2**: Complete & merged to `main` (`1cbe3db`, 66/66 backend tests incl. live PostgreSQL 18 RLS, 14/14 frontend tests, migration `0007_p2_fact_vault` applied).
  - Reused directly: `Fact`, `FactVersion`, `FactSource`, `EvidenceRecord`, `ExtractedClaim`, `FactChange`, `propose_change()`, `OutboxEvent`, `JobRun`, `SecureWebsiteFetcher`, `AIProviderConnector`.

## 2. Phase 3 Implementation Scope
- **Module A**: Truth Source Registry (`TruthSource`, trust classification, authority scopes, frequency, pause/resume, SSRF validation).
- **Module B**: Automated Truth Monitoring (conditional HTTP `If-None-Match`/`If-Modified-Since`/`304`, `SourceSnapshot`, `SourceCheckRun`, `MonitoringSchedule`, Celery tasks).
- **Module C**: Fact Observation Engine (`FactObservation` separating unverified observations from verified `Fact`s).
- **Module D**: Drift Detection Engine (`DriftRecord`, `DriftEvidence` covering `value_drift`, `missing_info`, `conflicting_info`, `stale_info`, `unsupported_info`, `ai_answer_drift`; failed fetches never create missing-info drift; low-confidence extractions never confirm drift).
- **Module E**: Explainable Drift Scoring (`DriftScore` with stored factor breakdown & configurable thresholds).
- **Module F**: Human Reconciliation (`ReconciliationRecord` reusing Phase 2 `propose_change` — never auto-overwrites verified facts).
- **Module G**: AI Answer Truth Check (compares Phase 1 `ExtractedClaim` against verified `Fact`s).
- **Module H**: Seven Logical Agents (`agents.py`: Master Orchestrator, Source Monitoring, Fact Extraction, Drift Detection, Evidence Analysis, AI Answer Truth, Reconciliation) with Pydantic v2 outputs and strict RBAC/RLS/human-approval boundaries.
- **Module L**: Idempotent Outbox Notifications (`notifications.py`).
- **Module J & K**: `/v1` API router + 6 Next.js portal pages (`/businesses/[id]/truth-sources`, `/businesses/[id]/truth-monitoring`, `/businesses/[id]/drifts`, `/drifts/[id]`, `/reconciliation`, `/businesses/[id]/monitoring-settings`).
