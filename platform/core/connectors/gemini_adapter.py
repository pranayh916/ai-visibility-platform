"""Google Gemini connector adapter with Google Search grounding support (P0-08)."""

from __future__ import annotations

import logging
import re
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
from core.logging import correlation_id_var

logger = logging.getLogger(__name__)


def _safe_error_message(response: httpx.Response, api_key: str) -> str:
    try:
        payload = response.json()
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        message = error.get("message", "") if isinstance(error, dict) else ""
    except (ValueError, TypeError):
        message = ""
    if not isinstance(message, str) or not message.strip():
        message = "Google did not provide an error message."
    if api_key:
        message = message.replace(api_key, "[REDACTED]")
    message = re.sub(
        r"(?i)(x-goog-api-key|api[_ -]?key|authorization|bearer)\s*[:=]\s*[^\s,;]+",
        r"\1=[REDACTED]",
        message,
    )
    return message.strip()[:500]


def _log_provider_error(*, model: str, status_code: int | None, message: str) -> None:
    correlation_id = correlation_id_var.get()
    logger.warning(
        "Gemini provider request failed",
        extra={
            "event_type": "ai_provider.error",
            "extra_data": {
                "provider": "gemini",
                "model": model,
                "http_status": status_code,
                "safe_provider_message": message,
                "correlation_id": correlation_id,
            },
        },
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
        generation_config: dict[str, Any] = {}
        if request.response_schema is not None:
            generation_config["responseMimeType"] = "application/json"
        if request.temperature is not None:
            generation_config["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            generation_config["maxOutputTokens"] = request.max_output_tokens
        if request.response_schema is not None:
            generation_config["responseSchema"] = request.response_schema
        if generation_config:
            body["generationConfig"] = generation_config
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
            _log_provider_error(model=model, status_code=None, message="Gemini request timed out.")
            raise ProviderTimeoutError("Gemini request timed out.") from exc
        except httpx.HTTPError as exc:
            _log_provider_error(model=model, status_code=None, message="Gemini network request failed.")
            raise ProviderHTTPError("Gemini network request failed.") from exc

        if resp.status_code >= 400:
            safe_message = _safe_error_message(resp, key)
            _log_provider_error(model=model, status_code=resp.status_code, message=safe_message)
        if resp.status_code == 429:
            raise RateLimitError(f"Gemini rate limit exceeded (HTTP 429): {safe_message}")
        if resp.status_code == 401:
            raise ProviderHTTPError(
                f"Gemini API credentials were rejected (HTTP 401): {safe_message}",
                status_code=resp.status_code,
                provider_message=safe_message,
            )
        if resp.status_code == 403:
            raise ProviderHTTPError(
                f"Gemini denied this request (HTTP 403): {safe_message}",
                status_code=resp.status_code,
                provider_message=safe_message,
            )
        if resp.status_code == 404:
            raise ProviderHTTPError(
                f"Configured Gemini model '{model}' is unavailable for generateContent. "
                "Check GEMINI_DEFAULT_MODEL against the models available to this API key. "
                f"Google reported: {safe_message}",
                status_code=resp.status_code,
                provider_message=safe_message,
            )
        if resp.status_code == 503:
            raise ProviderHTTPError(
                f"Gemini is temporarily unavailable (HTTP 503). Please retry shortly. {safe_message}",
                status_code=resp.status_code,
                provider_message=safe_message,
            )
        if resp.status_code >= 400:
            raise ProviderHTTPError(
                f"Gemini returned HTTP {resp.status_code}: {safe_message}",
                status_code=resp.status_code,
                provider_message=safe_message,
            )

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
