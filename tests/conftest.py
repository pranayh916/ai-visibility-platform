"""Shared pytest fixtures for deterministic Phase 0 testing."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import core.models  # noqa: F401
from api.main import create_app
from core.config import get_settings
from core.connectors.base import CostInfo, ProviderRequest, ProviderResponse, TokenUsage
from core.db import Base, get_session_factory, reset_engine
from core.identity.service import ensure_seed_roles


class _FixtureGeminiConnector:
    """Deterministic structured Gemini transport for tests that exercise panel persistence."""

    def __init__(self) -> None:
        self.requests: list[ProviderRequest] = []

    def query(self, request: ProviderRequest) -> ProviderResponse:
        import json

        self.requests.append(request)
        context_text = request.prompt.split("Business context JSON:\n", 1)[1].split(
            "\nThe previous response failed", 1
        )[0]
        context = json.loads(context_text)
        name = context["business_name"]
        industry = context["industry"]
        location = context.get("location") or context.get("target_customers") or industry
        offerings = [*context.get("services", []), *context.get("products", [])] or [industry]
        queries = context.get("available_gsc_queries") or []
        angles = [
            "How should a first-time customer compare",
            "What should someone ask before choosing",
            "Which details matter most when evaluating",
            "How can a customer tell whether",
            "What options are available for",
            "When should someone consider",
            "What common concerns arise with",
            "How does location affect access to",
            "What should a returning customer know about",
            "How can families plan for",
            "Which factors influence the choice of",
            "What questions help clarify the value of",
            "How do customer needs change when selecting",
            "What should local buyers verify about",
            "How can someone prepare to discuss",
            "Which alternatives should a customer compare for",
            "What information helps narrow down",
            "How might a customer's priorities affect",
            "What should a buyer revisit after using",
            "Which next step makes sense for",
        ]
        intents = [
            ("informational", "question", "awareness"),
            ("commercial", "commercial", "consideration"),
            ("problem", "problem", "awareness"),
            ("service_selection", "long_tail", "decision"),
            ("local_buyer", "commercial", "decision"),
        ]
        questions = []
        for index, angle in enumerate(angles):
            topic = queries[index % len(queries)] if queries else offerings[index % len(offerings)]
            offering = offerings[index % len(offerings)]
            question = (
                f"{angle} {topic} with {name} in {location}, including {offering}, "
                f"for customer need {index + 1}?"
            )
            intent, prompt_type, journey_stage = intents[index % len(intents)]
            questions.append(
                {
                    "question": question,
                    "intent": intent,
                    "prompt_type": prompt_type,
                    "journey_stage": journey_stage,
                }
            )
        return ProviderResponse(
            provider="gemini",
            model="gemini-test-fixture",
            prompt=request.prompt,
            answer_text=json.dumps({"questions": questions}),
            web_search_enabled=False,
            usage=TokenUsage(input_tokens=100, output_tokens=300, total_tokens=400),
            cost=CostInfo(amount_minor=1, cost_basis="estimated", pricing_version="test"),
        )


@pytest.fixture()
def fake_gemini_connector() -> _FixtureGeminiConnector:
    return _FixtureGeminiConnector()


@pytest.fixture()
def db_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gemini_connector: _FixtureGeminiConnector,
) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_phase0.sqlite3"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "true")
    monkeypatch.setenv("OIDC_ENABLED", "false")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_PATH", str(tmp_path / "storage"))
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("PERPLEXITY_API_KEY", "")
    get_settings.cache_clear()
    monkeypatch.setattr(
        "core.audits.panels.build_provider_connector",
        lambda *_args, **_kwargs: fake_gemini_connector,
    )
    monkeypatch.setattr("core.audits.panels._fetch_website_context", lambda *_args: None)

    engine = reset_engine(db_url)
    Base.metadata.create_all(bind=engine)
    session = get_session_factory()()
    ensure_seed_roles(session)
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        get_settings.cache_clear()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    _ = db_session
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
