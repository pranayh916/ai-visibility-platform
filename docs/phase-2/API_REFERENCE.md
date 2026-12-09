# Phase 2 API Reference (`/v1`)

All endpoints require authentication (`avp_session` cookie or Bearer token), `X-Tenant-ID` header, and RBAC permission checks. Full schema is exported in `openapi.yaml` (79 total paths).

## Facts & History
- `GET /v1/businesses/{business_id}/facts` (`fact:read`) — filter by `category`, `verification_status`, `location_id`, `search`; sort & paginate
- `POST /v1/businesses/{business_id}/facts` (`fact:write`, supports `Idempotency-Key`)
- `GET /v1/facts/{fact_id}` (`fact:read`) — fact + linked evidence
- `PATCH /v1/facts/{fact_id}` (`fact:write`) — creates new `FactVersion`
- `GET /v1/facts/{fact_id}/versions` (`fact:read`)
- `GET /v1/facts/{fact_id}/history` (`fact:read`) — versions, verifications, changes, audit events
- `POST /v1/businesses/{business_id}/facts/ai-extract` (`fact:write`)
- `POST /v1/businesses/{business_id}/facts/compare` (`fact:write`)

## Evidence
- `GET /v1/businesses/{business_id}/evidence` (`evidence:read`)
- `POST /v1/businesses/{business_id}/evidence` (`evidence:write`)
- `POST /v1/businesses/{business_id}/evidence/upload` (`evidence:write`)
- `GET /v1/evidence/{evidence_id}` (`evidence:read`)
- `GET /v1/evidence/{evidence_id}/download` (`evidence:read`)
- `POST /v1/evidence/{evidence_id}/review` (`fact:verify`)

## Verification, Claims, Findings & Verified Fixes
- `POST /v1/facts/{fact_id}/submit-verification` (`fact:write`)
- `GET /v1/verifications` (`fact:read`)
- `POST /v1/verifications/{verification_id}/{approve|reject|request-changes}` (`fact:verify`)
- `GET /v1/businesses/{business_id}/claims` (`fact:read`) — Phase 1 `ExtractedClaim` + Phase 2 `ClaimFactLink`
- `POST /v1/businesses/{business_id}/claims/{claim_id}/link-fact` (`fact:write`)
- `GET /v1/businesses/{business_id}/findings` (`fact:read`), `POST /v1/businesses/{business_id}/findings` (`fact:write`)
- `POST /v1/findings/{finding_id}/{resolve|dismiss}` (`fact:write`)
- `GET /v1/businesses/{business_id}/changes` (`fact:read`), `POST /v1/businesses/{business_id}/changes` (`fact:write`)
- `GET /v1/changes/{change_id}` (`fact:read`)
- `POST /v1/changes/{change_id}/{approve|reject|apply}` (`change:approve`)
