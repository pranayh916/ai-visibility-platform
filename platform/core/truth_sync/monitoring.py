"""Automated Truth Monitoring, Snapshots, Observations & Drift Detection Engine (Modules B, C, D).

Strict reliability rules:
- Uses conditional HTTP (`If-None-Match` / `If-Modified-Since` / `304 Not Modified`) & normalized SHA-256.
- Respects `robots.txt` and full SSRF protection via `SecureWebsiteFetcher`.
- NEVER classifies a failed fetch or source outage as `missing_info` drift.
- NEVER treats low-confidence extraction (< schedule.min_confidence_for_drift) as confirmed drift.
- NEVER automatically overwrites verified `Fact` records.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from browser.fetcher import SecureWebsiteFetcher
from browser.policies import FetcherPolicyError, SSRFBlockedError
from core.db import set_tenant_rls_context
from core.entities.context import load_business_context
from core.evidence.models import EvidenceRecord
from core.evidence.service import create_evidence_record
from core.facts.ai_intelligence import extract_candidates_from_html
from core.facts.models import Fact, FactSource
from core.truth_sync.models import (
    DriftEvidence,
    DriftRecord,
    DriftScore,
    FactObservation,
    SourceCheckRun,
    SourceSnapshot,
    TruthSource,
)
from core.truth_sync.notifications import emit_truth_sync_notification
from core.truth_sync.registry import (
    evaluate_source_authority,
    get_or_create_monitoring_schedule,
)
from core.truth_sync.scoring import compute_drift_score


def normalize_content(raw_text: str) -> str:
    """Normalize whitespace for deterministic content-hash comparison."""
    return re.sub(r"\s+", " ", raw_text).strip()


def _record_drift_with_score(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    fact: Fact | None,
    observation: FactObservation | None,
    fact_key: str,
    fact_category: str,
    previous_value: str | None,
    newly_observed_value: str | None,
    drift_category: str,
    confidence: float,
    source_references: list[dict[str, object]],
    source_reliability_weight: int,
    evidence_record_id: uuid.UUID | None,
    recommended_action: str,
    ai_explanation: str | None = None,
) -> DriftRecord:
    sched = get_or_create_monitoring_schedule(db, tenant_id=tenant_id, business_id=business_id)
    breakdown = compute_drift_score(
        fact_key=fact_key,
        fact_category=fact_category,
        drift_category=drift_category,
        confidence=confidence,
        source_reliability_weight=source_reliability_weight,
        conflicting_sources_count=max(1, len(source_references)),
        unresolved_days=0,
        critical_threshold=sched.critical_threshold,
        high_threshold=sched.high_threshold,
        medium_threshold=sched.medium_threshold,
    )

    drift = DriftRecord(
        tenant_id=tenant_id,
        business_id=business_id,
        fact_id=fact.id if fact else None,
        observation_id=observation.id if observation else None,
        fact_key=fact_key,
        previous_value=previous_value,
        newly_observed_value=newly_observed_value,
        source_references=source_references,
        drift_category=drift_category,
        severity=breakdown.severity,
        confidence=confidence,
        status="detected",
        recommended_action=recommended_action,
        ai_explanation=ai_explanation,
    )
    db.add(drift)
    db.flush()

    db.add(
        DriftScore(
            tenant_id=tenant_id,
            drift_id=drift.id,
            total_score=breakdown.total_score,
            computed_severity=breakdown.severity,
            factors_json=breakdown.factors,
            formula_version=breakdown.formula_version,
        )
    )
    if evidence_record_id is not None:
        db.add(
            DriftEvidence(
                tenant_id=tenant_id,
                drift_id=drift.id,
                evidence_record_id=evidence_record_id,
            )
        )
    db.flush()

    if breakdown.severity == "critical" and sched.notify_on_critical:
        emit_truth_sync_notification(
            db,
            tenant_id=tenant_id,
            event_type="drift.critical_detected",
            idempotency_key=f"drift-notify:{drift.id}:critical",
            payload={"drift_id": str(drift.id), "business_id": str(business_id), "fact_key": fact_key},
        )
    elif breakdown.severity == "high" and sched.notify_on_high:
        emit_truth_sync_notification(
            db,
            tenant_id=tenant_id,
            event_type="drift.high_detected",
            idempotency_key=f"drift-notify:{drift.id}:high",
            payload={"drift_id": str(drift.id), "business_id": str(business_id), "fact_key": fact_key},
        )
    from core.agent_layer.read_service import invalidate_agent_read_cache

    invalidate_agent_read_cache(tenant_id, business_id)
    return drift


def check_truth_source(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    source_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
    fetcher: SecureWebsiteFetcher | None = None,
) -> SourceCheckRun:
    """Execute a single SSRF-safe, conditional-HTTP monitoring check on a TruthSource."""
    set_tenant_rls_context(db, tenant_id)
    src = db.scalar(
        select(TruthSource).where(TruthSource.tenant_id == tenant_id, TruthSource.id == source_id)
    )
    if src is None:
        raise ValueError("Truth source not found.")
    if not src.source_url:
        raise ValueError("Truth source has no URL configured for HTTP monitoring.")

    now = datetime.now(UTC)
    run = SourceCheckRun(
        tenant_id=tenant_id,
        business_id=src.business_id,
        truth_source_id=src.id,
        status="running",
        started_at=now,
    )
    db.add(run)
    db.flush()

    sched = get_or_create_monitoring_schedule(db, tenant_id=tenant_id, business_id=src.business_id)
    biz_ctx = load_business_context(db, tenant_id=tenant_id, business_id=src.business_id)
    safe_fetcher = fetcher or SecureWebsiteFetcher()

    try:
        fetch_ev = safe_fetcher.fetch(
            src.source_url,
            respect_robots=True,
            if_none_match=src.http_etag,
            if_modified_since=src.http_last_modified,
        )
    except SSRFBlockedError as exc:
        src.last_checked_at = now
        src.status = "error"
        src.last_error = f"SSRF blocked: {exc}"
        run.status = "blocked_ssrf"
        run.error_message = str(exc)
        run.completed_at = datetime.now(UTC)
        db.flush()
        return run
    except (FetcherPolicyError, httpx.HTTPError) as exc:
        # CRITICAL: Failed fetch / outage must NEVER create missing_info drift!
        src.last_checked_at = now
        src.status = "error"
        src.last_error = str(exc)
        run.status = "failed_fetch"
        run.error_message = str(exc)
        run.completed_at = datetime.now(UTC)
        if sched.notify_on_source_failure:
            emit_truth_sync_notification(
                db,
                tenant_id=tenant_id,
                event_type="source.monitoring_failed",
                idempotency_key=f"source-fail:{src.id}:{now.strftime('%Y%m%d%H')}",
                payload={"source_id": str(src.id), "error": str(exc)[:300]},
            )
        db.flush()
        return run

    src.last_checked_at = now
    run.http_status_code = fetch_ev.status_code

    # Non-2xx (except 304) is a fetch error, NOT missing business information
    if fetch_ev.status_code >= 400:
        src.status = "error"
        src.last_error = f"HTTP {fetch_ev.status_code}"
        run.status = "failed_fetch"
        run.error_message = f"HTTP {fetch_ev.status_code}"
        run.completed_at = datetime.now(UTC)
        db.flush()
        return run

    src.last_successful_check_at = now
    src.last_error = None
    if src.is_enabled:
        src.status = "active"

    # 304 Not Modified -> skip re-downloading / re-extracting
    if fetch_ev.not_modified:
        run.status = "succeeded_unchanged"
        run.completed_at = datetime.now(UTC)
        db.flush()
        return run

    raw_html = fetch_ev.body.decode("utf-8", errors="replace")
    normalized = normalize_content(raw_html)
    norm_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    if src.last_content_hash == norm_hash:
        src.http_etag = fetch_ev.etag or src.http_etag
        src.http_last_modified = fetch_ev.last_modified or src.http_last_modified
        run.status = "succeeded_unchanged"
        run.completed_at = datetime.now(UTC)
        db.flush()
        return run

    # Content changed -> archive evidence & create immutable SourceSnapshot
    ev_rec = create_evidence_record(
        db,
        tenant_id=tenant_id,
        business_id=src.business_id,
        actor_user_id=actor_user_id or uuid.UUID(int=0),
        evidence_type="official_website",
        source_name=f"Truth Monitor Snapshot: {src.source_name}",
        source_url=fetch_ev.final_url,
        notes=f"Normalized SHA-256={norm_hash[:12]}, HTTP {fetch_ev.status_code}",
        content_text=raw_html[:8000],
    ) if actor_user_id is not None else None

    if ev_rec is None:
        ev_rec = EvidenceRecord(
            tenant_id=tenant_id,
            business_id=src.business_id,
            source_type="truth_monitor_snapshot",
            source_ref=fetch_ev.final_url,
            content_sha256=norm_hash,
            metadata_json={
                "source_id": str(src.id),
                "http_status": fetch_ev.status_code,
                "business_name": biz_ctx.name,
                "trade_category": biz_ctx.trade_category,
                "country": biz_ctx.country,
            },
            evidence_type="official_website",
            source_name=f"Truth Monitor Snapshot: {src.source_name}",
            verification_status="unverified",
        )
        db.add(ev_rec)
        db.flush()

    prev_snapshot = db.scalar(
        select(SourceSnapshot)
        .where(
            SourceSnapshot.tenant_id == tenant_id,
            SourceSnapshot.truth_source_id == src.id,
        )
        .order_by(SourceSnapshot.captured_at.desc())
        .limit(1)
    )

    candidates = extract_candidates_from_html(raw_html)
    snapshot = SourceSnapshot(
        tenant_id=tenant_id,
        truth_source_id=src.id,
        business_id=src.business_id,
        evidence_record_id=ev_rec.id,
        http_status_code=fetch_ev.status_code,
        content_sha256=norm_hash,
        http_etag=fetch_ev.etag,
        http_last_modified=fetch_ev.last_modified,
        changed_from_previous=True,
        extracted_facts_json=[c.model_dump() for c in candidates],
    )
    db.add(snapshot)
    db.flush()

    src.http_etag = fetch_ev.etag
    src.http_last_modified = fetch_ev.last_modified
    src.last_content_hash = norm_hash
    src.last_modified_at = now
    run.snapshot_id = snapshot.id

    # Load existing Fact Vault records for this business
    existing_facts = {
        f.fact_key.lower(): f
        for f in db.scalars(
            select(Fact).where(Fact.tenant_id == tenant_id, Fact.business_id == src.business_id)
        ).all()
    }

    obs_count = 0
    drift_count = 0
    observed_keys: set[str] = set()

    for cand in candidates:
        k_lower = cand.fact_key.lower()
        observed_keys.add(k_lower)
        matched_fact = existing_facts.get(k_lower)

        if matched_fact is None:
            obs_type = "new_fact"
        elif cand.confidence < sched.min_confidence_for_drift:
            obs_type = "uncertain_fact"
        elif matched_fact.fact_value.strip().lower() == cand.fact_value.strip().lower():
            obs_type = "unchanged_fact"
        else:
            obs_type = "changed_fact"

        obs = FactObservation(
            tenant_id=tenant_id,
            business_id=src.business_id,
            related_fact_id=matched_fact.id if matched_fact else None,
            truth_source_id=src.id,
            snapshot_id=snapshot.id,
            fact_category=cand.category,
            fact_key=cand.fact_key,
            observed_value=cand.fact_value,
            observation_type=obs_type,
            extraction_method=(
                "deterministic_jsonld"
                if (cand.source_excerpt or "").startswith("JSON-LD")
                else "deterministic_html"
            ),
            confidence_score=cand.confidence,
            review_status="unreviewed",
        )
        db.add(obs)
        db.flush()
        obs_count += 1

        # Create value_drift only when verified/existing fact differs AND confidence meets threshold
        if (
            obs_type == "changed_fact"
            and matched_fact is not None
            and cand.confidence >= sched.min_confidence_for_drift
        ):
            auth = evaluate_source_authority(src, cand.category)
            _record_drift_with_score(
                db,
                tenant_id=tenant_id,
                business_id=src.business_id,
                fact=matched_fact,
                observation=obs,
                fact_key=matched_fact.fact_key,
                fact_category=matched_fact.category,
                previous_value=matched_fact.fact_value,
                newly_observed_value=cand.fact_value,
                drift_category="value_drift",
                confidence=cand.confidence,
                source_references=[
                    {
                        "source_id": str(src.id),
                        "source_name": src.source_name,
                        "source_url": src.source_url,
                        "authority": auth,
                    }
                ],
                source_reliability_weight=int(str(auth["effective_weight"])),
                evidence_record_id=ev_rec.id,
                recommended_action=(
                    f"Review '{matched_fact.fact_key}' change from '{matched_fact.fact_value}' "
                    f"to '{cand.fact_value}' and propose a Verified Fix if confirmed."
                ),
            )
            drift_count += 1

    # Detect missing_info drift if a key was present in the PREVIOUS snapshot from this source and disappeared
    if prev_snapshot is not None:
        prev_keys = {
            str(item.get("fact_key", "")).lower(): item
            for item in (prev_snapshot.extracted_facts_json or [])
            if isinstance(item, dict) and item.get("fact_key")
        }
        for missing_key, prev_item in prev_keys.items():
            if missing_key not in observed_keys:
                matched_fact = existing_facts.get(missing_key)
                obs = FactObservation(
                    tenant_id=tenant_id,
                    business_id=src.business_id,
                    related_fact_id=matched_fact.id if matched_fact else None,
                    truth_source_id=src.id,
                    snapshot_id=snapshot.id,
                    fact_category=str(prev_item.get("category", "identity")),
                    fact_key=str(prev_item.get("fact_key", missing_key)),
                    observed_value=None,
                    observation_type="missing_fact",
                    extraction_method="snapshot_diff",
                    confidence_score=0.80,
                )
                db.add(obs)
                db.flush()
                obs_count += 1

                auth = evaluate_source_authority(src, obs.fact_category)
                _record_drift_with_score(
                    db,
                    tenant_id=tenant_id,
                    business_id=src.business_id,
                    fact=matched_fact,
                    observation=obs,
                    fact_key=obs.fact_key,
                    fact_category=obs.fact_category,
                    previous_value=str(prev_item.get("fact_value", "")),
                    newly_observed_value=None,
                    drift_category="missing_info",
                    confidence=0.80,
                    source_references=[{"source_id": str(src.id), "source_name": src.source_name}],
                    source_reliability_weight=int(str(auth["effective_weight"])),
                    evidence_record_id=ev_rec.id,
                    recommended_action=f"Verify why '{obs.fact_key}' is no longer present on {src.source_name}.",
                )
                drift_count += 1

    run.observations_created = obs_count
    run.drifts_detected = drift_count
    run.status = "succeeded_changed"
    run.completed_at = datetime.now(UTC)
    db.flush()
    return run


def detect_stale_and_unsupported_drifts(
    db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID
) -> list[DriftRecord]:
    """Detect stale_info (unreviewed past threshold) and unsupported_info (verified fact lacking evidence)."""
    set_tenant_rls_context(db, tenant_id)
    sched = get_or_create_monitoring_schedule(db, tenant_id=tenant_id, business_id=business_id)
    cutoff = datetime.now(UTC) - timedelta(days=sched.stale_review_days)
    created: list[DriftRecord] = []

    facts = list(
        db.scalars(
            select(Fact).where(
                Fact.tenant_id == tenant_id,
                Fact.business_id == business_id,
                Fact.verification_status == "verified",
            )
        ).all()
    )
    for fact in facts:
        if fact.verified_at is not None:
            v_at = fact.verified_at if fact.verified_at.tzinfo else fact.verified_at.replace(tzinfo=UTC)
            if v_at < cutoff:
                created.append(
                    _record_drift_with_score(
                        db,
                        tenant_id=tenant_id,
                        business_id=business_id,
                        fact=fact,
                        observation=None,
                        fact_key=fact.fact_key,
                        fact_category=fact.category,
                        previous_value=fact.fact_value,
                        newly_observed_value=None,
                        drift_category="stale_info",
                        confidence=0.90,
                        source_references=[{"source_type": "fact_vault_review_policy"}],
                        source_reliability_weight=16,
                        evidence_record_id=None,
                        recommended_action=f"Fact '{fact.fact_key}' exceeded {sched.stale_review_days}-day review window.",
                    )
                )

        ev_count = len(
            list(
                db.scalars(
                    select(FactSource.id).where(
                        FactSource.tenant_id == tenant_id, FactSource.fact_id == fact.id
                    )
                ).all()
            )
        )
        if ev_count == 0:
            created.append(
                _record_drift_with_score(
                    db,
                    tenant_id=tenant_id,
                    business_id=business_id,
                    fact=fact,
                    observation=None,
                    fact_key=fact.fact_key,
                    fact_category=fact.category,
                    previous_value=fact.fact_value,
                    newly_observed_value=None,
                    drift_category="unsupported_info",
                    confidence=0.95,
                    source_references=[{"source_type": "evidence_audit"}],
                    source_reliability_weight=18,
                    evidence_record_id=None,
                    recommended_action=f"Attach verified supporting evidence to '{fact.fact_key}'.",
                )
            )
    return created
