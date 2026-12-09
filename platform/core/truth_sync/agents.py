"""Seven Logical Agents Architecture for Truth Sync & Drift Detection (Phase 3 Module H).

Strict guardrails:
- Agents call deterministic domain services; they NEVER bypass RBAC, RLS, or human approval.
- Every agent returns a validated Pydantic v2 structured output.
- Agents NEVER automatically overwrite verified facts or approve their own recommendations.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from browser.fetcher import SecureWebsiteFetcher
from core.db import set_tenant_rls_context
from core.truth_sync.ai_truth_check import run_ai_answer_truth_check
from core.truth_sync.models import DriftEvidence, DriftRecord, TruthSource
from core.truth_sync.monitoring import check_truth_source, detect_stale_and_unsupported_drifts
from core.truth_sync.registry import evaluate_source_authority


class SourceMonitoringReport(BaseModel):
    agent: str = "SourceMonitoringAgent"
    sources_checked: int
    changed_count: int
    unchanged_count: int
    failed_count: int
    check_run_ids: list[str] = Field(default_factory=list)


class FactExtractionReport(BaseModel):
    agent: str = "FactExtractionAgent"
    observations_created: int


class DriftDetectionReport(BaseModel):
    agent: str = "DriftDetectionAgent"
    source_drifts_detected: int
    stale_or_unsupported_drifts: int


class EvidenceAnalysisReport(BaseModel):
    agent: str = "EvidenceAnalysisAgent"
    drifts_analyzed: int
    drifts_missing_evidence: int
    authority_notes: list[str] = Field(default_factory=list)


class AiAnswerTruthReport(BaseModel):
    agent: str = "AiAnswerTruthAgent"
    ai_drifts_detected: int
    drift_ids: list[str] = Field(default_factory=list)


class ReconciliationBriefItem(BaseModel):
    drift_id: str
    fact_key: str
    severity: str
    drift_category: str
    recommended_action: str
    requires_human_approval: bool = True


class ReconciliationReport(BaseModel):
    agent: str = "ReconciliationAgent"
    pending_reconciliation_count: int
    briefs: list[ReconciliationBriefItem] = Field(default_factory=list)


class TruthSyncOrchestrationReport(BaseModel):
    agent: str = "MasterOrchestrator"
    tenant_id: str
    business_id: str
    executed_at: datetime
    monitoring: SourceMonitoringReport
    extraction: FactExtractionReport
    drift_detection: DriftDetectionReport
    evidence_analysis: EvidenceAnalysisReport
    ai_answer_truth: AiAnswerTruthReport
    reconciliation: ReconciliationReport


class SourceMonitoringAgent:
    """Agent 2 — Monitors registered sources and tracks availability/errors."""

    def run(
        self,
        db: Session,
        *,
        tenant_id: uuid.UUID,
        business_id: uuid.UUID,
        actor_user_id: uuid.UUID | None = None,
        fetcher: SecureWebsiteFetcher | None = None,
    ) -> tuple[SourceMonitoringReport, int, int]:
        set_tenant_rls_context(db, tenant_id)
        sources = list(
            db.scalars(
                select(TruthSource).where(
                    TruthSource.tenant_id == tenant_id,
                    TruthSource.business_id == business_id,
                    TruthSource.is_enabled.is_(True),
                    TruthSource.source_url.is_not(None),
                )
            ).all()
        )
        changed = unchanged = failed = total_obs = total_drifts = 0
        run_ids: list[str] = []
        for src in sources:
            run = check_truth_source(
                db,
                tenant_id=tenant_id,
                source_id=src.id,
                actor_user_id=actor_user_id,
                fetcher=fetcher,
            )
            run_ids.append(str(run.id))
            total_obs += run.observations_created
            total_drifts += run.drifts_detected
            if run.status == "succeeded_changed":
                changed += 1
            elif run.status == "succeeded_unchanged":
                unchanged += 1
            else:
                failed += 1

        return (
            SourceMonitoringReport(
                sources_checked=len(sources),
                changed_count=changed,
                unchanged_count=unchanged,
                failed_count=failed,
                check_run_ids=run_ids,
            ),
            total_obs,
            total_drifts,
        )


class FactExtractionAgent:
    """Agent 3 — Summarizes structured observations extracted from source snapshots."""

    def run(self, *, observations_created: int) -> FactExtractionReport:
        return FactExtractionReport(observations_created=observations_created)


class DriftDetectionAgent:
    """Agent 4 — Detects stale and unsupported fact drift alongside source value/missing drift."""

    def run(
        self, db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID, source_drifts: int
    ) -> DriftDetectionReport:
        stale_drifts = detect_stale_and_unsupported_drifts(
            db, tenant_id=tenant_id, business_id=business_id
        )
        return DriftDetectionReport(
            source_drifts_detected=source_drifts,
            stale_or_unsupported_drifts=len(stale_drifts),
        )


class EvidenceAnalysisAgent:
    """Agent 5 — Evaluates source authority and detects evidence gaps on open drift records."""

    def run(self, db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID) -> EvidenceAnalysisReport:
        set_tenant_rls_context(db, tenant_id)
        open_drifts = list(
            db.scalars(
                select(DriftRecord).where(
                    DriftRecord.tenant_id == tenant_id,
                    DriftRecord.business_id == business_id,
                    DriftRecord.status == "detected",
                )
            ).all()
        )
        missing_ev = 0
        notes: list[str] = []
        sources = list(
            db.scalars(
                select(TruthSource).where(
                    TruthSource.tenant_id == tenant_id,
                    TruthSource.business_id == business_id,
                )
            ).all()
        )
        for s in sources:
            auth = evaluate_source_authority(s, "contact")
            notes.append(str(auth["explanation"]))
        for d in open_drifts:
            cnt = len(
                list(
                    db.scalars(
                        select(DriftEvidence.id).where(
                            DriftEvidence.tenant_id == tenant_id, DriftEvidence.drift_id == d.id
                        )
                    ).all()
                )
            )
            if cnt == 0:
                missing_ev += 1
        return EvidenceAnalysisReport(
            drifts_analyzed=len(open_drifts),
            drifts_missing_evidence=missing_ev,
            authority_notes=notes[:10],
        )


class AiAnswerTruthAgent:
    """Agent 6 — Compares Phase 1 AI claims against verified Phase 2 facts."""

    def run(self, db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID) -> AiAnswerTruthReport:
        drifts = run_ai_answer_truth_check(db, tenant_id=tenant_id, business_id=business_id)
        return AiAnswerTruthReport(
            ai_drifts_detected=len(drifts),
            drift_ids=[str(d.id) for d in drifts],
        )


class ReconciliationAgent:
    """Agent 7 — Prepares human reviewer briefs and action recommendations (never self-approves)."""

    def run(self, db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID) -> ReconciliationReport:
        set_tenant_rls_context(db, tenant_id)
        pending = list(
            db.scalars(
                select(DriftRecord)
                .where(
                    DriftRecord.tenant_id == tenant_id,
                    DriftRecord.business_id == business_id,
                    DriftRecord.status.in_(["detected", "under_review", "confirmed_drift"]),
                )
                .order_by(DriftRecord.first_detected_at.desc())
                .limit(25)
            ).all()
        )
        briefs = [
            ReconciliationBriefItem(
                drift_id=str(d.id),
                fact_key=d.fact_key,
                severity=d.severity,
                drift_category=d.drift_category,
                recommended_action=d.recommended_action or "Review drift and confirm or dismiss.",
                requires_human_approval=True,
            )
            for d in pending
        ]
        return ReconciliationReport(pending_reconciliation_count=len(pending), briefs=briefs)


class MasterOrchestrator:
    """Agent 1 — Coordinates Agents 2–7 within strict tenant, RBAC, and RLS boundaries."""

    def run_business_truth_sync(
        self,
        db: Session,
        *,
        tenant_id: uuid.UUID,
        business_id: uuid.UUID,
        actor_user_id: uuid.UUID | None = None,
        fetcher: SecureWebsiteFetcher | None = None,
    ) -> TruthSyncOrchestrationReport:
        mon_rep, obs_count, src_drifts = SourceMonitoringAgent().run(
            db,
            tenant_id=tenant_id,
            business_id=business_id,
            actor_user_id=actor_user_id,
            fetcher=fetcher,
        )
        ext_rep = FactExtractionAgent().run(observations_created=obs_count)
        drift_rep = DriftDetectionAgent().run(
            db, tenant_id=tenant_id, business_id=business_id, source_drifts=src_drifts
        )
        ai_rep = AiAnswerTruthAgent().run(db, tenant_id=tenant_id, business_id=business_id)
        ev_rep = EvidenceAnalysisAgent().run(db, tenant_id=tenant_id, business_id=business_id)
        rec_rep = ReconciliationAgent().run(db, tenant_id=tenant_id, business_id=business_id)

        return TruthSyncOrchestrationReport(
            tenant_id=str(tenant_id),
            business_id=str(business_id),
            executed_at=datetime.now(UTC),
            monitoring=mon_rep,
            extraction=ext_rep,
            drift_detection=drift_rep,
            evidence_analysis=ev_rep,
            ai_answer_truth=ai_rep,
            reconciliation=rec_rep,
        )
