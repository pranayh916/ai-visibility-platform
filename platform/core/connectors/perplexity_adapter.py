"""Perplexity connector adapter with search citation capture (P0-08)."""

from __future__ import annotations

from typing import Any

import httpx

from core.connectors.base import (
    AIProviderConnector,
    Citation,
    InvalidProviderResponseError,
    ProviderHTTPError,
    ProviderRequest,
    ProviderResponse,
    ProviderTimeoutError,
    RateLimitError,
    TokenUsage,
)


class PerplexityConnector(AIProviderConnector):
    provider_name = "perplexity"
    endpoint_url = "https://api.perplexity.ai/chat/completions"

    def __init__(
        self,
        *,
        api_key: str,
        default_model: str,
        timeout_seconds: float,
        pricing_catalog: Any,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            default_model=default_model,
            timeout_seconds=timeout_seconds,
            pricing_catalog=pricing_catalog,
        )
        self._transport = transport

    def query(self, request: ProviderRequest) -> ProviderResponse:
        key = self._require_key()
        model = request.model or self.default_model
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if not request.web_search_enabled:
            body["disable_search"] = True

        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self._transport) as client:
                resp = client.post(
                    self.endpoint_url,
                    headers={
                        "Authorization": f"Bearer {key}",
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f"Perplexity request timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ProviderHTTPError(f"Perplexity network error: {exc}") from exc

        if resp.status_code == 429:
            raise RateLimitError("Perplexity rate limit exceeded (HTTP 429).")
        if resp.status_code >= 400:
            raise ProviderHTTPError(f"Perplexity returned HTTP {resp.status_code}.")

        try:
            payload = resp.json()
            choices = payload.get("choices", [])
            if not choices:
                raise InvalidProviderResponseError("Perplexity response contained no choices.")
            answer_text = str(choices[0].get("message", {}).get("content", "")).strip()
            if not answer_text:
                raise InvalidProviderResponseError("Perplexity response contained empty content.")

            citations = [Citation(url=str(u)) for u in payload.get("citations", []) if u]
            usage_raw = payload.get("usage", {})
            usage = TokenUsage(
                input_tokens=usage_raw.get("prompt_tokens"),
                output_tokens=usage_raw.get("completion_tokens"),
                total_tokens=usage_raw.get("total_tokens"),
            )
            cost = self.pricing_catalog.estimate_cost(
                provider=self.provider_name,
                model=model,
                usage=usage,
                web_search_enabled=request.web_search_enabled,
            )
            return ProviderResponse(
                provider=self.provider_name,
                model=model,
                prompt=request.prompt,
                answer_text=answer_text,
                citations=citations,
                web_search_enabled=request.web_search_enabled,
                usage=usage,
                cost=cost,
                config_snapshot={"web_search_enabled": request.web_search_enabled, "model": model},
                raw_payload=payload,
            )
        except InvalidProviderResponseError:
            raise
        except Exception as exc:
            raise InvalidProviderResponseError(
                f"Failed to parse Perplexity response: {exc}"
            ) from exc
