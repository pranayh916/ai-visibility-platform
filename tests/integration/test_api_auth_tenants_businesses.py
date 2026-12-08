"""API integration tests for auth, tenant switching, RBAC, businesses, idempotency, and integrations."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.identity.models import Membership
from core.identity.rbac import RoleName
from core.identity.service import upsert_user_from_identity


def _login(client: TestClient, email: str, name: str) -> dict:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    return resp.json()


def test_health_and_auth_and_business_crud_with_idempotency(client: TestClient) -> None:
    assert client.get("/health").status_code == 200

    # Unauthenticated access is rejected
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/businesses").status_code == 401

    login_info = client.get("/api/auth/login")
    assert login_info.status_code == 200
    assert login_info.json()["auth_mode"] == "local_dev_adapter"

    me = _login(client, "alice@dayton.example", "Alice Owner")
    tenant_id = me["tenants"][0]["id"]
    headers = {"X-Tenant-ID": tenant_id, "Idempotency-Key": "create-biz-1"}

    # Create business with idempotency key
    r1 = client.post(
        "/api/businesses",
        headers=headers,
        json={
            "name": "Dayton Comfort HVAC",
            "trade_category": "hvac",
            "primary_website_url": "https://daytoncomfort.example",
            "city": "Dayton",
            "state": "OH",
        },
    )
    assert r1.status_code == 201
    biz = r1.json()

    # Duplicate request with same Idempotency-Key returns same record without 409
    r2 = client.post(
        "/api/businesses",
        headers=headers,
        json={
            "name": "Dayton Comfort HVAC",
            "trade_category": "hvac",
            "primary_website_url": "https://daytoncomfort.example",
            "city": "Dayton",
            "state": "OH",
        },
    )
    assert r2.status_code == 201
    assert r2.json()["id"] == biz["id"]

    # Patch business
    patch = client.patch(
        f"/api/businesses/{biz['id']}",
        headers={"X-Tenant-ID": tenant_id},
        json={"primary_website_url": "https://updated-dayton.example"},
    )
    assert patch.status_code == 200
    assert patch.json()["primary_website_url"] == "https://updated-dayton.example"

    # Integration status reports truthfully (AI providers not_configured when keys unset)
    int_resp = client.get("/api/integrations/status", headers={"X-Tenant-ID": tenant_id})
    assert int_resp.status_code == 200
    items = {i["name"]: i for i in int_resp.json()["items"]}
    assert items["PostgreSQL"]["status"] == "connected"
    assert items["OpenAI"]["status"] == "not_configured"


def test_cross_tenant_isolation_and_viewer_rbac(
    client: TestClient, db_session: Session
) -> None:
    # Tenant A created by Alice
    alice_me = _login(client, "alice-iso@dayton.example", "Alice Iso")
    tenant_a = alice_me["tenants"][0]["id"]
    created = client.post(
        "/api/businesses",
        headers={"X-Tenant-ID": tenant_a},
        json={"name": "Tenant A Secret Plumbing", "trade_category": "plumbing"},
    )
    assert created.status_code == 201
    biz_a_id = created.json()["id"]

    # Bob signs in (gets Tenant B)
    bob_me = _login(client, "bob-iso@dayton.example", "Bob Iso")
    tenant_b = bob_me["tenants"][0]["id"]

    # Bob cannot access Tenant A at all (403)
    assert client.get("/api/businesses", headers={"X-Tenant-ID": tenant_a}).status_code == 403
    assert client.get(f"/api/tenants/{tenant_a}").status_code == 403

    # Bob in Tenant B cannot read Tenant A's business by ID (404)
    assert (
        client.get(f"/api/businesses/{biz_a_id}", headers={"X-Tenant-ID": tenant_b}).status_code
        == 404
    )

    # Add Bob as VIEWER to Tenant A: can read, CANNOT write (403)
    bob_user = upsert_user_from_identity(
        db_session,
        oidc_subject="dev-local:bob-iso@dayton.example",
        email="bob-iso@dayton.example",
        full_name="Bob Iso",
    )
    import uuid

    db_session.add(
        Membership(
            tenant_id=uuid.UUID(tenant_a),
            user_id=bob_user.id,
            role_name=RoleName.VIEWER.value,
            status="active",
        )
    )
    db_session.commit()

    read_resp = client.get("/api/businesses", headers={"X-Tenant-ID": tenant_a})
    assert read_resp.status_code == 200
    assert len(read_resp.json()) == 1

    write_resp = client.post(
        "/api/businesses",
        headers={"X-Tenant-ID": tenant_a},
        json={"name": "Viewer Should Fail", "trade_category": "hvac"},
    )
    assert write_resp.status_code == 403
