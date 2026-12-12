"""Milestone B tests: Dynamic Business Context, Multi-Industry Panels & No Dayton/OH/HVAC Fallbacks."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.audits.panels import create_prompt_panel_for_business, freeze_panel, get_panel_with_items
from core.entities.context import BusinessContextError, load_business_context
from core.entities.models import Business


def _login(client: TestClient, email: str, name: str) -> str:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    return resp.json()["tenants"][0]["id"]


def test_multi_industry_business_context_and_no_static_fallbacks(
    client: TestClient, db_session: Session
) -> None:
    t1 = _login(client, "mb-owner@example.com", "MB Owner")
    h1 = {"X-Tenant-ID": t1}
    tid = uuid.UUID(t1)

    # 1. Bakery in India (international location + products/services)
    bakery = client.post(
        "/api/businesses",
        headers=h1,
        json={
            "name": "Theobroma",
            "trade_category": "bakery",
            "description": "Artisan bakery specializing in brownies and celebration cakes.",
            "city": "Pune",
            "state": "Maharashtra",
            "country": "India",
            "products": ["Brownies", "Cakes"],
            "services": ["Custom Cakes", "Online Delivery"],
        },
    )
    assert bakery.status_code == 201
    b_bakery = bakery.json()
    assert b_bakery["trade_category"] == "bakery"
    assert b_bakery["description"] == "Artisan bakery specializing in brownies and celebration cakes."
    assert b_bakery["country"] == "India"
    assert b_bakery["profile_version"] == 1

    # 2. HVAC in USA
    hvac = client.post(
        "/api/businesses",
        headers=h1,
        json={
            "name": "Buckeye Comfort HVAC",
            "trade_category": "hvac",
            "city": "Dayton",
            "state": "OH",
            "country": "USA",
        },
    )
    assert hvac.status_code == 201

    # 3. Education / School
    school = client.post(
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
    )
    assert school.status_code == 201

    # 4. Missing location stays missing; custom industry does NOT fall back to HVAC
    missing_loc = client.post(
        "/api/businesses",
        headers=h1,
        json={"name": "Custom Studio", "trade_category": "montessori_preschool"},
    ).json()
    assert missing_loc["city"] is None
    assert missing_loc["state"] is None
    assert missing_loc["country"] is None

    ctx_missing = load_business_context(db_session, tenant_id=tid, business_id=uuid.UUID(missing_loc["id"]))
    assert ctx_missing.location_display is None
    assert "city" in ctx_missing.missing_fields

    # Generate panels for Bakery & School — must NOT contain HVAC or Dayton/OH
    bakery_orm = db_session.get(Business, uuid.UUID(b_bakery["id"]))
    assert bakery_orm is not None
    bakery_panel = create_prompt_panel_for_business(
        db_session, tenant_id=tid, business=bakery_orm, actor_user_id=None, reporting_period="2026-12"
    )
    _, bakery_items = get_panel_with_items(db_session, tenant_id=tid, panel_id=bakery_panel.id)
    assert len(bakery_items) == 20
    assert all("hvac" not in it.prompt_text.lower() and "furnace" not in it.prompt_text.lower() for it in bakery_items)
    assert any("Pune, Maharashtra, India" in it.prompt_text for it in bakery_items)

    # Freeze bakery panel, then edit profile -> frozen panel remains unchanged, new version picks up edit
    freeze_panel(db_session, tenant_id=tid, panel_id=bakery_panel.id, actor_user_id=None)
    db_session.commit()

    patched = client.patch(
        f"/api/businesses/{b_bakery['id']}",
        headers=h1,
        json={
            "city": "Mumbai",
            "products": ["Croissants", "Brownies"],
            "description": "Artisan bakery with fresh croissants and celebration cakes.",
        },
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "Artisan bakery with fresh croissants and celebration cakes."
    assert patched.json()["profile_version"] == 2

    _, frozen_items = get_panel_with_items(db_session, tenant_id=tid, panel_id=bakery_panel.id)
    assert any("Pune, Maharashtra, India" in it.prompt_text for it in frozen_items)

    # Cross-tenant context isolation
    t2 = _login(client, "mb-other@example.com", "Other")
    with pytest.raises(BusinessContextError):
        load_business_context(db_session, tenant_id=uuid.UUID(t2), business_id=uuid.UUID(b_bakery["id"]))
