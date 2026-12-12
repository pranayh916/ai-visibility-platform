"""Shared provider construction for audits and content generation."""

from __future__ import annotations

from core.config import Settings
from core.connectors.base import AIProviderConnector, PricingCatalog
from core.connectors.gemini_adapter import GeminiConnector
from core.connectors.openai_adapter import OpenAIConnector
from core.connectors.perplexity_adapter import PerplexityConnector


def build_provider_connector(
    provider: str, settings: Settings, pricing: PricingCatalog
) -> AIProviderConnector:
    if provider == "openai":
        return OpenAIConnector(
            api_key=settings.openai_api_key.get_secret_value(),
            default_model=settings.openai_default_model,
            timeout_seconds=settings.ai_request_timeout_seconds,
            pricing_catalog=pricing,
        )
    if provider == "gemini":
        return GeminiConnector(
            api_key=settings.gemini_api_key.get_secret_value(),
            default_model=settings.gemini_default_model,
            timeout_seconds=settings.ai_request_timeout_seconds,
            pricing_catalog=pricing,
        )
    if provider == "perplexity":
        return PerplexityConnector(
            api_key=settings.perplexity_api_key.get_secret_value(),
            default_model=settings.perplexity_default_model,
            timeout_seconds=settings.ai_request_timeout_seconds,
            pricing_catalog=pricing,
        )
    raise ValueError(f"Unsupported AI provider '{provider}'.")
