# Phase 2 Gap Analysis — Business Fact Vault & Verified Fixes

## 1. Existing Reusable Components (Inspected in Repo)

| Domain | Existing Asset | Reuse Strategy in Phase 2 |
|---|---|---|
| **Identity & RBAC** | `platform/core/identity/{models,rbac,service,auth}.py` | Extend `PermissionCode` & `ROLE_PERMISSIONS` with `fact:read`, `fact:write`, `fact:verify`, `change:approve` (`owner`/`admin` only for approvals). Reuse `record_audit_event()` and `IdempotencyKey`. |
| **Business Entities** | `platform/core/entities/models.py` (`Business`, `BusinessLocation`, `BusinessWebsite`) | Reuse directly via composite tenant-aware foreign keys `(tenant_id, business_id)` and optional `(tenant_id, location_id)` for location-specific facts. |
| **Facts (Phase 0 stub)** | `platform/core/facts/models.py` (`Fact`, `FactSource`) | **Extend in place** (additive columns on `facts` via Alembic migration `0007`) rather than duplicating; keep `fact_sources` as the Fact–Evidence join table. |
| **Evidence & Object Storage** | `platform/core/evidence/{models,storage}.py` (`EvidenceObject`, `EvidenceRecord`, `LocalObjectStorage`, `S3ObjectStorage`) | Reuse tenant-scoped object storage (`tenant/{tenant_id}/evidence/{sha256}`). Extend `ALLOWED_CONTENT_TYPES` with `image/png`, `image/jpeg`, `image/webp`. Add Phase 2 review/expiration/filename columns to `evidence_records`. |
| **Phase 1 Claims & Technical Findings** | `platform/core/audits/models.py` (`ExtractedClaim`, `AiObservation`, `TechnicalFinding`) | Do **not** duplicate `ExtractedClaim`. Add `claim_fact_links` (linking `ExtractedClaim` ↔ `Fact` ↔ `EvidenceRecord` with Phase 2 claim review status) and a general `business_findings` table for fact/evidence/AI discrepancies. |
| **AI Connectors & Pricing** | `platform/core/connectors/{base,openai_adapter,gemini_adapter,perplexity_adapter}.py` | Reuse `AIProviderConnector` and `PricingCatalog` for AI-assisted fact extraction/comparison; always mark AI outputs unverified (`verification_status='draft'`, `ai_generated=True`). |
| **SSRF Fetcher** | `platform/browser/{fetcher,policies}.py` (`SecureWebsiteFetcher`) | Reuse for authorized website fact extraction and evidence URL retrieval. |
| **Workers & Outbox** | `platform/workers/celery_app.py`, `platform/core/metering/outbox.py` | Register `workers.tasks.fact_tasks` on existing Celery app; reuse `JobRun` & `OutboxEvent`. |
| **Frontend Shell** | `web/components/DashboardShell.tsx`, `web/lib/{api,AuthContext}.tsx`, `web/types/api.ts` | Extend sidebar navigation, centralized `apiClient`, and TypeScript models without redesigning the shell. |

---

## 2. Missing Functionality (Phase 2 Scope)

1. **Structured Fact Vault (Module A)**: Categories (`identity`, `contact`, `location`, `products_services`, `policies`, `additional`), structured JSON + text values, location-specific facts, expiration/review dates, search/filter/pagination.
2. **Evidence Management & Review (Module B)**: Multipart file upload (PDF/images/text/JSON), URL evidence ingestion, original filename preservation, explicit human review workflow (`unverified` → `verified` | `rejected` | `expired`), secure authenticated download.
3. **Fact Verification Engine (Module C)**: Full 7-state lifecycle (`draft`, `pending_verification`, `verified`, `rejected`, `needs_review`, `expired`, `disputed`), completeness checks, `verification_reviews` queue, mandatory human reviewer decisions with reasons, immutable audit events.
4. **Fact Versioning & History (Module D)**: Immutable `fact_versions` snapshots on every create/update/apply, version diff/comparison, full change & verification history.
5. **Claims & Findings Integration (Module E)**: Business-scoped claim linkage to verified facts and evidence (`claim_fact_links`), plus evidence-backed `business_findings` (severity `low|medium|high|critical`, status `open|in_progress|awaiting_review|resolved|dismissed`).
6. **Verified Fixes / Change Management (Module F)**: `fact_changes` proposals (`draft`, `pending_review`, `approved`, `rejected`, `applied`, `cancelled`) with supporting `change_evidence`, mandatory human approval (`change:approve`), and transactional application creating a new `FactVersion` and resolving linked findings. Never auto-publishes externally.
7. **AI-Assisted Fact Intelligence (Module G)**: Provider-agnostic extraction from uploaded text/documents or authorized website HTML (via `SecureWebsiteFetcher`), contradiction & missing-fact comparison against the Fact Vault, Pydantic-validated outputs, cost metering, always labeled unverified.
8. **Background Tasks (Module K)**: Celery tasks for website fact extraction, expiration checks, and discrepancy finding generation (`workers/tasks/fact_tasks.py`).
9. **Frontend Pages (Module J)**: `/businesses/[id]/facts`, `/businesses/[id]/evidence`, `/verification`, `/businesses/[id]/findings`, `/businesses/[id]/changes`, `/facts/[id]`.

---

## 3. Required Schema Changes (`0007_p2_fact_vault_and_verified_fixes`)

- **Alter `facts`** (additive, backward-compatible): `category`, `location_id`, `structured_value` (JSON), `current_version` (int), `expires_at`, `next_review_at`, `created_by_user_id`, `verified_by_user_id`, `verified_at`, `ai_generated`, `source_notes`.
- **Alter `evidence_records`** (additive, backward-compatible): `evidence_type`, `source_name`, `original_filename`, `uploaded_by_user_id`, `last_checked_at`, `verification_status` (default `unverified`), `reviewed_by_user_id`, `reviewed_at`, `expires_at`, `notes`.
- **New RLS-protected tenant-owned tables** (all with `ENABLE` + `FORCE ROW LEVEL SECURITY` and `tenant_id = app_current_tenant_id()`):
  1. `fact_versions`
  2. `verification_reviews`
  3. `claim_fact_links`
  4. `business_findings`
  5. `finding_evidence`
  6. `fact_changes`
  7. `change_evidence`
- **Seed new RBAC permissions** into `permissions` and `role_permissions`.

---

## 4. API Changes (`/v1/*`)

New modular router `platform/api/routers/v1_facts_vault.py` mounted on `api/main.py`:
- **Facts & History**: `GET/POST /v1/businesses/{business_id}/facts`, `GET/PATCH /v1/facts/{fact_id}`, `GET /v1/facts/{fact_id}/versions`, `GET /v1/facts/{fact_id}/history`
- **Evidence**: `GET/POST /v1/businesses/{business_id}/evidence`, `POST /v1/businesses/{business_id}/evidence/upload`, `GET /v1/evidence/{evidence_id}`, `GET /v1/evidence/{evidence_id}/download`, `POST /v1/evidence/{evidence_id}/review`
- **Verification**: `POST /v1/facts/{fact_id}/submit-verification`, `GET /v1/verifications`, `POST /v1/verifications/{verification_id}/approve`, `POST /v1/verifications/{verification_id}/reject`, `POST /v1/verifications/{verification_id}/request-changes`
- **Claims & Findings**: `GET /v1/businesses/{business_id}/claims`, `POST /v1/businesses/{business_id}/claims/{claim_id}/link-fact`, `GET/POST /v1/businesses/{business_id}/findings`, `POST /v1/findings/{finding_id}/resolve`, `POST /v1/findings/{finding_id}/dismiss`
- **Verified Fixes**: `GET/POST /v1/businesses/{business_id}/changes`, `GET /v1/changes/{change_id}`, `POST /v1/changes/{change_id}/approve`, `POST /v1/changes/{change_id}/reject`, `POST /v1/changes/{change_id}/apply`
- **AI Fact Intelligence**: `POST /v1/businesses/{business_id}/facts/ai-extract`, `POST /v1/businesses/{business_id}/facts/compare`

---

## 5. Security Considerations & Implementation Sequence

- All new tables enforce PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY` tested with `avp_app` (`NOBYPASSRLS`).
- Only `owner` and `admin` hold `fact:verify` and `change:approve`; `member` can draft/propose; `viewer` is strictly read-only.
- AI extraction/comparison never auto-approves facts or changes and never publishes externally.
- Implementation proceeds in exact Section 19 order: Gap Analysis → DB/Migration → Fact Vault & Versioning → Evidence → Verification → Claims & Findings → Verified Fixes → AI Intelligence → Celery Tasks → API Routers → Frontend Pages → Security/RLS/Regression Tests → Documentation.
