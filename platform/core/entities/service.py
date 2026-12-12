"""Business entity domain service with tenant isolation and audit logging."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db import set_tenant_rls_context
from core.entities.models import Business, BusinessWebsite
from core.identity.service import record_audit_event


def list_businesses(db: Session, *, tenant_id: uuid.UUID) -> list[Business]:
    set_tenant_rls_context(db, tenant_id)
    stmt = select(Business).where(Business.tenant_id == tenant_id).order_by(Business.created_at.desc())
    return list(db.scalars(stmt).all())


def get_business(db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID) -> Business | None:
    set_tenant_rls_context(db, tenant_id)
    return db.scalar(
        select(Business).where(Business.tenant_id == tenant_id, Business.id == business_id)
    )


def create_business(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    name: str,
    trade_category: str,
    description: str | None = None,
    primary_website_url: str | None = None,
    city: str | None = None,
    state: str | None = None,
    country: str | None = None,
    branches: list[str] | None = None,
    products: list[str] | None = None,
    services: list[str] | None = None,
    target_audience: str | None = None,
    service_areas: list[str] | None = None,
) -> Business:
    set_tenant_rls_context(db, tenant_id)
    business = Business(
        tenant_id=tenant_id,
        name=name.strip(),
        trade_category=trade_category.strip(),
        description=description.strip() if description and description.strip() else None,
        primary_website_url=primary_website_url.strip() if primary_website_url else None,
        city=city.strip() if city else None,
        state=state.strip() if state else None,
        country=country.strip() if country else None,
        branches=[b.strip() for b in (branches or []) if b.strip()],
        products=[p.strip() for p in (products or []) if p.strip()],
        services=[s.strip() for s in (services or []) if s.strip()],
        target_audience=target_audience.strip() if target_audience else None,
        service_areas=[a.strip() for a in (service_areas or []) if a.strip()],
        profile_version=1,
    )
    db.add(business)
    db.flush()

    if business.primary_website_url:
        db.add(
            BusinessWebsite(
                tenant_id=tenant_id,
                business_id=business.id,
                url=business.primary_website_url,
                is_primary=True,
            )
        )
        db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="business.created",
        resource_type="business",
        resource_id=str(business.id),
        details={"name": business.name, "trade_category": business.trade_category},
    )
    return business


def update_business(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    business: Business,
    name: str | None = None,
    trade_category: str | None = None,
    description: str | None = None,
    primary_website_url: str | None = None,
    city: str | None = None,
    state: str | None = None,
    country: str | None = None,
    branches: list[str] | None = None,
    products: list[str] | None = None,
    services: list[str] | None = None,
    target_audience: str | None = None,
    service_areas: list[str] | None = None,
    status: str | None = None,
) -> Business:
    set_tenant_rls_context(db, tenant_id)
    changes: dict[str, object] = {}
    if name is not None:
        business.name = name.strip()
        changes["name"] = business.name
    if trade_category is not None:
        business.trade_category = trade_category.strip()
        changes["trade_category"] = business.trade_category
    if description is not None:
        business.description = description.strip() or None
        changes["description"] = business.description
    if primary_website_url is not None:
        business.primary_website_url = primary_website_url.strip() or None
        changes["primary_website_url"] = business.primary_website_url
    if city is not None:
        business.city = city.strip() or None
        changes["city"] = business.city
    if state is not None:
        business.state = state.strip() or None
        changes["state"] = business.state
    if country is not None:
        business.country = country.strip() or None
        changes["country"] = business.country
    if branches is not None:
        business.branches = [b.strip() for b in branches if b.strip()]
        changes["branches"] = business.branches
    if products is not None:
        business.products = [p.strip() for p in products if p.strip()]
        changes["products"] = business.products
    if services is not None:
        business.services = [s.strip() for s in services if s.strip()]
        changes["services"] = business.services
    if target_audience is not None:
        business.target_audience = target_audience.strip() or None
        changes["target_audience"] = business.target_audience
    if service_areas is not None:
        business.service_areas = [a.strip() for a in service_areas if a.strip()]
        changes["service_areas"] = business.service_areas
    if status is not None:
        business.status = status
        changes["status"] = business.status
    if changes:
        business.profile_version = (business.profile_version or 1) + 1
        changes["profile_version"] = business.profile_version
    db.flush()

    from core.agent_layer.read_service import invalidate_agent_read_cache

    invalidate_agent_read_cache(tenant_id, business.id)

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="business.updated",
        resource_type="business",
        resource_id=str(business.id),
        details=changes,
    )
    return business
