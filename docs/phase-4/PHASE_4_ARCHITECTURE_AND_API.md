# Phase 4: Controlled Agent Read Layer & Test Lab

## 1. Architecture Overview
Phase 4 adds two integrated capabilities on top of the Phase 0–3 Fact Vault, Truth Sync, RBAC, and PostgreSQL RLS foundation:
1. **Controlled Agent Read Layer (`platform/core/agent_layer/{credentials,read_service}.py`, `v1_agent_read.py`):**
   - Issues revocable, hashed (`SHA-256`) API credentials (`avp_ag_<token>`) with optional business-level scoping, expiration, and sliding-window per-minute rate limiting (`429`).
   - Exposes `GET /v1/agent/discovery` and `GET /v1/agent/businesses/{business_id}/facts` authenticated via `Authorization: Bearer <key>` or `X-Agent-Key: <key>`.
   - Uses PostgreSQL `SECURITY DEFINER` function `resolve_agent_credential(TEXT)` (migration `0010`) to map the hashed key to `tenant_id`, then binds `app_current_tenant_id()` via `set_tenant_rls_context()` so all queries remain strictly RLS-enforced.
   - Enforces strict trust filtering: returns ONLY `verification_status == "verified"` and non-expired facts, excludes rejected evidence, explicitly surfaces `missing_or_unverified_keys` and `conflict_alerts`, and logs every request in `agent_access_logs`.
   - Uses a tenant-scoped 30-second read cache invalidated whenever facts are verified, expired, or updated via Verified Fixes.

2. **Agent Test Lab (`platform/core/agent_layer/test_lab.py`, `v1_test_lab.py`, `workers/tasks/agent_lab_tasks.py`):**
   - Stores reusable test suites (`test_lab_configs`), immutable historical runs (`test_lab_runs`), and per-question evaluations (`test_lab_results`).
   - Supports `mock` mode (deterministic grounded simulator) and `live` mode via existing `OpenAIConnector`, `GeminiConnector`, and `PerplexityConnector` adapters.
   - Evaluates responses against an immutable snapshot of verified Fact Vault records using type-aware matching (phone digit normalization, email/exact matching, token overlap, and contradiction detection) and records `CostRecord` entries.
   - Supports async execution via Celery task `workers.tasks.agent_lab_tasks.run_test_lab` and historical run comparison (`GET /v1/test-lab/runs/compare`).

## 2. Example Agent Read Request & Response
```http
GET /v1/agent/businesses/<business_id>/facts?category=contact&limit=20&offset=0
Authorization: Bearer avp_ag_<credential>
```
Response (`200 OK`):
```json
{
  "schema_version": "2026-12-01",
  "business_id": "...",
  "business_name": "Dayton Agent Plumbing",
  "trade_category": "plumbing",
  "location_id": null,
  "retrieved_at": "2026-12-10T05:15:00Z",
  "total_verified_facts": 1,
  "returned_count": 1,
  "limit": 20,
  "offset": 0,
  "facts": [
    {
      "fact_id": "...",
      "category": "contact",
      "fact_key": "primary_phone",
      "fact_value": "(937) 555-0144",
      "verification_status": "verified",
      "version": 1,
      "evidence_refs": []
    }
  ],
  "missing_or_unverified_keys": [],
  "conflict_alerts": []
}
```

## 3. Migrations, Workers & Environment Variables
- **Migrations:** `0009_p4_agent_read_and_test_lab` (5 RLS-protected tables) and `0010_p4_agent_cred_resolver` (`resolve_agent_credential(TEXT)`).
- **Celery Worker:** Includes `workers.tasks.agent_lab_tasks` on `celery_app`.
- **Environment Variable Names:** `DATABASE_URL`, `MIGRATION_DATABASE_URL`, `TEST_POSTGRES_APP_URL`, `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `PERPLEXITY_API_KEY`.
- **Known Limitations:** External live AI provider tests require valid API keys (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `PERPLEXITY_API_KEY`); rate limiting is process-local sliding-window in-memory; no separate Phase 4 spec document existed in `docs/`, so schema/endpoints follow Phase 0–3 conventions.
