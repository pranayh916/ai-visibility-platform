"""Milestone D tests: Dynamic, industry-neutral Fact Vault, Evidence, Verification & AI Fact Intelligence."""

from __future__ import annotations

import base64
import hashlib
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.facts.ai_intelligence import (
    compare_vault_and_generate_findings,
    extract_facts_assisted,
)


def _login(client: TestClient, email: str, name: str) -> str:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    return resp.json()["tenants"][0]["id"]


def test_milestone_d_three_industries_dynamic_categories_evidence_and_lifecycle(
    client: TestClient, db_session: Session
) -> None:
    t1 = _login(client, "md-owner@example.com", "MD Owner")
    h1 = {"X-Tenant-ID": t1}
    tid = uuid.UUID(t1)

    # 1. Create three distinct businesses across different industries & locations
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
            "products": ["Overload Brownie", "Dutch Truffle Cake"],
            "services": ["Same-Day Delivery"],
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
            "services": ["K-12 CBSE Curriculum", "Admissions"],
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
            "services": ["Furnace Repair", "Heat Pump Installation"],
        },
    ).json()

    # 2. Upload evidence for Theobroma & verify SHA-256 hash & unverified initial state
    menu_bytes = b"Theobroma Pune Menu: Overload Brownie INR 120, Dutch Truffle Cake INR 650"
    ev_theo = client.post(
        f"/v1/businesses/{theo['id']}/evidence/upload",
        headers=h1,
        json={
            "filename": "theobroma_menu.txt",
            "content_type": "text/plain",
            "content_base64": base64.b64encode(menu_bytes).decode("ascii"),
            "evidence_type": "business_document",
            "source_name": "Theobroma Official Menu",
        },
    )
    assert ev_theo.status_code == 201
    ev_theo_data = ev_theo.json()
    assert ev_theo_data["verification_status"] == "unverified"
    assert ev_theo_data["content_sha256"] == hashlib.sha256(menu_bytes).hexdigest()

    # Verify the evidence
    rev = client.post(
        f"/v1/evidence/{ev_theo_data['id']}/review",
        headers=h1,
        json={"decision": "verified", "notes": "Confirmed against official menu"},
    )
    assert rev.status_code == 200
    assert rev.json()["verification_status"] == "verified"

    # 3. Dynamic standard & custom fact categories across all 3 businesses
    # Theobroma: 'products' + custom slug 'allergen_info'
    f_theo_prod = client.post(
        f"/v1/businesses/{theo['id']}/facts",
        headers=h1,
        json={
            "category": "products",
            "fact_key": "signature_brownies",
            "fact_value": "Overload Brownie, Millionaire Brownie",
            "evidence_ids": [ev_theo_data["id"]],
        },
    )
    assert f_theo_prod.status_code == 201
    assert f_theo_prod.json()["category"] == "products"
    assert f_theo_prod.json()["verification_status"] == "draft"

    f_theo_custom = client.post(
        f"/v1/businesses/{theo['id']}/facts",
        headers=h1,
        json={
            "category": "allergen_info",
            "fact_key": "eggless_options",
            "fact_value": "Eggless brownies and celebration cakes available",
        },
    )
    assert f_theo_custom.status_code == 201
    assert f_theo_custom.json()["category"] == "allergen_info"

    # ABC School: 'opening_hours' & 'credentials'
    f_abc_hours = client.post(
        f"/v1/businesses/{abc['id']}/facts",
        headers=h1,
        json={
            "category": "opening_hours",
            "fact_key": "school_hours",
            "fact_value": "Mon-Fri 08:00-14:30 IST",
        },
    )
    assert f_abc_hours.status_code == 201
    assert f_abc_hours.json()["category"] == "opening_hours"

    # Buckeye Comfort HVAC: 'credentials'
    f_hvac_cred = client.post(
        f"/v1/businesses/{buckeye['id']}/facts",
        headers=h1,
        json={
            "category": "credentials",
            "fact_key": "ohio_hvac_license",
            "fact_value": "OH-HVAC-99881",
        },
    )
    assert f_hvac_cred.status_code == 201
    assert f_hvac_cred.json()["category"] == "credentials"

    # Invalid category format is rejected (400)
    bad_cat = client.post(
        f"/v1/businesses/{theo['id']}/facts",
        headers=h1,
        json={
            "category": "Bad Category!",
            "fact_key": "test_key",
            "fact_value": "test_val",
        },
    )
    assert bad_cat.status_code == 400

    # 4. Verification lifecycle + FactChange versioning for Theobroma
    sub = client.post(
        f"/v1/facts/{f_theo_prod.json()['id']}/submit-verification",
        headers=h1,
    )
    assert sub.status_code == 201
    appr = client.post(
        f"/v1/verifications/{sub.json()['id']}/approve",
        headers=h1,
        json={"reason": "Menu verified"},
    )
    assert appr.status_code == 200
    assert appr.json()["status"] == "approved"

    chg = client.post(
        f"/v1/businesses/{theo['id']}/changes",
        headers=h1,
        json={
            "fact_id": f_theo_prod.json()["id"],
            "proposed_value": "Overload Brownie, Millionaire Brownie, Walnut Brownie",
            "reason": "Seasonal menu addition",
            "evidence_ids": [ev_theo_data["id"]],
        },
    ).json()
    assert (
        client.post(
            f"/v1/changes/{chg['id']}/approve",
            headers=h1,
            json={"reason": "Approved menu update"},
        ).status_code
        == 200
    )
    applied = client.post(f"/v1/changes/{chg['id']}/apply", headers=h1)
    assert applied.status_code == 200
    assert applied.json()["applied_version_number"] == 2

    versions = client.get(
        f"/v1/facts/{f_theo_prod.json()['id']}/versions", headers=h1
    ).json()
    assert len(versions) == 2
    assert versions[0]["version_number"] == 2
    assert versions[1]["version_number"] == 1

    # 5. Business-context-aware AI Fact Intelligence:
    #    - extracted facts remain unverified drafts (ai_generated=True)
    #    - missing_services_fact / missing_products_fact are generated from business profile
    ext = extract_facts_assisted(
        db_session,
        tenant_id=tid,
        business_id=uuid.UUID(theo["id"]),
        actor_user_id=None,
        source_text=(
            '<script type="application/ld+json">'
            '{"@type": "Bakery", "name": "Theobroma", '
            '"telephone": "+91-20-5555-0199", "email": "care@theobroma.example"}'
            "</script>"
        ),
        persist_as_drafts=True,
    )
    db_session.commit()
    assert ext.created_fact_ids
    for fid in ext.created_fact_ids:
        f_detail = client.get(f"/v1/facts/{fid}", headers=h1).json()["fact"]
        assert f_detail["verification_status"] == "draft"
        assert f_detail["ai_generated"] is True

    # ABC School has services=["K-12 CBSE Curriculum", "Admissions"] but no services fact yet
    abc_findings = compare_vault_and_generate_findings(
        db_session,
        tenant_id=tid,
        business_id=uuid.UUID(abc["id"]),
        actor_user_id=None,
    )
    db_session.commit()
    finding_types = {f.finding_type for f in abc_findings}
    assert "missing_services_fact" in finding_types
    # Should NOT fabricate missing_products_fact since ABC School has no products listed
    assert "missing_products_fact" not in finding_types
    # Verify finding text references ABC School's actual services, not HVAC
    svc_finding = next(f for f in abc_findings if f.finding_type == "missing_services_fact")
    assert "K-12 CBSE Curriculum" in svc_finding.description
    assert "hvac" not in svc_finding.description.lower()

    # 6. Cross-tenant isolation: Tenant B cannot view or mutate Tenant A's facts
    t2 = _login(client, "md-other@example.com", "Other Owner")
    h2 = {"X-Tenant-ID": t2}
    assert client.get(f"/v1/businesses/{theo['id']}/facts", headers=h2).status_code in (403, 404)
    assert (
        client.get(f"/v1/facts/{f_theo_prod.json()['id']}", headers=h2).status_code in (403, 404)
    )
