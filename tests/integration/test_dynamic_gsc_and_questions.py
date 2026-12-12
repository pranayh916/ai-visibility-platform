from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.audits.panels import (
    create_new_panel_version,
    create_prompt_panel_for_business,
    freeze_panel,
    get_panel_with_items,
)
from core.config import get_settings
from core.entities.models import Business
from core.entities.service import create_business, update_business
from core.identity.service import create_tenant, upsert_user_from_identity
from core.integrations.gsc import (
    GscIntegrationError,
    GscPermissionError,
    connect_gsc_mock,
    select_gsc_property,
    sync_gsc_90_days,
)
from core.integrations.models import GscSearchMetric, IntegrationConnection


def _create_business(
    db: Session,
    *,
    tenant_name: str,
    business_name: str,
    trade_category: str,
    website: str | None,
    products: list[str] | None = None,
    services: list[str] | None = None,
    city: str | None = None,
) -> tuple[uuid.UUID, Business]:
    user = upsert_user_from_identity(
        db,
        oidc_subject=f"subject-{tenant_name}",
        email=f"{tenant_name.lower().replace(' ', '-')}@example.com",
        full_name="Test Owner",
    )
    tenant = create_tenant(db, name=tenant_name, owner=user)
    business = create_business(
        db,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        name=business_name,
        trade_category=trade_category,
        primary_website_url=website,
        city=city,
        products=products,
        services=services,
    )
    db.commit()
    return tenant.id, business


@pytest.mark.parametrize(
    ("business_name", "trade_category", "website", "offering", "city"),
    [
        ("Theobroma", "bakery", "https://theobroma.example/", "Brownies", "Pune"),
        ("ABC School", "education", "https://abc-school.example/", "Admissions", "Pune"),
        ("Buckeye Comfort", "hvac", "https://buckeye.example/", "Furnace Repair", "Dayton"),
    ],
)
def test_mock_gsc_queries_are_derived_from_selected_business(
    db_session: Session,
    business_name: str,
    trade_category: str,
    website: str,
    offering: str,
    city: str,
) -> None:
    tenant_id, business = _create_business(
        db_session,
        tenant_name=f"{business_name} Tenant",
        business_name=business_name,
        trade_category=trade_category,
        website=website,
        services=[offering],
        city=city,
    )

    connection = connect_gsc_mock(
        db_session,
        tenant_id=tenant_id,
        business_id=business.id,
    )
    summary = sync_gsc_90_days(db_session, conn=connection, settings=get_settings())
    rows = list(
        db_session.scalars(
            select(GscSearchMetric).where(
                GscSearchMetric.tenant_id == tenant_id,
                GscSearchMetric.connection_id == connection.id,
            )
        ).all()
    )

    assert connection.selected_property_uri == website
    assert summary["mode"] == "mock"
    assert summary["source"] == "synthetic_business_profile"
    assert len(rows) == 5
    assert all(row.query.lower().find(offering.lower()) >= 0 or business_name.lower() in row.query.lower() or trade_category in row.query.lower() for row in rows)
    assert all(row.property_uri == website for row in rows)
    assert "example-hvac.com" not in " ".join(row.query for row in rows)


def test_mock_gsc_does_not_fabricate_missing_website_or_offerings(db_session: Session) -> None:
    tenant_id, no_website = _create_business(
        db_session,
        tenant_name="No Website Tenant",
        business_name="No Website Bakery",
        trade_category="bakery",
        website=None,
        services=["Custom Cakes"],
    )
    connection = connect_gsc_mock(
        db_session,
        tenant_id=tenant_id,
        business_id=no_website.id,
    )
    assert connection.selected_property_uri is None
    assert connection.available_properties == []
    with pytest.raises(GscIntegrationError, match="No Search Console property"):
        sync_gsc_90_days(db_session, conn=connection, settings=get_settings())

    _tenant_id, no_offerings = _create_business(
        db_session,
        tenant_name="No Offerings Tenant",
        business_name="Unconfigured Studio",
        trade_category="studio",
        website="https://studio.example/",
    )
    connection = connect_gsc_mock(
        db_session,
        tenant_id=_tenant_id,
        business_id=no_offerings.id,
    )
    summary = sync_gsc_90_days(db_session, conn=connection, settings=get_settings())
    assert summary["rows_ingested"] == 0
    assert summary["warning"]
    assert connection.data_completeness == "unavailable"


def test_mock_gsc_rows_are_scoped_and_stale_mock_rows_are_cleared(db_session: Session) -> None:
    tenant_a, bakery = _create_business(
        db_session,
        tenant_name="Tenant A",
        business_name="Bakery A",
        trade_category="bakery",
        website="https://bakery-a.example/",
        services=["Brownies"],
    )
    tenant_b, school = _create_business(
        db_session,
        tenant_name="Tenant B",
        business_name="School B",
        trade_category="education",
        website="https://school-b.example/",
        services=["Admissions"],
    )

    conn_a = connect_gsc_mock(db_session, tenant_id=tenant_a, business_id=bakery.id)
    conn_b = connect_gsc_mock(db_session, tenant_id=tenant_b, business_id=school.id)
    sync_gsc_90_days(db_session, conn=conn_a, settings=get_settings())
    sync_gsc_90_days(db_session, conn=conn_b, settings=get_settings())

    rows_a = list(
        db_session.scalars(
            select(GscSearchMetric).where(
                GscSearchMetric.tenant_id == tenant_a,
                GscSearchMetric.connection_id == conn_a.id,
            )
        ).all()
    )
    rows_b = list(
        db_session.scalars(
            select(GscSearchMetric).where(
                GscSearchMetric.tenant_id == tenant_b,
                GscSearchMetric.connection_id == conn_b.id,
            )
        ).all()
    )
    assert all(row.business_id == bakery.id for row in rows_a)
    assert all(row.business_id == school.id for row in rows_b)
    assert not ({row.query for row in rows_a} & {row.query for row in rows_b})

    update_business(
        db_session,
        tenant_id=tenant_a,
        actor_user_id=None,
        business=bakery,
        services=["Croissants"],
    )
    db_session.commit()
    connect_gsc_mock(db_session, tenant_id=tenant_a, business_id=bakery.id)
    assert db_session.scalars(
        select(GscSearchMetric).where(
            GscSearchMetric.tenant_id == tenant_a,
            GscSearchMetric.connection_id == conn_a.id,
        )
    ).all() == []


def test_oauth_property_must_match_business_website(db_session: Session) -> None:
    tenant_id, business = _create_business(
        db_session,
        tenant_name="OAuth Tenant",
        business_name="OAuth Bakery",
        trade_category="bakery",
        website="https://bakery.example/",
        services=["Bread"],
    )
    connection = IntegrationConnection(
        tenant_id=tenant_id,
        business_id=business.id,
        kind="gsc",
        status="connected",
        auth_mode="oauth",
        available_properties=[
            {"siteUrl": "https://other.example/", "permissionLevel": "siteOwner"}
        ],
    )
    db_session.add(connection)
    db_session.flush()

    with pytest.raises(GscPermissionError, match="does not match"):
        select_gsc_property(
            db_session,
            conn=connection,
            property_uri="https://other.example/",
        )


def test_question_generation_uses_profile_and_gsc_without_fixed_templates(
    db_session: Session,
    fake_gemini_connector,
) -> None:
    tenant_id, bakery = _create_business(
        db_session,
        tenant_name="Question Tenant",
        business_name="Theobroma",
        trade_category="bakery",
        website="https://theobroma.example/",
        products=["Brownies"],
        services=["Custom Cakes"],
        city="Pune",
    )
    panel = create_prompt_panel_for_business(
        db_session,
        tenant_id=tenant_id,
        business=bakery,
        actor_user_id=None,
        reporting_period="2026-12",
    )
    _, items = get_panel_with_items(db_session, tenant_id=tenant_id, panel_id=panel.id)
    text = " ".join(item.prompt_text.lower() for item in items)

    assert len(items) == 20
    assert "brownies" in text
    assert "custom cakes" in text
    assert "furnace" not in text
    assert "hvac" not in text
    assert panel.generation_metadata["sources"] == ["business_profile"]
    assert panel.generation_metadata["generator"] == "gemini"
    assert panel.generation_metadata["model"] == "gemini-test-fixture"
    assert len(fake_gemini_connector.requests) == 1

    connection = connect_gsc_mock(db_session, tenant_id=tenant_id, business_id=bakery.id)
    sync_gsc_90_days(db_session, conn=connection, settings=get_settings())
    panel_v2 = create_new_panel_version(
        db_session,
        tenant_id=tenant_id,
        panel_id=panel.id,
        actor_user_id=None,
    )
    _, items_v2 = get_panel_with_items(db_session, tenant_id=tenant_id, panel_id=panel_v2.id)
    assert panel_v2.parent_panel_id == panel.id
    assert panel_v2.generation_metadata["gsc_available"] is True
    assert panel_v2.generation_metadata["gsc_mode"] == "mock"
    assert len(fake_gemini_connector.requests) == 2
    assert any(
        "brownies" in item.prompt_text.lower() or "custom cakes" in item.prompt_text.lower()
        for item in items_v2
    )

    freeze_panel(db_session, tenant_id=tenant_id, panel_id=panel.id, actor_user_id=None)
    update_business(
        db_session,
        tenant_id=tenant_id,
        actor_user_id=None,
        business=bakery,
        services=["Online Delivery"],
    )
    db_session.commit()
    panel_v3 = create_new_panel_version(
        db_session,
        tenant_id=tenant_id,
        panel_id=panel_v2.id,
        actor_user_id=None,
    )
    _, frozen_items = get_panel_with_items(db_session, tenant_id=tenant_id, panel_id=panel.id)
    _, items_v3 = get_panel_with_items(db_session, tenant_id=tenant_id, panel_id=panel_v3.id)
    assert any("custom cakes" in item.prompt_text.lower() for item in frozen_items)
    assert any("online delivery" in item.prompt_text.lower() for item in items_v3)
