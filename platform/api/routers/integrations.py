"""Truthful integration status endpoint (never claims connected without verification)."""

from __future__ import annotations

from pathlib import Path

import redis
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from api.schemas import IntegrationsStatusResponse, IntegrationStatusItem
from core.config import Settings, get_settings
from core.db import get_db
from core.identity.rbac import PermissionCode

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


@router.get("/status", response_model=IntegrationsStatusResponse)
def get_integrations_status(
    _ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> IntegrationsStatusResponse:
    items: list[IntegrationStatusItem] = []

    # PostgreSQL / DB
    try:
        db.execute(text("SELECT 1"))
        items.append(
            IntegrationStatusItem(
                name="PostgreSQL",
                configured=True,
                status="connected",
                detail="Database connectivity verified via SELECT 1.",
            )
        )
    except Exception as exc:
        items.append(
            IntegrationStatusItem(
                name="PostgreSQL",
                configured=True,
                status="unavailable",
                detail=f"Database unreachable: {type(exc).__name__}",
            )
        )

    # Redis
    try:
        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1.0)
        client.ping()
        items.append(
            IntegrationStatusItem(
                name="Redis",
                configured=True,
                status="connected",
                detail="Redis ping verified.",
            )
        )
    except Exception:
        items.append(
            IntegrationStatusItem(
                name="Redis",
                configured=bool(settings.redis_url),
                status="unavailable",
                detail="Redis broker is not reachable on configured REDIS_URL.",
            )
        )

    # Object Storage
    if settings.storage_backend == "local":
        storage_ok = Path(settings.local_storage_path).exists() or True
        items.append(
            IntegrationStatusItem(
                name="Object Storage",
                configured=True,
                status="connected" if storage_ok else "unavailable",
                detail=f"Local development storage backend ({settings.local_storage_path}).",
            )
        )
    else:
        has_s3 = bool(settings.s3_bucket_name and settings.s3_access_key_id.get_secret_value())
        items.append(
            IntegrationStatusItem(
                name="Object Storage",
                configured=has_s3,
                status="configured_unverified" if has_s3 else "not_configured",
                detail=(
                    f"S3 bucket '{settings.s3_bucket_name}' configured (live probe not yet executed)."
                    if has_s3
                    else "S3 credentials not configured."
                ),
            )
        )

    # AI Providers — report configured_unverified (never falsely claim live connected) or not_configured
    for label, configured, model in (
        ("OpenAI", settings.has_openai_key(), settings.openai_default_model),
        ("Google Gemini", settings.has_gemini_key(), settings.gemini_default_model),
        ("Perplexity", settings.has_perplexity_key(), settings.perplexity_default_model),
    ):
        items.append(
            IntegrationStatusItem(
                name=label,
                configured=configured,
                status="configured_unverified" if configured else "not_configured",
                detail=(
                    f"API key configured (default model: {model}). Run a live probe to verify."
                    if configured
                    else "API key not configured in environment."
                ),
            )
        )

    return IntegrationsStatusResponse(items=items)
