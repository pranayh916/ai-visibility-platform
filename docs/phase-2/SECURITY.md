# Phase 2 Security Controls

1. **PostgreSQL Row-Level Security (RLS)**: All 7 new Phase 2 tables (`fact_versions`, `verification_reviews`, `claim_fact_links`, `business_findings`, `finding_evidence`, `fact_changes`, `change_evidence`) enforce `ENABLE` and `FORCE ROW LEVEL SECURITY` with `tenant_id = app_current_tenant_id()`, tested live using the restricted `avp_app` (`NOSUPERUSER NOBYPASSRLS`) role.
2. **RBAC Separation of Duties**:
   - `owner` / `admin`: `fact:read`, `fact:write`, `fact:verify`, `change:approve`.
   - `member`: `fact:read`, `fact:write` only (HTTP 403 on verification approval and change approval/application).
   - `viewer`: `fact:read` only (HTTP 403 on all mutations).
3. **Upload & Storage Security**: Path-traversal filename sanitization, MIME allowlist, 10 MB size cap, SHA-256 content-addressed tenant-scoped object keys (`tenant/{tenant_id}/evidence/{sha256}`), authenticated-only downloads.
4. **SSRF Protection**: Website fact extraction uses `SecureWebsiteFetcher` (blocks localhost, private IPv4/IPv6, cloud metadata `169.254.169.254`, and unsafe redirects).
5. **AI Guardrails**: AI outputs are Pydantic-validated, always marked `ai_generated=True` and `verification_status='draft'`, never auto-approved, and never auto-published externally.
