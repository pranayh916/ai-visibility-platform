# AI Visibility Platform — Phase 0 Foundation (Docker-Free)

Production-oriented, Docker-free foundation for the AI Visibility Platform.

## Architecture Notes

- **No Docker**: Runs directly on local Python, Node.js, PostgreSQL, and Redis (Memurai / WSL Redis / managed Redis).
- **Stdlib `platform` safety**: `platform/` intentionally has no root `__init__.py`; `pyproject.toml` and `alembic.ini` add `platform` to `PYTHONPATH` so backend imports (`api.*`, `core.*`, `workers.*`, `browser.*`, `cli.*`) never shadow Python's built-in `platform` module.
- **Database Isolation**: Separate `avp_migrator` (schema owner) and `avp_app` (`NOSUPERUSER NOBYPASSRLS`) roles with PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY` on all tenant-owned tables.

## Local Setup (Windows PowerShell)

### 1. Python Virtual Environment
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
*(Or `py -3.12 -m venv .venv` if Python 3.12 is installed.)*

### 2. Configure Environment
```powershell
Copy-Item .env.example .env
# Edit .env with your local PostgreSQL, Redis, and optional OIDC / AI provider settings.
```

### 3. Bootstrap PostgreSQL Roles, Databases & Migrations
```powershell
psql -U postgres -f scripts/setup_postgres.sql
alembic upgrade head
```

### 4. Start FastAPI Backend
```powershell
$env:PYTHONPATH = "platform"
uvicorn api.main:app --app-dir platform --reload --host 127.0.0.1 --port 8000
```

### 5. Start Celery Worker (Separate Terminal, requires local/managed Redis)
```powershell
$env:PYTHONPATH = "platform"
celery -A workers.celery_app worker --loglevel=info --pool=solo
```

### 6. Start Next.js Portal (Separate Terminal)
```powershell
Set-Location web
npm install
npm run dev
```

### 7. Run CLI Pilot Audit (P0-10)
```powershell
$env:PYTHONPATH = "platform"
python platform/cli/pilot_audit.py --business-name "Example Dayton HVAC" --website-url "https://example.com" --trade hvac --city Dayton --state OH
```

## Verification Commands
```powershell
# Backend tests, lint, and type check
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\ruff.exe check platform tests
.\.venv\Scripts\mypy.exe platform

# Live PostgreSQL RLS test (after running scripts/setup_postgres.sql & alembic upgrade head)
$env:TEST_POSTGRES_APP_URL = "postgresql+psycopg://avp_app:avp_app_dev_password@localhost:5432/ai_visibility_test"
.\.venv\Scripts\pytest.exe tests/tenant_isolation/test_rls_isolation.py -v

# Frontend lint, typecheck, tests, and build
Set-Location web
npm run lint
npm run typecheck
npm run test
npm run build
```
