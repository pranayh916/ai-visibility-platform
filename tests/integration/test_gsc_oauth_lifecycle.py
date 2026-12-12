from __future__ import annotations

import uuid
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from core.config import get_settings
from core.integrations.crypto import encrypt_credentials
from core.integrations.gsc import (
    GSC_REQUIRED_SCOPES,
    GscIntegrationError,
    build_gsc_auth_url,
    disconnect_gsc,
    exchange_gsc_code,
    verify_gsc_oauth_state,
)
from core.integrations.models import IntegrationConnection


def _setup_business(client: TestClient, email: str) -> tuple[str, str]:
    callback = client.get(
        "/api/auth/callback",
        params={"code": f"code-{email}", "dev_email": email, "dev_name": "OAuth Tester"},
    )
    assert callback.status_code == 200
    tenant = client.post("/api/tenants", json={"name": f"Tenant {email}"})
    assert tenant.status_code == 201
    tenant_id = tenant.json()["id"]
    business = client.post(
        "/api/businesses",
        headers={"X-Tenant-ID": tenant_id},
        json={
            "name": "OAuth Bakery",
            "trade_category": "bakery",
            "primary_website_url": "https://bakery.example/",
            "services": ["Custom Cakes"],
        },
    )
    assert business.status_code == 201
    return tenant_id, business.json()["id"]


def test_gsc_auth_url_has_readonly_scope_and_signed_random_state() -> None:
    settings = get_settings()
    settings.google_oauth_client_id = "oauth-client-fixture"
    settings.google_oauth_client_secret = type(settings.google_oauth_client_secret)("oauth-secret-fixture")
    tenant_id, business_id, user_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    url_one, state_one = build_gsc_auth_url(
        tenant_id=tenant_id, business_id=business_id, user_id=user_id, settings=settings
    )
    url_two, state_two = build_gsc_auth_url(
        tenant_id=tenant_id, business_id=business_id, user_id=user_id, settings=settings
    )
    params = parse_qs(urlparse(url_one).query)

    assert params["scope"] == [GSC_REQUIRED_SCOPES[0]]
    assert params["access_type"] == ["offline"]
    assert state_one != state_two
    state_data = verify_gsc_oauth_state(state_one, settings)
    assert state_data["tenant_id"] == str(tenant_id)
    assert state_data["business_id"] == str(business_id)
    assert state_data["user_id"] == str(user_id)
    assert len(state_data["nonce"]) >= 32
    with pytest.raises(GscIntegrationError, match="invalid or expired"):
        verify_gsc_oauth_state(f"{state_one}x", settings)
    with pytest.raises(GscIntegrationError, match="invalid or expired"):
        verify_gsc_oauth_state(state_one, settings, max_age_seconds=-1)


def test_callback_handles_success_cancellation_and_invalid_state(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    tenant_id, business_id = _setup_business(client, "callback-flow@example.com")
    settings = get_settings()
    settings.google_oauth_client_id = "oauth-client-fixture"
    settings.google_oauth_client_secret = type(settings.google_oauth_client_secret)("oauth-secret-fixture")
    auth = client.post(
        "/v1/integrations/gsc/connect",
        headers={"X-Tenant-ID": tenant_id},
        json={"business_id": business_id, "mode": "oauth"},
    )
    assert auth.status_code == 200
    state = parse_qs(urlparse(auth.json()["auth_url"]).query)["state"][0]

    cancelled = client.get(
        "/v1/integrations/gsc/callback",
        params={"state": state, "error": "access_denied"},
        follow_redirects=False,
    )
    assert cancelled.status_code == 303
    assert "gsc_status=cancelled" in cancelled.headers["location"]

    invalid = client.get(
        "/v1/integrations/gsc/callback",
        params={"state": "invalid-state", "code": "test-code"},
        follow_redirects=False,
    )
    assert invalid.status_code == 400

    def exchange(db, *, tenant_id, business_id, code, settings):
        assert code == "google-code-fixture"
        connection = IntegrationConnection(
            tenant_id=tenant_id,
            business_id=business_id,
            kind="gsc",
            status="connected",
            auth_mode="oauth",
            scopes=GSC_REQUIRED_SCOPES,
        )
        db.add(connection)
        db.flush()
        return connection

    monkeypatch.setattr("api.routers.v1_integrations.exchange_gsc_code", exchange)
    success = client.get(
        "/v1/integrations/gsc/callback",
        params={"state": state, "code": "google-code-fixture"},
        follow_redirects=False,
    )
    assert success.status_code == 303
    assert "gsc_status=connected" in success.headers["location"]
    assert f"business_id={business_id}" in success.headers["location"]


def test_mock_connection_disconnect_is_tenant_scoped(client: TestClient) -> None:
    tenant_id, business_id = _setup_business(client, "disconnect-owner@example.com")
    other_tenant = client.post("/api/tenants", json={"name": "Other disconnect tenant"})
    assert other_tenant.status_code == 201
    other_tenant_id = other_tenant.json()["id"]
    connected = client.post(
        "/v1/integrations/gsc/connect",
        headers={"X-Tenant-ID": tenant_id},
        json={"business_id": business_id, "mode": "mock"},
    )
    assert connected.status_code == 200
    connection = connected.json()["connection"]
    assert connection["auth_mode"] == "mock"
    assert "encrypted_credentials" not in connection

    forbidden = client.post(
        f"/v1/integrations/gsc/{connection['id']}/disconnect",
        headers={"X-Tenant-ID": other_tenant_id},
    )
    assert forbidden.status_code == 404

    disconnected = client.post(
        f"/v1/integrations/gsc/{connection['id']}/disconnect",
        headers={"X-Tenant-ID": tenant_id},
    )
    assert disconnected.status_code == 200
    assert disconnected.json()["status"] == "disconnected"


def test_token_exchange_failure_and_disconnect_revoke_without_exposing_tokens(db_session) -> None:
    from core.entities.service import create_business
    from core.identity.service import create_tenant, upsert_user_from_identity

    settings = get_settings()
    settings.google_oauth_client_id = "oauth-client-fixture"
    settings.google_oauth_client_secret = type(settings.google_oauth_client_secret)("oauth-secret-fixture")
    user = upsert_user_from_identity(
        db_session, oidc_subject="oauth-lifecycle", email="oauth-lifecycle@example.com", full_name="Test"
    )
    tenant = create_tenant(db_session, name="OAuth Lifecycle Tenant", owner=user)
    business = create_business(
        db_session,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        name="OAuth Lifecycle Bakery",
        trade_category="bakery",
        primary_website_url="https://lifecycle.example/",
    )
    fail_transport = httpx.MockTransport(lambda _request: httpx.Response(400, json={"error": "invalid_grant"}))
    with httpx.Client(transport=fail_transport) as failing_client:
        with pytest.raises(GscIntegrationError, match="HTTP 400"):
            exchange_gsc_code(
                db_session,
                tenant_id=tenant.id,
                business_id=business.id,
                code="expired-code",
                settings=settings,
                http_client=failing_client,
            )

    connection = db_session.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == tenant.id,
            IntegrationConnection.business_id == business.id,
            IntegrationConnection.kind == "gsc",
        )
    )
    assert connection is not None
    connection.status = "connected"
    connection.auth_mode = "oauth"
    connection.encrypted_credentials = encrypt_credentials(
        {"access_token": "private-access", "refresh_token": "private-refresh"}, settings
    )
    connection.scopes = GSC_REQUIRED_SCOPES
    db_session.flush()
    revoked = []

    def revoke(request: httpx.Request) -> httpx.Response:
        revoked.append(request.content.decode())
        return httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(revoke)) as revoke_client:
        result = disconnect_gsc(db_session, conn=connection, settings=settings, http_client=revoke_client)

    assert revoked and "private-refresh" in revoked[0]
    assert result.status == "disconnected"
    assert result.encrypted_credentials is None
    assert "private-access" not in str(result.__dict__)
