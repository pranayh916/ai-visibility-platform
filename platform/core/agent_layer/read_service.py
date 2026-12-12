"""Controlled Agent Read Layer service with strict trust filtering, conflict surfacing & tenant-safe cache."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.agent_layer.models import AgentAccessLog
from core.db import set_tenant_rls_context
from core.entities.context import build_business_context
from core.entities.models import Business, BusinessLocation
from core.evidence.models import EvidenceRecord
from core.facts.models import Fact, FactSource
from core.truth_sync.models import DriftRecord


class AgentEvidenceRef(BaseModel):
    evidence_type: str
    source_name: str | None = None
    source_url: str | None = None
    verification_status: str
    reviewed_at: datetime | None = None


class AgentReadableFact(BaseModel):
    fact_id: str
    category: str
    fact_key: str
    fact_value: str
    structured_value: dict[str, object] | None = None
    location_id: str | None = None
    verification_status: str
    version: int
    verified_at: datetime | None = None
    expires_at: datetime | None = None
    evidence_refs: list[AgentEvidenceRef] = Field(default_factory=list)


class AgentConflictAlert(BaseModel):
    category: str
    fact_key: str
    location_id: str | None = None
    distinct_verified_values: list[str]
    message: str
    observed_values: list[str] = Field(default_factory=list)
    source_references: list[dict[str, object]] = Field(default_factory=list)


class AgentBusinessFactsResponse(BaseModel):
    schema_version: str = "2026-12-01"
    business_id: str
    business_name: str
    trade_category: str
    location_display: str | None = None
    country: str | None = None
    location_id: str | None = None
    retrieved_at: datetime
    total_verified_facts: int
    returned_count: int
    limit: int
    offset: int
    facts: list[AgentReadableFact] = Field(default_factory=list)
    missing_or_unverified_keys: list[dict[str, str]] = Field(default_factory=list)
    conflict_alerts: list[AgentConflictAlert] = Field(default_factory=list)
    trust_policy_notice: str = (
        "Only human-verified, non-expired facts are returned. Draft, AI-generated unverified, "
        "rejected, and expired facts are excluded."
    )


_CACHE_LOCK = threading.Lock()
_CACHE_TTL_SECONDS = 30.0
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def invalidate_agent_read_cache(tenant_id: uuid.UUID, business_id: uuid.UUID | None = None) -> None:
    """Invalidate tenant-scoped Agent Read Layer cache after verified fact changes."""
    prefix = f"{tenant_id}:" + (f"{business_id}:" if business_id else "")
    with _CACHE_LOCK:
        for k in [k for k in _CACHE if k.startswith(prefix)]:
            _CACHE.pop(k, None)


def _cache_key(
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    category: str | None,
    location_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> str:
    return f"{tenant_id}:{business_id}:{category or '*'}:{location_id or '*'}:{limit}:{offset}"


def get_verified_business_facts_for_agent(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    category: str | None = None,
    location_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
    use_cache: bool = True,
) -> AgentBusinessFactsResponse | None:
    """Retrieve verified, non-expired facts for external AI agents with provenance & conflict alerts."""
    set_tenant_rls_context(db, tenant_id)
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    key = _cache_key(tenant_id, business_id, category, location_id, bounded_limit, bounded_offset)
    if use_cache:
        with _CACHE_LOCK:
            cached = _CACHE.get(key)
            if cached is not None and cached[0] > time.monotonic():
                return AgentBusinessFactsResponse.model_validate(cached[1])

    biz = db.scalar(
        select(Business).where(Business.tenant_id == tenant_id, Business.id == business_id)
    )
    if biz is None:
        return None

    if location_id is not None:
        loc = db.scalar(
            select(BusinessLocation).where(
                BusinessLocation.tenant_id == tenant_id,
                BusinessLocation.business_id == business_id,
                BusinessLocation.id == location_id,
            )
        )
        if loc is None:
            return None

    stmt = select(Fact).where(Fact.tenant_id == tenant_id, Fact.business_id == business_id)
    if category:
        stmt = stmt.where(Fact.category == category)
    if location_id is not None:
        stmt = stmt.where(Fact.location_id == location_id)
    all_facts = list(db.scalars(stmt.order_by(Fact.category.asc(), Fact.fact_key.asc())).all())

    now = datetime.now(UTC)
    verified_facts: list[Fact] = []
    missing_or_unverified: list[dict[str, str]] = []

    for f in all_facts:
        is_expired = False
        if f.expires_at is not None:
            exp = f.expires_at if f.expires_at.tzinfo else f.expires_at.replace(tzinfo=UTC)
            is_expired = exp <= now

        if f.verification_status == "verified" and not is_expired:
            verified_facts.append(f)
        else:
            status_label = "expired" if is_expired else f.verification_status
            missing_or_unverified.append(
                {
                    "category": f.category,
                    "fact_key": f.fact_key,
                    "status": status_label,
                }
            )

    # Detect conflicts among verified facts with the same (category, fact_key, location_id)
    grouped: dict[tuple[str, str, str | None], list[Fact]] = {}
    for vf in verified_facts:
        gk = (vf.category, vf.fact_key.lower(), str(vf.location_id) if vf.location_id else None)
        grouped.setdefault(gk, []).append(vf)

    conflict_alerts: list[AgentConflictAlert] = []
    for (cat, fkey, loc_str), group in grouped.items():
        distinct_vals = list(dict.fromkeys(g.fact_value.strip() for g in group))
        if len(distinct_vals) > 1:
            conflict_alerts.append(
                AgentConflictAlert(
                    category=cat,
                    fact_key=fkey,
                    location_id=loc_str,
                    distinct_verified_values=distinct_vals,
                    message=f"Multiple conflicting verified values exist for '{fkey}'; returning all.",
                )
            )

    # Surface active Phase 3 Truth Sync drift alerts for this business
    open_drifts = list(
        db.scalars(
            select(DriftRecord).where(
                DriftRecord.tenant_id == tenant_id,
                DriftRecord.business_id == business_id,
                DriftRecord.status.in_(
                    ("detected", "under_review", "confirmed_drift", "change_proposed")
                ),
            )
        ).all()
    )
    for dr in open_drifts:
        vals = [v for v in (dr.previous_value, dr.newly_observed_value) if v]
        conflict_alerts.append(
            AgentConflictAlert(
                category="truth_sync",
                fact_key=dr.fact_key,
                location_id=None,
                distinct_verified_values=[],
                message=(
                    f"Active Truth Sync drift ({dr.drift_category}, severity={dr.severity}, status={dr.status}) "
                    f"detected for '{dr.fact_key}'."
                ),
                source_references=list(dr.source_references or []),
                observed_values=list(dict.fromkeys(vals)),
            )
        )

    page = verified_facts[bounded_offset : bounded_offset + bounded_limit]
    fact_ids = [f.id for f in page]
    evidence_map: dict[uuid.UUID, list[AgentEvidenceRef]] = {fid: [] for fid in fact_ids}

    if fact_ids:
        rows = db.execute(
            select(FactSource.fact_id, EvidenceRecord)
            .join(
                EvidenceRecord,
                (FactSource.tenant_id == EvidenceRecord.tenant_id)
                & (FactSource.evidence_record_id == EvidenceRecord.id),
            )
            .where(
                FactSource.tenant_id == tenant_id,
                FactSource.fact_id.in_(fact_ids),
                EvidenceRecord.verification_status != "rejected",
            )
        ).all()
        for fid, ev in rows:
            evidence_map[fid].append(
                AgentEvidenceRef(
                    evidence_type=ev.evidence_type,
                    source_name=ev.source_name,
                    source_url=ev.source_ref if ev.source_ref.startswith(("http://", "https://")) else None,
                    verification_status=ev.verification_status,
                    reviewed_at=ev.reviewed_at,
                )
            )

    readable = [
        AgentReadableFact(
            fact_id=str(f.id),
            category=f.category,
            fact_key=f.fact_key,
            fact_value=f.fact_value,
            structured_value=f.structured_value,
            location_id=str(f.location_id) if f.location_id else None,
            verification_status=f.verification_status,
            version=f.current_version,
            verified_at=f.verified_at,
            expires_at=f.expires_at,
            evidence_refs=evidence_map.get(f.id, []),
        )
        for f in page
    ]

    biz_ctx = build_business_context(biz)
    resp = AgentBusinessFactsResponse(
        business_id=str(biz.id),
        business_name=biz_ctx.name,
        trade_category=biz_ctx.trade_category,
        location_display=biz_ctx.location_display,
        country=biz_ctx.country,
        location_id=str(location_id) if location_id else None,
        retrieved_at=now,
        total_verified_facts=len(verified_facts),
        returned_count=len(readable),
        limit=bounded_limit,
        offset=bounded_offset,
        facts=readable,
        missing_or_unverified_keys=missing_or_unverified,
        conflict_alerts=conflict_alerts,
    )
    if use_cache:
        ttl = _CACHE_TTL_SECONDS
        expiries = [f.expires_at for f in readable if f.expires_at is not None]
        if expiries:
            earliest = min(
                exp if exp.tzinfo else exp.replace(tzinfo=UTC)
                for exp in expiries
            )
            ttl = min(ttl, max(0.0, (earliest - now).total_seconds()))
        if ttl <= 0:
            return resp
        with _CACHE_LOCK:
            _CACHE[key] = (time.monotonic() + ttl, resp.model_dump(mode="json"))
    return resp


def record_agent_access_log(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID | None,
    credential_id: uuid.UUID | None,
    endpoint: str,
    http_method: str,
    status_code: int,
    fact_count_returned: int,
    requested_categories: list[str] | None,
    correlation_id: str | None,
    latency_ms: int,
) -> AgentAccessLog:
    set_tenant_rls_context(db, tenant_id)
    row = AgentAccessLog(
        tenant_id=tenant_id,
        business_id=business_id,
        credential_id=credential_id,
        endpoint=endpoint,
        http_method=http_method,
        status_code=status_code,
        fact_count_returned=fact_count_returned,
        requested_categories=requested_categories or [],
        correlation_id=correlation_id,
        latency_ms=latency_ms,
    )
    db.add(row)
    db.flush()
    return row
