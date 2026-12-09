"""Truth Source Registry & Monitoring Schedule service (Phase 3 Module A)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from browser.policies import (
    ALLOWED_SCHEMES,
    BLOCKED_HOSTNAMES,
    BLOCKED_SUFFIXES,
    SSRFBlockedError,
    is_ip_blocked,
    validate_url_and_resolve,
)
from core.db import set_tenant_rls_context
from core.identity.service import record_audit_event
from core.truth_sync.models import MonitoringSchedule, TruthSource

VALID_SOURCE_TYPES = frozenset(
    {
        "official_website",
        "location_page",
        "uploaded_document",
        "authorized_api",
        "approved_profile",
        "other",
    }
)
VALID_TRUST_LEVELS = frozenset({"primary", "high", "medium", "advisory"})
VALID_OWNERSHIP = frozenset({"business_owned", "third_party_approved", "regulator"})


class TruthSourceError(ValueError):
    """Domain error for Truth Source Registry operations."""


def validate_source_url_static(url: str) -> str:
    """Static URL/SSRF validation for registration time (live DNS is re-checked on fetch)."""
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise SSRFBlockedError(f"Unsupported URL scheme: '{parsed.scheme}'.")
    if not parsed.hostname:
        raise SSRFBlockedError("Source URL must include a hostname.")
    if parsed.username or parsed.password:
        raise SSRFBlockedError("Embedded URL credentials are not allowed.")
    host = parsed.hostname.lower().rstrip(".")
    if host in BLOCKED_HOSTNAMES or host.endswith(BLOCKED_SUFFIXES):
        raise SSRFBlockedError(f"Blocked internal/local hostname: '{host}'.")
    try:
        if is_ip_blocked(host):
            raise SSRFBlockedError(f"Blocked non-public IP address: '{host}'.")
    except ValueError as exc:
        if isinstance(exc, SSRFBlockedError):
            raise
    return url.strip()


def evaluate_source_authority(source: TruthSource, fact_category: str) -> dict[str, object]:
    """Explainable context-aware authority evaluation for a source & fact category."""
    scopes = [str(s).lower() for s in (source.authority_scopes or [])]
    in_scope = (not scopes) or (fact_category.lower() in scopes)
    base_weight = {"primary": 20, "high": 16, "medium": 11, "advisory": 6}.get(
        source.trust_classification, 10
    )
    effective_weight = base_weight if in_scope else max(4, base_weight // 2)
    explanation = (
        f"Source '{source.source_name}' ({source.trust_classification}, {source.source_ownership}) "
        + (
            f"is in-scope for '{fact_category}' facts."
            if in_scope
            else f"is outside its primary authority scopes {scopes} for '{fact_category}' (treated as advisory)."
        )
    )
    return {
        "in_scope": in_scope,
        "base_weight": base_weight,
        "effective_weight": effective_weight,
        "explanation": explanation,
    }


def register_truth_source(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    source_type: str,
    source_name: str,
    source_url: str | None = None,
    source_ownership: str = "business_owned",
    trust_classification: str = "high",
    authority_scopes: list[str] | None = None,
    monitoring_frequency_hours: int = 24,
    dns_resolver: Callable[[str, int], list[str]] | None = None,
) -> TruthSource:
    set_tenant_rls_context(db, tenant_id)
    if source_type not in VALID_SOURCE_TYPES:
        raise TruthSourceError(f"Unsupported source_type '{source_type}'.")
    if trust_classification not in VALID_TRUST_LEVELS:
        raise TruthSourceError(f"Unsupported trust_classification '{trust_classification}'.")
    if source_ownership not in VALID_OWNERSHIP:
        raise TruthSourceError(f"Unsupported source_ownership '{source_ownership}'.")
    if monitoring_frequency_hours < 1 or monitoring_frequency_hours > 720:
        raise TruthSourceError("monitoring_frequency_hours must be between 1 and 720.")

    clean_url: str | None = None
    if source_url:
        if dns_resolver is not None:
            clean_url, _ = validate_url_and_resolve(source_url, dns_resolver=dns_resolver)
        else:
            clean_url = validate_source_url_static(source_url)

    src = TruthSource(
        tenant_id=tenant_id,
        business_id=business_id,
        source_type=source_type,
        source_name=source_name.strip(),
        source_url=clean_url,
        source_ownership=source_ownership,
        trust_classification=trust_classification,
        authority_scopes=authority_scopes or [],
        monitoring_frequency_hours=monitoring_frequency_hours,
        is_enabled=True,
        status="active",
    )
    db.add(src)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="truth_source.registered",
        resource_type="truth_source",
        resource_id=str(src.id),
        details={"source_type": source_type, "trust_classification": trust_classification},
    )
    return src


def list_truth_sources(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> list[TruthSource]:
    set_tenant_rls_context(db, tenant_id)
    stmt = (
        select(TruthSource)
        .where(TruthSource.tenant_id == tenant_id, TruthSource.business_id == business_id)
        .order_by(TruthSource.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(stmt).all())


def get_truth_source(
    db: Session, *, tenant_id: uuid.UUID, source_id: uuid.UUID
) -> TruthSource | None:
    set_tenant_rls_context(db, tenant_id)
    return db.scalar(
        select(TruthSource).where(TruthSource.tenant_id == tenant_id, TruthSource.id == source_id)
    )


def update_truth_source(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    source_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    source_name: str | None = None,
    trust_classification: str | None = None,
    authority_scopes: list[str] | None = None,
    monitoring_frequency_hours: int | None = None,
    is_enabled: bool | None = None,
) -> TruthSource:
    set_tenant_rls_context(db, tenant_id)
    src = get_truth_source(db, tenant_id=tenant_id, source_id=source_id)
    if src is None:
        raise TruthSourceError("Truth source not found.")

    if source_name is not None:
        src.source_name = source_name.strip()
    if trust_classification is not None:
        if trust_classification not in VALID_TRUST_LEVELS:
            raise TruthSourceError(f"Unsupported trust_classification '{trust_classification}'.")
        src.trust_classification = trust_classification
    if authority_scopes is not None:
        src.authority_scopes = authority_scopes
    if monitoring_frequency_hours is not None:
        src.monitoring_frequency_hours = monitoring_frequency_hours
    if is_enabled is not None:
        src.is_enabled = is_enabled
        src.status = "active" if is_enabled else "paused"
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="truth_source.updated",
        resource_type="truth_source",
        resource_id=str(src.id),
        details={"is_enabled": src.is_enabled, "status": src.status},
    )
    return src


def get_or_create_monitoring_schedule(
    db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID
) -> MonitoringSchedule:
    set_tenant_rls_context(db, tenant_id)
    sched = db.scalar(
        select(MonitoringSchedule).where(
            MonitoringSchedule.tenant_id == tenant_id,
            MonitoringSchedule.business_id == business_id,
        )
    )
    if sched is None:
        sched = MonitoringSchedule(
            tenant_id=tenant_id,
            business_id=business_id,
            is_active=True,
            next_run_at=datetime.now(UTC) + timedelta(hours=24),
        )
        db.add(sched)
        db.flush()
    return sched


def set_monitoring_active(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    is_active: bool,
    default_frequency_hours: int | None = None,
    stale_review_days: int | None = None,
    min_confidence_for_drift: float | None = None,
    critical_threshold: int | None = None,
    high_threshold: int | None = None,
    medium_threshold: int | None = None,
    notify_on_critical: bool | None = None,
    notify_on_high: bool | None = None,
    notify_on_source_failure: bool | None = None,
) -> MonitoringSchedule:
    sched = get_or_create_monitoring_schedule(db, tenant_id=tenant_id, business_id=business_id)
    sched.is_active = is_active
    if default_frequency_hours is not None:
        sched.default_frequency_hours = default_frequency_hours
    if stale_review_days is not None:
        sched.stale_review_days = stale_review_days
    if min_confidence_for_drift is not None:
        sched.min_confidence_for_drift = min_confidence_for_drift
    if critical_threshold is not None:
        sched.critical_threshold = critical_threshold
    if high_threshold is not None:
        sched.high_threshold = high_threshold
    if medium_threshold is not None:
        sched.medium_threshold = medium_threshold
    if notify_on_critical is not None:
        sched.notify_on_critical = notify_on_critical
    if notify_on_high is not None:
        sched.notify_on_high = notify_on_high
    if notify_on_source_failure is not None:
        sched.notify_on_source_failure = notify_on_source_failure
    if is_active:
        sched.next_run_at = datetime.now(UTC) + timedelta(hours=sched.default_frequency_hours)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="monitoring.started" if is_active else "monitoring.paused",
        resource_type="monitoring_schedule",
        resource_id=str(sched.id),
        details={"is_active": is_active, "frequency_hours": sched.default_frequency_hours},
    )
    return sched
