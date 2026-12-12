"""Integration tests for Phase 1 Milestone D APIs (P1-08 Technical Audit & P1-09 SoA)."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from browser.fetcher import SecureWebsiteFetcher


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
            "primary_website_url": "https://example-hvac.com",
            "city": "Dayton",
            "state": "OH",
            "services": ["Furnace Repair"],
        },
    )
    assert b_resp.status_code == 201
    return tenant_id, b_resp.json()["id"]


def test_p1_08_ssrf_block_and_controlled_technical_audit(client: TestClient, db_session) -> None:
    t1, b1 = _setup_tenant_and_business(
        client, email="md1@example.com", tenant_name="MD Tenant 1", biz_name="MD HVAC"
    )
    headers1 = {"X-Tenant-ID": t1}

    # SSRF protection must block private/metadata IP URLs
    ssrf_resp = client.post(
        "/v1/technical-audits",
        headers=headers1,
        json={"business_id": b1, "website_url": "http://169.254.169.254/latest/meta-data/"},
    )
    assert ssrf_resp.status_code == 400
    assert "SSRF" in ssrf_resp.json()["detail"]

    # Controlled HTTP fixture test via run_technical_website_audit
    from uuid import UUID

    from core.audits.technical_auditor import run_technical_website_audit
    from core.config import get_settings

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(
                200,
                headers={"content-type": "text/plain"},
                text="User-agent: Googlebot\nAllow: /\n\nUser-agent: Google-Extended\nDisallow: /\n",
            )
        if req.url.path == "/sitemap.xml":
            return httpx.Response(404)
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text=(
                "<html><head><title>MD HVAC</title><meta name='description' content='ok'>"
                "<meta name='viewport' content='width=device-width'>"
                "<script type='application/ld+json'>{\"@type\":\"LocalBusiness\"}</script></head>"
                "<body><h1>MD HVAC</h1><h2>How much is furnace repair?</h2></body></html>"
            ),
        )

    fetcher = SecureWebsiteFetcher(
        dns_resolver=lambda _h, _p: ["93.184.216.34"],
        transport=httpx.MockTransport(handler),
    )
    run = run_technical_website_audit(
        db_session,
        tenant_id=UUID(t1),
        business_id=UUID(b1),
        website_url="https://example-hvac.com",
        settings=get_settings(),
        fetcher=fetcher,
    )
    db_session.commit()
    assert run.bot_policies["Google-Extended"] == "blocked"
    assert run.bot_policies["Googlebot"] == "allowed"
    assert run.visible_qa_present is True
    assert "LocalBusiness" in run.json_ld_types

    # Findings API + resolve
    findings = client.get(f"/v1/findings?state=open&business_id={b1}", headers=headers1)
    assert findings.status_code == 200
    f_list = findings.json()
    assert len(f_list) >= 1

    res_resp = client.patch(
        f"/v1/findings/{f_list[0]['id']}",
        headers=headers1,
        json={"state": "resolved"},
    )
    assert res_resp.status_code == 200
    assert res_resp.json()["state"] == "resolved"


def test_p1_09_soa_api_and_tenant_isolation(client: TestClient) -> None:
    t1, b1 = _setup_tenant_and_business(
        client, email="soa1@example.com", tenant_name="SoA Tenant 1", biz_name="SoA HVAC"
    )
    headers1 = {"X-Tenant-ID": t1}

    panel = client.post(
        f"/v1/businesses/{b1}/prompt-panels",
        headers=headers1,
        json={"reporting_period": "2026-12"},
    ).json()
    audit = client.post(
        "/v1/audits",
        headers={**headers1, "Idempotency-Key": "soa-audit-1"},
        json={
            "business_id": b1,
            "panel_id": panel["id"],
            "providers": ["gemini"],
            "repeated_runs": 1,
            "execution_mode": "mock",
            "run_async": False,
        },
    ).json()

    soa_resp = client.post(
        "/v1/share-of-answers",
        headers=headers1,
        json={"business_id": b1, "audit_run_id": audit["id"], "reporting_period": "2026-12"},
    )
    assert soa_resp.status_code == 201
    soa = soa_resp.json()
    assert soa["eligible_observations"] == 20
    assert soa["unique_prompts"] == 20
    assert soa["brand_mention_share"]["denominator"] == 20
    assert "api:gemini" in soa["provider_breakdown"]

    # Cross-tenant isolation
    t2, _b2 = _setup_tenant_and_business(
        client, email="soa2@example.com", tenant_name="SoA Tenant 2", biz_name="Other HVAC"
    )
    assert client.get("/v1/share-of-answers", headers={"X-Tenant-ID": t2}).json() == []
    assert client.get(f"/v1/share-of-answers/{soa['id']}", headers={"X-Tenant-ID": t2}).status_code == 404
