"""Milestone E tests: Dynamic, multi-industry Truth Sync, Drift Scoring & International AI Truth Check."""

from __future__ import annotations

import uuid

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from browser.fetcher import SecureWebsiteFetcher
from core.audits.models import AiObservation, AuditRun, ExtractedClaim
from core.audits.panels import create_prompt_panel_for_business
from core.entities.models import Business
from core.truth_sync.ai_truth_check import run_ai_answer_truth_check
from core.truth_sync.monitoring import check_truth_source


def _login(client: TestClient, email: str, name: str) -> str:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    return resp.json()["tenants"][0]["id"]


def _verify_fact(client: TestClient, headers: dict[str, str], biz_id: str, category: str, key: str, value: str) -> dict:
    import base64

    ev = client.post(
        f"/v1/businesses/{biz_id}/evidence/upload",
        headers=headers,
        json={
            "filename": f"{key}.txt",
            "content_type": "text/plain",
            "content_base64": base64.b64encode(f"{key}={value}".encode()).decode("ascii"),
            "evidence_type": "business_document",
            "source_name": f"Official {key}",
        },
    )
    assert ev.status_code == 201
    ev_id = ev.json()["id"]
    rev = client.post(
        f"/v1/evidence/{ev_id}/review",
        headers=headers,
        json={"decision": "verified", "notes": "Verified for Milestone E"},
    )
    assert rev.status_code == 200

    created = client.post(
        f"/v1/businesses/{biz_id}/facts",
        headers=headers,
        json={"category": category, "fact_key": key, "fact_value": value, "evidence_ids": [ev_id]},
    )
    assert created.status_code == 201
    fact = created.json()
    sub = client.post(f"/v1/facts/{fact['id']}/submit-verification", headers=headers)
    assert sub.status_code == 201
    appr = client.post(
        f"/v1/verifications/{sub.json()['id']}/approve",
        headers=headers,
        json={"reason": "Verified for Milestone E test"},
    )
    assert appr.status_code == 200
    return fact


def test_milestone_e_three_industries_truth_sync_failure_safety_and_intl_ai_check(
    client: TestClient, db_session: Session
) -> None:
    t1 = _login(client, "me-owner@example.com", "ME Owner")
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
            "products": ["Overload Brownie"],
        },
    ).json()
    abc = client.post(
        "/api/businesses",
        headers=h1,
        json={
            "name": "ABC School",
            "trade_category": "education",
            "primary_website_url": "https://abcschool.example",
            "city": "Pune",
            "state": "Maharashtra",
            "country": "India",
            "services": ["K-12 Education"],
        },
    ).json()
    buckeye = client.post(
        "/api/businesses",
        headers=h1,
        json={
            "name": "Buckeye Comfort HVAC",
            "trade_category": "hvac",
            "primary_website_url": "https://buckeyehvac.example",
            "city": "Dayton",
            "state": "OH",
            "country": "USA",
            "services": ["Furnace Repair"],
        },
    ).json()

    # 2. Verify facts per business
    theo_phone = _verify_fact(client, h1, theo["id"], "contact", "primary_phone", "+91-20-5555-0199")
    _verify_fact(client, h1, theo["id"], "contact", "primary_email", "care@theobroma.example")
    _verify_fact(client, h1, abc["id"], "opening_hours", "school_hours", "Mon-Fri 08:00-14:30 IST")
    _verify_fact(client, h1, buckeye["id"], "contact", "primary_phone", "(937) 555-0100")

    # 3. Register Truth Sources
    src_theo = client.post(
        f"/v1/businesses/{theo['id']}/truth-sources",
        headers=h1,
        json={
            "source_type": "official_website",
            "source_name": "Theobroma Website",
            "source_url": "https://theobroma.example/contact",
            "trust_tier": "primary",
            "monitoring_frequency_hours": 12,
        },
    )
    assert src_theo.status_code == 201
    src_abc = client.post(
        f"/v1/businesses/{abc['id']}/truth-sources",
        headers=h1,
        json={
            "source_type": "official_website",
            "source_name": "ABC School Website",
            "source_url": "https://abcschool.example/hours",
            "trust_tier": "primary",
            "monitoring_frequency_hours": 24,
        },
    )
    assert src_abc.status_code == 201

    # 4. Failed fetch (HTTP 503) must NOT create missing_info drift or alter verified facts
    def _transport_503(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        return httpx.Response(503, text="Service Unavailable")

    fetcher_503 = SecureWebsiteFetcher(
        transport=httpx.MockTransport(_transport_503),
        dns_resolver=lambda host, port: ["93.184.216.34"],
    )
    run_fail = check_truth_source(
        db_session,
        tenant_id=tid,
        source_id=uuid.UUID(src_abc.json()["id"]),
        fetcher=fetcher_503,
    )
    db_session.commit()
    assert run_fail.status == "failed_fetch"
    assert run_fail.drifts_detected == 0
    abc_drifts = client.get(f"/v1/businesses/{abc['id']}/drifts", headers=h1).json()
    assert abc_drifts == []

    # 5. Changed content on Theobroma website detects value_drift WITHOUT overwriting verified fact
    def _transport_changed(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        html = (
            '<html><head><script type="application/ld+json">'
            '{"@type": "Bakery", "name": "Theobroma", "telephone": "+91-20-1111-2222"}'
            "</script></head><body>Theobroma Pune</body></html>"
        )
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    fetcher_ok = SecureWebsiteFetcher(
        transport=httpx.MockTransport(_transport_changed),
        dns_resolver=lambda host, port: ["93.184.216.34"],
    )
    run_ok = check_truth_source(
        db_session,
        tenant_id=tid,
        source_id=uuid.UUID(src_theo.json()["id"]),
        fetcher=fetcher_ok,
    )
    db_session.commit()
    assert run_ok.status == "succeeded_changed"
    assert run_ok.drifts_detected >= 1

    # Verified fact remains unchanged until human reconciliation + FactChange apply
    theo_fact_detail = client.get(f"/v1/facts/{theo_phone['id']}", headers=h1).json()["fact"]
    assert theo_fact_detail["fact_value"] == "+91-20-5555-0199"
    assert theo_fact_detail["verification_status"] == "verified"

    # 6. International AI Answer Truth Check (phone & email mismatch on Theobroma)
    b_theo = db_session.get(Business, uuid.UUID(theo["id"]))
    assert b_theo is not None
    panel = create_prompt_panel_for_business(
        db_session, tenant_id=tid, business=b_theo, actor_user_id=None, reporting_period="2026-12"
    )
    audit_run = AuditRun(
        tenant_id=tid,
        business_id=uuid.UUID(theo["id"]),
        panel_id=panel.id,
        panel_version=panel.panel_version,
        status="completed",
        execution_mode="fixture",
        providers=["openai"],
        idempotency_key="me-test-audit-run",
    )
    db_session.add(audit_run)
    db_session.flush()
    obs = AiObservation(
        tenant_id=tid,
        audit_run_id=audit_run.id,
        business_id=uuid.UUID(theo["id"]),
        panel_version=panel.panel_version,
        prompt_version="v1",
        provider="openai",
        model="gpt-4o-mini",
        prompt_text="Theobroma Pune contact",
        status="succeeded",
        answer_text="Call +91-20-9999-8888 or email wrong@theobroma.example.",
    )
    db_session.add(obs)
    db_session.flush()
    claim = ExtractedClaim(
        tenant_id=tid,
        business_id=uuid.UUID(theo["id"]),
        audit_run_id=audit_run.id,
        observation_id=obs.id,
        provider="openai",
        model="gpt-4o-mini",
        extraction_model="deterministic_v1",
        factual_claims=["Call Theobroma at +91-20-9999-8888 or email wrong@theobroma.example."],
        services_claimed=[],
        citations=[],
    )
    db_session.add(claim)
    db_session.commit()

    ai_drifts = run_ai_answer_truth_check(
        db_session, tenant_id=tid, business_id=uuid.UUID(theo["id"])
    )
    db_session.commit()
    assert len(ai_drifts) == 2
    assert {d.fact_key for d in ai_drifts} == {"primary_phone", "primary_email"}

    # 7. Cross-tenant isolation
    t2 = _login(client, "me-other@example.com", "Other Owner")
    h2 = {"X-Tenant-ID": t2}
    assert (
        client.get(f"/v1/businesses/{theo['id']}/truth-sources", headers=h2).status_code
        in (403, 404)
    )
    assert client.get(f"/v1/drifts/{ai_drifts[0].id}", headers=h2).status_code in (403, 404)
