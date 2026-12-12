"""Recorded-fixture tests for OpenAI, Gemini, and Perplexity connectors (P0-08)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from core.connectors.base import (
    InvalidProviderResponseError,
    MissingCredentialsError,
    PricingCatalog,
    ProviderHTTPError,
    ProviderRequest,
    ProviderTimeoutError,
    RateLimitError,
)
from core.connectors.gemini_adapter import GeminiConnector
from core.connectors.openai_adapter import OpenAIConnector
from core.connectors.perplexity_adapter import PerplexityConnector

PRICING = PricingCatalog(Path("infra/configuration/provider_pricing.json"))


def _fixture_transport(fixture_file: str, status_code: int = 200) -> httpx.MockTransport:
    payload = json.loads(Path(fixture_file).read_text(encoding="utf-8"))["response_payload"]
    return httpx.MockTransport(lambda _req: httpx.Response(status_code, json=payload))


def test_openai_connector_fixture_and_cost() -> None:
    connector = OpenAIConnector(
        api_key="test-openai-key",
        default_model="gpt-4o-mini",
        timeout_seconds=10.0,
        pricing_catalog=PRICING,
        transport=_fixture_transport("fixtures/ai_responses/openai_sample.json"),
    )
    resp = connector.query(ProviderRequest(prompt="Best HVAC in Dayton, OH?", web_search_enabled=True))
    assert resp.provider == "openai"
    assert "Buckeye Comfort HVAC" in resp.answer_text
    assert len(resp.citations) == 1
    assert resp.usage.input_tokens == 120
    assert resp.cost.cost_basis == "estimated"
    assert resp.cost.amount_minor is not None and resp.cost.amount_minor > 0


def test_gemini_connector_fixture_and_cost() -> None:
    connector = GeminiConnector(
        api_key="test-gemini-key",
        default_model="gemini-3.8-flash",
        timeout_seconds=10.0,
        pricing_catalog=PRICING,
        transport=_fixture_transport("fixtures/ai_responses/gemini_sample.json"),
    )
    resp = connector.query(ProviderRequest(prompt="Best HVAC in Dayton, OH?", web_search_enabled=True))
    assert resp.provider == "gemini"
    assert resp.model == "gemini-3.8-flash"
    assert "Gem City Mechanical" in resp.answer_text
    assert len(resp.citations) == 1
    assert resp.usage.output_tokens == 52
    assert resp.cost.cost_basis == "estimated"
    assert resp.cost.amount_minor is not None and resp.cost.amount_minor > 0


def test_gemini_connector_sends_configured_model_and_structured_request() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"questions":[]}'}]}}],
                "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 3, "totalTokenCount": 5},
            },
        )

    connector = GeminiConnector(
        api_key="fixture-gemini-key",
        default_model="gemini-3.8-flash",
        timeout_seconds=10.0,
        pricing_catalog=PRICING,
        transport=httpx.MockTransport(handler),
    )
    response = connector.query(
        ProviderRequest(
            prompt="Return a JSON object.",
            response_schema={"type": "OBJECT", "properties": {"questions": {"type": "ARRAY"}}},
        )
    )

    assert response.model == "gemini-3.8-flash"
    assert requests[0].url.path.endswith("/models/gemini-3.8-flash:generateContent")
    assert requests[0].headers["x-goog-api-key"] == "fixture-gemini-key"
    assert "key=" not in str(requests[0].url)


def test_gemini_404_preserves_safe_provider_message_and_correlation(caplog) -> None:
    from core.logging import correlation_id_var

    correlation = correlation_id_var.set("corr-gemini-404")
    connector = GeminiConnector(
        api_key="fixture-gemini-key",
        default_model="retired-model",
        timeout_seconds=10.0,
        pricing_catalog=PRICING,
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(
                404,
                json={
                    "error": {
                        "code": 404,
                        "message": "models/retired-model not found; key=fixture-gemini-key",
                    }
                },
            )
        ),
    )
    try:
        with pytest.raises(ProviderHTTPError, match="unavailable for generateContent") as error:
            connector.query(ProviderRequest(prompt="Return JSON."))
    finally:
        correlation_id_var.reset(correlation)

    assert error.value.status_code == 404
    assert error.value.provider_message == "models/retired-model not found; key=[REDACTED]"
    assert "fixture-gemini-key" not in error.value.provider_message
    record = next(record for record in caplog.records if record.getMessage() == "Gemini provider request failed")
    assert record.extra_data["http_status"] == 404
    assert record.extra_data["correlation_id"] == "corr-gemini-404"
    assert "fixture-gemini-key" not in str(record.extra_data)


def test_perplexity_connector_fixture_and_cost() -> None:
    connector = PerplexityConnector(
        api_key="test-pplx-key",
        default_model="sonar",
        timeout_seconds=10.0,
        pricing_catalog=PRICING,
        transport=_fixture_transport("fixtures/ai_responses/perplexity_sample.json"),
    )
    resp = connector.query(ProviderRequest(prompt="Best HVAC in Dayton, OH?", web_search_enabled=True))
    assert resp.provider == "perplexity"
    assert "Miami Valley Heating" in resp.answer_text
    assert len(resp.citations) == 2
    assert resp.cost.cost_basis == "estimated"
    assert resp.cost.amount_minor is not None and resp.cost.amount_minor > 0


def test_connector_error_handling() -> None:
    # Missing credentials
    unconfigured = OpenAIConnector(
        api_key="",
        default_model="gpt-4o-mini",
        timeout_seconds=5.0,
        pricing_catalog=PRICING,
    )
    with pytest.raises(MissingCredentialsError):
        unconfigured.query(ProviderRequest(prompt="hello"))

    # Rate limit 429
    rate_limited = PerplexityConnector(
        api_key="test-key",
        default_model="sonar",
        timeout_seconds=5.0,
        pricing_catalog=PRICING,
        transport=httpx.MockTransport(lambda _req: httpx.Response(429, json={"error": "rate_limit"})),
    )
    with pytest.raises(RateLimitError):
        rate_limited.query(ProviderRequest(prompt="hello"))

    # Timeout
    def _raise_timeout(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    timed_out = GeminiConnector(
        api_key="test-key",
        default_model="gemini-3.8-flash",
        timeout_seconds=1.0,
        pricing_catalog=PRICING,
        transport=httpx.MockTransport(_raise_timeout),
    )
    with pytest.raises(ProviderTimeoutError):
        timed_out.query(ProviderRequest(prompt="hello"))

    # Invalid response shape
    malformed = OpenAIConnector(
        api_key="test-key",
        default_model="gpt-4o-mini",
        timeout_seconds=5.0,
        pricing_catalog=PRICING,
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={"unexpected": True})),
    )
    with pytest.raises(InvalidProviderResponseError):
        malformed.query(ProviderRequest(prompt="hello"))
