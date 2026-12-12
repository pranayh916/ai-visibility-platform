"""Integration & security tests for Phase 1 Milestone E (P1-10, P1-11, P1-12)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient

from core.audits.models import ShareLink


def _setup_tenant_and_business(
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
        json={
            "name": biz_name,
            "trade_category": "hvac",
            "city": "Dayton",
            "state": "OH",
            "services": ["Furnace Repair"],
        },
    )
    assert b_resp.status_code == 201
    return tenant_id, b_resp.json()["id"]


def test_p1_10_p1_11_p1_12_end_to_end_and_security(client: TestClient, db_session) -> None:
    t1, b1 = _setup_tenant_and_business(
        client, email="me1@example.com", tenant_name="ME Tenant 1", biz_name="ME Dayton HVAC"
    )
    headers1 = {"X-Tenant-ID": t1}

    # Generate panel + run mock audit with budget
    panel = client.post(
        f"/v1/businesses/{b1}/prompt-panels",
        headers=headers1,
        json={"reporting_period": "2026-12"},
    ).json()
    audit = client.post(
        "/v1/audits",
        headers={**headers1, "Idempotency-Key": "me-audit-1"},
        json={
            "business_id": b1,
            "panel_id": panel["id"],
            "providers": ["gemini"],
            "repeated_runs": 1,
            "execution_mode": "mock",
            "budget_limit_minor": 20000,
            "run_async": False,
        },
    ).json()

    # P1-10: Generate Scorecard + PDF (< 2 MB)
    sc_resp = client.post(
        "/v1/scorecards",
        headers=headers1,
        json={"business_id": b1, "audit_run_id": audit["id"], "reporting_period": "2026-12"},
    )
    assert sc_resp.status_code == 201
    sc = sc_resp.json()
    assert sc["business_name"] == "ME Dayton HVAC"
    assert sc["pdf_byte_size"] is not None
    assert 0 < sc["pdf_byte_size"] < 2 * 1024 * 1024

    pdf_resp = client.get(f"/v1/scorecards/{sc['id']}?format=pdf", headers=headers1)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

    # P1-11: Create Share Link -> Public Access -> Revoke -> 410 Gone
    link_resp = client.post(
        "/v1/share-links",
        headers=headers1,
        json={"scorecard_id": sc["id"], "expires_in_hours": 24},
    )
    assert link_resp.status_code == 201
    link_data = link_resp.json()
    token = link_data["token"]
    assert token and len(token) >= 32

    # Unauthenticated public access (separate client without cookies)
    pub_resp = client.get(f"/v1/public/share/{token}")
    assert pub_resp.status_code == 200
    pub_json = pub_resp.json()
    assert pub_json["business_name"] == "ME Dayton HVAC"
    assert "tenant_id" not in pub_json
    assert "evidence_references" not in pub_json

    # Unknown token -> 404
    assert client.get("/v1/public/share/nonexistent-token-xyz").status_code == 404

    # Revoke link -> immediate 410 Gone
    rev_resp = client.delete(f"/v1/share-links/{link_data['id']}", headers=headers1)
    assert rev_resp.status_code == 200
    assert rev_resp.json()["status"] == "revoked"
    assert client.get(f"/v1/public/share/{token}").status_code == 410

    # Expired link -> 410 Gone
    link2 = client.post(
        "/v1/share-links",
        headers=headers1,
        json={"scorecard_id": sc["id"], "expires_in_hours": 1},
    ).json()
    db_link2 = db_session.get(ShareLink, UUID(link2["id"]))
    assert db_link2 is not None
    db_link2.expires_at = datetime.now(UTC) - timedelta(minutes=5)
    db_session.commit()
    assert client.get(f"/v1/public/share/{link2['token']}").status_code == 410

    # P1-12: Audit Cost Meter
    cost_resp = client.get(f"/v1/costs?business_id={b1}&provider=gemini", headers=headers1)
    assert cost_resp.status_code == 200
    costs = cost_resp.json()
    assert costs["total_amount_minor"] == 10000  # 20 mock probes * 500 micro-USD
    assert costs["estimated_amount_minor"] == 10000
    assert costs["by_audit"][0]["budget_utilization_pct"] == 50.0

    # Cross-tenant isolation
    t2, _b2 = _setup_tenant_and_business(
        client, email="me2@example.com", tenant_name="ME Tenant 2", biz_name="Other HVAC"
    )
    assert client.get(f"/v1/scorecards/{sc['id']}", headers={"X-Tenant-ID": t2}).status_code == 404
    assert client.delete(f"/v1/share-links/{link2['id']}", headers={"X-Tenant-ID": t2}).status_code == 404
    assert client.get("/v1/costs", headers={"X-Tenant-ID": t2}).json()["total_amount_minor"] == 0
