"""Share-of-Answers (SoA) deterministic metric engine with clustered intervals (P1-09)."""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.audits.claim_extractor import extract_claims_for_audit
from core.audits.models import (
    AiObservation,
    AuditRun,
    ExtractedClaim,
    PromptPanel,
    ShareOfAnswersReport,
)
from core.entities.models import Business

SOA_METHODOLOGY = (
    "Share-of-Answers = eligible observations matching target/competitor divided by total eligible "
    "observations (status='succeeded' with succeeded claim extraction). Failed, not_configured, "
    "budget_skipped, and empty responses are excluded and reported separately. Repeated runs per "
    "prompt are treated as clustered observations; 95% uncertainty intervals use cluster-robust "
    "standard errors across unique prompts (with Wilson fallback when cluster variance is zero)."
)


def _wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def compute_clustered_metric(
    cluster_outcomes: list[list[int]],
) -> dict[str, Any]:
    """Compute share, numerator, denominator, and 95% CI treating repeated runs per prompt as clustered."""
    denominator = sum(len(c) for c in cluster_outcomes)
    numerator = sum(sum(c) for c in cluster_outcomes)
    k = len(cluster_outcomes)

    if denominator == 0 or k == 0:
        return {
            "numerator": 0,
            "denominator": 0,
            "unique_prompts": 0,
            "share": None,
            "ci_low": None,
            "ci_high": None,
            "method": "clustered_prompt_se",
            "insufficient_sample": True,
        }

    p_hat = numerator / denominator
    cluster_means = [sum(c) / len(c) for c in cluster_outcomes if len(c) > 0]
    insufficient = k < 5 or denominator < 5

    if len(cluster_means) >= 2:
        mean_c = sum(cluster_means) / len(cluster_means)
        var_c = sum((m - mean_c) ** 2 for m in cluster_means) / (len(cluster_means) * (len(cluster_means) - 1))
        se = math.sqrt(var_c)
        if se > 0:
            ci_low = round(max(0.0, p_hat - 1.96 * se), 4)
            ci_high = round(min(1.0, p_hat + 1.96 * se), 4)
            method = "clustered_prompt_se"
        else:
            ci_low, ci_high = _wilson_interval(numerator, denominator)
            method = "wilson_fallback_zero_cluster_var"
    else:
        ci_low, ci_high = _wilson_interval(numerator, denominator)
        method = "wilson_single_cluster"

    return {
        "numerator": numerator,
        "denominator": denominator,
        "unique_prompts": len(cluster_means),
        "share": round(p_hat, 4),
        "ci_low": ci_low,
        "ci_high": ci_high,
        "method": method,
        "insufficient_sample": insufficient,
    }


def compute_and_store_share_of_answers(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    audit_run_id: uuid.UUID | None = None,
    reporting_period: str | None = None,
    execution_mode: str | None = None,
    provider: str | None = None,
) -> ShareOfAnswersReport:
    """Calculate Share-of-Answers (mention, recommendation, competitor, provider breakdown) & persist."""
    biz = db.scalar(
        select(Business).where(Business.tenant_id == tenant_id, Business.id == business_id)
    )
    if biz is None:
        raise ValueError("Business not found.")

    # Separate live vs mock observations: default production reporting to live only
    effective_mode = execution_mode
    audit_stmt = select(AuditRun).where(
        AuditRun.tenant_id == tenant_id, AuditRun.business_id == business_id
    )
    if audit_run_id is not None:
        audit_stmt = audit_stmt.where(AuditRun.id == audit_run_id)
        if execution_mode is not None:
            audit_stmt = audit_stmt.where(AuditRun.execution_mode == execution_mode)
    else:
        effective_mode = execution_mode or "live"
        audit_stmt = audit_stmt.where(AuditRun.execution_mode == effective_mode)
        if reporting_period:
            panel_ids = list(
                db.scalars(
                    select(PromptPanel.id).where(
                        PromptPanel.tenant_id == tenant_id,
                        PromptPanel.business_id == business_id,
                        PromptPanel.reporting_period == reporting_period,
                    )
                ).all()
            )
            if panel_ids:
                audit_stmt = audit_stmt.where(AuditRun.panel_id.in_(panel_ids))
            else:
                audit_stmt = audit_stmt.where(AuditRun.id == uuid.UUID(int=0))

    audits = list(db.scalars(audit_stmt).all())
    if effective_mode is None:
        effective_mode = audits[0].execution_mode if audits else "live"
    for a in audits:
        extract_claims_for_audit(db, tenant_id=tenant_id, audit_run_id=a.id)

    audit_ids = [a.id for a in audits]
    observations: list[AiObservation] = []
    claims_by_obs: dict[uuid.UUID, ExtractedClaim] = {}
    if audit_ids:
        obs_stmt = select(AiObservation).where(
            AiObservation.tenant_id == tenant_id,
            AiObservation.audit_run_id.in_(audit_ids),
        )
        if provider:
            obs_stmt = obs_stmt.where(AiObservation.provider == provider)
        observations = list(db.scalars(obs_stmt).all())
        claims = list(
            db.scalars(
                select(ExtractedClaim).where(
                    ExtractedClaim.tenant_id == tenant_id,
                    ExtractedClaim.audit_run_id.in_(audit_ids),
                )
            ).all()
        )
        claims_by_obs = {c.observation_id: c for c in claims}

    exclusions = {"failed": 0, "not_configured": 0, "budget_skipped": 0, "skipped_empty": 0}
    eligible_pairs: list[tuple[AiObservation, ExtractedClaim]] = []
    for obs in observations:
        if obs.status in exclusions:
            exclusions[obs.status] += 1
            continue
        if obs.status != "succeeded":
            exclusions["failed"] += 1
            continue
        claim = claims_by_obs.get(obs.id)
        if claim is None or claim.extraction_status != "succeeded":
            exclusions["skipped_empty"] += 1
            continue
        eligible_pairs.append((obs, claim))

    # Group by prompt cluster for clustered SE
    mention_clusters: dict[str, list[int]] = defaultdict(list)
    rec_clusters: dict[str, list[int]] = defaultdict(list)
    competitor_names: set[str] = set()
    by_surface_provider: dict[str, list[tuple[AiObservation, ExtractedClaim]]] = defaultdict(list)
    max_run_index = 1

    for obs, claim in eligible_pairs:
        cluster_key = str(obs.panel_item_id or obs.prompt_text)
        mention_clusters[cluster_key].append(1 if claim.target_brand_mentioned else 0)
        rec_clusters[cluster_key].append(1 if claim.brand_role == "recommended_provider" else 0)
        competitor_names.update(claim.competitor_mentions)
        by_surface_provider[f"{obs.surface}:{obs.provider}"].append((obs, claim))
        if obs.run_index > max_run_index:
            max_run_index = obs.run_index

    brand_mention_share = compute_clustered_metric(list(mention_clusters.values()))
    recommendation_share = compute_clustered_metric(list(rec_clusters.values()))

    competitor_shares: list[dict[str, Any]] = []
    for comp in sorted(competitor_names):
        comp_clusters: dict[str, list[int]] = defaultdict(list)
        for obs, claim in eligible_pairs:
            cluster_key = str(obs.panel_item_id or obs.prompt_text)
            comp_clusters[cluster_key].append(1 if comp in claim.competitor_mentions else 0)
        comp_metric = compute_clustered_metric(list(comp_clusters.values()))
        competitor_shares.append({"competitor_name": comp, **comp_metric})
    competitor_shares.sort(key=lambda x: -(x["numerator"] or 0))

    provider_breakdown: dict[str, Any] = {}
    for sp_key, sp_items in sorted(by_surface_provider.items()):
        sp_m: dict[str, list[int]] = defaultdict(list)
        sp_r: dict[str, list[int]] = defaultdict(list)
        for obs, claim in sp_items:
            ck = str(obs.panel_item_id or obs.prompt_text)
            sp_m[ck].append(1 if claim.target_brand_mentioned else 0)
            sp_r[ck].append(1 if claim.brand_role == "recommended_provider" else 0)
        provider_breakdown[sp_key] = {
            "brand_mention_share": compute_clustered_metric(list(sp_m.values())),
            "recommendation_share": compute_clustered_metric(list(sp_r.values())),
        }

    mode_tag = f"[MODE: {effective_mode.upper()}]"
    provider_tag = f" [PROVIDER: {provider}]" if provider else ""
    report = ShareOfAnswersReport(
        tenant_id=tenant_id,
        business_id=business_id,
        audit_run_id=audit_run_id,
        reporting_period=reporting_period or "all",
        target_brand_name=biz.name,
        total_observations=len(observations),
        eligible_observations=len(eligible_pairs),
        unique_prompts=len(mention_clusters),
        repeated_runs=max_run_index if eligible_pairs else 0,
        exclusions_json=exclusions,
        brand_mention_share=brand_mention_share,
        recommendation_share=recommendation_share,
        competitor_shares=competitor_shares,
        provider_breakdown=provider_breakdown,
        methodology=f"{mode_tag}{provider_tag} {SOA_METHODOLOGY}",
    )
    db.add(report)
    db.flush()
    return report
