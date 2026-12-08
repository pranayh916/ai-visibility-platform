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
    primary_website_url: str | None = None,
    city: str | None = None,
    state: str | None = None,
) -> Business:
    set_tenant_rls_context(db, tenant_id)
    business = Business(
        tenant_id=tenant_id,
        name=name.strip(),
        trade_category=trade_category.strip(),
        primary_website_url=primary_website_url.strip() if primary_website_url else None,
        city=city.strip() if city else None,
        state=state.strip() if state else None,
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
    primary_website_url: str | None = None,
    city: str | None = None,
    state: str | None = None,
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
    if primary_website_url is not None:
        business.primary_website_url = primary_website_url.strip() or None
        changes["primary_website_url"] = business.primary_website_url
    if city is not None:
        business.city = city.strip() or None
        changes["city"] = business.city
    if state is not None:
        business.state = state.strip() or None
        changes["state"] = business.state
    if status is not None:
        business.status = status
        changes["status"] = business.status
    db.flush()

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
