# Phase 3 Security & Reliability Controls

1. **PostgreSQL RLS**: All 9 new Phase 3 tables enforce `ENABLE` and `FORCE ROW LEVEL SECURITY` (`tenant_id = app_current_tenant_id()`), verified live under `avp_app` (`NOSUPERUSER NOBYPASSRLS`).
2. **RBAC**: Only `owner`/`admin` (`fact:verify`) can confirm/dismiss drifts; `member` can register sources & propose fixes (`fact:write`) but gets `403` on drift confirmation; `viewer` gets `403` on all mutations.
3. **SSRF & Robots.txt**: `TruthSource` registration validates URLs against private/loopback/metadata IPs, and every monitoring fetch enforces `SecureWebsiteFetcher` (`respect_robots=True`, per-hop redirect re-validation, 10 MB cap, timeouts).
4. **False-Drift Protection**: Failed fetches (`4xx/5xx`, timeouts, SSRF blocks) never generate `missing_info` drift; low-confidence extractions never trigger confirmed drift.
5. **Idempotent Notifications & Tasks**: Outbox notifications and Celery `run_business_truth_sync` use tenant-scoped `idempotency_key` deduplication.
