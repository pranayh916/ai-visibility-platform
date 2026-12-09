"""Explainable Drift Scoring & Prioritization Engine (Phase 3 Module E).

Transparent deterministic formula (`drift-score-v1`, 0-100):
- customer_facing_impact (0-25): phone, hours, address, emergency services, pricing
- fact_importance (0-20): category criticality
- source_reliability (0-20): source trust classification & scope authority
- confidence_factor (0-15): scaled extraction/comparison confidence
- conflicting_sources_factor (0-10): count of conflicting sources/providers
- unresolved_duration_factor (0-10): days unresolved
"""

from __future__ import annotations

from dataclasses import dataclass

CUSTOMER_FACING_KEYS = frozenset(
    {
        "primary_phone",
        "street_address",
        "business_hours",
        "emergency_service",
        "website",
        "primary_email",
        "pricing",
    }
)

CATEGORY_IMPORTANCE = {
    "contact": 20,
    "location": 19,
    "identity": 18,
    "products_services": 16,
    "policies": 14,
    "additional": 12,
}


@dataclass(frozen=True)
class DriftScoreBreakdown:
    total_score: int
    severity: str
    factors: dict[str, object]
    formula_version: str = "drift-score-v1"


def compute_drift_score(
    *,
    fact_key: str,
    fact_category: str,
    drift_category: str,
    confidence: float,
    source_reliability_weight: int = 16,
    conflicting_sources_count: int = 1,
    unresolved_days: int = 0,
    critical_threshold: int = 80,
    high_threshold: int = 60,
    medium_threshold: int = 40,
) -> DriftScoreBreakdown:
    is_customer_facing = fact_key.lower() in CUSTOMER_FACING_KEYS or drift_category == "ai_answer_drift"
    customer_impact = 25 if is_customer_facing else 12
    fact_importance = CATEGORY_IMPORTANCE.get(fact_category.lower(), 12)
    reliability = max(0, min(20, int(source_reliability_weight)))
    conf_pts = max(0, min(15, round(float(confidence) * 15)))
    conflict_pts = min(10, max(1, conflicting_sources_count) * 4)
    duration_pts = min(10, max(0, unresolved_days))

    total = min(
        100,
        customer_impact + fact_importance + reliability + conf_pts + conflict_pts + duration_pts,
    )

    if total >= critical_threshold:
        severity = "critical"
    elif total >= high_threshold:
        severity = "high"
    elif total >= medium_threshold:
        severity = "medium"
    elif total >= 20:
        severity = "low"
    else:
        severity = "informational"

    factors: dict[str, object] = {
        "customer_facing_impact": customer_impact,
        "fact_importance": fact_importance,
        "source_reliability": reliability,
        "confidence_factor": conf_pts,
        "conflicting_sources_factor": conflict_pts,
        "unresolved_duration_factor": duration_pts,
        "thresholds": {
            "critical": critical_threshold,
            "high": high_threshold,
            "medium": medium_threshold,
        },
    }
    return DriftScoreBreakdown(total_score=total, severity=severity, factors=factors)
