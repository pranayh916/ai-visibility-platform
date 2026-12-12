"""Single validated Business Context loader (no hardcoded industry or location fallbacks)."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db import set_tenant_rls_context
from core.entities.models import Business


class BusinessContextError(ValueError):
    """Raised when a business cannot be resolved for the authenticated tenant."""


class BusinessContext(BaseModel):
    business_id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    trade_category: str
    description: str | None = None
    primary_website_url: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None
    branches: list[str] = Field(default_factory=list)
    products: list[str] = Field(default_factory=list)
    services: list[str] = Field(default_factory=list)
    target_audience: str | None = None
    service_areas: list[str] = Field(default_factory=list)
    profile_version: int = 1
    location_display: str | None = None
    missing_fields: list[str] = Field(default_factory=list)


def build_business_context(business: Business) -> BusinessContext:
    """Build a validated BusinessContext from a Business ORM row without inventing missing data."""
    loc_parts = [
        p.strip()
        for p in (business.city, business.state, business.country)
        if p and p.strip()
    ]
    location_display = ", ".join(loc_parts) if loc_parts else None

    missing: list[str] = []
    if not business.city:
        missing.append("city")
    if not business.state:
        missing.append("state")
    if not business.country:
        missing.append("country")
    if not business.primary_website_url:
        missing.append("primary_website_url")

    return BusinessContext(
        business_id=business.id,
        tenant_id=business.tenant_id,
        name=business.name,
        trade_category=business.trade_category,
        description=business.description,
        primary_website_url=business.primary_website_url,
        city=business.city,
        state=business.state,
        country=business.country,
        branches=list(business.branches or []),
        products=list(business.products or []),
        services=list(business.services or []),
        target_audience=business.target_audience,
        service_areas=list(business.service_areas or []),
        profile_version=business.profile_version,
        location_display=location_display,
        missing_fields=missing,
    )


def load_business_context(
    db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID
) -> BusinessContext:
    """Load and validate tenant-scoped BusinessContext from the database."""
    set_tenant_rls_context(db, tenant_id)
    biz = db.scalar(
        select(Business).where(Business.tenant_id == tenant_id, Business.id == business_id)
    )
    if biz is None:
        raise BusinessContextError("Business not found in active tenant.")
    return build_business_context(biz)
