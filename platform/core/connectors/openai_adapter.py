"""OpenAI connector adapter with web search config and deterministic transport injection (P0-08)."""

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


class OpenAIConnector(AIProviderConnector):
    provider_name = "openai"
    endpoint_url = "https://api.openai.com/v1/responses"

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
            "input": request.prompt,
        }
        if request.web_search_enabled:
            body["tools"] = [{"type": "web_search_preview"}]
        if request.max_output_tokens is not None:
            body["max_output_tokens"] = request.max_output_tokens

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
            raise ProviderTimeoutError(f"OpenAI request timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ProviderHTTPError(f"OpenAI network error: {exc}") from exc

        if resp.status_code == 429:
            raise RateLimitError("OpenAI rate limit exceeded (HTTP 429).")
        if resp.status_code >= 400:
            raise ProviderHTTPError(f"OpenAI returned HTTP {resp.status_code}.")

        try:
            payload = resp.json()
            answer_parts: list[str] = []
            citations: list[Citation] = []
            for item in payload.get("output", []):
                for content in item.get("content", []):
                    if content.get("type") in {"output_text", "text"} and content.get("text"):
                        answer_parts.append(str(content["text"]))
                    for ann in content.get("annotations", []):
                        if ann.get("type") == "url_citation" and ann.get("url"):
                            citations.append(Citation(url=str(ann["url"]), title=ann.get("title")))
            if not answer_parts and isinstance(payload.get("output_text"), str):
                answer_parts.append(payload["output_text"])
            if not answer_parts:
                raise InvalidProviderResponseError("OpenAI response contained no answer text.")

            usage_raw = payload.get("usage", {})
            usage = TokenUsage(
                input_tokens=usage_raw.get("input_tokens"),
                output_tokens=usage_raw.get("output_tokens"),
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
                answer_text="\n".join(answer_parts),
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
            raise InvalidProviderResponseError(f"Failed to parse OpenAI response: {exc}") from exc
