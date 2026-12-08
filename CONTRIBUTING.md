# Contributing

1. **No Docker**: Never add Dockerfiles, `docker-compose.yml`, or Docker-dependent CI steps.
2. **Thin Routers & Tasks**: Keep domain logic inside `platform/core/*`.
3. **Tenant Isolation**: Every new tenant-owned table must include `tenant_id`, tenant-aware foreign keys where applicable, PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY` policies, and tenant isolation tests.
4. **No Hardcoded Secrets or Prices**: Use environment variables and `infra/configuration/provider_pricing.json`.
5. **Money**: Store amounts in integer minor units (`BIGINT`) with ISO `currency_code` and explicit `cost_basis`.
6. **Quality Gates**: Run `ruff check`, `mypy`, `pytest`, and frontend `lint`, `typecheck`, `test`, `build` before opening a PR.
