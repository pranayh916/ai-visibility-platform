"""Milestone C tests: Dynamic Claim Extraction, Technical Audit, & Live vs Mock SoA Separation."""

from __future__ import annotations

import uuid

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from browser.fetcher import SecureWebsiteFetcher
from core.audits.claim_extractor import extract_claims_deterministic
from core.audits.models import AiObservation, AuditRun
from core.audits.panels import create_prompt_panel_for_business, freeze_panel, get_panel_with_items
from core.audits.technical_auditor import run_technical_website_audit
from core.config import get_settings
from core.entities.models import Business


def _login(client: TestClient, email: str, name: str) -> str:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    return resp.json()["tenants"][0]["id"]


def test_milestone_c_three_industries_claims_technical_and_soa_mode_separation(
    client: TestClient, db_session: Session
) -> None:
    t1 = _login(client, "mc-owner@example.com", "MC Owner")
    h1 = {"X-Tenant-ID": t1}
    tid = uuid.UUID(t1)

    # 1. Three distinct businesses
    theo = client.post(
        "/api/businesses",
        headers=h1,
        json={
            "name": "Theobroma",
            "trade_category": "bakery",
            "primary_website_url": "https://theobroma.example",
            "city": "Pune",
            "state": "Maharashtra",
            "country": "India",
            "products": ["Brownies", "Custom Cakes"],
            "services": ["Online Delivery"],
        },
    ).json()
    abc = client.post(
        "/api/businesses",
        headers=h1,
        json={
            "name": "ABC School",
            "trade_category": "education",
            "city": "Pune",
            "state": "Maharashtra",
            "country": "India",
            "services": ["K-12 Education", "Admissions"],
        },
    ).json()
    buckeye = client.post(
        "/api/businesses",
        headers=h1,
        json={
            "name": "Buckeye Comfort HVAC",
            "trade_category": "hvac",
            "city": "Dayton",
            "state": "OH",
            "country": "USA",
            "services": ["Furnace Repair"],
        },
    ).json()

    b_theo = db_session.get(Business, uuid.UUID(theo["id"]))
    b_abc = db_session.get(Business, uuid.UUID(abc["id"]))
    b_hvac = db_session.get(Business, uuid.UUID(buckeye["id"]))
    assert b_theo is not None and b_abc is not None and b_hvac is not None

    # Verify distinct prompts across all 3 industries
    p_theo = create_prompt_panel_for_business(
        db_session, tenant_id=tid, business=b_theo, actor_user_id=None, reporting_period="2026-12"
    )
    p_abc = create_prompt_panel_for_business(
        db_session, tenant_id=tid, business=b_abc, actor_user_id=None, reporting_period="2026-12"
    )
    p_hvac = create_prompt_panel_for_business(
        db_session, tenant_id=tid, business=b_hvac, actor_user_id=None, reporting_period="2026-12"
    )
    _, items_theo = get_panel_with_items(db_session, tenant_id=tid, panel_id=p_theo.id)
    _, items_abc = get_panel_with_items(db_session, tenant_id=tid, panel_id=p_abc.id)
    _, items_hvac = get_panel_with_items(db_session, tenant_id=tid, panel_id=p_hvac.id)

    assert any("bakery" in it.prompt_text.lower() or "brownies" in it.prompt_text.lower() for it in items_theo)
    assert any("education" in it.prompt_text.lower() for it in items_abc)
    assert any("dayton" in it.prompt_text.lower() for it in items_hvac)

    # 2. Dynamic Claim Extraction across Bakery & Education (not HVAC-only)
    bakery_claims = extract_claims_deterministic(
        answer_text=(
            "Theobroma is recommended for Brownies and Custom Cakes starting at ₹450 in Pune. "
            "1. Kayani Bakery - classic option.\n2. German Bakery Cafe - another local bakery."
        ),
        target_business_name="Theobroma",
        business_products=["Brownies", "Custom Cakes"],
        business_services=["Online Delivery"],
        industry="bakery",
    )
    assert bakery_claims.target_brand_mentioned is True
    assert bakery_claims.brand_role == "recommended_provider"
    assert "brownies" in bakery_claims.services_claimed
    assert "custom cakes" in bakery_claims.services_claimed
    assert any("Kayani Bakery" in c for c in bakery_claims.competitor_mentions)
    assert len(bakery_claims.commercial_claims) >= 1

    # 3. Dynamic Technical Auditor uses business context (brownies/menu, not hvac/plumbing)
    def _handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        if u.endswith("/robots.txt"):
            return httpx.Response(200, text="User-agent: *\nAllow: /\n", headers={"content-type": "text/plain"})
        if u.endswith("/sitemap.xml"):
            return httpx.Response(200, text="<urlset></urlset>", headers={"content-type": "application/xml"})
        return httpx.Response(
            200,
            text=(
                "<html><head><title>Theobroma</title></head><body><h1>Theobroma</h1>"
                "<a href='/brownies'>Brownies</a><a href='/about'>About</a>"
                "</body></html>"
            ),
            headers={"content-type": "text/html"},
        )

    fetcher = SecureWebsiteFetcher(
        transport=httpx.MockTransport(_handler),
        dns_resolver=lambda _host, _port: ["93.184.216.34"],
    )
    tech = run_technical_website_audit(
        db_session,
        tenant_id=tid,
        business_id=uuid.UUID(theo["id"]),
        website_url="https://theobroma.example",
        settings=get_settings(),
        fetcher=fetcher,
        max_pages=2,
    )
    assert any("/brownies" in p for p in tech.important_pages)

    # 4. Share-of-Answers separates mock vs live observations
    freeze_panel(db_session, tenant_id=tid, panel_id=p_theo.id, actor_user_id=None)
    mock_audit = AuditRun(
        tenant_id=tid,
        business_id=uuid.UUID(theo["id"]),
        panel_id=p_theo.id,
        panel_version=p_theo.panel_version,
        execution_mode="mock",
        providers=["gemini"],
        status="completed",
        total_probes=1,
        completed_probes=1,
        idempotency_key="mc-mock-1",
    )
    db_session.add(mock_audit)
    db_session.flush()
    db_session.add(
        AiObservation(
            tenant_id=tid,
            audit_run_id=mock_audit.id,
            business_id=uuid.UUID(theo["id"]),
            panel_version=p_theo.panel_version,
            prompt_version="v1",
            prompt_text="Best bakery?",
            provider="gemini",
            model="mock",
            status="succeeded",
            answer_text="Theobroma is recommended for Brownies.",
        )
    )
    db_session.commit()

    # Default (live) SoA must NOT include the mock audit observation!
    live_soa = client.post(
        "/v1/share-of-answers",
        headers=h1,
        json={"business_id": theo["id"], "reporting_period": "2026-12"},
    ).json()
    assert live_soa["execution_mode"] == "live"
    assert live_soa["eligible_observations"] == 0
    assert live_soa["total_observations"] == 0

    # Explicit mock view returns the mock observation
    mock_soa = client.post(
        "/v1/share-of-answers",
        headers=h1,
        json={"business_id": theo["id"], "reporting_period": "2026-12", "execution_mode": "mock"},
    ).json()
    assert mock_soa["execution_mode"] == "mock"
    assert mock_soa["eligible_observations"] == 1
