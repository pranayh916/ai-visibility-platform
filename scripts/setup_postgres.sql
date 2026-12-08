-- =============================================================================
-- PostgreSQL Bootstrap Script (Docker-Free Local Development)
-- Run as PostgreSQL superuser (e.g., psql -U postgres -f scripts/setup_postgres.sql)
-- Replace placeholder passwords before executing in shared environments.
-- =============================================================================

-- 1. Create separate migration-owner role (owns schema, runs Alembic)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'avp_migrator') THEN
        CREATE ROLE avp_migrator LOGIN PASSWORD 'avp_migrator_dev_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
END
$$;

-- 2. Create restricted application role (NO superuser, NO BYPASSRLS)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'avp_app') THEN
        CREATE ROLE avp_app LOGIN PASSWORD 'avp_app_dev_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END
$$;

-- 3. Create development database owned by avp_migrator
SELECT 'CREATE DATABASE ai_visibility_dev OWNER avp_migrator'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'ai_visibility_dev')\gexec

-- 4. Create test database owned by avp_migrator
SELECT 'CREATE DATABASE ai_visibility_test OWNER avp_migrator'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'ai_visibility_test')\gexec

\connect ai_visibility_dev
GRANT CONNECT ON DATABASE ai_visibility_dev TO avp_app;
GRANT USAGE ON SCHEMA public TO avp_app;
ALTER DEFAULT PRIVILEGES FOR ROLE avp_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO avp_app;
ALTER DEFAULT PRIVILEGES FOR ROLE avp_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO avp_app;

\connect ai_visibility_test
GRANT CONNECT ON DATABASE ai_visibility_test TO avp_app;
GRANT USAGE ON SCHEMA public TO avp_app;
ALTER DEFAULT PRIVILEGES FOR ROLE avp_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO avp_app;
ALTER DEFAULT PRIVILEGES FOR ROLE avp_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO avp_app;
