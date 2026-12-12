"""Prompt Panel Builder service (P1-04) using structured Gemini generation."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from browser.fetcher import SecureWebsiteFetcher
from browser.policies import FetcherPolicyError, SSRFBlockedError
from core.audits.models import PromptPanel, PromptPanelItem
from core.config import Settings, get_settings
from core.connectors.base import (
    AIProviderConnector,
    InvalidProviderResponseError,
    MissingCredentialsError,
    PricingCatalog,
    ProviderHTTPError,
    ProviderRequest,
    ProviderResponse,
    ProviderTimeoutError,
    RateLimitError,
)
from core.connectors.factory import build_provider_connector
from core.entities.context import BusinessContext, build_business_context
from core.entities.models import Business
from core.integrations.models import GscSearchMetric, IntegrationConnection
from core.logging import correlation_id_var

VALID_PROMPT_TYPES = ("question", "commercial", "problem", "long_tail")
VALID_JOURNEY_STAGES = ("awareness", "consideration", "decision", "retention")

_INTENT_TO_PROMPT_TYPE = {
    "informational": "question",
    "commercial": "commercial",
    "problem": "problem",
    "service_selection": "long_tail",
    "local_buyer": "commercial",
}

_INTENT_TO_JOURNEY = {
    "informational": "awareness",
    "problem": "awareness",
    "commercial": "consideration",
    "service_selection": "decision",
    "local_buyer": "decision",
}


class PanelError(ValueError):
    """Base error for Prompt Panel operations."""


class FrozenPanelError(PanelError):
    """Raised when attempting to modify a frozen or superseded panel."""


class PanelGenerationError(PanelError):
    """Raised when Gemini cannot produce a valid prompt panel."""

    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class GeneratedQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=10, max_length=2000)
    intent: Literal["informational", "commercial", "problem", "service_selection", "local_buyer"]
    prompt_type: Literal["question", "commercial", "problem", "long_tail"]
    journey_stage: Literal["awareness", "consideration", "decision", "retention"]

    @model_validator(mode="after")
    def validate_intent_mapping(self) -> GeneratedQuestion:
        if self.prompt_type != _INTENT_TO_PROMPT_TYPE[self.intent]:
            raise ValueError("prompt_type does not match intent")
        if self.journey_stage != _INTENT_TO_JOURNEY[self.intent]:
            raise ValueError("journey_stage does not match intent")
        return self


class GeneratedQuestionSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    questions: list[GeneratedQuestion] = Field(min_length=20, max_length=20)


_QUESTION_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "questions": {
            "type": "ARRAY",
            "minItems": 20,
            "maxItems": 20,
            "items": {
                "type": "OBJECT",
                "properties": {
                    "question": {"type": "STRING"},
                    "intent": {
                        "type": "STRING",
                        "enum": ["informational", "commercial", "problem", "service_selection", "local_buyer"],
                    },
                    "prompt_type": {
                        "type": "STRING",
                        "enum": ["question", "commercial", "problem", "long_tail"],
                    },
                    "journey_stage": {
                        "type": "STRING",
                        "enum": ["awareness", "consideration", "decision", "retention"],
                    },
                },
                "required": ["question", "intent", "prompt_type", "journey_stage"],
            },
        }
    },
    "required": ["questions"],
}


class _WebsiteTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._ignored_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, _attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self._ignored_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"} and self._ignored_depth:
            self._ignored_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth and data.strip():
            self.parts.append(data.strip())


def _fetch_website_context(ctx: BusinessContext, settings: Settings) -> str | None:
    if not ctx.primary_website_url:
        return None
    fetcher = SecureWebsiteFetcher(
        connect_timeout_seconds=settings.fetcher_connect_timeout_seconds,
        read_timeout_seconds=settings.fetcher_read_timeout_seconds,
        max_response_bytes=settings.fetcher_max_response_bytes,
        max_redirects=settings.fetcher_max_redirects,
        user_agent=settings.fetcher_user_agent,
    )
    try:
        evidence = fetcher.fetch(ctx.primary_website_url, respect_robots=True)
    except (SSRFBlockedError, FetcherPolicyError, httpx.HTTPError):
        return None
    if evidence.status_code != 200:
        return None
    parser = _WebsiteTextParser()
    try:
        parser.feed(evidence.body.decode("utf-8", errors="replace"))
    except Exception:
        return None
    content = " ".join(" ".join(parser.parts).split())
    return content[:12000] or None


def _next_panel_version(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    reporting_period: str,
) -> int:
    max_ver = db.scalar(
        select(func.max(PromptPanel.panel_version)).where(
            PromptPanel.tenant_id == tenant_id,
            PromptPanel.business_id == business_id,
            PromptPanel.reporting_period == reporting_period,
        )
    )
    return int(max_ver or 0) + 1


def _load_gsc_question_sources(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
) -> tuple[list[str], str | None]:
    connection = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == tenant_id,
            IntegrationConnection.business_id == business_id,
            IntegrationConnection.kind == "gsc",
        )
    )
    if (
        connection is None
        or connection.status not in {"connected", "mock_connected"}
        or connection.data_completeness == "unavailable"
    ):
        return [], None
    queries = list(
        db.scalars(
            select(GscSearchMetric.query)
            .where(
                GscSearchMetric.tenant_id == tenant_id,
                GscSearchMetric.business_id == business_id,
                GscSearchMetric.connection_id == connection.id,
            )
            .order_by(GscSearchMetric.metric_date.desc(), GscSearchMetric.impressions.desc())
            .limit(8)
        ).all()
    )
    return list(dict.fromkeys(queries)), connection.auth_mode


def _generate_dynamic_prompts(
    ctx: BusinessContext,
    gsc_queries: list[str],
    gsc_mode: str | None,
    *,
    settings: Settings | None = None,
    connector: AIProviderConnector | None = None,
) -> tuple[list[tuple[str, str, str, str, str]], dict[str, object]]:
    """Generate and validate all panel questions with the configured Gemini connector."""
    active_settings = settings or get_settings()
    active_connector = connector or build_provider_connector(
        "gemini", active_settings, PricingCatalog(active_settings.pricing_config_file)
    )
    website_context = _fetch_website_context(ctx, active_settings)
    sources = ["business_profile"]
    if gsc_queries:
        sources.append("gsc_search_queries")
    if website_context:
        sources.append("website_content")

    input_context = {
        "business_name": ctx.name,
        "industry": ctx.trade_category,
        "description": ctx.description,
        "location": ctx.location_display,
        "products": ctx.products,
        "services": ctx.services,
        "target_customers": ctx.target_audience,
        "website_url": ctx.primary_website_url,
        "website_context": website_context,
        "website_content_fetched": bool(website_context),
        "service_areas": ctx.service_areas,
        "branches": ctx.branches,
        "available_gsc_queries": gsc_queries,
        "gsc_mode": gsc_mode,
    }
    prompt = (
        "Create exactly 20 distinct, realistic questions a customer might ask an AI search engine. "
        "Use only facts and offerings in the supplied business context. Questions must be grounded in "
        "this business, its actual products/services, location, audience, and provided Search Console "
        "queries. Do not invent services, credentials, prices, locations, guarantees, or business facts. "
        "Do not write answers or generic template variants. Return only the requested JSON object.\n\n"
        "For every item choose intent from informational, commercial, problem, service_selection, "
        "local_buyer. Map informational to prompt_type question and journey_stage awareness; problem "
        "to problem and awareness; commercial to commercial and consideration; service_selection to "
        "long_tail and decision; local_buyer to commercial and decision.\n\n"
        f"Business context JSON:\n{json.dumps(input_context, ensure_ascii=False)}"
    )
    relevant_terms = {
        token.lower()
        for text in [
            ctx.name,
            *ctx.products,
            *ctx.services,
            *gsc_queries,
        ]
        for token in re.findall(r"[\w-]{3,}", text)
        if token.lower() not in {"the", "and", "for", "with", "from", "near", "best", "how", "what"}
    }

    last_validation_error = "unknown response validation error"
    provider_response: ProviderResponse | None = None
    generated: GeneratedQuestionSet | None = None
    retry_count = 0
    for attempt in range(2):
        try:
            provider_response = active_connector.query(
                ProviderRequest(
                    prompt=prompt,
                    model=active_settings.gemini_default_model,
                    web_search_enabled=False,
                    temperature=0.3,
                    max_output_tokens=8192,
                    response_schema=_QUESTION_RESPONSE_SCHEMA,
                )
            )
            generated = GeneratedQuestionSet.model_validate(json.loads(provider_response.answer_text))
            normalized = [" ".join(item.question.casefold().split()) for item in generated.questions]
            if len(set(normalized)) != 20:
                raise ValueError("questions must be distinct")
            for item in generated.questions:
                question_terms = {token.lower() for token in re.findall(r"[\w-]{3,}", item.question)}
                if not relevant_terms.intersection(question_terms):
                    raise ValueError("each question must refer to the supplied business context")
            retry_count = attempt
            break
        except (json.JSONDecodeError, ValidationError, ValueError, InvalidProviderResponseError) as exc:
            last_validation_error = str(exc)
            if attempt == 0:
                prompt += (
                    "\nThe previous response failed validation. Correct the response and return a "
                    "single JSON object with exactly 20 unique, context-grounded questions and valid mappings."
                )
                continue
            raise PanelGenerationError(
                f"Gemini returned an invalid prompt set after one retry: {last_validation_error}"
            ) from exc
        except MissingCredentialsError as exc:
            raise PanelGenerationError(
                "Gemini is not configured. Set GEMINI_API_KEY to generate prompt panels.", status_code=503
            ) from exc
        except RateLimitError as exc:
            correlation_id = correlation_id_var.get()
            detail = "Gemini rate limit reached. Wait and retry prompt generation."
            if correlation_id:
                detail = f"{detail} Correlation ID: {correlation_id}."
            raise PanelGenerationError(detail, status_code=429) from exc
        except ProviderTimeoutError as exc:
            correlation_id = correlation_id_var.get()
            detail = "Gemini prompt generation timed out. Please retry."
            if correlation_id:
                detail = f"{detail} Correlation ID: {correlation_id}."
            raise PanelGenerationError(detail, status_code=504) from exc
        except ProviderHTTPError as exc:
            correlation_id = correlation_id_var.get()
            detail = str(exc)
            if correlation_id:
                detail = f"{detail} Correlation ID: {correlation_id}."
            status_code = 503 if exc.status_code in {401, 403, 404} else 502
            raise PanelGenerationError(detail, status_code=status_code) from exc

    if generated is None or provider_response is None:
        raise PanelGenerationError("Gemini did not return a valid prompt set.")

    specs: list[tuple[str, str, str, str, str]] = [
        (f"gemini_{index:02d}", item.question.strip(), str(item.intent), str(item.prompt_type), str(item.journey_stage))
        for index, item in enumerate(generated.questions, start=1)
    ]
    metadata: dict[str, object] = {
        "generator": "gemini",
        "provider": provider_response.provider,
        "model": provider_response.model,
        "generated_at": provider_response.requested_at.isoformat(),
        "profile_version": ctx.profile_version,
        "sources": sources,
        "gsc_available": bool(gsc_queries),
        "gsc_mode": gsc_mode,
        "website_context_available": bool(website_context),
        "website_url_available": bool(ctx.primary_website_url),
        "website_content_fetched": bool(website_context),
        "token_usage": provider_response.usage.model_dump(),
        "estimated_cost": provider_response.cost.model_dump(),
        "retry_count": retry_count,
        "warnings": []
        if website_context
        else [
            "Website URL was missing or website content could not be safely fetched; "
            "the business profile and available GSC queries were used."
        ],
    }
    return specs, metadata


def create_prompt_panel_for_business(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business: Business,
    actor_user_id: uuid.UUID | None,
    reporting_period: str,
    panel_name: str | None = None,
    settings: Settings | None = None,
    gemini_connector: AIProviderConnector | None = None,
) -> PromptPanel:
    """Generate a 20-question Gemini panel from business and available GSC context."""
    ctx = build_business_context(business)
    if not ctx.trade_category.strip():
        raise PanelError("Business trade_category/industry is required to build a prompt panel.")

    location_ctx = ctx.location_display or "unspecified-location"
    trade = ctx.trade_category.lower()
    gsc_queries, gsc_mode = _load_gsc_question_sources(
        db,
        tenant_id=tenant_id,
        business_id=business.id,
    )
    dyn_specs, generation_metadata = _generate_dynamic_prompts(
        ctx, gsc_queries, gsc_mode, settings=settings, connector=gemini_connector
    )

    version_num = _next_panel_version(
        db,
        tenant_id=tenant_id,
        business_id=business.id,
        reporting_period=reporting_period,
    )
    panel = PromptPanel(
        tenant_id=tenant_id,
        business_id=business.id,
        panel_name=panel_name or f"{business.name} — {reporting_period} (v{version_num})",
        reporting_period=reporting_period,
        panel_version=version_num,
        status="draft",
        trade_category=business.trade_category,
        template_version="gemini-v1",
        generation_metadata=generation_metadata,
        created_by_user_id=actor_user_id,
    )
    db.add(panel)
    db.flush()

    items: list[PromptPanelItem] = []
    for idx, (code, rendered, intent, prompt_type, journey_stage) in enumerate(dyn_specs, start=1):
        tags = sorted({trade, journey_stage, prompt_type, location_ctx})
        items.append(
            PromptPanelItem(
                tenant_id=tenant_id,
                panel_id=panel.id,
                position=idx,
                prompt_code=code,
                prompt_text=rendered,
                prompt_type=prompt_type,
                journey_stage=journey_stage,
                intent=intent,
                location_context=location_ctx,
                tags=tags,
                prompt_version=f"dynamic-v{ctx.profile_version}",
                is_edited=False,
            )
        )

    db.add_all(items)
    db.flush()
    return panel


def get_panel_with_items(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    panel_id: uuid.UUID,
) -> tuple[PromptPanel, list[PromptPanelItem]]:
    panel = db.scalar(
        select(PromptPanel).where(
            PromptPanel.tenant_id == tenant_id,
            PromptPanel.id == panel_id,
        )
    )
    if panel is None:
        raise PanelError("Prompt panel not found.")
    items = list(
        db.scalars(
            select(PromptPanelItem)
            .where(
                PromptPanelItem.tenant_id == tenant_id,
                PromptPanelItem.panel_id == panel.id,
            )
            .order_by(PromptPanelItem.position.asc())
        ).all()
    )
    return panel, items


def update_panel_item(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    panel_id: uuid.UUID,
    item_id: uuid.UUID,
    prompt_text: str | None = None,
    prompt_type: str | None = None,
    journey_stage: str | None = None,
    intent: str | None = None,
    tags: list[str] | None = None,
) -> PromptPanelItem:
    panel, _ = get_panel_with_items(db, tenant_id=tenant_id, panel_id=panel_id)
    if panel.status != "draft":
        raise FrozenPanelError(
            f"Panel v{panel.panel_version} is '{panel.status}' and cannot be modified. Create a new version instead."
        )

    item = db.scalar(
        select(PromptPanelItem).where(
            PromptPanelItem.tenant_id == tenant_id,
            PromptPanelItem.panel_id == panel.id,
            PromptPanelItem.id == item_id,
        )
    )
    if item is None:
        raise PanelError("Prompt panel item not found.")

    if prompt_text is not None:
        cleaned = prompt_text.strip()
        if len(cleaned) < 10:
            raise PanelError("Prompt text must be at least 10 characters.")
        item.prompt_text = cleaned
    if prompt_type is not None:
        if prompt_type not in VALID_PROMPT_TYPES:
            raise PanelError(f"Invalid prompt_type '{prompt_type}'.")
        item.prompt_type = prompt_type
    if journey_stage is not None:
        if journey_stage not in VALID_JOURNEY_STAGES:
            raise PanelError(f"Invalid journey_stage '{journey_stage}'.")
        item.journey_stage = journey_stage
    if intent is not None:
        item.intent = intent.strip()
    if tags is not None:
        item.tags = [t.strip() for t in tags if t.strip()]

    item.is_edited = True
    db.flush()
    return item


def freeze_panel(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    panel_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
) -> PromptPanel:
    panel, items = get_panel_with_items(db, tenant_id=tenant_id, panel_id=panel_id)
    if panel.status == "frozen":
        return panel
    if panel.status != "draft":
        raise FrozenPanelError(f"Cannot freeze panel in status '{panel.status}'.")
    if len(items) != 20:
        raise PanelError(f"Panel must contain exactly 20 prompts before freezing (found {len(items)}).")

    panel.status = "frozen"
    panel.frozen_at = datetime.now(UTC)
    panel.frozen_by_user_id = actor_user_id
    db.flush()
    return panel


def create_new_panel_version(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    panel_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    settings: Settings | None = None,
    gemini_connector: AIProviderConnector | None = None,
) -> PromptPanel:
    """Generate a fresh draft version from current business context and GSC data."""
    old_panel, _ = get_panel_with_items(db, tenant_id=tenant_id, panel_id=panel_id)
    business = db.scalar(
        select(Business).where(
            Business.tenant_id == tenant_id,
            Business.id == old_panel.business_id,
        )
    )
    if business is None:
        raise PanelError("Business not found.")
    new_panel = create_prompt_panel_for_business(
        db,
        tenant_id=tenant_id,
        business=business,
        actor_user_id=actor_user_id,
        reporting_period=old_panel.reporting_period,
        panel_name=f"{old_panel.panel_name.split(' (v')[0]} (v{old_panel.panel_version + 1})",
        settings=settings,
        gemini_connector=gemini_connector,
    )
    new_panel.panel_name = (
        f"{old_panel.panel_name.split(' (v')[0]} (v{new_panel.panel_version})"
    )
    new_panel.parent_panel_id = old_panel.id
    db.flush()
    return new_panel


def reject_panel(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    panel_id: uuid.UUID,
) -> PromptPanel:
    panel, _ = get_panel_with_items(db, tenant_id=tenant_id, panel_id=panel_id)
    if panel.status != "draft":
        raise FrozenPanelError(f"Panel v{panel.panel_version} is '{panel.status}' and cannot be rejected.")
    panel.status = "rejected"
    db.flush()
    return panel
