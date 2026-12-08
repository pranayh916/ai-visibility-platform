# Infrastructure & Environment Configuration (P0-02)

All environments run **without Docker**. Secrets are injected via environment variables or a managed secret store (AWS Secrets Manager / GCP Secret Manager / Azure Key Vault) and must never be committed to Git.

## Environment Matrix

| Setting | Development | Staging | Production |
|---|---|---|---|
| `APP_ENV` | `development` | `staging` | `production` |
| PostgreSQL | Local PostgreSQL 16+/18 | Managed PostgreSQL 16+ (TLS required) | Managed PostgreSQL 16+ Multi-AZ (TLS required) |
| DB Roles | `avp_migrator` (owner), `avp_app` (`NOBYPASSRLS`) | Separate migrator & app roles | Separate migrator & app roles, rotated credentials |
| Redis | Local Memurai / WSL Redis | Managed Redis (TLS + AUTH) | Managed Redis HA (TLS + AUTH) |
| Object Storage | `STORAGE_BACKEND=local` or S3-compatible | Private S3 bucket (`STORAGE_BACKEND=s3`) | Private S3 bucket with versioning & KMS/AES256 |
| Authentication | `OIDC_ENABLED=true` (or explicit dev adapter if `false`) | `OIDC_ENABLED=true` (mandatory) | `OIDC_ENABLED=true` (mandatory) |
| Session Cookies | `SESSION_COOKIE_SECURE=false` | `SESSION_COOKIE_SECURE=true` | `SESSION_COOKIE_SECURE=true` |
| Telemetry | Console / optional OTLP | OTLP collector (`OTEL_ENABLED=true`) | OTLP collector (`OTEL_ENABLED=true`) |

## Secret Management Interface

Application code reads configuration exclusively through `core.config.Settings` (`platform/core/config.py`), which supports environment variables and `.env` files locally. In staging/production, inject secrets from the platform secret manager into process environment variables before starting Uvicorn or Celery.
