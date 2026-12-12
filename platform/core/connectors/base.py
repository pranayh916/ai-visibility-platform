"""Common AI provider connector interface, error hierarchy, and configurable pricing (P0-08)."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


class ProviderError(Exception):
    """Base error for AI provider adapters."""


class MissingCredentialsError(ProviderError):
    """Raised when a provider API key is not configured."""


class RateLimitError(ProviderError):
    """Raised when a provider returns HTTP 429."""


class ProviderTimeoutError(ProviderError):
    """Raised on network/read timeouts."""


class ProviderHTTPError(ProviderError):
    """Raised on non-2xx provider HTTP responses."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        provider_message: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.provider_message = provider_message


class InvalidProviderResponseError(ProviderError):
    """Raised when provider JSON cannot be parsed into expected structure."""


class Citation(BaseModel):
    url: str
    title: str | None = None


class TokenUsage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class CostInfo(BaseModel):
    """Integer minor units (micro-USD) + ISO currency + explicit cost_basis."""

    amount_minor: int | None = None
    currency_code: str = "USD"
    cost_basis: Literal["actual", "estimated", "unavailable"] = "unavailable"
    pricing_version: str | None = None


class ProviderRequest(BaseModel):
    prompt: str
    model: str | None = None
    web_search_enabled: bool = True
    temperature: float | None = None
    max_output_tokens: int | None = None
    response_schema: dict[str, Any] | None = None


class ProviderResponse(BaseModel):
    provider: str
    model: str
    prompt: str
    answer_text: str
    citations: list[Citation] = Field(default_factory=list)
    web_search_enabled: bool = True
    usage: TokenUsage = Field(default_factory=TokenUsage)
    cost: CostInfo = Field(default_factory=CostInfo)
    status: Literal["succeeded", "failed"] = "succeeded"
    error_message: str | None = None
    requested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    config_snapshot: dict[str, Any] = Field(default_factory=dict)
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class PricingCatalog:
    """Loads provider pricing from JSON configuration (never hardcoded in business logic)."""

    def __init__(self, config_path: Path | str) -> None:
        self.config_path = Path(config_path)
        self._data: dict[str, Any] = {}
        if self.config_path.exists():
            self._data = json.loads(self.config_path.read_text(encoding="utf-8"))

    @property
    def version(self) -> str | None:
        val = self._data.get("version")
        return str(val) if val is not None else None

    @property
    def currency(self) -> str:
        return str(self._data.get("currency", "USD"))

    def estimate_cost(
        self,
        *,
        provider: str,
        model: str,
        usage: TokenUsage,
        web_search_enabled: bool,
    ) -> CostInfo:
        provider_map = self._data.get("providers", {}).get(provider, {})
        model_pricing = provider_map.get(model)
        if not model_pricing or usage.input_tokens is None or usage.output_tokens is None:
            return CostInfo(
                amount_minor=None,
                currency_code=self.currency,
                cost_basis="unavailable",
                pricing_version=self.version,
            )

        in_rate = int(model_pricing["input_per_1m_tokens_minor"])
        out_rate = int(model_pricing["output_per_1m_tokens_minor"])
        search_minor = int(model_pricing.get("web_search_per_call_minor", 0)) if web_search_enabled else 0

        # Integer arithmetic in micro-USD: (tokens * minor_per_1m) // 1_000_000
        input_cost = (usage.input_tokens * in_rate) // 1_000_000
        output_cost = (usage.output_tokens * out_rate) // 1_000_000
        total_minor = input_cost + output_cost + search_minor
        return CostInfo(
            amount_minor=total_minor,
            currency_code=self.currency,
            cost_basis="estimated",
            pricing_version=self.version,
        )


class AIProviderConnector(ABC):
    provider_name: str

    def __init__(
        self,
        *,
        api_key: str,
        default_model: str,
        timeout_seconds: float,
        pricing_catalog: PricingCatalog,
    ) -> None:
        self.api_key = api_key.strip()
        self.default_model = default_model
        self.timeout_seconds = timeout_seconds
        self.pricing_catalog = pricing_catalog

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _require_key(self) -> str:
        if not self.api_key:
            raise MissingCredentialsError(
                f"{self.provider_name} API key is not configured. Set the provider environment variable."
            )
        return self.api_key

    @abstractmethod
    def query(self, request: ProviderRequest) -> ProviderResponse: ...
