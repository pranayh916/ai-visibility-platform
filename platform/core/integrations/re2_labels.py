"""Genuine RE2 (google-re2) search query classification & labeling engine (P1-02)."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import re2  # Never fall back to stdlib `re`
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.integrations.models import QueryClassification, QueryLabelRule

DEFAULT_RULE_VERSION = "re2_v1"

DEFAULT_LABEL_PATTERNS: dict[str, str] = {
    "question": r"(?i)^(?:who|what|when|where|why|how|can|does|do|is|are|should|will|which)\b|\?$",
    "commercial": r"(?i)\b(?:best|top|price|prices|pricing|cost|quote|quotes|estimate|hire|company|contractor|service|services|near me|repair service|replacement|installation|installer|review|reviews|compare)\b",
    "problem": r"(?i)\b(?:broken|leaking|leak|not working|won't start|wont start|blowing warm|blowing cold|frozen|clogged|overflowing|noise|noisy|smell|odor|error code|tripping|flickering|failed|failure|issue|problem|emergency|dripping|backed up|burst)\b",
    "long_tail": r"^\S+\s+\S+\s+\S+\s+\S+",  # 4 or more whitespace-separated tokens
}


class UnsafeRegexError(ValueError):
    """Raised when a pattern is invalid or unsupported by RE2."""


def _re2_options() -> Any:
    opts = re2.Options()
    opts.log_errors = False
    return opts


def validate_re2_pattern(pattern: str) -> Any:
    """Compile and validate a pattern using genuine google-re2 (linear-time)."""
    if not pattern or len(pattern) > 2000:
        raise UnsafeRegexError("Pattern must be non-empty and at most 2000 characters.")
    try:
        return re2.compile(pattern, options=_re2_options())
    except re2.error as exc:
        msg = exc.args[0].decode("utf-8", errors="replace") if isinstance(exc.args[0], bytes) else str(exc)
        raise UnsafeRegexError(f"Invalid or unsupported RE2 pattern: {msg}") from exc


@dataclass(frozen=True)
class ClassificationOutput:
    query_text: str
    labels: list[str]
    excluded_by_brand: bool
    rule_version: str


class RE2LabelLibrary:
    """Reusable genuine RE2 query classifier with brand exclusion."""

    def __init__(
        self,
        *,
        patterns: dict[str, str] | None = None,
        excluding_regex: str | None = None,
        rule_version: str = DEFAULT_RULE_VERSION,
    ) -> None:
        self.rule_version = rule_version
        raw_patterns = patterns or DEFAULT_LABEL_PATTERNS
        self.compiled_rules: dict[str, Any] = {
            label: validate_re2_pattern(pat) for label, pat in raw_patterns.items()
        }
        self.excluding_pattern: Any | None = (
            validate_re2_pattern(excluding_regex) if excluding_regex and excluding_regex.strip() else None
        )

    def classify(self, query_text: str) -> ClassificationOutput:
        cleaned = " ".join(query_text.strip().split())
        if not cleaned:
            return ClassificationOutput(
                query_text="",
                labels=[],
                excluded_by_brand=False,
                rule_version=self.rule_version,
            )

        excluded = bool(self.excluding_pattern and self.excluding_pattern.search(cleaned))
        if excluded:
            return ClassificationOutput(
                query_text=cleaned,
                labels=[],
                excluded_by_brand=True,
                rule_version=self.rule_version,
            )

        matched = [
            label for label, compiled in self.compiled_rules.items() if compiled.search(cleaned)
        ]
        return ClassificationOutput(
            query_text=cleaned,
            labels=matched,
            excluded_by_brand=False,
            rule_version=self.rule_version,
        )


def build_library_for_tenant(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    rule_version: str = DEFAULT_RULE_VERSION,
    excluding_regex: str | None = None,
) -> RE2LabelLibrary:
    """Load tenant-configured rules merged over defaults."""
    patterns = dict(DEFAULT_LABEL_PATTERNS)
    db_rules = list(
        db.scalars(
            select(QueryLabelRule).where(
                QueryLabelRule.tenant_id == tenant_id,
                QueryLabelRule.rule_version == rule_version,
                QueryLabelRule.is_active.is_(True),
            )
        ).all()
    )
    resolved_excl = excluding_regex
    for rule in db_rules:
        patterns[rule.label_name] = rule.pattern
        if resolved_excl is None and rule.excluding_regex:
            resolved_excl = rule.excluding_regex
    return RE2LabelLibrary(
        patterns=patterns,
        excluding_regex=resolved_excl,
        rule_version=rule_version,
    )


def classify_and_store_queries(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    queries: list[str],
    excluding_regex: str | None = None,
    rule_version: str = DEFAULT_RULE_VERSION,
) -> list[QueryClassification]:
    """Classify queries and persist idempotent QueryClassification rows."""
    lib = build_library_for_tenant(
        db,
        tenant_id=tenant_id,
        rule_version=rule_version,
        excluding_regex=excluding_regex,
    )
    results: list[QueryClassification] = []
    for raw_q in queries:
        out = lib.classify(raw_q)
        if not out.query_text:
            continue
        q_hash = hashlib.sha256(out.query_text.lower().encode("utf-8")).hexdigest()
        existing = db.scalar(
            select(QueryClassification).where(
                QueryClassification.tenant_id == tenant_id,
                QueryClassification.business_id == business_id,
                QueryClassification.query_hash == q_hash,
                QueryClassification.rule_version == lib.rule_version,
            )
        )
        if existing is None:
            existing = QueryClassification(
                tenant_id=tenant_id,
                business_id=business_id,
                query_text=out.query_text,
                query_hash=q_hash,
                labels=out.labels,
                excluded_by_brand=out.excluded_by_brand,
                rule_version=lib.rule_version,
                review_status="auto",
            )
            db.add(existing)
        elif existing.review_status == "auto":
            existing.labels = out.labels
            existing.excluded_by_brand = out.excluded_by_brand
        results.append(existing)
    db.flush()
    return results


def review_query_classification(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    classification_id: uuid.UUID,
    reviewer_user_id: uuid.UUID,
    labels: list[str],
    excluded_by_brand: bool,
) -> QueryClassification:
    """Allow authorized users to review and correct query labels."""
    row = db.scalar(
        select(QueryClassification).where(
            QueryClassification.tenant_id == tenant_id,
            QueryClassification.id == classification_id,
        )
    )
    if row is None:
        raise ValueError("Query classification not found.")
    changed = (row.labels != labels) or (row.excluded_by_brand != excluded_by_brand)
    row.labels = list(labels)
    row.excluded_by_brand = excluded_by_brand
    row.review_status = "corrected" if changed else "reviewed"
    row.reviewed_by_user_id = reviewer_user_id
    row.reviewed_at = datetime.now(UTC)
    db.flush()
    return row
