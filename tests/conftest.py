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
from core.db import Base, get_session_factory, reset_engine
from core.identity.service import ensure_seed_roles


@pytest.fixture()
def db_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Session, None, None]:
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
