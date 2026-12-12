from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import inspect

from core.connectors.base import ProviderHTTPError
from core.db import get_session_factory


def _create_business(client: TestClient, email: str) -> tuple[str, str]:
    auth = client.get(
        "/api/auth/callback",
        params={"code": f"code-{email}", "dev_email": email, "dev_name": "Tester"},
    )
    assert auth.status_code == 200
    tenant = client.post("/api/tenants", json={"name": f"Tenant {email}"})
    assert tenant.status_code == 201
    tenant_id = tenant.json()["id"]
    business = client.post(
        "/api/businesses",
        headers={"X-Tenant-ID": tenant_id},
        json={
            "name": "Panel Test Business",
            "trade_category": "hvac",
            "description": "Residential heating and cooling repair for Dayton homeowners.",
            "city": "Dayton",
            "state": "OH",
            "services": ["Furnace repair"],
        },
    )
    assert business.status_code == 201
    assert business.json()["description"] == "Residential heating and cooling repair for Dayton homeowners."
    return tenant_id, business.json()["id"]


def test_prompt_panel_get_empty_existing_and_post_validation(client: TestClient) -> None:
    tenant_id, business_id = _create_business(client, "prompt-panels@example.com")
    headers = {"X-Tenant-ID": tenant_id}

    empty = client.get(f"/v1/businesses/{business_id}/prompt-panels", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == []

    invalid = client.post(
        f"/v1/businesses/{business_id}/prompt-panels",
        headers=headers,
        json={"reporting_period": ""},
    )
    assert invalid.status_code == 422
    assert invalid.json()["detail"][0]["loc"] == ["body", "reporting_period"]

    created = client.post(
        f"/v1/businesses/{business_id}/prompt-panels",
        headers=headers,
        json={"reporting_period": "2026-12", "panel_name": "Winter panel"},
    )
    assert created.status_code == 201
    panel = created.json()
    assert panel["generation_metadata"]["sources"] == ["business_profile"]
    assert len(panel["items"]) == 20

    existing = client.get(f"/v1/businesses/{business_id}/prompt-panels", headers=headers)
    assert existing.status_code == 200
    assert [item["id"] for item in existing.json()] == [panel["id"]]

    columns = {column["name"] for column in inspect(get_session_factory().kw["bind"]).get_columns("prompt_panels")}
    assert "generation_metadata" in columns


def test_prompt_panel_get_enforces_tenant_business_ownership(client: TestClient) -> None:
    tenant_one, business_id = _create_business(client, "panel-owner@example.com")
    tenant_two, _ = _create_business(client, "panel-outsider@example.com")

    response = client.get(
        f"/v1/businesses/{business_id}/prompt-panels",
        headers={"X-Tenant-ID": tenant_two},
    )
    assert response.status_code == 404
    assert tenant_one != tenant_two


def test_prompt_panel_cors_headers_on_success_and_validation_error(client: TestClient) -> None:
    tenant_id, business_id = _create_business(client, "panel-cors@example.com")
    headers = {"X-Tenant-ID": tenant_id, "Origin": "http://localhost:3000"}

    success = client.get(f"/v1/businesses/{business_id}/prompt-panels", headers=headers)
    assert success.status_code == 200
    assert success.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert success.headers["access-control-allow-credentials"] == "true"

    error = client.post(
        f"/v1/businesses/{business_id}/prompt-panels",
        headers=headers,
        json={"reporting_period": ""},
    )
    assert error.status_code == 422
    assert error.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_gemini_model_404_returns_actionable_error_and_correlation_id(
    client: TestClient, monkeypatch
) -> None:
    tenant_id, business_id = _create_business(client, "gemini-model-error@example.com")

    class UnavailableGemini:
        def query(self, _request):
            raise ProviderHTTPError(
                "Configured Gemini model 'retired-model' is unavailable for generateContent. "
                "Check GEMINI_DEFAULT_MODEL against the models available to this API key. "
                "Google reported: model not found.",
                status_code=404,
                provider_message="model not found",
            )

    monkeypatch.setattr(
        "core.audits.panels.build_provider_connector",
        lambda *_args, **_kwargs: UnavailableGemini(),
    )
    response = client.post(
        f"/v1/businesses/{business_id}/prompt-panels",
        headers={"X-Tenant-ID": tenant_id, "X-Correlation-ID": "corr-gemini-panel"},
        json={"reporting_period": "2026-12"},
    )

    assert response.status_code == 503
    assert "unavailable for generateContent" in response.json()["detail"]
    assert "GEMINI_DEFAULT_MODEL" in response.json()["detail"]
    assert "corr-gemini-panel" in response.json()["detail"]
    assert response.headers["x-correlation-id"] == "corr-gemini-panel"
