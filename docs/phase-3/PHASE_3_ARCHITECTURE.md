# Phase 3 Architecture — Truth Sync & Drift Detection

## Domain Modules (`platform/core/truth_sync/`)
- `models.py`: 9 tenant-owned RLS-protected SQLAlchemy 2 models (`TruthSource`, `SourceSnapshot`, `SourceCheckRun`, `MonitoringSchedule`, `FactObservation`, `DriftRecord`, `DriftEvidence`, `DriftScore`, `ReconciliationRecord`).
- `registry.py`: Source registration, SSRF validation, context-aware `evaluate_source_authority()`, and `MonitoringSchedule` management.
- `monitoring.py`: Conditional HTTP (`If-None-Match`/`If-Modified-Since`/`304`), normalized SHA-256 snapshotting, `FactObservation` creation, `value_drift`/`missing_info`/`stale_info`/`unsupported_info` detection.
- `scoring.py`: Transparent 6-factor `drift-score-v1` (0–100) with configurable severity thresholds.
- `ai_truth_check.py`: Compares Phase 1 `ExtractedClaim` against verified Phase 2 `Fact`s to detect `ai_answer_drift`.
- `reconciliation.py`: Human-reviewed drift confirmation/dismissal and Phase 2 `propose_change()` integration.
- `agents.py`: Seven logical agents (`MasterOrchestrator`, `SourceMonitoringAgent`, `FactExtractionAgent`, `DriftDetectionAgent`, `EvidenceAnalysisAgent`, `AiAnswerTruthAgent`, `ReconciliationAgent`).
- `notifications.py`: Idempotent outbox event emission (`OutboxEvent`).

## Migration, API, Workers & UI
- Migration: `migrations/versions/0008_p3_truth_sync_and_drift.py` (`ENABLE` + `FORCE ROW LEVEL SECURITY`).
- Router: `platform/api/routers/v1_truth_sync.py` (98 total OpenAPI paths in `openapi.yaml`).
- Celery task: `platform/workers/tasks/truth_sync_tasks.py` (`run_business_truth_sync`).
- Frontend: `/businesses/[id]/truth-sources`, `/businesses/[id]/truth-monitoring`, `/businesses/[id]/drifts`, `/drifts/[id]`, `/reconciliation`, `/businesses/[id]/monitoring-settings`.
