"""AI Visibility Scorecard & Multi-Page PDF Report Generator (P1-10)."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.audits.calibration import evaluate_calibration_dataset
from core.audits.models import (
    AiObservation,
    CalibrationDataset,
    ExtractedClaim,
    Scorecard,
    TechnicalAuditRun,
    TechnicalFinding,
)
from core.audits.share_of_answers import compute_and_store_share_of_answers
from core.config import Settings
from core.entities.models import Business
from core.evidence.models import EvidenceObject
from core.evidence.storage import create_object_storage
from core.integrations.models import GscSearchMetric

MAX_PDF_BYTES = 2 * 1024 * 1024  # 2 MB


def _format_pct(metric: dict[str, Any]) -> str:
    share = metric.get("share")
    denom = metric.get("denominator", 0)
    num = metric.get("numerator", 0)
    if share is None or denom == 0:
        return "N/A (0/0)"
    ci_l = metric.get("ci_low")
    ci_h = metric.get("ci_high")
    ci_str = (
        f" [95% CI {ci_l * 100:.1f}%–{ci_h * 100:.1f}%]"
        if ci_l is not None and ci_h is not None
        else ""
    )
    return f"{share * 100:.1f}% ({num}/{denom}){ci_str}"


def render_scorecard_pdf(scorecard_payload: dict[str, Any]) -> bytes:
    """Render a multi-page ReportLab PDF matching the stored scorecard payload (< 2 MB)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
        title=f"AI Visibility Scorecard - {scorecard_payload.get('business_name', '')}",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=16, spaceAfter=8)
    h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("Body", parent=styles["BodyText"], fontSize=9, leading=12)
    cell_style = ParagraphStyle("Cell", parent=styles["BodyText"], fontSize=8, leading=10)

    story: list[Any] = []
    story.append(Paragraph(f"AI Visibility Scorecard: {scorecard_payload['business_name']}", h1))
    story.append(
        Paragraph(
            f"Reporting Period: {scorecard_payload['reporting_period']} | "
            f"Generated: {scorecard_payload['generated_at']}",
            body,
        )
    )
    story.append(Spacer(1, 10))

    # 1. Share of Answers
    soa = scorecard_payload.get("share_of_answers", {})
    story.append(Paragraph("1. AI Share-of-Answers Summary", h2))
    soa_rows = [
        ["Metric", "Value"],
        ["Target Brand Mention Share", _format_pct(soa.get("brand_mention_share", {}))],
        ["Recommendation Share", _format_pct(soa.get("recommendation_share", {}))],
        [
            "Eligible / Total Observations",
            f"{soa.get('eligible_observations', 0)} / {soa.get('total_observations', 0)} "
            f"(Unique prompts: {soa.get('unique_prompts', 0)}, Repeated runs: {soa.get('repeated_runs', 0)})",
        ],
    ]
    t_soa = Table(soa_rows, colWidths=[2.3 * inch, 4.7 * inch])
    t_soa.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(t_soa)
    story.append(Spacer(1, 8))

    # 2. Competitor Comparison
    comps = scorecard_payload.get("competitor_comparisons", [])
    story.append(Paragraph("2. Competitor Comparisons", h2))
    if comps:
        comp_rows = [["Competitor", "Share (Numerator / Denominator & 95% CI)"]]
        for c in comps[:10]:
            comp_rows.append([Paragraph(str(c.get("competitor_name", "")), cell_style), _format_pct(c)])
        t_comp = Table(comp_rows, colWidths=[2.5 * inch, 4.5 * inch])
        t_comp.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ]
            )
        )
        story.append(t_comp)
    else:
        story.append(Paragraph("No competitor mentions recorded in eligible observations.", body))
    story.append(Spacer(1, 8))

    # 3. Top Missed Questions
    missed = scorecard_payload.get("top_missed_questions", [])
    story.append(Paragraph("3. Top Missed Customer Questions", h2))
    if missed:
        m_rows = [["Provider", "Prompt", "Competitors Mentioned"]]
        for m in missed[:10]:
            m_rows.append(
                [
                    str(m.get("provider", "")),
                    Paragraph(str(m.get("prompt_text", ""))[:180], cell_style),
                    Paragraph(", ".join(m.get("competitor_mentions", [])) or "None", cell_style),
                ]
            )
        t_missed = Table(m_rows, colWidths=[1.0 * inch, 4.0 * inch, 2.0 * inch])
        t_missed.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(t_missed)
    else:
        story.append(Paragraph("No missed questions recorded.", body))
    story.append(Spacer(1, 8))

    # 4. Technical Website Health
    tech = scorecard_payload.get("technical_summary", {})
    story.append(Paragraph("4. Technical Website Audit & Blockers", h2))
    if tech.get("available"):
        story.append(
            Paragraph(
                f"Website: {tech.get('website_url')} | Pages Scanned: {tech.get('pages_scanned')} | "
                f"Visible Q&A: {tech.get('visible_qa_present')} | JSON-LD Types: {', '.join(tech.get('json_ld_types', [])) or 'None'}",
                body,
            )
        )
        blockers = scorecard_payload.get("technical_blockers", [])
        if blockers:
            b_rows = [["Severity", "Check", "Title"]]
            for b in blockers[:12]:
                b_rows.append(
                    [
                        str(b.get("severity", "")).upper(),
                        str(b.get("check_name", "")),
                        Paragraph(str(b.get("title", "")), cell_style),
                    ]
                )
            t_b = Table(b_rows, colWidths=[0.9 * inch, 2.1 * inch, 4.0 * inch])
            t_b.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ]
                )
            )
            story.append(t_b)
    else:
        story.append(Paragraph("No technical website audit recorded yet.", body))
    story.append(Spacer(1, 8))

    # 5. Recommendations, Methodology & Limitations
    story.append(Paragraph("5. Prioritized Recommendations", h2))
    for rec in scorecard_payload.get("recommendations", []):
        story.append(Paragraph(f"[{rec['priority'].upper()}] {rec['title']}: {rec['detail']}", body))

    story.append(Spacer(1, 8))
    story.append(Paragraph("6. Methodology, Limitations & Evidence References", h2))
    story.append(Paragraph(f"Methodology: {scorecard_payload.get('methodology', '')}", body))
    story.append(Paragraph(f"Limitations: {scorecard_payload.get('limitations', '')}", body))
    ev_refs = scorecard_payload.get("evidence_references", [])
    story.append(
        Paragraph(
            f"Linked Evidence Record IDs ({len(ev_refs)}): {', '.join(ev_refs[:15]) or 'None'}",
            body,
        )
    )

    doc.build(story)
    pdf_bytes = buf.getvalue()
    if len(pdf_bytes) >= MAX_PDF_BYTES:
        raise ValueError(f"Generated PDF exceeded 2 MB limit ({len(pdf_bytes)} bytes).")
    return pdf_bytes


def generate_scorecard(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    audit_run_id: uuid.UUID | None = None,
    reporting_period: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    settings: Settings,
) -> Scorecard:
    """Aggregate verified Phase 1 data into a reproducible Scorecard + PDF artifact."""
    biz = db.scalar(
        select(Business).where(Business.tenant_id == tenant_id, Business.id == business_id)
    )
    if biz is None:
        raise ValueError("Business not found.")

    soa = compute_and_store_share_of_answers(
        db,
        tenant_id=tenant_id,
        business_id=biz.id,
        audit_run_id=audit_run_id,
        reporting_period=reporting_period,
    )

    # Missed questions (eligible observations where brand not mentioned)
    claim_stmt = select(ExtractedClaim).where(
        ExtractedClaim.tenant_id == tenant_id,
        ExtractedClaim.business_id == biz.id,
        ExtractedClaim.extraction_status == "succeeded",
        ExtractedClaim.target_brand_mentioned.is_(False),
    )
    if audit_run_id is not None:
        claim_stmt = claim_stmt.where(ExtractedClaim.audit_run_id == audit_run_id)
    missed_claims = list(db.scalars(claim_stmt.limit(20)).all())

    obs_map: dict[uuid.UUID, AiObservation] = {}
    if missed_claims:
        obs_ids = [c.observation_id for c in missed_claims]
        obs_rows = list(
            db.scalars(
                select(AiObservation).where(
                    AiObservation.tenant_id == tenant_id, AiObservation.id.in_(obs_ids)
                )
            ).all()
        )
        obs_map = {o.id: o for o in obs_rows}

    top_missed: list[dict[str, Any]] = []
    evidence_refs: list[str] = []
    for c in missed_claims:
        obs = obs_map.get(c.observation_id)
        if obs and obs.evidence_record_id:
            ev_s = str(obs.evidence_record_id)
            if ev_s not in evidence_refs:
                evidence_refs.append(ev_s)
        top_missed.append(
            {
                "claim_id": str(c.id),
                "observation_id": str(c.observation_id),
                "evidence_record_id": str(obs.evidence_record_id) if obs and obs.evidence_record_id else None,
                "provider": c.provider,
                "prompt_text": obs.prompt_text if obs else "",
                "competitor_mentions": list(c.competitor_mentions),
            }
        )
    # Sort so prompts where competitors WERE mentioned appear first
    top_missed.sort(key=lambda x: -len(x["competitor_mentions"]))

    # Technical website audit summary
    tech_run = db.scalar(
        select(TechnicalAuditRun)
        .where(TechnicalAuditRun.tenant_id == tenant_id, TechnicalAuditRun.business_id == biz.id)
        .order_by(TechnicalAuditRun.crawled_at.desc())
    )
    tech_summary: dict[str, Any] = {"available": False}
    tech_blockers: list[dict[str, Any]] = []
    if tech_run is not None:
        if tech_run.evidence_record_id and str(tech_run.evidence_record_id) not in evidence_refs:
            evidence_refs.append(str(tech_run.evidence_record_id))
        tech_summary = {
            "available": True,
            "technical_audit_id": str(tech_run.id),
            "website_url": tech_run.website_url,
            "pages_scanned": tech_run.pages_scanned,
            "bot_policies": dict(tech_run.bot_policies),
            "json_ld_types": list(tech_run.json_ld_types),
            "visible_qa_present": tech_run.visible_qa_present,
        }
        findings = list(
            db.scalars(
                select(TechnicalFinding)
                .where(
                    TechnicalFinding.tenant_id == tenant_id,
                    TechnicalFinding.technical_audit_id == tech_run.id,
                    TechnicalFinding.state == "open",
                )
                .order_by(TechnicalFinding.severity.asc())
            ).all()
        )
        tech_blockers = [
            {
                "finding_id": str(f.id),
                "severity": f.severity,
                "check_name": f.check_name,
                "title": f.title,
                "affected_url": f.affected_url,
                "evidence_record_id": str(f.evidence_record_id) if f.evidence_record_id else None,
            }
            for f in findings
        ]

    # GSC insights
    gsc_rows = list(
        db.scalars(
            select(GscSearchMetric)
            .where(GscSearchMetric.tenant_id == tenant_id, GscSearchMetric.business_id == biz.id)
            .order_by(GscSearchMetric.clicks.desc())
            .limit(10)
        ).all()
    )
    gsc_insights = {
        "available": len(gsc_rows) > 0,
        "top_queries": [
            {"query": r.query, "clicks": r.clicks, "impressions": r.impressions, "position": r.position}
            for r in gsc_rows
        ],
    }

    # Calibration summary
    latest_cal = db.scalar(
        select(CalibrationDataset)
        .where(CalibrationDataset.tenant_id == tenant_id)
        .order_by(CalibrationDataset.created_at.desc())
    )
    cal_summary: dict[str, Any] = {"available": False}
    if latest_cal is not None:
        ev = evaluate_calibration_dataset(db, tenant_id=tenant_id, dataset_id=latest_cal.id)
        cal_summary = {
            "available": True,
            "dataset_name": ev.dataset_name,
            "provenance": ev.provenance,
            "independently_human_reviewed": ev.independently_human_reviewed,
            "sample_size": ev.sample_size,
            "mention_agreement_rate": ev.mention_agreement_rate,
        }

    # Deterministic recommendations
    recommendations: list[dict[str, str]] = []
    if top_missed:
        recommendations.append(
            {
                "priority": "high",
                "title": "Address missed customer questions",
                "detail": f"{len(top_missed)} eligible prompts omitted {biz.name}. Publish clear service & FAQ pages answering these queries.",
            }
        )
    if any(b["severity"] == "error" for b in tech_blockers):
        recommendations.append(
            {
                "priority": "high",
                "title": "Resolve critical website technical errors",
                "detail": "Fix HTTP errors or invalid JSON-LD structured data identified in the technical audit.",
            }
        )
    if tech_run and not tech_run.visible_qa_present:
        recommendations.append(
            {
                "priority": "medium",
                "title": "Add visible Q&A content and FAQPage schema",
                "detail": "No visible Q&A headings or FAQPage schema were detected on crawled pages.",
            }
        )
    if not recommendations:
        recommendations.append(
            {
                "priority": "low",
                "title": "Maintain periodic monitoring",
                "detail": "Continue scheduled probes and technical checks to track changes over time.",
            }
        )

    now_iso = datetime.now(UTC).isoformat()
    payload: dict[str, Any] = {
        "business_name": biz.name,
        "trade_category": biz.trade_category,
        "city": biz.city,
        "state": biz.state,
        "website_url": biz.primary_website_url,
        "reporting_period": soa.reporting_period,
        "generated_at": now_iso,
        "share_of_answers": {
            "total_observations": soa.total_observations,
            "eligible_observations": soa.eligible_observations,
            "unique_prompts": soa.unique_prompts,
            "repeated_runs": soa.repeated_runs,
            "exclusions": soa.exclusions_json,
            "brand_mention_share": soa.brand_mention_share,
            "recommendation_share": soa.recommendation_share,
        },
        "competitor_comparisons": soa.competitor_shares,
        "provider_comparisons": soa.provider_breakdown,
        "top_missed_questions": top_missed,
        "technical_summary": tech_summary,
        "technical_blockers": tech_blockers,
        "gsc_insights": gsc_insights,
        "calibration_summary": cal_summary,
        "recommendations": recommendations,
        "evidence_references": evidence_refs,
        "methodology": soa.methodology,
        "limitations": (
            "API observations use developer API endpoints and are not identical to consumer-facing "
            "AI interfaces. Insufficient-sample warnings apply when unique prompts or observations < 5."
        ),
    }

    pdf_bytes = render_scorecard_pdf(payload)
    storage = create_object_storage(settings)
    stored = storage.put_object(tenant_id=tenant_id, data=pdf_bytes, content_type="application/pdf")
    ev_obj = db.scalar(
        select(EvidenceObject).where(
            EvidenceObject.tenant_id == tenant_id,
            EvidenceObject.object_key == stored.object_key,
        )
    )
    if ev_obj is None:
        ev_obj = EvidenceObject(
            tenant_id=tenant_id,
            object_key=stored.object_key,
            content_sha256=stored.content_sha256,
            content_type="application/pdf",
            byte_size=stored.byte_size,
            storage_backend=stored.storage_backend,
        )
        db.add(ev_obj)
        db.flush()

    sc = Scorecard(
        tenant_id=tenant_id,
        business_id=biz.id,
        audit_run_id=audit_run_id,
        soa_report_id=soa.id,
        technical_audit_id=tech_run.id if tech_run else None,
        business_name=biz.name,
        reporting_period=soa.reporting_period,
        overall_summary={
            "brand_mention_share": soa.brand_mention_share,
            "recommendation_share": soa.recommendation_share,
            "open_technical_blockers": len(tech_blockers),
            "missed_questions_count": len(top_missed),
        },
        scorecard_payload=payload,
        pdf_evidence_object_id=ev_obj.id,
        pdf_byte_size=len(pdf_bytes),
        created_by_user_id=actor_user_id,
    )
    db.add(sc)
    db.flush()
    return sc


def get_scorecard_pdf_bytes(db: Session, *, scorecard: Scorecard, settings: Settings) -> bytes:
    if scorecard.pdf_evidence_object_id is not None:
        ev_obj = db.scalar(
            select(EvidenceObject).where(
                EvidenceObject.tenant_id == scorecard.tenant_id,
                EvidenceObject.id == scorecard.pdf_evidence_object_id,
            )
        )
        if ev_obj is not None:
            storage = create_object_storage(settings)
            return storage.get_object(tenant_id=scorecard.tenant_id, object_key=ev_obj.object_key)
    return render_scorecard_pdf(scorecard.scorecard_payload)
