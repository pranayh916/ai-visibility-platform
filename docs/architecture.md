# Architecture Overview (Phase 0)

- **Monorepo Layout**: `platform/` (FastAPI API, core domain modules, Celery workers, secure website fetcher, pilot CLI), `web/` (Next.js App Router portal), `migrations/` (Alembic), `fixtures/` (reviewed trade templates, recorded AI responses, 110 labelled cases), `tests/`, `infra/`, `docs/`, `scripts/`.
- **Domain Boundaries**:
  - `core/identity`: OIDC auth, signed sessions, tenant CRUD, RBAC (`owner`, `admin`, `member`, `viewer`), audit events, idempotency keys.
  - `core/entities`: Businesses, locations, websites with composite tenant-aware foreign keys.
  - `core/evidence`: Tenant-scoped S3-compatible / local object storage (`tenant/{tenant_id}/evidence/{sha256}`).
  - `core/facts`: Verified facts and evidence source links.
  - `core/connectors`: Common AI provider interface + OpenAI, Gemini, Perplexity adapters with configurable pricing.
  - `core/observations`: Versioned, reviewed trade prompt templates (`hvac_v1`, `plumbing_v1`).
  - `core/metering`: Transactional outbox, `job_runs` lifecycle, and minor-unit `cost_records`.
- **Docker-Free**: All runtime, migration, worker, frontend, and CI steps run natively without Docker.
