# Evidence Management (`Module B`)

- Reuses Phase 0 tenant-scoped object storage (`tenant/{tenant_id}/evidence/{sha256}`).
- Allowed upload MIME types: `application/pdf`, `image/png`, `image/jpeg`, `image/webp`, `text/plain`, `text/html`, `text/csv`, `application/json`, `application/octet-stream` (max 10 MB).
- Filenames are sanitized via `sanitize_filename()` to strip directory traversal (`..`, `/`, `\`).
- Every uploaded or URL evidence record starts as `verification_status='unverified'`.
- Only `owner` or `admin` (`fact:verify`) may review evidence via `POST /v1/evidence/{id}/review` (`verified` | `rejected` | `expired`), recording reviewer, timestamp, notes, and an `AuditEvent`.
- Private evidence files are only accessible via authenticated, tenant-scoped `GET /v1/evidence/{id}/download`.
