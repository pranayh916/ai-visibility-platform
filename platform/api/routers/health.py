"""Health and readiness endpoints."""

from __future__ import annotations

import redis
from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.schemas import HealthResponse, ReadinessCheck, ReadinessResponse
from core.config import Settings, get_settings
from core.db import get_db

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
    )


@router.get("/health/ready", response_model=ReadinessResponse)
def readiness(
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ReadinessResponse:
    checks: dict[str, ReadinessCheck] = {}

    # Database check
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = ReadinessCheck(status="ok", detail="Database connection succeeded.")
    except Exception as exc:
        checks["database"] = ReadinessCheck(status="unavailable", detail=f"DB error: {type(exc).__name__}")

    # Redis check
    try:
        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1.5)
        client.ping()
        checks["redis"] = ReadinessCheck(status="ok", detail="Redis ping succeeded.")
    except Exception as exc:
        checks["redis"] = ReadinessCheck(
            status="unavailable",
            detail=f"Redis unreachable ({type(exc).__name__}).",
        )

    is_ready = checks["database"].status == "ok" and (
        checks["redis"].status == "ok" or settings.celery_task_always_eager
    )
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="ready" if is_ready else "not_ready", checks=checks)
