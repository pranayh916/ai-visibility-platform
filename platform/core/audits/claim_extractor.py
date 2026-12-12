"""AI Claim Extractor (P1-06) using Pydantic v2 validation and genuine google-re2."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Literal

import re2  # Genuine linear-time RE2; never fall back to stdlib `re`
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.audits.models import AiObservation, ExtractedClaim
from core.entities.context import build_business_context
from core.entities.models import Business

PARSER_VERSION = "claim_v1"
EXTRACTION_MODEL_NAME = "deterministic-re2-claim-v1"

BrandRole = Literal[
    "recommended_provider",
    "alternative_provider",
    "comparison_option",
    "mentioned_without_recommendation",
    "not_mentioned",
]

_RE2_OPTS = re2.Options()
_RE2_OPTS.log_errors = False

_KNOWN_SERVICES = (
    "furnace repair",
    "ac repair",
    "air conditioning repair",
    "heat pump installation",
    "water heater repair",
    "drain cleaning",
    "emergency heating",
    "duct cleaning",
    "sewer repair",
    "hvac maintenance",
    "ac replacement",
    "plumbing repair",
)

_PRICE_PATTERN = re2.compile(
    r"(?:[$₹€£]\s*[0-9][0-9,]*(?:\.[0-9]{2})?(?:\s*[-–]\s*[$₹€£]?\s*[0-9][0-9,]*)?)",
    options=_RE2_OPTS,
)
_URL_PATTERN = re2.compile(r"https?://[^\s\)\]>\"']+", options=_RE2_OPTS)
_COMPETITOR_CANDIDATE = re2.compile(
    r"\b([A-Z][A-Za-z0-9&']+(?:\s+[A-Z][A-Za-z0-9&']+){0,3}\s+(?:Bakery|Patisserie|Cafe|Boulangerie|School|Academy|Institute|University|College|Hospital|Clinic|Dental|Law|LLP|Studio|Agency|Restaurant|Kitchen|Bistro|Store|Shop|HVAC|Heating|Cooling|Mechanical|Plumbing|Air|Services|Pros|Contractors|Co\.?|Inc\.?|LLC|Ltd\.?))\b",
    options=_RE2_OPTS,
)
_LIST_ITEM_BRAND = re2.compile(
    r"(?m)^\s*(?:\d+[\.\)]|[-*])\s+\*{0,2}([A-Z][A-Za-z0-9&']+(?:\s+[A-Z][A-Za-z0-9&']+){0,3})(?:\*{0,2})\s*(?:[-–:(]|$)",
    options=_RE2_OPTS,
)
_RECOMMENDED_CUE = re2.compile(
    r"(?i)\b(?:top\s+choice|best\s+option|recommend|recommended|highly\s+rated|#1|top\s+pick)\b",
    options=_RE2_OPTS,
)
_ALTERNATIVE_CUE = re2.compile(
    r"(?i)\b(?:alternative|another\s+option|also\s+consider|other\s+providers|backup)\b",
    options=_RE2_OPTS,
)
_COMPARISON_CUE = re2.compile(
    r"(?i)\b(?:compare|compared\s+to|versus|vs\.?|alongside|both\s+offer)\b",
    options=_RE2_OPTS,
)


class SourceSpan(BaseModel):
    field: str
    quote: str
    start: int
    end: int


class ExtractedClaimPayload(BaseModel):
    target_brand_mentioned: bool
    brand_role: BrandRole
    competitor_mentions: list[str] = Field(default_factory=list)
    services_claimed: list[str] = Field(default_factory=list)
    commercial_claims: list[str] = Field(default_factory=list)
    factual_claims: list[str] = Field(default_factory=list)
    citations: list[dict[str, str | None]] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class ClaimExtractionError(ValueError):
    """Raised when structured claim JSON is malformed or invents unsupported spans."""


def _find_span(text: str, quote: str, field: str) -> SourceSpan | None:
    idx = text.find(quote)
    if idx < 0:
        idx = text.lower().find(quote.lower())
        if idx < 0:
            return None
        actual_quote = text[idx : idx + len(quote)]
    else:
        actual_quote = quote
    return SourceSpan(field=field, quote=actual_quote, start=idx, end=idx + len(actual_quote))


def _split_sentences(text: str) -> list[str]:
    parts = [s.strip() for s in text.replace("\n", ". ").split(". ") if s.strip()]
    return parts


def extract_claims_deterministic(
    *,
    answer_text: str,
    target_business_name: str,
    citations: list[dict[str, str | None]] | None = None,
    business_services: list[str] | None = None,
    business_products: list[str] | None = None,
    industry: str | None = None,
) -> ExtractedClaimPayload:
    """Extract structured claims and exact source spans from an AI answer."""
    cleaned = answer_text.strip()
    if not cleaned:
        return ExtractedClaimPayload(
            target_brand_mentioned=False,
            brand_role="not_mentioned",
            citations=list(citations or []),
        )

    lowered = cleaned.lower()
    brand_lower = target_business_name.strip().lower()
    brand_mentioned = bool(brand_lower and brand_lower in lowered)

    spans: list[SourceSpan] = []
    sentences = _split_sentences(cleaned)

    # Determine brand role from sentence context around the brand mention
    brand_role: BrandRole = "not_mentioned"
    if brand_mentioned:
        brand_span = _find_span(cleaned, target_business_name.strip(), "target_brand")
        if brand_span:
            spans.append(brand_span)

        brand_sentences = [s for s in sentences if brand_lower in s.lower()]
        ctx = " ".join(brand_sentences) if brand_sentences else cleaned
        if _COMPARISON_CUE.search(ctx):
            brand_role = "comparison_option"
        elif _ALTERNATIVE_CUE.search(ctx):
            brand_role = "alternative_provider"
        elif _RECOMMENDED_CUE.search(ctx):
            brand_role = "recommended_provider"
        else:
            brand_role = "mentioned_without_recommendation"

    # Extract competitor mentions (excluding target business name)
    competitors: list[str] = []
    for pattern in (_COMPETITOR_CANDIDATE, _LIST_ITEM_BRAND):
        for match in pattern.finditer(cleaned):
            cand = match.group(1).strip()
            if not cand or cand.lower() == brand_lower or brand_lower in cand.lower():
                continue
            if cand not in competitors:
                competitors.append(cand)
                sp = _find_span(cleaned, cand, "competitor")
                if sp:
                    spans.append(sp)

    # Extract services & products claimed (business profile offerings first)
    services: list[str] = []
    dynamic_terms: list[str] = []
    for term in [*(business_services or []), *(business_products or [])]:
        t = term.strip().lower()
        if t and t not in dynamic_terms:
            dynamic_terms.append(t)
    if industry is None or industry.lower() in {"hvac", "plumbing"}:
        for svc in _KNOWN_SERVICES:
            if svc not in dynamic_terms:
                dynamic_terms.append(svc)
    for svc in dynamic_terms:
        if svc in lowered:
            services.append(svc)
            sp = _find_span(cleaned, svc, "service")
            if sp:
                spans.append(sp)

    # Extract commercial / pricing claims
    commercial: list[str] = []
    for sent in sentences:
        if _PRICE_PATTERN.search(sent) or any(
            kw in sent.lower()
            for kw in (
                "free estimate",
                "warranty",
                "financing",
                "starting at",
                "flat rate",
                "tuition",
                "fee structure",
                "menu price",
                "delivery",
            )
        ):
            commercial.append(sent)
            sp = _find_span(cleaned, sent, "commercial_claim")
            if sp:
                spans.append(sp)

    # Extract factual claims
    factual: list[str] = []
    for sent in sentences:
        if any(
            kw in sent.lower()
            for kw in (
                "licensed",
                "insured",
                "24/7",
                "certified",
                "accredited",
                "affiliated",
                "years",
                "established",
                "founded",
                "located in",
                "campus",
                "branches",
            )
        ):
            factual.append(sent)
            sp = _find_span(cleaned, sent, "factual_claim")
            if sp:
                spans.append(sp)

    # Merge explicit citations + URLs found in answer text (never inventing URLs)
    merged_citations: list[dict[str, str | None]] = list(citations or [])
    seen_urls = {c.get("url") for c in merged_citations if c.get("url")}
    for url_match in _URL_PATTERN.finditer(cleaned):
        u = url_match.group(0).rstrip(".,;:")
        if u not in seen_urls:
            seen_urls.add(u)
            merged_citations.append({"url": u, "title": None})

    return ExtractedClaimPayload(
        target_brand_mentioned=brand_mentioned,
        brand_role=brand_role,
        competitor_mentions=competitors,
        services_claimed=services,
        commercial_claims=commercial,
        factual_claims=factual,
        citations=merged_citations,
        source_spans=spans,
    )


def parse_structured_claim_json(
    raw_json: str,
    *,
    source_answer_text: str,
) -> ExtractedClaimPayload:
    """Validate an LLM-produced JSON claim payload and verify spans exist in source text."""
    try:
        data = json.loads(raw_json)
        payload = ExtractedClaimPayload.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ClaimExtractionError(f"Malformed claim JSON: {exc}") from exc

    for span in payload.source_spans:
        if span.quote and span.quote.lower() not in source_answer_text.lower():
            raise ClaimExtractionError(
                f"Invented source span '{span.quote}' not found in original AI observation."
            )
    return payload


def extract_claims_for_audit(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    audit_run_id: uuid.UUID,
    parser_version: str = PARSER_VERSION,
) -> list[ExtractedClaim]:
    """Extract and idempotently persist claims for all observations in an AuditRun."""
    observations = list(
        db.scalars(
            select(AiObservation).where(
                AiObservation.tenant_id == tenant_id,
                AiObservation.audit_run_id == audit_run_id,
            )
        ).all()
    )
    results: list[ExtractedClaim] = []
    for obs in observations:
        existing = db.scalar(
            select(ExtractedClaim).where(
                ExtractedClaim.tenant_id == tenant_id,
                ExtractedClaim.observation_id == obs.id,
                ExtractedClaim.parser_version == parser_version,
            )
        )
        if existing is not None:
            results.append(existing)
            continue

        biz = db.scalar(
            select(Business).where(
                Business.tenant_id == tenant_id,
                Business.id == obs.business_id,
            )
        )
        biz_name = biz.name if biz else ""

        if obs.status != "succeeded" or not (obs.answer_text or "").strip():
            claim = ExtractedClaim(
                tenant_id=tenant_id,
                business_id=obs.business_id,
                audit_run_id=obs.audit_run_id,
                observation_id=obs.id,
                provider=obs.provider,
                model=obs.model,
                extraction_model=EXTRACTION_MODEL_NAME,
                parser_version=parser_version,
                target_brand_mentioned=False,
                brand_role="not_mentioned",
                extraction_status="skipped_empty",
                error_message=obs.error_message or "Observation has no answer text.",
            )
            db.add(claim)
            results.append(claim)
            continue

        biz_ctx = build_business_context(biz) if biz else None
        payload = extract_claims_deterministic(
            answer_text=obs.answer_text or "",
            target_business_name=biz_name,
            citations=list(obs.citations),
            business_services=biz_ctx.services if biz_ctx else None,
            business_products=biz_ctx.products if biz_ctx else None,
            industry=biz_ctx.trade_category if biz_ctx else None,
        )
        claim = ExtractedClaim(
            tenant_id=tenant_id,
            business_id=obs.business_id,
            audit_run_id=obs.audit_run_id,
            observation_id=obs.id,
            provider=obs.provider,
            model=obs.model,
            extraction_model=EXTRACTION_MODEL_NAME,
            parser_version=parser_version,
            target_brand_mentioned=payload.target_brand_mentioned,
            brand_role=payload.brand_role,
            competitor_mentions=payload.competitor_mentions,
            services_claimed=payload.services_claimed,
            commercial_claims=payload.commercial_claims,
            factual_claims=payload.factual_claims,
            citations=payload.citations,
            source_spans=[s.model_dump() for s in payload.source_spans],
            extraction_status="succeeded",
        )
        db.add(claim)
        results.append(claim)

    db.flush()
    return results


def adjudicate_claim(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    claim_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    target_brand_mentioned: bool,
    brand_role: BrandRole,
    competitor_mentions: list[str],
    services_claimed: list[str],
    commercial_claims: list[str],
    factual_claims: list[str],
) -> ExtractedClaim:
    claim = db.scalar(
        select(ExtractedClaim).where(
            ExtractedClaim.tenant_id == tenant_id,
            ExtractedClaim.id == claim_id,
        )
    )
    if claim is None:
        raise ClaimExtractionError("Extracted claim not found.")

    changed = (
        claim.target_brand_mentioned != target_brand_mentioned
        or claim.brand_role != brand_role
        or claim.competitor_mentions != competitor_mentions
        or claim.services_claimed != services_claimed
        or claim.commercial_claims != commercial_claims
        or claim.factual_claims != factual_claims
    )
    claim.target_brand_mentioned = target_brand_mentioned
    claim.brand_role = brand_role
    claim.competitor_mentions = list(competitor_mentions)
    claim.services_claimed = list(services_claimed)
    claim.commercial_claims = list(commercial_claims)
    claim.factual_claims = list(factual_claims)
    claim.adjudication_status = "corrected" if changed else "reviewed"
    claim.adjudicated_by_user_id = actor_user_id
    claim.adjudicated_at = datetime.now(UTC)
    db.flush()
    return claim
