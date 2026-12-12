from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

from core.audits.panels import (
    PanelGenerationError,
    _fetch_website_context,
    _generate_dynamic_prompts,
)
from core.config import Settings
from core.connectors.base import (
    CostInfo,
    PricingCatalog,
    ProviderHTTPError,
    ProviderRequest,
    ProviderResponse,
    ProviderTimeoutError,
    RateLimitError,
    TokenUsage,
)
from core.connectors.factory import build_provider_connector
from core.connectors.gemini_adapter import GeminiConnector
from core.entities.context import BusinessContext


def _context() -> BusinessContext:
    return BusinessContext(
        business_id="11111111-1111-4111-8111-111111111111",
        tenant_id="22222222-2222-4222-8222-222222222222",
        name="Theobroma Pune",
        trade_category="bakery",
        description="Artisan bakery known for brownies and celebration cakes.",
        primary_website_url="https://theobroma.example/",
        city="Pune",
        state="Maharashtra",
        products=["Brownies"],
        services=["Custom Cakes"],
        target_audience="local families",
        location_display="Pune, Maharashtra",
    )


class _SequenceConnector:
    provider_name = "gemini"

    def __init__(self, responses: list[str | Exception]) -> None:
        self.responses = responses
        self.requests = []

    def query(self, request):
        self.requests.append(request)
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return ProviderResponse(
            provider="gemini",
            model="gemini-test",
            prompt=request.prompt,
            answer_text=result,
            usage=TokenUsage(input_tokens=25, output_tokens=50, total_tokens=75),
            cost=CostInfo(amount_minor=3, cost_basis="estimated", pricing_version="fixture"),
        )


def _question_set(*, duplicate: bool = False, wrong_intent: bool = False) -> str:
    types = [
        ("informational", "question", "awareness"),
        ("commercial", "commercial", "consideration"),
        ("problem", "problem", "awareness"),
        ("service_selection", "long_tail", "decision"),
        ("local_buyer", "commercial", "decision"),
    ]
    questions = []
    for index in range(20):
        intent, prompt_type, stage = types[index % len(types)]
        text = f"How should Theobroma Pune customers compare Custom Cakes in Pune for need {index}?"
        if duplicate and index == 19:
            text = questions[0]["question"]
        if wrong_intent and index == 2:
            intent = "commercial"
        questions.append(
            {"question": text, "intent": intent, "prompt_type": prompt_type, "journey_stage": stage}
        )
    return json.dumps({"questions": questions})


def test_generation_calls_gemini_with_business_and_real_gsc_context(fake_gemini_connector, monkeypatch) -> None:
    monkeypatch.setattr(
        "core.audits.panels._fetch_website_context",
        lambda *_args: "Theobroma Pune bakes custom desserts and brownies for local families.",
    )
    settings = Settings(gemini_api_key="fixture-key", gemini_default_model="gemini-test")
    specs, metadata = _generate_dynamic_prompts(
        _context(),
        ["custom cake delivery Pune", "brownies near me"],
        "oauth",
        settings=settings,
        connector=fake_gemini_connector,
    )

    assert len(fake_gemini_connector.requests) == 1
    request = fake_gemini_connector.requests[0]
    assert request.response_schema is not None
    assert "Theobroma Pune" in request.prompt
    assert "Artisan bakery known for brownies and celebration cakes" in request.prompt
    assert "Custom Cakes" in request.prompt
    assert "local families" in request.prompt
    assert "custom cake delivery Pune" in request.prompt
    assert "bakes custom desserts" in request.prompt
    assert len(specs) == 20
    assert metadata["generator"] == "gemini"
    assert metadata["gsc_mode"] == "oauth"
    assert metadata["token_usage"]["total_tokens"] == 400
    assert metadata["estimated_cost"]["amount_minor"] == 1
    assert metadata["website_context_available"] is True
    assert "website_content" in metadata["sources"]


def test_invalid_json_is_retried_once_and_duplicate_questions_are_rejected() -> None:
    settings = Settings(gemini_api_key="fixture-key")
    connector = _SequenceConnector(["not json", _question_set()])
    specs, metadata = _generate_dynamic_prompts(_context(), [], None, settings=settings, connector=connector)
    assert len(specs) == 20
    assert metadata["retry_count"] == 1
    assert len(connector.requests) == 2

    duplicate_connector = _SequenceConnector([_question_set(duplicate=True), _question_set(duplicate=True)])
    with pytest.raises(PanelGenerationError, match="invalid prompt set"):
        _generate_dynamic_prompts(_context(), [], None, settings=settings, connector=duplicate_connector)


def test_invalid_intent_mapping_and_provider_failures_are_controlled() -> None:
    settings = Settings(gemini_api_key="fixture-key")
    invalid = _SequenceConnector([_question_set(wrong_intent=True), _question_set(wrong_intent=True)])
    with pytest.raises(PanelGenerationError, match="invalid prompt set"):
        _generate_dynamic_prompts(_context(), [], None, settings=settings, connector=invalid)

    with pytest.raises(PanelGenerationError, match="rate limit") as limited:
        _generate_dynamic_prompts(
            _context(), [], None, settings=settings, connector=_SequenceConnector([RateLimitError("429")])
        )
    assert limited.value.status_code == 429

    with pytest.raises(PanelGenerationError, match="timed out") as timed_out:
        _generate_dynamic_prompts(
            _context(), [], None, settings=settings, connector=_SequenceConnector([ProviderTimeoutError("timeout")])
        )
    assert timed_out.value.status_code == 504

    with pytest.raises(PanelGenerationError, match="401"):
        _generate_dynamic_prompts(
            _context(), [], None, settings=settings, connector=_SequenceConnector([ProviderHTTPError("401 unauthorized")])
        )


def test_missing_key_has_configuration_error() -> None:
    settings = Settings(gemini_api_key="")
    connector = build_provider_connector("gemini", settings, pricing=PricingCatalog(settings.pricing_config_file))
    with pytest.raises(PanelGenerationError, match="Set GEMINI_API_KEY") as missing:
        _generate_dynamic_prompts(_context(), [], None, settings=settings, connector=connector)
    assert missing.value.status_code == 503


def test_website_context_reuses_safe_fetcher_and_excludes_scripts(monkeypatch) -> None:
    calls = []

    class FakeFetcher:
        def __init__(self, **_kwargs) -> None:
            pass

        def fetch(self, url: str, *, respect_robots: bool):
            calls.append((url, respect_robots))
            return SimpleNamespace(
                status_code=200,
                body=b"<html><body><h1>Custom Cakes</h1><script>secret()</script>Fresh brownies</body></html>",
            )

    monkeypatch.setattr("core.audits.panels.SecureWebsiteFetcher", FakeFetcher)
    content = _fetch_website_context(_context(), Settings())
    assert content == "Custom Cakes Fresh brownies"
    assert calls == [("https://theobroma.example/", True)]


@pytest.mark.parametrize(
    ("provider_status", "error_type", "message"),
    [
        (401, ProviderHTTPError, "credentials"),
        (429, RateLimitError, "rate limit"),
        (503, ProviderHTTPError, "temporarily unavailable"),
    ],
)
def test_gemini_connector_reports_provider_statuses(provider_status, error_type, message) -> None:
    connector = GeminiConnector(
        api_key="fixture-key",
        default_model="gemini-test",
        timeout_seconds=1,
        pricing_catalog=PricingCatalog("missing-pricing.json"),
        transport=httpx.MockTransport(lambda _request: httpx.Response(provider_status)),
    )
    with pytest.raises(error_type, match=message):
        connector.query(ProviderRequest(prompt="return JSON", response_schema={"type": "OBJECT"}))
