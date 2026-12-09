# Phase 2 Architecture — Business Fact Vault & Verified Fixes

## Module Map

- **Database Models**:
  - Extended `platform/core/facts/models.py`: `Fact`, `FactSource`, `FactVersion`, `VerificationReview`, `ClaimFactLink`, `BusinessFinding`, `FindingEvidence`, `FactChange`, `ChangeEvidence`.
  - Extended `platform/core/evidence/models.py`: additive review/filename/expiration columns on `EvidenceRecord`.
  - Migration: `migrations/versions/0007_p2_fact_vault_and_verified_fixes.py` (with `ENABLE` + `FORCE ROW LEVEL SECURITY` on all 7 new tables).
- **Domain Services**:
  - `core/facts/vault.py`: Fact Vault CRUD, search/filter/sort, immutable `FactVersion` creation, full history aggregation.
  - `core/evidence/service.py`: URL/document evidence creation, secure base64 file upload via tenant-scoped `ObjectStorage`, authenticated download, human review.
  - `core/facts/verification.py`: 7-state verification workflow, completeness checks, human-only approval/rejection/request-changes, expiration flagging.
  - `core/facts/claims_findings.py`: Links Phase 1 `ExtractedClaim` to verified `Fact`s & `EvidenceRecord`s; manages evidence-backed `BusinessFinding`s.
  - `core/facts/changes.py`: Verified Fixes proposal, human approval/rejection, transactional application creating a new `FactVersion` and resolving linked findings.
  - `core/facts/ai_intelligence.py`: Provider-agnostic extraction (via `AIProviderConnector` + `SecureWebsiteFetcher`) and discrepancy detection. Always produces unverified drafts.
- **API Routers**: `platform/api/routers/v1_facts_vault.py`, `platform/api/routers/v1_facts_workflow.py` (mounted on `api/main.py`, reflected in `openapi.yaml`).
- **Background Tasks**: `platform/workers/tasks/fact_tasks.py` registered on `workers/celery_app.py`.
- **Frontend Pages (`web/app/`)**: `/businesses/[id]/facts`, `/businesses/[id]/evidence`, `/verification`, `/businesses/[id]/findings`, `/businesses/[id]/changes`, `/facts/[id]`.
