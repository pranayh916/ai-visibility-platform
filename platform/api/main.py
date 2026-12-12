"""FastAPI application entrypoint (Phase 0 Foundation)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.middleware.security import SecurityAndCorrelationMiddleware
from api.routers import (
    auth,
    businesses,
    health,
    integrations,
    jobs,
    tenants,
    v1_agent_read,
    v1_audits,
    v1_claims_calibration,
    v1_facts_vault,
    v1_facts_workflow,
    v1_integrations,
    v1_scorecards_sharing_costs,
    v1_technical_soa,
    v1_test_lab,
    v1_truth_sync,
)
from core.config import get_settings
from core.logging import configure_logging
from core.telemetry import configure_telemetry


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(level=settings.log_level, service_name=settings.app_name)
    configure_telemetry(settings)

    app = FastAPI(
        title="AI Visibility Platform API",
        version=settings.app_version,
        description="Phase 0 Foundation API — OIDC Auth, Tenants, RBAC, Businesses, Integrations, Jobs.",
    )

    app.add_middleware(SecurityAndCorrelationMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Tenant-ID", "Idempotency-Key", "X-Correlation-ID"],
    )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(tenants.router)
    app.include_router(businesses.router)
    app.include_router(integrations.router)
    app.include_router(jobs.router)
    app.include_router(v1_integrations.router)
    app.include_router(v1_audits.router)
    app.include_router(v1_claims_calibration.router)
    app.include_router(v1_technical_soa.router)
    app.include_router(v1_scorecards_sharing_costs.router)
    app.include_router(v1_facts_vault.router)
    app.include_router(v1_facts_workflow.router)
    app.include_router(v1_truth_sync.router)
    app.include_router(v1_agent_read.router)
    app.include_router(v1_test_lab.router)
    return app


app = create_app()
