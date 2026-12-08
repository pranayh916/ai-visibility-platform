"""Google Gemini connector adapter with Google Search grounding support (P0-08)."""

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


class GeminiConnector(AIProviderConnector):
    provider_name = "gemini"
    base_url = "https://generativelanguage.googleapis.com/v1beta/models"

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
        url = f"{self.base_url}/{model}:generateContent"
        body: dict[str, Any] = {
            "contents": [{"parts": [{"text": request.prompt}]}],
        }
        if request.web_search_enabled:
            body["tools"] = [{"google_search": {}}]

        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self._transport) as client:
                resp = client.post(
                    url,
                    headers={
                        "x-goog-api-key": key,
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f"Gemini request timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ProviderHTTPError(f"Gemini network error: {exc}") from exc

        if resp.status_code == 429:
            raise RateLimitError("Gemini rate limit exceeded (HTTP 429).")
        if resp.status_code >= 400:
            raise ProviderHTTPError(f"Gemini returned HTTP {resp.status_code}.")

        try:
            payload = resp.json()
            candidates = payload.get("candidates", [])
            if not candidates:
                raise InvalidProviderResponseError("Gemini response contained no candidates.")
            cand = candidates[0]
            parts = cand.get("content", {}).get("parts", [])
            text_parts = [str(p["text"]) for p in parts if "text" in p]
            if not text_parts:
                raise InvalidProviderResponseError("Gemini candidate contained no text.")

            citations: list[Citation] = []
            grounding = cand.get("groundingMetadata", {})
            for chunk in grounding.get("groundingChunks", []):
                web = chunk.get("web", {})
                if web.get("uri"):
                    citations.append(Citation(url=str(web["uri"]), title=web.get("title")))

            usage_raw = payload.get("usageMetadata", {})
            usage = TokenUsage(
                input_tokens=usage_raw.get("promptTokenCount"),
                output_tokens=usage_raw.get("candidatesTokenCount"),
                total_tokens=usage_raw.get("totalTokenCount"),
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
                answer_text="\n".join(text_parts),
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
            raise InvalidProviderResponseError(f"Failed to parse Gemini response: {exc}") from exc
