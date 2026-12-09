"""Claims Integration (with Phase 1 ExtractedClaim) & Evidence-Based Findings service (Module E)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.audits.models import ExtractedClaim
from core.db import set_tenant_rls_context
from core.evidence.models import EvidenceRecord
from core.facts.models import BusinessFinding, ClaimFactLink, Fact, FindingEvidence
from core.identity.service import record_audit_event

VALID_CLAIM_LINK_STATUSES = frozenset(
    {"draft", "submitted", "under_review", "supported", "unsupported", "rejected", "archived"}
)
VALID_FINDING_SEVERITIES = frozenset({"low", "medium", "high", "critical"})
VALID_FINDING_STATUSES = frozenset({"open", "in_progress", "awaiting_review", "resolved", "dismissed"})


class ClaimsFindingsError(ValueError):
    """Domain error for claims linking and findings management."""


def list_business_claims_with_links(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> list[tuple[ExtractedClaim, list[ClaimFactLink]]]:
    """Integrate directly with Phase 1 ExtractedClaim without duplicating claim storage."""
    set_tenant_rls_context(db, tenant_id)
    claims = list(
        db.scalars(
            select(ExtractedClaim)
            .where(
                ExtractedClaim.tenant_id == tenant_id,
                ExtractedClaim.business_id == business_id,
            )
            .order_by(ExtractedClaim.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    results: list[tuple[ExtractedClaim, list[ClaimFactLink]]] = []
    for claim in claims:
        links = list(
            db.scalars(
                select(ClaimFactLink).where(
                    ClaimFactLink.tenant_id == tenant_id,
                    ClaimFactLink.extracted_claim_id == claim.id,
                )
            ).all()
        )
        results.append((claim, links))
    return results


def link_claim_to_fact(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    extracted_claim_id: uuid.UUID,
    fact_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    claim_status: str = "under_review",
    evidence_record_id: uuid.UUID | None = None,
    notes: str | None = None,
) -> ClaimFactLink:
    set_tenant_rls_context(db, tenant_id)
    if claim_status not in VALID_CLAIM_LINK_STATUSES:
        raise ClaimsFindingsError(f"Invalid claim status '{claim_status}'.")

    claim = db.scalar(
        select(ExtractedClaim).where(
            ExtractedClaim.tenant_id == tenant_id,
            ExtractedClaim.business_id == business_id,
            ExtractedClaim.id == extracted_claim_id,
        )
    )
    if claim is None:
        raise ClaimsFindingsError("Phase 1 ExtractedClaim not found for this business.")

    fact = db.scalar(
        select(Fact).where(
            Fact.tenant_id == tenant_id,
            Fact.business_id == business_id,
            Fact.id == fact_id,
        )
    )
    if fact is None:
        raise ClaimsFindingsError("Fact not found for this business.")

    existing = db.scalar(
        select(ClaimFactLink).where(
            ClaimFactLink.tenant_id == tenant_id,
            ClaimFactLink.extracted_claim_id == extracted_claim_id,
            ClaimFactLink.fact_id == fact_id,
        )
    )
    if existing is not None:
        existing.claim_status = claim_status
        existing.evidence_record_id = evidence_record_id
        existing.notes = notes
        existing.reviewed_by_user_id = actor_user_id
        db.flush()
        return existing

    link = ClaimFactLink(
        tenant_id=tenant_id,
        business_id=business_id,
        extracted_claim_id=extracted_claim_id,
        fact_id=fact_id,
        evidence_record_id=evidence_record_id,
        claim_status=claim_status,
        notes=notes,
        reviewed_by_user_id=actor_user_id,
    )
    db.add(link)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="claim.fact_linked",
        resource_type="extracted_claim",
        resource_id=str(extracted_claim_id),
        details={"fact_id": str(fact_id), "claim_status": claim_status},
    )
    return link


def create_finding(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    finding_type: str,
    description: str,
    severity: str = "medium",
    detection_source: str = "manual",
    related_fact_id: uuid.UUID | None = None,
    recommended_action: str | None = None,
    evidence_ids: list[uuid.UUID] | None = None,
) -> BusinessFinding:
    set_tenant_rls_context(db, tenant_id)
    if severity not in VALID_FINDING_SEVERITIES:
        raise ClaimsFindingsError(f"Invalid severity '{severity}'.")
    if not finding_type.strip() or not description.strip():
        raise ClaimsFindingsError("finding_type and description are required.")

    finding = BusinessFinding(
        tenant_id=tenant_id,
        business_id=business_id,
        related_fact_id=related_fact_id,
        finding_type=finding_type.strip(),
        description=description.strip(),
        severity=severity,
        status="open",
        detection_source=detection_source.strip(),
        recommended_action=recommended_action,
    )
    db.add(finding)
    db.flush()

    for eid in evidence_ids or []:
        ev = db.scalar(
            select(EvidenceRecord).where(
                EvidenceRecord.tenant_id == tenant_id, EvidenceRecord.id == eid
            )
        )
        if ev is None:
            raise ClaimsFindingsError(f"Evidence record '{eid}' not found in tenant.")
        db.add(FindingEvidence(tenant_id=tenant_id, finding_id=finding.id, evidence_record_id=eid))
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="finding.created",
        resource_type="business_finding",
        resource_id=str(finding.id),
        details={"finding_type": finding.finding_type, "severity": severity},
    )
    return finding


def list_findings(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    severity: str | None = None,
    status: str | None = None,
    finding_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[BusinessFinding]:
    set_tenant_rls_context(db, tenant_id)
    stmt = select(BusinessFinding).where(
        BusinessFinding.tenant_id == tenant_id,
        BusinessFinding.business_id == business_id,
    )
    if severity:
        stmt = stmt.where(BusinessFinding.severity == severity)
    if status:
        stmt = stmt.where(BusinessFinding.status == status)
    if finding_type:
        stmt = stmt.where(BusinessFinding.finding_type == finding_type)
    stmt = stmt.order_by(BusinessFinding.created_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


def resolve_or_dismiss_finding(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    finding_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    target_status: str,
    resolution_notes: str,
) -> BusinessFinding:
    set_tenant_rls_context(db, tenant_id)
    if target_status not in {"resolved", "dismissed"}:
        raise ClaimsFindingsError("target_status must be 'resolved' or 'dismissed'.")
    if not resolution_notes.strip():
        raise ClaimsFindingsError("resolution_notes are required.")

    finding = db.scalar(
        select(BusinessFinding).where(
            BusinessFinding.tenant_id == tenant_id,
            BusinessFinding.id == finding_id,
        )
    )
    if finding is None:
        raise ClaimsFindingsError("Finding not found.")

    finding.status = target_status
    finding.resolution_notes = resolution_notes.strip()
    finding.resolved_by_user_id = actor_user_id
    finding.resolved_at = datetime.now(UTC)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type=f"finding.{target_status}",
        resource_type="business_finding",
        resource_id=str(finding.id),
        details={"resolution_notes": resolution_notes.strip()},
    )
    return finding
