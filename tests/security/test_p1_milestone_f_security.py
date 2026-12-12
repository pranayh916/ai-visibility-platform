"""Milestone F (F2) comprehensive security, RBAC, isolation, and SSRF regression tests."""

from __future__ import annotations

import io
import logging
import uuid
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from core.audits.models import ShareLink
from core.config import get_settings
from core.evidence.storage import StorageAccessDeniedError, create_object_storage
from core.identity.models import Membership
from core.identity.service import upsert_user_from_identity


def _login(client: TestClient, email: str) -> str:
    resp = client.get(
        "/api/auth/callback",
        params={"code": f"sec-{email}", "dev_email": email, "dev_name": "Sec Tester"},
    )
    assert resp.status_code == 200
    return str(resp.json()["user"]["id"])


def test_f2_unauthenticated_access_blocked_on_all_protected_v1_endpoints(client: TestClient) -> None:
    fake_id = str(uuid.uuid4())
    protected_calls = [
        ("GET", "/v1/integrations/gsc/connections"),
        ("POST", "/v1/integrations/gsc/connect"),
        ("POST", "/v1/labels/classify"),
        ("POST", "/v1/ai-clicks/import"),
        ("POST", f"/v1/businesses/{fake_id}/prompt-panels"),
        ("POST", "/v1/audits"),
        ("GET", f"/v1/audits/{fake_id}"),
        ("POST", "/v1/probe-schedules"),
        ("POST", f"/v1/audits/{fake_id}/extract-claims"),
        ("GET", "/v1/claims"),
        ("POST", "/v1/calibration/datasets/load-sample"),
        ("POST", "/v1/technical-audits"),
        ("GET", "/v1/findings"),
        ("POST", "/v1/share-of-answers"),
        ("POST", "/v1/scorecards"),
        ("POST", "/v1/share-links"),
        ("GET", "/v1/costs"),
    ]
    for method, path in protected_calls:
        resp = client.request(method, path)
        assert resp.status_code == 401, f"{method} {path} returned {resp.status_code}, expected 401"


def test_f2_rbac_viewer_blocked_from_all_phase1_write_endpoints(
    client: TestClient, db_session
) -> None:
    # Owner creates tenant + business + panel + scorecard
    _login(client, "f2-owner@example.com")
    t_id = client.post("/api/tenants", json={"name": "F2 RBAC Tenant"}).json()["id"]
    h_owner = {"X-Tenant-ID": t_id}
    b_id = client.post(
        "/api/businesses",
        headers=h_owner,
        json={"name": "F2 HVAC", "trade_category": "hvac", "services": ["Furnace Repair"]},
    ).json()["id"]
    p_id = client.post(
        f"/v1/businesses/{b_id}/prompt-panels",
        headers=h_owner,
        json={"reporting_period": "2026-12"},
    ).json()["id"]
    sc_id = client.post(
        "/v1/scorecards",
        headers=h_owner,
        json={"business_id": b_id},
    ).json()["id"]

    # Add a viewer user directly to tenant
    viewer = upsert_user_from_identity(
        db_session, oidc_subject="f2-viewer-sub", email="f2-viewer@example.com", full_name="Viewer"
    )
    db_session.add(Membership(tenant_id=UUID(t_id), user_id=viewer.id, role_name="viewer"))
    db_session.commit()

    # Log in as viewer
    _login(client, "f2-viewer@example.com")
    h_viewer = {"X-Tenant-ID": t_id}

    forbidden_writes = [
        ("POST", "/v1/integrations/gsc/connect", {"business_id": b_id, "mode": "mock"}),
        ("POST", "/v1/labels/classify", {"business_id": b_id, "queries": ["furnace repair"]}),
        (
            "POST",
            "/v1/ai-clicks/import",
            {
                "business_id": b_id,
                "filename": "x.csv",
                "csv_content": "query_group,ai_clicks\nhvac,1\n",
                "import_version": "v1",
                "column_mapping": {"query_group": "query_group", "ai_clicks": "ai_clicks"},
            },
        ),
        ("POST", f"/v1/businesses/{b_id}/prompt-panels", {"reporting_period": "2027-01"}),
        ("POST", f"/v1/prompt-panels/{p_id}/freeze", None),
        (
            "POST",
            "/v1/audits",
            {"business_id": b_id, "panel_id": p_id, "providers": ["gemini"], "execution_mode": "mock"},
        ),
        (
            "POST",
            "/v1/probe-schedules",
            {
                "business_id": b_id,
                "panel_id": p_id,
                "name": "Viewer Sched",
                "providers": ["gemini"],
                "frequency": "daily",
                "execution_mode": "mock",
            },
        ),
        ("POST", "/v1/calibration/datasets/load-sample", None),
        ("POST", "/v1/technical-audits", {"business_id": b_id, "website_url": "https://example.com"}),
        ("POST", "/v1/share-of-answers", {"business_id": b_id}),
        ("POST", "/v1/scorecards", {"business_id": b_id}),
        ("POST", "/v1/share-links", {"scorecard_id": sc_id, "expires_in_hours": 24}),
    ]
    for method, path, body in forbidden_writes:
        resp = client.request(method, path, headers=h_viewer, json=body)
        assert resp.status_code == 403, f"Viewer {method} {path} returned {resp.status_code}"

    # Viewer CAN read scorecards and costs
    assert client.get("/v1/scorecards", headers=h_viewer).status_code == 200
    assert client.get("/v1/costs", headers=h_viewer).status_code == 200


def test_f2_ssrf_share_token_hygiene_and_evidence_storage_isolation(
    client: TestClient, db_session
) -> None:
    log_buf = io.StringIO()
    handler = logging.StreamHandler(log_buf)
    logging.getLogger().addHandler(handler)

    _login(client, "f2-sec@example.com")
    t1 = client.post("/api/tenants", json={"name": "F2 Sec Tenant 1"}).json()["id"]
    h1 = {"X-Tenant-ID": t1}
    b1 = client.post(
        "/api/businesses",
        headers=h1,
        json={"name": "F2 Sec HVAC", "trade_category": "hvac"},
    ).json()["id"]

    # SSRF blocklist
    for unsafe_url in (
        "http://127.0.0.1:8000/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/",
        "file:///etc/passwd",
    ):
        resp = client.post(
            "/v1/technical-audits",
            headers=h1,
            json={"business_id": b1, "website_url": unsafe_url},
        )
        assert resp.status_code == 400, f"Unsafe URL {unsafe_url} was not blocked"

    # Share token never stored in plaintext and never logged
    sc_id = client.post("/v1/scorecards", headers=h1, json={"business_id": b1}).json()["id"]
    link_resp = client.post(
        "/v1/share-links",
        headers=h1,
        json={"scorecard_id": sc_id, "expires_in_hours": 24},
    ).json()
    plaintext_token = link_resp["token"]
    db_link = db_session.get(ShareLink, UUID(link_resp["id"]))
    assert db_link is not None
    assert db_link.token_hash != plaintext_token
    assert plaintext_token not in log_buf.getvalue()

    # Evidence object storage blocks cross-tenant access
    storage = create_object_storage(get_settings())
    stored = storage.put_object(tenant_id=t1, data=b'{"ok":true}', content_type="application/json")
    t2 = client.post("/api/tenants", json={"name": "F2 Sec Tenant 2"}).json()["id"]
    with pytest.raises(StorageAccessDeniedError):
        storage.get_object(tenant_id=t2, object_key=stored.object_key)
