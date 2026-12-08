"""Integration tests for Phase 1 Milestone A APIs (P1-01, P1-02, P1-03)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from core.config import get_settings
from core.integrations.crypto import decrypt_credentials, encrypt_credentials
from core.integrations.gsc import exchange_gsc_code, sync_gsc_90_days


def _login_and_create_business(
    client: TestClient, *, email: str, tenant_name: str, biz_name: str
) -> tuple[str, str]:
    cb = client.get(
        "/api/auth/callback",
        params={"code": f"code-{email}", "dev_email": email, "dev_name": "Tester"},
    )
    assert cb.status_code == 200
    t_resp = client.post("/api/tenants", json={"name": tenant_name})
    assert t_resp.status_code == 201
    tenant_id = t_resp.json()["id"]

    b_resp = client.post(
        "/api/businesses",
        headers={"X-Tenant-ID": tenant_id},
        json={"name": biz_name, "trade_category": "hvac", "city": "Dayton", "state": "OH"},
    )
    assert b_resp.status_code == 201
    return tenant_id, b_resp.json()["id"]


def test_p1_01_gsc_mock_connect_sync_and_totals_match(client: TestClient) -> None:
    tenant_id, biz_id = _login_and_create_business(
        client, email="gsc@example.com", tenant_name="GSC Tenant", biz_name="Dayton HVAC"
    )
    headers = {"X-Tenant-ID": tenant_id}

    conn_resp = client.post(
        "/v1/integrations/gsc/connect",
        headers=headers,
        json={"business_id": biz_id, "mode": "mock"},
    )
    assert conn_resp.status_code == 200
    conn = conn_resp.json()["connection"]
    assert conn["status"] == "mock_connected"
    conn_id = conn["id"]

    sync_resp = client.post(f"/v1/integrations/gsc/{conn_id}/sync", headers=headers)
    assert sync_resp.status_code == 200
    assert sync_resp.json()["data_completeness"] == "complete"

    metrics_resp = client.get(f"/v1/integrations/gsc/{conn_id}/metrics", headers=headers)
    assert metrics_resp.status_code == 200
    metrics = metrics_resp.json()

    fixture = json.loads(Path("fixtures/gsc/gsc_sample_90d.json").read_text(encoding="utf-8"))
    expected_clicks = sum(r["clicks"] for r in fixture["rows"])
    expected_impressions = sum(r["impressions"] for r in fixture["rows"])
    assert metrics["total_clicks"] == expected_clicks
    assert metrics["total_impressions"] == expected_impressions
    assert metrics["row_count"] == len(fixture["rows"])


def test_p1_01_gsc_oauth_encryption_refresh_and_pagination(db_session) -> None:
    from core.entities.service import create_business
    from core.identity.service import create_tenant, upsert_user_from_identity

    settings = get_settings()
    settings.google_oauth_client_id = "test-client-id"
    settings.google_oauth_client_secret = type(settings.google_oauth_client_secret)("test-secret")

    user = upsert_user_from_identity(
        db_session, oidc_subject="gsc-oauth-u", email="gsc-oauth@example.com", full_name="OAuth"
    )
    tenant = create_tenant(db_session, name="GSC OAuth Tenant", owner=user)
    biz = create_business(
        db_session, tenant_id=tenant.id, actor_user_id=user.id, name="OAuth HVAC", trade_category="hvac"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2.googleapis.com/token" in str(request.url):
            return httpx.Response(
                200,
                json={"access_token": "acc-123", "refresh_token": "ref-456", "expires_in": 3600},
            )
        if request.url.path.endswith("/sites"):
            return httpx.Response(
                200,
                json={"siteEntry": [{"siteUrl": "sc-domain:oauth-hvac.com", "permissionLevel": "siteOwner"}]},
            )
        if "searchAnalytics/query" in str(request.url):
            body = json.loads(request.content.decode("utf-8"))
            if body["startRow"] == 0:
                return httpx.Response(
                    200,
                    json={
                        "rows": [
                            {
                                "keys": ["2026-12-01", "furnace repair", "https://oauth-hvac.com/"],
                                "clicks": 10,
                                "impressions": 100,
                                "ctr": 0.1,
                                "position": 2.0,
                            }
                        ]
                    },
                )
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        conn = exchange_gsc_code(
            db_session,
            tenant_id=tenant.id,
            business_id=biz.id,
            code="auth-code-xyz",
            settings=settings,
            http_client=http_client,
        )
        assert conn.encrypted_credentials is not None
        assert "acc-123" not in conn.encrypted_credentials
        decrypted = decrypt_credentials(conn.encrypted_credentials, settings)
        assert decrypted["refresh_token"] == "ref-456"

        # Force token expiry to verify refresh path
        decrypted["expires_at"] = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
        conn.encrypted_credentials = encrypt_credentials(decrypted, settings)
        summary = sync_gsc_90_days(
            db_session, conn=conn, settings=settings, http_client=http_client, row_limit=25000
        )
        assert summary["rows_ingested"] == 1
        assert conn.data_completeness == "complete"


def test_p1_02_and_p1_03_api_and_tenant_isolation(client: TestClient) -> None:
    t1, b1 = _login_and_create_business(
        client, email="p1a@example.com", tenant_name="P1 Tenant A", biz_name="Biz A"
    )
    headers1 = {"X-Tenant-ID": t1}

    # P1-02: classify + review
    cls_resp = client.post(
        "/v1/labels/classify",
        headers=headers1,
        json={
            "business_id": b1,
            "queries": ["why is my furnace leaking water", "biz a phone number"],
            "excluding_regex": r"(?i)\bbiz\s+a\b",
        },
    )
    assert cls_resp.status_code == 200
    rows = cls_resp.json()
    assert len(rows) == 2
    assert "question" in rows[0]["labels"]
    assert "problem" in rows[0]["labels"]
    assert rows[1]["excluded_by_brand"] is True

    rev_resp = client.patch(
        f"/v1/labels/classifications/{rows[0]['id']}",
        headers=headers1,
        json={"labels": ["question", "problem", "long_tail"], "excluded_by_brand": False},
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["review_status"] == "reviewed"

    # P1-03: CSV import preserving missing and suppressed
    csv_body = (
        "query_group,provider,metric_date,ai_clicks,impressions\n"
        "hvac_q,gemini,2026-12-01,12,100\n"
        "ac_q,openai,2026-12-01,suppressed,50\n"
        "heat_q,perplexity,2026-12-01,,\n"
    )
    imp_resp = client.post(
        "/v1/ai-clicks/import",
        headers=headers1,
        json={
            "business_id": b1,
            "filename": "clicks.csv",
            "csv_content": csv_body,
            "import_version": "v1",
            "column_mapping": {
                "query_group": "query_group",
                "provider": "provider",
                "metric_date": "metric_date",
                "ai_clicks": "ai_clicks",
                "impressions": "impressions",
            },
        },
    )
    assert imp_resp.status_code == 201
    imp_rows = imp_resp.json()["rows"]
    assert imp_rows[0]["ai_clicks"] == 12
    assert imp_rows[0]["ai_clicks_state"] == "present"
    assert imp_rows[1]["ai_clicks"] is None
    assert imp_rows[1]["ai_clicks_state"] == "suppressed"
    assert imp_rows[2]["ai_clicks"] is None
    assert imp_rows[2]["ai_clicks_state"] == "missing"
    assert imp_rows[2]["impressions"] is None
    assert imp_rows[2]["impressions_state"] == "missing"

    # Duplicate import must return 409
    dup_resp = client.post(
        "/v1/ai-clicks/import",
        headers=headers1,
        json={
            "business_id": b1,
            "filename": "clicks.csv",
            "csv_content": csv_body,
            "import_version": "v1",
            "column_mapping": {
                "query_group": "query_group",
                "provider": "provider",
                "metric_date": "metric_date",
                "ai_clicks": "ai_clicks",
                "impressions": "impressions",
            },
        },
    )
    assert dup_resp.status_code == 409

    # Cross-tenant isolation check
    t2, _b2 = _login_and_create_business(
        client, email="p1b@example.com", tenant_name="P1 Tenant B", biz_name="Biz B"
    )
    cross = client.get(
        f"/v1/ai-clicks/imports?business_id={b1}",
        headers={"X-Tenant-ID": t2},
    )
    assert cross.status_code == 200
    assert cross.json() == []
    cross_cls = client.post(
        "/v1/labels/classify",
        headers={"X-Tenant-ID": t2},
        json={"business_id": str(uuid.UUID(b1)), "queries": ["test query"]},
    )
    assert cross_cls.status_code == 404
