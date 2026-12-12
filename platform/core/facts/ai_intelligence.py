"""AI-Assisted Fact Intelligence: extraction, comparison, and discrepancy detection (Phase 2 Module G).

Strict rules:
- Uses existing AIProviderConnector interface and SecureWebsiteFetcher (SSRF-protected).
- All AI outputs are validated with Pydantic v2 schemas and ALWAYS labeled unverified (`draft`).
- AI NEVER automatically approves facts or changes and NEVER invents citations or evidence.
- Records provider/model/timestamp/confidence and logs provider costs into CostRecord.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from bs4 import BeautifulSoup, Tag
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from browser.fetcher import SecureWebsiteFetcher
from core.audits.models import ExtractedClaim
from core.connectors.base import AIProviderConnector, ProviderError, ProviderRequest
from core.db import set_tenant_rls_context
from core.entities.context import load_business_context
from core.evidence.service import create_evidence_record
from core.facts.claims_findings import create_finding
from core.facts.models import BusinessFinding, Fact
from core.facts.vault import create_fact, normalize_fact_category
from core.metering.models import CostRecord


class ExtractedFactCandidate(BaseModel):
    category: str = Field(min_length=2, max_length=64)
    fact_key: str = Field(min_length=2, max_length=128)
    fact_value: str = Field(min_length=1, max_length=2000)
    confidence: float = Field(ge=0.0, le=1.0)
    source_excerpt: str | None = None


class FactExtractionResult(BaseModel):
    provider: str
    model: str
    extracted_at: datetime
    evidence_record_id: uuid.UUID | None = None
    unverified_notice: str = "AI-assisted draft output — requires human review and approval."
    candidates: list[ExtractedFactCandidate] = Field(default_factory=list)
    created_fact_ids: list[uuid.UUID] = Field(default_factory=list)
    cost_minor: int | None = None
    cost_basis: str = "unavailable"


CORE_EXPECTED_FACT_KEYS: tuple[tuple[str, str, str], ...] = (
    ("contact", "primary_phone", "Add a verified primary business phone number."),
    ("location", "street_address", "Add a verified street address for the business."),
    ("additional", "business_hours", "Add verified operating hours."),
    ("identity", "website", "Add the official business website URL."),
)


def _extract_candidates_from_html_jsonld(html: str) -> list[ExtractedFactCandidate]:
    """Deterministic structured extractor for JSON-LD on authorized website HTML."""
    soup = BeautifulSoup(html, "html.parser")
    candidates: list[ExtractedFactCandidate] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = (script.string or script.get_text() or "").strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        items = parsed if isinstance(parsed, list) else [parsed]
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("name"):
                candidates.append(
                    ExtractedFactCandidate(
                        category="identity",
                        fact_key="brand_name",
                        fact_value=str(item["name"]),
                        confidence=0.85,
                        source_excerpt=f"JSON-LD name: {item['name']}",
                    )
                )
            if item.get("telephone"):
                candidates.append(
                    ExtractedFactCandidate(
                        category="contact",
                        fact_key="primary_phone",
                        fact_value=str(item["telephone"]),
                        confidence=0.85,
                        source_excerpt=f"JSON-LD telephone: {item['telephone']}",
                    )
                )
            if item.get("email"):
                candidates.append(
                    ExtractedFactCandidate(
                        category="contact",
                        fact_key="primary_email",
                        fact_value=str(item["email"]),
                        confidence=0.85,
                        source_excerpt=f"JSON-LD email: {item['email']}",
                    )
                )
            if item.get("url"):
                candidates.append(
                    ExtractedFactCandidate(
                        category="identity",
                        fact_key="website",
                        fact_value=str(item["url"]),
                        confidence=0.85,
                        source_excerpt=f"JSON-LD url: {item['url']}",
                    )
                )
            if item.get("openingHours"):
                hrs = item["openingHours"]
                hrs_str = ", ".join(str(h) for h in hrs) if isinstance(hrs, list) else str(hrs)
                candidates.append(
                    ExtractedFactCandidate(
                        category="additional",
                        fact_key="business_hours",
                        fact_value=hrs_str,
                        confidence=0.80,
                        source_excerpt=f"JSON-LD openingHours: {hrs_str}",
                    )
                )
            addr = item.get("address")
            if isinstance(addr, dict) and addr.get("streetAddress"):
                parts = [
                    str(addr.get(k))
                    for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode")
                    if addr.get(k)
                ]
                candidates.append(
                    ExtractedFactCandidate(
                        category="location",
                        fact_key="street_address",
                        fact_value=", ".join(parts),
                        confidence=0.85,
                        source_excerpt="JSON-LD PostalAddress",
                    )
                )
    return candidates


def extract_candidates_from_html(html: str) -> list[ExtractedFactCandidate]:
    """Extract business fact candidates from JSON-LD first, then high-signal visible HTML tags."""
    candidates = _extract_candidates_from_html_jsonld(html)
    seen_keys = {c.fact_key.lower() for c in candidates}

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()

    if "primary_phone" not in seen_keys:
        tel_link = soup.find("a", href=lambda h: isinstance(h, str) and h.strip().lower().startswith("tel:"))
        if isinstance(tel_link, Tag):
            href = str(tel_link.get("href", ""))
            phone = href.split(":", 1)[1].split("?", 1)[0].strip()
            if 5 <= len(phone) <= 64:
                candidates.append(
                    ExtractedFactCandidate(
                        category="contact",
                        fact_key="primary_phone",
                        fact_value=phone,
                        confidence=0.75,
                        source_excerpt=f"HTML tel: link ({phone})",
                    )
                )
                seen_keys.add("primary_phone")

    if "primary_email" not in seen_keys:
        mail_link = soup.find(
            "a", href=lambda h: isinstance(h, str) and h.strip().lower().startswith("mailto:")
        )
        if isinstance(mail_link, Tag):
            href = str(mail_link.get("href", ""))
            email = href.split(":", 1)[1].split("?", 1)[0].strip()
            if "@" in email and 5 <= len(email) <= 128:
                candidates.append(
                    ExtractedFactCandidate(
                        category="contact",
                        fact_key="primary_email",
                        fact_value=email,
                        confidence=0.75,
                        source_excerpt=f"HTML mailto: link ({email})",
                    )
                )
                seen_keys.add("primary_email")

    if "street_address" not in seen_keys:
        addr_tag = soup.find("address")
        if isinstance(addr_tag, Tag):
            addr_text = " ".join(addr_tag.get_text(" ", strip=True).split())
            if 8 <= len(addr_text) <= 300:
                candidates.append(
                    ExtractedFactCandidate(
                        category="location",
                        fact_key="street_address",
                        fact_value=addr_text,
                        confidence=0.72,
                        source_excerpt=f"HTML <address>: {addr_text[:120]}",
                    )
                )
                seen_keys.add("street_address")

    if "website" not in seen_keys:
        canonical = soup.find("link", rel=lambda r: r is not None and "canonical" in [str(x).lower() for x in (r if isinstance(r, list) else [r])])
        if isinstance(canonical, Tag):
            href = str(canonical.get("href", "")).strip()
            if href.startswith(("http://", "https://")) and len(href) <= 500:
                candidates.append(
                    ExtractedFactCandidate(
                        category="identity",
                        fact_key="website",
                        fact_value=href,
                        confidence=0.70,
                        source_excerpt=f"HTML canonical link ({href})",
                    )
                )
                seen_keys.add("website")

    if "brand_name" not in seen_keys:
        h1 = soup.find("h1")
        if isinstance(h1, Tag):
            h1_text = " ".join(h1.get_text(" ", strip=True).split())
            if 2 <= len(h1_text) <= 120:
                candidates.append(
                    ExtractedFactCandidate(
                        category="identity",
                        fact_key="brand_name",
                        fact_value=h1_text,
                        confidence=0.68,
                        source_excerpt=f"HTML <h1>: {h1_text}",
                    )
                )
                seen_keys.add("brand_name")

    return candidates


def extract_facts_assisted(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    source_text: str | None = None,
    website_url: str | None = None,
    connector: AIProviderConnector | None = None,
    fetcher: SecureWebsiteFetcher | None = None,
    persist_as_drafts: bool = True,
) -> FactExtractionResult:
    """Extract business facts from authorized website HTML or document text as unverified drafts."""
    set_tenant_rls_context(db, tenant_id)
    if not source_text and not website_url:
        raise ValueError("Provide either source_text or website_url for fact extraction.")

    raw_content = source_text or ""
    evidence_rec = None

    if website_url:
        safe_fetcher = fetcher or SecureWebsiteFetcher()
        ev = safe_fetcher.fetch(website_url, respect_robots=True)
        raw_content = ev.body.decode("utf-8", errors="replace")
        evidence_rec = create_evidence_record(
            db,
            tenant_id=tenant_id,
            business_id=business_id,
            actor_user_id=actor_user_id,
            evidence_type="official_website",
            source_name=f"Website fetch: {website_url}",
            source_url=ev.final_url,
            notes=f"Fetched via SecureWebsiteFetcher (HTTP {ev.status_code}, sha256={ev.content_sha256[:12]}).",
            content_text=raw_content[:8000],
        )
    elif source_text:
        evidence_rec = create_evidence_record(
            db,
            tenant_id=tenant_id,
            business_id=business_id,
            actor_user_id=actor_user_id,
            evidence_type="business_document",
            source_name="Uploaded text for AI extraction",
            notes="Preserved original text prior to AI-assisted fact extraction.",
            content_text=source_text[:8000],
        )

    candidates: list[ExtractedFactCandidate] = []
    provider_name = "deterministic_structured_parser"
    model_name = "jsonld-v1"
    cost_minor: int | None = None
    cost_basis = "unavailable"

    biz_ctx = load_business_context(db, tenant_id=tenant_id, business_id=business_id)
    if connector is not None and connector.is_configured:
        prompt = (
            f"Extract factual business attributes for '{biz_ctx.name}' "
            f"(industry: {biz_ctx.trade_category}, location: {biz_ctx.location_display or 'unspecified'}) "
            "as a JSON array of objects with keys: "
            "category (identity|contact|location|products|services|opening_hours|pricing|service_areas|policies|credentials|additional), "
            "fact_key, fact_value, confidence (0.0-1.0), source_excerpt. "
            "Do NOT invent any facts not explicitly present in the source text.\n\n"
            f"SOURCE:\n{raw_content[:6000]}"
        )
        try:
            resp = connector.query(ProviderRequest(prompt=prompt, web_search_enabled=False))
            provider_name = resp.provider
            model_name = resp.model
            cost_minor = resp.cost.amount_minor
            cost_basis = resp.cost.cost_basis

            db.add(
                CostRecord(
                    tenant_id=tenant_id,
                    workflow_id=f"fact_extract:{business_id}",
                    provider=resp.provider,
                    model=resp.model,
                    category="model",
                    amount_minor=resp.cost.amount_minor,
                    currency_code=resp.cost.currency_code,
                    cost_basis=resp.cost.cost_basis,
                    usage_units=resp.usage.model_dump(),
                )
            )
            db.flush()

            parsed = json.loads(resp.answer_text)
            raw_list = parsed if isinstance(parsed, list) else parsed.get("facts", [])
            for item in raw_list:
                if isinstance(item, dict) and item.get("category"):
                    item["category"] = normalize_fact_category(str(item["category"]))
                    candidates.append(ExtractedFactCandidate.model_validate(item))
        except (ProviderError, json.JSONDecodeError, ValueError):
            # Fall back safely to deterministic JSON-LD + visible HTML parser without fabricating facts
            candidates = extract_candidates_from_html(raw_content)
    else:
        candidates = extract_candidates_from_html(raw_content)

    created_ids: list[uuid.UUID] = []
    if persist_as_drafts:
        ev_ids = [evidence_rec.id] if evidence_rec is not None else []
        for cand in candidates:
            fact = create_fact(
                db,
                tenant_id=tenant_id,
                business_id=business_id,
                actor_user_id=actor_user_id,
                category=cand.category,
                fact_key=cand.fact_key,
                fact_value=cand.fact_value,
                source_notes=(
                    f"Unverified AI-assisted draft ({provider_name}/{model_name}, "
                    f"confidence={cand.confidence:.2f}). {cand.source_excerpt or ''}"
                ).strip(),
                evidence_ids=ev_ids,
                ai_generated=True,
            )
            created_ids.append(fact.id)

    return FactExtractionResult(
        provider=provider_name,
        model=model_name,
        extracted_at=datetime.now(UTC),
        evidence_record_id=evidence_rec.id if evidence_rec else None,
        candidates=candidates,
        created_fact_ids=created_ids,
        cost_minor=cost_minor,
        cost_basis=cost_basis,
    )


def compare_vault_and_generate_findings(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
) -> list[BusinessFinding]:
    """Compare Fact Vault against core completeness & Phase 1 AI claims to surface evidence-based findings."""
    set_tenant_rls_context(db, tenant_id)
    facts = list(
        db.scalars(
            select(Fact).where(Fact.tenant_id == tenant_id, Fact.business_id == business_id)
        ).all()
    )
    existing_keys = {f.fact_key.lower() for f in facts}
    created_findings: list[BusinessFinding] = []

    # 1. Missing core business facts
    for category, key, recommendation in CORE_EXPECTED_FACT_KEYS:
        if key not in existing_keys:
            created_findings.append(
                create_finding(
                    db,
                    tenant_id=tenant_id,
                    business_id=business_id,
                    actor_user_id=actor_user_id,
                    finding_type=f"missing_{key}",
                    description=f"Business Fact Vault is missing a '{key}' record in category '{category}'.",
                    severity="high" if key in {"primary_phone", "street_address"} else "medium",
                    detection_source="fact_vault_completeness_check",
                    recommended_action=recommendation,
                )
            )

    # 1b. Business-profile-driven missing offerings check (only when configured on profile)
    biz_ctx = load_business_context(db, tenant_id=tenant_id, business_id=business_id)
    if biz_ctx.products and not any(f.category in {"products", "products_services"} for f in facts):
        created_findings.append(
            create_finding(
                db,
                tenant_id=tenant_id,
                business_id=business_id,
                actor_user_id=actor_user_id,
                finding_type="missing_products_fact",
                description=f"Profile lists products ({', '.join(biz_ctx.products[:3])}) with no verified Fact Vault record.",
                severity="medium",
                detection_source="business_profile_completeness_check",
                recommended_action="Add and verify a products fact backed by official menu/catalog evidence.",
            )
        )
    if biz_ctx.services and not any(f.category in {"services", "products_services"} for f in facts):
        created_findings.append(
            create_finding(
                db,
                tenant_id=tenant_id,
                business_id=business_id,
                actor_user_id=actor_user_id,
                finding_type="missing_services_fact",
                description=f"Profile lists services ({', '.join(biz_ctx.services[:3])}) with no verified Fact Vault record.",
                severity="medium",
                detection_source="business_profile_completeness_check",
                recommended_action="Add and verify a services fact backed by official website/document evidence.",
            )
        )

    # 2. Expired or needs_review facts
    for fact in facts:
        if fact.verification_status in {"expired", "needs_review"}:
            created_findings.append(
                create_finding(
                    db,
                    tenant_id=tenant_id,
                    business_id=business_id,
                    actor_user_id=actor_user_id,
                    finding_type="stale_or_unverified_fact",
                    description=f"Fact '{fact.fact_key}' is currently '{fact.verification_status}' and requires review.",
                    severity="medium",
                    detection_source="fact_vault_freshness_check",
                    related_fact_id=fact.id,
                    recommended_action="Attach current evidence and submit for human verification.",
                )
            )

    # 3. Compare Phase 1 ExtractedClaims against verified facts for unsupported claims
    verified_text = " ".join(
        f.fact_value.lower() for f in facts if f.verification_status == "verified"
    )
    claims = list(
        db.scalars(
            select(ExtractedClaim).where(
                ExtractedClaim.tenant_id == tenant_id,
                ExtractedClaim.business_id == business_id,
            )
        ).all()
    )
    for claim in claims:
        for fc in claim.factual_claims:
            snippet = str(fc).strip()
            if snippet and verified_text and snippet.lower() not in verified_text:
                created_findings.append(
                    create_finding(
                        db,
                        tenant_id=tenant_id,
                        business_id=business_id,
                        actor_user_id=actor_user_id,
                        finding_type="unverified_ai_claim",
                        description=(
                            f"AI provider '{claim.provider}' stated '{snippet[:200]}', "
                            "which is not yet corroborated by a verified Fact Vault record."
                        ),
                        severity="medium",
                        detection_source=f"phase1_claim_comparison:{claim.provider}",
                        recommended_action="Verify this claim against official business documentation or propose a verified fix.",
                    )
                )
                break  # Avoid flooding duplicate findings per single observation

    return created_findings
