"""Milestone F (F3) Complete Phase 1 End-to-End Workflow Integration Test."""

from __future__ import annotations

from uuid import UUID

import httpx
from fastapi.testclient import TestClient

from browser.fetcher import SecureWebsiteFetcher
from core.audits.technical_auditor import run_technical_website_audit
from core.config import get_settings


def test_f3_complete_phase1_e2e_workflow(client: TestClient, db_session) -> None:
    # 1. Authenticate and create tenant
    cb = client.get(
        "/api/auth/callback",
        params={"code": "f3-e2e-code", "dev_email": "f3-e2e@example.com", "dev_name": "E2E Owner"},
    )
    assert cb.status_code == 200
    t_resp = client.post("/api/tenants", json={"name": "F3 E2E Tenant"})
    assert t_resp.status_code == 201
    tenant_id = t_resp.json()["id"]
    headers = {"X-Tenant-ID": tenant_id}

    # 2. Create business
    b_resp = client.post(
        "/api/businesses",
        headers=headers,
        json={
            "name": "F3 Dayton Comfort HVAC",
            "trade_category": "hvac",
            "primary_website_url": "https://f3-hvac.example.com",
            "city": "Dayton",
            "state": "OH",
            "services": ["Furnace Repair"],
        },
    )
    assert b_resp.status_code == 201
    biz_id = b_resp.json()["id"]

    # Connect GSC fixture & sync 90d data
    gsc_conn = client.post(
        "/v1/integrations/gsc/connect",
        headers=headers,
        json={"business_id": biz_id, "mode": "mock"},
    )
    assert gsc_conn.status_code == 200
    conn_id = gsc_conn.json()["connection"]["id"]
    assert client.post(f"/v1/integrations/gsc/{conn_id}/sync", headers=headers).status_code == 200

    # 3. Generate & freeze 20-prompt panel
    panel = client.post(
        f"/v1/businesses/{biz_id}/prompt-panels",
        headers=headers,
        json={"reporting_period": "2026-12"},
    ).json()
    assert len(panel["items"]) == 20
    freeze_resp = client.post(f"/v1/prompt-panels/{panel['id']}/freeze", headers=headers)
    assert freeze_resp.status_code == 200
    assert freeze_resp.json()["status"] == "frozen"

    # 4-6. Launch audit & verify observations + raw evidence + config
    audit = client.post(
        "/v1/audits",
        headers={**headers, "Idempotency-Key": "f3-e2e-audit-1"},
        json={
            "business_id": biz_id,
            "panel_id": panel["id"],
            "providers": ["gemini"],
            "repeated_runs": 1,
            "execution_mode": "mock",
            "budget_limit_minor": 50000,
            "run_async": False,
        },
    )
    assert audit.status_code == 201
    audit_data = audit.json()
    assert audit_data["status"] == "completed"
    assert audit_data["completed_probes"] == 20
    assert len(audit_data["observations"]) == 20
    for obs in audit_data["observations"]:
        assert obs["evidence_record_id"] is not None
        assert obs["status"] == "succeeded"

    # 7. Extract claims & adjudicate
    claims_resp = client.post(f"/v1/audits/{audit_data['id']}/extract-claims", headers=headers)
    assert claims_resp.status_code == 200
    claims = claims_resp.json()
    assert len(claims) == 20

    adj_resp = client.patch(
        f"/v1/claims/{claims[0]['id']}/adjudicate",
        headers=headers,
        json={
            "target_brand_mentioned": claims[0]["target_brand_mentioned"],
            "brand_role": claims[0]["brand_role"],
            "competitor_mentions": claims[0]["competitor_mentions"],
            "services_claimed": claims[0]["services_claimed"],
            "commercial_claims": claims[0]["commercial_claims"],
            "factual_claims": claims[0]["factual_claims"],
        },
    )
    assert adj_resp.status_code == 200
    assert adj_resp.json()["adjudication_status"] == "reviewed"

    # 8. Technical audit (controlled HTTP fixture) + findings adjudication
    def tech_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(
                200,
                headers={"content-type": "text/plain"},
                text="User-agent: *\nAllow: /\n\nUser-agent: Google-Extended\nDisallow: /\n",
            )
        if req.url.path == "/sitemap.xml":
            return httpx.Response(404)
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html><head><title>F3 HVAC</title></head><body><h1>F3 HVAC</h1></body></html>",
        )

    fetcher = SecureWebsiteFetcher(
        dns_resolver=lambda _h, _p: ["93.184.216.34"],
        transport=httpx.MockTransport(tech_handler),
    )
    run_technical_website_audit(
        db_session,
        tenant_id=UUID(tenant_id),
        business_id=UUID(biz_id),
        website_url="https://f3-hvac.example.com",
        settings=get_settings(),
        fetcher=fetcher,
    )
    db_session.commit()
    findings = client.get(f"/v1/findings?state=open&business_id={biz_id}", headers=headers).json()
    assert len(findings) >= 1

    # 9. Calculate Share-of-Answers
    soa = client.post(
        "/v1/share-of-answers",
        headers=headers,
        json={"business_id": biz_id, "audit_run_id": audit_data["id"], "reporting_period": "2026-12"},
    )
    assert soa.status_code == 201
    assert soa.json()["eligible_observations"] == 20

    # 10-11. Generate Scorecard & download PDF
    sc_resp = client.post(
        "/v1/scorecards",
        headers=headers,
        json={"business_id": biz_id, "audit_run_id": audit_data["id"], "reporting_period": "2026-12"},
    )
    assert sc_resp.status_code == 201
    sc = sc_resp.json()
    assert sc["scorecard_payload"]["gsc_insights"]["available"] is True
    assert sc["scorecard_payload"]["technical_summary"]["available"] is True
    assert len(sc["scorecard_payload"]["evidence_references"]) >= 1

    pdf_resp = client.get(f"/v1/scorecards/{sc['id']}?format=pdf", headers=headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) < 2 * 1024 * 1024

    # 12-14. Create share link -> public access -> revoke -> 410 Gone
    link = client.post(
        "/v1/share-links",
        headers=headers,
        json={"scorecard_id": sc["id"], "expires_in_hours": 48},
    ).json()
    token = link["token"]
    pub = client.get(f"/v1/public/share/{token}")
    assert pub.status_code == 200
    assert pub.json()["business_name"] == "F3 Dayton Comfort HVAC"

    assert client.delete(f"/v1/share-links/{link['id']}", headers=headers).status_code == 200
    assert client.get(f"/v1/public/share/{token}").status_code == 410

    # 15. Verify cost aggregation & budget utilization
    costs = client.get(f"/v1/costs?business_id={biz_id}", headers=headers).json()
    assert costs["total_amount_minor"] == 10000
    assert costs["by_audit"][0]["budget_limit_minor"] == 50000
    assert costs["by_audit"][0]["budget_utilization_pct"] == 20.0
