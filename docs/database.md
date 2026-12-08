# Database & Migration Guide (Phase 0)

- **Engine**: PostgreSQL 16+ (verified locally on PostgreSQL 18.6) with SQLAlchemy 2 + Alembic.
- **Role Separation**:
  - `avp_migrator`: Owns schema objects; used exclusively via `MIGRATION_DATABASE_URL` for `alembic upgrade head`.
  - `avp_app`: Restricted runtime role (`NOSUPERUSER NOBYPASSRLS`); used via `DATABASE_URL` by FastAPI and Celery.
- **Money Representation**: Integer minor units (`BIGINT`, micro-USD) + `currency_code` (`CHAR(3)`) + `cost_basis` (`actual` | `estimated` | `unavailable`).
- **Rollback**: See `migrations/versions/0001_phase0_foundation.py` header for downgrade notes; always take a `pg_dump` backup before running `alembic downgrade`.
