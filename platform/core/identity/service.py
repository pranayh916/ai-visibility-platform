"""Identity, Tenant, Membership, and Audit domain services (P0-03)."""

from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db import set_tenant_rls_context
from core.identity.models import AuditEvent, Membership, Role, Tenant, User
from core.identity.rbac import RoleName
from core.logging import correlation_id_var


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or f"tenant-{uuid.uuid4().hex[:8]}"


def ensure_seed_roles(db: Session) -> None:
    """Ensure base RBAC roles exist (helpful for SQLite unit tests without Alembic)."""
    existing = set(db.scalars(select(Role.name)).all())
    for role in RoleName:
        if role.value not in existing:
            db.add(Role(name=role.value, description=f"{role.value.title()} role"))
    db.flush()


def upsert_user_from_identity(
    db: Session,
    *,
    oidc_subject: str,
    email: str,
    full_name: str,
) -> User:
    user = db.scalar(select(User).where(User.oidc_subject == oidc_subject))
    if user is None:
        user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(oidc_subject=oidc_subject, email=email, full_name=full_name)
        db.add(user)
        db.flush()
    else:
        user.oidc_subject = oidc_subject
        user.email = email
        user.full_name = full_name
        db.flush()
    return user


def record_audit_event(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    event_type: str,
    resource_type: str,
    resource_id: str | None = None,
    details: dict[str, object] | None = None,
) -> AuditEvent:
    set_tenant_rls_context(db, tenant_id)
    evt = AuditEvent(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        resource_type=resource_type,
        resource_id=resource_id,
        correlation_id=correlation_id_var.get(),
        details=details or {},
    )
    db.add(evt)
    db.flush()
    return evt


def create_tenant(
    db: Session,
    *,
    name: str,
    owner: User,
    slug: str | None = None,
) -> Tenant:
    ensure_seed_roles(db)
    base_slug = _slugify(slug or name)
    candidate = base_slug
    if db.scalar(select(Tenant).where(Tenant.slug == candidate)) is not None:
        candidate = f"{base_slug}-{uuid.uuid4().hex[:6]}"

    tenant = Tenant(name=name.strip(), slug=candidate, owner_user_id=owner.id, status="active")
    db.add(tenant)
    db.flush()

    membership = Membership(
        tenant_id=tenant.id,
        user_id=owner.id,
        role_name=RoleName.OWNER.value,
        status="active",
    )
    db.add(membership)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant.id,
        actor_user_id=owner.id,
        event_type="tenant.created",
        resource_type="tenant",
        resource_id=str(tenant.id),
        details={"slug": tenant.slug, "name": tenant.name},
    )
    return tenant


def list_user_tenants(db: Session, user_id: uuid.UUID) -> list[tuple[Tenant, Membership]]:
    stmt = (
        select(Tenant, Membership)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .where(Membership.user_id == user_id, Membership.status == "active")
        .order_by(Tenant.created_at.asc())
    )
    return list(db.execute(stmt).tuples().all())


def get_membership(
    db: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> Membership | None:
    return db.scalar(
        select(Membership).where(
            Membership.tenant_id == tenant_id,
            Membership.user_id == user_id,
            Membership.status == "active",
        )
    )


def list_tenant_members(db: Session, tenant_id: uuid.UUID) -> list[tuple[User, Membership]]:
    stmt = (
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.tenant_id == tenant_id)
        .order_by(Membership.created_at.asc())
    )
    return list(db.execute(stmt).tuples().all())
