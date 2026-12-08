# AI Visibility Platform — Local Setup & Runbook (Windows)

Verified local development setup for **AI Visibility Platform (Phase 0 Foundation, Docker-Free)** on Windows 11.

---

## 1. Prerequisites & Installed Versions

| Tool | Required | Verified Local Version |
| :--- | :--- | :--- |
| Python | `>= 3.12` | `3.13.12` |
| Node.js & npm | Node 20+ / npm 10+ | Node `v22.20.0`, npm `11.10.0` |
| PostgreSQL | `16+` / `18` | PostgreSQL `18` (`postgresql-x64-18` service) |
| Redis | `7.x` (Memurai or WSL2 Redis) | Memurai Developer `4.1.8` (`Memurai` service) |
| Git | Any recent version | `2.51.0.windows.1` |
| Docker | **Not required** | — |

### Prerequisite Check Commands (PowerShell)

```powershell
py --list
python --version
node -v
npm -v
git --version
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" --version
Get-Service postgresql-x64-18, Memurai
```

---

## 2. Installation Commands

### Backend (Python Virtual Environment)

```powershell
Set-Location C:\Users\DELL\ai-visibility-platform
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Frontend (Next.js)

```powershell
Set-Location C:\Users\DELL\ai-visibility-platform\web
npm ci
```

### Redis on Windows (Memurai Developer)

Run in an **Administrator** PowerShell:

```powershell
choco install memurai-developer -y
```

---

## 3. Configuration Changes Made

1. **Created `.env`** from `.env.example` (gitignored):
   - Set `DATABASE_URL=postgresql+psycopg://avp_app:avp_app_dev_password@localhost:5432/ai_visibility_dev`
   - Set `MIGRATION_DATABASE_URL=postgresql+psycopg://avp_migrator:avp_migrator_dev_password@localhost:5432/ai_visibility_dev`
   - Generated a random 64-character hex `SESSION_SECRET_KEY`.
2. **Created `web/.env.local`** (gitignored):
   - Set `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`
3. **Updated `requirements.txt`**:
   - Changed `redis>=5.2.0,<6.0.0` to `redis>=6.1.0,<7.0.0` because `celery 5.7.0` / `kombu 5.7.0` requires `redis-py >= 6.1.0`.
4. **Updated `tests/tenant_isolation/test_rls_isolation.py`**:
   - Captured `t_a_id`, `biz_a_id`, and `biz_b_id` before `session.commit()` / `session.rollback()` so SQLAlchemy does not attempt to lazy-reload an expired `Business` row after PostgreSQL RLS hides it.

---

## 4. Environment Variables

### Backend (`.env`)

- **Required for local dev**:
  - `APP_ENV=development`
  - `API_HOST=127.0.0.1`, `API_PORT=8000`
  - `CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000`
  - `DATABASE_URL` (`avp_app` non-superuser, `NOBYPASSRLS` role)
  - `MIGRATION_DATABASE_URL` (`avp_migrator` schema-owner role)
  - `REDIS_URL=redis://localhost:6379/0`
  - `CELERY_BROKER_URL=redis://localhost:6379/0`
  - `CELERY_RESULT_BACKEND=redis://localhost:6379/1`
  - `SESSION_SECRET_KEY` (32+ chars)
  - `STORAGE_BACKEND=local`, `LOCAL_STORAGE_PATH=.local_storage`
- **Optional external services** (app runs without them; leave blank unless testing live connectors/OIDC/S3/OTel):
  - `OPENAI_API_KEY` (OpenAI API — https://platform.openai.com/api-keys)
  - `GEMINI_API_KEY` (Google AI Studio — https://aistudio.google.com/apikey)
  - `PERPLEXITY_API_KEY` (Perplexity API — https://www.perplexity.ai/settings/api)
  - `OIDC_ENABLED=false` (uses local dev auth adapter when `false` in `development`; set `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` only when `OIDC_ENABLED=true`)
  - `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` (only when `STORAGE_BACKEND=s3`)
  - `OTEL_ENABLED=false`, `OTEL_EXPORTER_OTLP_ENDPOINT` (only when `OTEL_ENABLED=true`)

### Frontend (`web/.env.local`)

- `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`

---

## 5. Database Setup & Migrations

### Bootstrap Roles & Databases (run once as `postgres` superuser)

```powershell
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -f "C:\Users\DELL\ai-visibility-platform\scripts\setup_postgres.sql"
```

Creates roles `avp_migrator` and `avp_app` and databases `ai_visibility_dev` and `ai_visibility_test` without modifying existing databases.

### Run Alembic Migrations (includes RBAC seed data & RLS policies)

```powershell
Set-Location C:\Users\DELL\ai-visibility-platform
$env:PYTHONPATH = "platform"
.\.venv\Scripts\alembic.exe upgrade head
```

*(Optional, for live RLS tests on `ai_visibility_test`)*:

```powershell
$env:MIGRATION_DATABASE_URL = "postgresql+psycopg://avp_migrator:avp_migrator_dev_password@localhost:5432/ai_visibility_test"
.\.venv\Scripts\alembic.exe upgrade head
```

---

## 6. Running the Complete Application (Separate Terminals)

1. **PostgreSQL** (Windows service — already running):
   ```powershell
   Start-Service postgresql-x64-18
   ```
2. **Redis / Memurai** (Windows service — already running):
   ```powershell
   Start-Service Memurai
   ```
3. **Backend API** (Terminal 1):
   ```powershell
   Set-Location C:\Users\DELL\ai-visibility-platform
   $env:PYTHONPATH = "platform"
   .\.venv\Scripts\uvicorn.exe api.main:app --app-dir platform --reload --host 127.0.0.1 --port 8000
   ```
4. **Celery Worker** (Terminal 2 — no Celery Beat scheduler is required):
   ```powershell
   Set-Location C:\Users\DELL\ai-visibility-platform
   $env:PYTHONPATH = "platform"
   .\.venv\Scripts\celery.exe -A workers.celery_app worker --loglevel=info --pool=solo
   ```
5. **Frontend** (Terminal 3):
   ```powershell
   Set-Location C:\Users\DELL\ai-visibility-platform\web
   npm run dev
   ```

---

## 7. Local Application URLs

- **Frontend Portal**: http://localhost:3000
- **Backend API**: http://127.0.0.1:8000
- **Swagger / OpenAPI Docs**: http://127.0.0.1:8000/docs
- **Health Check**: http://127.0.0.1:8000/health
- **Readiness Check (DB + Redis)**: http://127.0.0.1:8000/health/ready

---

## 8. Verification & Test Results

- `GET /health` -> `200 OK` (`{"status":"ok",...}`)
- `GET /health/ready` -> `200 OK` (`database: ok`, `redis: ok`)
- `GET /docs` -> `200 OK`
- `GET http://localhost:3000` -> `200 OK`
- `celery -A workers.celery_app inspect ping` -> `celery@DESKTOP-FTKE59M: OK (pong)`
- **Backend tests** (`pytest -v` with `TEST_POSTGRES_APP_URL` set): **38 passed** (unit, integration, acceptance, SSRF security, and live PostgreSQL RLS tenant isolation)
- **Backend lint & types**: `ruff check platform tests` passed; `mypy platform` passed (`0` issues in `51` source files)
- **Frontend checks**: `npm run lint`, `npm run typecheck`, `npm run test` (`2 passed`), and `npm run build` (`8/8` pages) all passed.

---

## 9. Common Errors & Solutions

1. **`psql: FATAL: password authentication failed for user "postgres"`**:
   - The `postgres` password is the one set during PostgreSQL installation. If forgotten, temporarily set `trust` in `C:\Program Files\PostgreSQL\18\data\pg_hba.conf`, restart `postgresql-x64-18`, run `ALTER USER postgres WITH PASSWORD '...';`, restore `scram-sha-256`, and restart the service.
2. **`kombu.exceptions.VersionMismatch: Redis transport requires redis-py versions 6.1.0 or later`**:
   - Resolved by updating `requirements.txt` to `redis>=6.1.0,<7.0.0` and running `pip install "redis>=6.1.0,<7.0.0"`.
3. **Celery worker hangs or fails with `PermissionError` on Windows**:
   - Always pass `--pool=solo` on Windows (`celery -A workers.celery_app worker --loglevel=info --pool=solo`).
4. **WSL2 Redis not reachable on `localhost:6379` from Windows**:
   - Use native Windows **Memurai Developer** (`choco install memurai-developer -y`) so `localhost:6379` is served directly on Windows.
