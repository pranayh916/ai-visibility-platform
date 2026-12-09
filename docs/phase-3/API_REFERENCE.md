# Phase 3 API Reference (`/v1`)

All endpoints require authentication, `X-Tenant-ID`, and RBAC checks (exported in `openapi.yaml`, 98 total paths).

- **Truth Sources**: `GET/POST /v1/businesses/{business_id}/truth-sources`, `GET/PATCH /v1/truth-sources/{source_id}`, `POST /v1/truth-sources/{source_id}/check`
- **Monitoring**: `GET /v1/businesses/{business_id}/monitoring`, `POST /v1/businesses/{business_id}/monitoring/start`, `POST /v1/businesses/{business_id}/monitoring/pause`, `POST /v1/businesses/{business_id}/monitoring/run-orchestrator`, `GET /v1/monitoring/runs`
- **Observations**: `GET /v1/businesses/{business_id}/observations`, `GET /v1/observations/{observation_id}`
- **Drifts**: `GET /v1/businesses/{business_id}/drifts`, `GET /v1/drifts/{drift_id}`, `POST /v1/drifts/{drift_id}/{review|confirm|dismiss}`
- **Reconciliation**: `GET /v1/businesses/{business_id}/reconciliation`, `GET /v1/reconciliation`, `POST /v1/drifts/{drift_id}/propose-fix`, `GET /v1/reconciliation/{reconciliation_id}`
