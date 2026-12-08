"""Audit Cost Meter aggregation & budget utilization service (P1-12)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.audits.models import AuditRun
from core.metering.models import CostRecord


def aggregate_tenant_costs(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    audit_id: uuid.UUID | None = None,
    business_id: uuid.UUID | None = None,
    provider: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Aggregate CostRecord entries without double-counting or fabricating missing costs."""
    audit_stmt = select(AuditRun).where(AuditRun.tenant_id == tenant_id)
    if business_id is not None:
        audit_stmt = audit_stmt.where(AuditRun.business_id == business_id)
    if audit_id is not None:
        audit_stmt = audit_stmt.where(AuditRun.id == audit_id)
    audits = list(db.scalars(audit_stmt.order_by(AuditRun.created_at.desc())).all())
    audit_map = {str(a.id): a for a in audits}

    cost_stmt = select(CostRecord).where(CostRecord.tenant_id == tenant_id)
    if audit_id is not None:
        cost_stmt = cost_stmt.where(CostRecord.workflow_id == str(audit_id))
    elif business_id is not None:
        if audit_map:
            cost_stmt = cost_stmt.where(CostRecord.workflow_id.in_(list(audit_map.keys())))
        else:
            cost_stmt = cost_stmt.where(CostRecord.id == uuid.UUID(int=0))
    if provider:
        cost_stmt = cost_stmt.where(CostRecord.provider == provider)
    if model:
        cost_stmt = cost_stmt.where(CostRecord.model == model)

    records = list(db.scalars(cost_stmt.order_by(CostRecord.created_at.desc())).all())

    total_minor = 0
    actual_minor = 0
    estimated_minor = 0
    unavailable_count = 0
    by_provider: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"amount_minor": 0, "requests": 0, "input_tokens": 0, "output_tokens": 0}
    )
    by_model: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"provider": "", "amount_minor": 0, "requests": 0, "input_tokens": 0, "output_tokens": 0}
    )
    by_month: dict[str, int] = defaultdict(int)
    by_audit_spend: dict[str, int] = defaultdict(int)

    for rec in records:
        amt = int(rec.amount_minor) if rec.amount_minor is not None else 0
        if rec.cost_basis == "actual" and rec.amount_minor is not None:
            actual_minor += amt
            total_minor += amt
        elif rec.cost_basis == "estimated" and rec.amount_minor is not None:
            estimated_minor += amt
            total_minor += amt
        else:
            unavailable_count += 1

        raw_in = rec.usage_units.get("input_tokens") if isinstance(rec.usage_units, dict) else None
        raw_out = rec.usage_units.get("output_tokens") if isinstance(rec.usage_units, dict) else None
        in_tok = int(raw_in) if isinstance(raw_in, (int, float)) else 0
        out_tok = int(raw_out) if isinstance(raw_out, (int, float)) else 0

        p_b = by_provider[rec.provider]
        p_b["amount_minor"] += amt
        p_b["requests"] += 1
        p_b["input_tokens"] += in_tok
        p_b["output_tokens"] += out_tok

        m_b = by_model[rec.model]
        m_b["provider"] = rec.provider
        m_b["amount_minor"] += amt
        m_b["requests"] += 1
        m_b["input_tokens"] += in_tok
        m_b["output_tokens"] += out_tok

        month_key = rec.created_at.strftime("%Y-%m")
        by_month[month_key] += amt
        if rec.workflow_id:
            by_audit_spend[rec.workflow_id] += amt

    by_audit = []
    for aid_str, a in audit_map.items():
        spent = by_audit_spend.get(aid_str, a.spent_minor)
        limit = a.budget_limit_minor
        util_pct = round((spent / limit) * 100.0, 2) if limit and limit > 0 else None
        by_audit.append(
            {
                "audit_id": aid_str,
                "business_id": str(a.business_id),
                "status": a.status,
                "execution_mode": a.execution_mode,
                "spent_minor": spent,
                "budget_limit_minor": limit,
                "budget_utilization_pct": util_pct,
                "created_at": a.created_at.isoformat(),
            }
        )

    return {
        "currency_code": "USD",
        "total_amount_minor": total_minor,
        "actual_amount_minor": actual_minor,
        "estimated_amount_minor": estimated_minor,
        "unavailable_records_count": unavailable_count,
        "total_records": len(records),
        "by_provider": [
            {"provider": k, **v} for k, v in sorted(by_provider.items())
        ],
        "by_model": [
            {"model": k, **v} for k, v in sorted(by_model.items())
        ],
        "by_audit": by_audit,
        "by_month": [
            {"month": k, "amount_minor": v} for k, v in sorted(by_month.items())
        ],
    }
