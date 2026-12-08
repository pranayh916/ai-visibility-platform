# Security Architecture (Phase 0)

1. **Authentication**: OIDC authorization code flow with signed HTTP-only session cookies. Local dev auth adapter is strictly blocked in `staging` and `production` via Pydantic settings validation.
2. **Authorization (RBAC)**: Centralized role-permission matrix in `platform/core/identity/rbac.py`, enforced server-side on every tenant-scoped endpoint.
3. **PostgreSQL Row-Level Security (RLS)**: `ENABLE` and `FORCE ROW LEVEL SECURITY` on all tenant-owned tables using transaction-local `set_config('app.current_tenant_id', ..., true)`. Application role `avp_app` has `NOSUPERUSER NOBYPASSRLS`.
4. **SSRF Protection (`platform/browser/`)**: Strict HTTP/HTTPS allowlist, hostname/DNS resolution check, blocking of loopback/private/link-local/metadata/CGNAT IPv4 & IPv6 ranges, manual per-hop redirect re-validation, 10 MB streaming cap, and timeouts.
5. **Secret Hygiene**: All credentials loaded from environment variables; structured JSON logs automatically redact keys matching `secret`, `token`, `password`, `api_key`, `authorization`, `cookie`, `credential`.
6. **Object Storage Isolation**: Every object key is prefixed `tenant/{tenant_id}/evidence/{sha256}` and validated against caller tenant ownership before read/delete.
