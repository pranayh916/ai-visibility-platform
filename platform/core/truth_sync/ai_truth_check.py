"""AI Answer Truth Check integrating Phase 1 ExtractedClaim with Phase 2 Verified Facts (Module G)."""

from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.audits.models import ExtractedClaim
from core.db import set_tenant_rls_context
from core.entities.context import load_business_context
from core.facts.models import Fact
from core.truth_sync.models import DriftRecord, FactObservation
from core.truth_sync.monitoring import _record_drift_with_score

PHONE_RE = re.compile(r"(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{2,4}\)?[-.\s]?)?\d{3,5}[-.\s]?\d{3,5}")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _digits_only(val: str) -> str:
    return re.sub(r"\D+", "", val)


def _phones_conflict(verified_digits: str, candidate_digits: str) -> bool:
    if not verified_digits or not (7 <= len(candidate_digits) <= 15):
        return False
    if verified_digits == candidate_digits:
        return False
    if len(verified_digits) >= 7 and len(candidate_digits) >= 7:
        if verified_digits.endswith(candidate_digits) or candidate_digits.endswith(verified_digits):
            return False
    return True


def run_ai_answer_truth_check(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
) -> list[DriftRecord]:
    """Compare Phase 1 ExtractedClaim records against verified Phase 2 Facts to detect AI answer drift."""
    set_tenant_rls_context(db, tenant_id)
    verified_facts = list(
        db.scalars(
            select(Fact).where(
                Fact.tenant_id == tenant_id,
                Fact.business_id == business_id,
                Fact.verification_status == "verified",
            )
        ).all()
    )
    if not verified_facts:
        return []

    biz_ctx = load_business_context(db, tenant_id=tenant_id, business_id=business_id)
    claims = list(
        db.scalars(
            select(ExtractedClaim).where(
                ExtractedClaim.tenant_id == tenant_id,
                ExtractedClaim.business_id == business_id,
            )
        ).all()
    )
    fact_by_key = {f.fact_key.lower(): f for f in verified_facts}
    drifts: list[DriftRecord] = []

    hours_fact = (
        fact_by_key.get("opening_hours")
        or fact_by_key.get("business_hours")
        or fact_by_key.get("school_hours")
        or fact_by_key.get("store_hours")
        or fact_by_key.get("emergency_service")
        or next((f for f in verified_facts if f.category.lower() == "opening_hours"), None)
    )
    phone_fact = (
        fact_by_key.get("primary_phone")
        or fact_by_key.get("phone")
        or next(
            (f for f in verified_facts if f.category.lower() == "contact" and "phone" in f.fact_key.lower()),
            None,
        )
    )
    email_fact = (
        fact_by_key.get("primary_email")
        or fact_by_key.get("email")
        or next(
            (f for f in verified_facts if f.category.lower() == "contact" and "email" in f.fact_key.lower()),
            None,
        )
    )

    for claim in claims:
        all_statements = [str(s) for s in (claim.factual_claims or [])] + [
            str(s) for s in (claim.services_claimed or [])
        ]
        raw_joined = " ".join(all_statements)
        joined = raw_joined.lower()
        if not joined.strip():
            continue

        # 1. Check operating hours contradiction against verified hours fact
        if hours_fact is not None and "24/7" in hours_fact.fact_value.lower():
            if any(phrase in joined for phrase in ("only normal working hours", "no emergency", "9am-5pm only", "closed weekends")):
                obs = FactObservation(
                    tenant_id=tenant_id,
                    business_id=business_id,
                    related_fact_id=hours_fact.id,
                    fact_category=hours_fact.category,
                    fact_key=hours_fact.fact_key,
                    observed_value=joined[:500],
                    observation_type="conflicting_fact",
                    extraction_method="phase1_ai_claim_check",
                    ai_provider=claim.provider,
                    ai_model=claim.model,
                    confidence_score=0.85,
                )
                db.add(obs)
                db.flush()
                drifts.append(
                    _record_drift_with_score(
                        db,
                        tenant_id=tenant_id,
                        business_id=business_id,
                        fact=hours_fact,
                        observation=obs,
                        fact_key=hours_fact.fact_key,
                        fact_category=hours_fact.category,
                        previous_value=hours_fact.fact_value,
                        newly_observed_value=joined[:300],
                        drift_category="ai_answer_drift",
                        confidence=0.85,
                        source_references=[
                            {
                                "provider": claim.provider,
                                "model": claim.model,
                                "extracted_claim_id": str(claim.id),
                                "observation_id": str(claim.observation_id),
                                "citations": list(claim.citations or []),
                                "business_name": biz_ctx.name,
                            }
                        ],
                        source_reliability_weight=16,
                        evidence_record_id=None,
                        recommended_action="Review AI answer contradiction against verified operating hours.",
                        ai_explanation=(
                            f"{claim.provider} ({claim.model}) reported restricted hours conflicting with "
                            f"verified Fact '{hours_fact.fact_key}': '{hours_fact.fact_value}'."
                        ),
                    )
                )

        # 2. Check phone number mismatch in AI claims (international + US formats)
        if phone_fact is not None:
            verified_digits = _digits_only(phone_fact.fact_value)
            for match in PHONE_RE.findall(raw_joined):
                cand_digits = _digits_only(match)
                if _phones_conflict(verified_digits, cand_digits):
                    obs = FactObservation(
                        tenant_id=tenant_id,
                        business_id=business_id,
                        related_fact_id=phone_fact.id,
                        fact_category=phone_fact.category,
                        fact_key=phone_fact.fact_key,
                        observed_value=match.strip(),
                        observation_type="conflicting_fact",
                        extraction_method="phase1_ai_claim_check",
                        ai_provider=claim.provider,
                        ai_model=claim.model,
                        confidence_score=0.90,
                    )
                    db.add(obs)
                    db.flush()
                    drifts.append(
                        _record_drift_with_score(
                            db,
                            tenant_id=tenant_id,
                            business_id=business_id,
                            fact=phone_fact,
                            observation=obs,
                            fact_key=phone_fact.fact_key,
                            fact_category=phone_fact.category,
                            previous_value=phone_fact.fact_value,
                            newly_observed_value=match.strip(),
                            drift_category="ai_answer_drift",
                            confidence=0.90,
                            source_references=[
                                {
                                    "provider": claim.provider,
                                    "model": claim.model,
                                    "extracted_claim_id": str(claim.id),
                                    "citations": list(claim.citations or []),
                                    "business_name": biz_ctx.name,
                                }
                            ],
                            source_reliability_weight=18,
                            evidence_record_id=None,
                            recommended_action="Investigate incorrect phone number cited by AI provider.",
                            ai_explanation=(
                                f"{claim.provider} ({claim.model}) stated phone '{match.strip()}' instead of "
                                f"verified '{phone_fact.fact_value}'."
                            ),
                        )
                    )
                    break

        # 3. Check email mismatch in AI claims
        if email_fact is not None:
            verified_email = email_fact.fact_value.strip().lower()
            for em in EMAIL_RE.findall(raw_joined):
                if em.lower() != verified_email:
                    obs = FactObservation(
                        tenant_id=tenant_id,
                        business_id=business_id,
                        related_fact_id=email_fact.id,
                        fact_category=email_fact.category,
                        fact_key=email_fact.fact_key,
                        observed_value=em,
                        observation_type="conflicting_fact",
                        extraction_method="phase1_ai_claim_check",
                        ai_provider=claim.provider,
                        ai_model=claim.model,
                        confidence_score=0.90,
                    )
                    db.add(obs)
                    db.flush()
                    drifts.append(
                        _record_drift_with_score(
                            db,
                            tenant_id=tenant_id,
                            business_id=business_id,
                            fact=email_fact,
                            observation=obs,
                            fact_key=email_fact.fact_key,
                            fact_category=email_fact.category,
                            previous_value=email_fact.fact_value,
                            newly_observed_value=em,
                            drift_category="ai_answer_drift",
                            confidence=0.90,
                            source_references=[
                                {
                                    "provider": claim.provider,
                                    "model": claim.model,
                                    "extracted_claim_id": str(claim.id),
                                    "citations": list(claim.citations or []),
                                    "business_name": biz_ctx.name,
                                }
                            ],
                            source_reliability_weight=18,
                            evidence_record_id=None,
                            recommended_action="Investigate incorrect email address cited by AI provider.",
                            ai_explanation=(
                                f"{claim.provider} ({claim.model}) stated email '{em}' instead of "
                                f"verified '{email_fact.fact_value}'."
                            ),
                        )
                    )
                    break
    return drifts
