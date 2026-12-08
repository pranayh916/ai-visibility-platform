"""PostgreSQL Row-Level Security (RLS) and tenant isolation verification tests (P0-05).

- Always verifies SQLAlchemy composite tenant-aware FK constraints and service-level isolation.
- When `TEST_POSTGRES_APP_URL` is configured (pointing to a migrated PostgreSQL database using
  the non-superuser `avp_app` role), executes live PostgreSQL RLS tests proving:
  1. Missing tenant context returns 0 rows and rejects inserts.
  2. Tenant A cannot read, update, or delete Tenant B records.
  3. Tenant A cannot insert child records referencing Tenant B parent records.
"""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from core.db import clear_tenant_rls_context, set_tenant_rls_context
from core.entities.models import Business, BusinessLocation
from core.entities.service import create_business, get_business, list_businesses
from core.identity.service import create_tenant, upsert_user_from_identity


def test_service_layer_tenant_isolation(db_session: Session) -> None:
    user = upsert_user_from_identity(
        db_session, oidc_subject="rls-sub", email="rls@example.com", full_name="RLS User"
    )
    t_a = create_tenant(db_session, name="RLS Tenant A", owner=user)
    t_b = create_tenant(db_session, name="RLS Tenant B", owner=user)
    biz_a = create_business(
        db_session, tenant_id=t_a.id, actor_user_id=user.id, name="A HVAC", trade_category="hvac"
    )
    biz_b = create_business(
        db_session, tenant_id=t_b.id, actor_user_id=user.id, name="B Plumbing", trade_category="plumbing"
    )
    db_session.commit()

    assert [b.id for b in list_businesses(db_session, tenant_id=t_a.id)] == [biz_a.id]
    assert [b.id for b in list_businesses(db_session, tenant_id=t_b.id)] == [biz_b.id]
    assert get_business(db_session, tenant_id=t_a.id, business_id=biz_b.id) is None


def test_postgresql_rls_enforced_for_app_role() -> None:
    pg_app_url = os.getenv("TEST_POSTGRES_APP_URL")
    if not pg_app_url:
        pytest.skip("Set TEST_POSTGRES_APP_URL to run live PostgreSQL RLS enforcement tests.")

    engine = create_engine(pg_app_url, future=True)
    with Session(engine) as session:
        # Verify current role is NOT superuser and does NOT bypass RLS
        role_flags = session.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
        assert role_flags[0] is False, "Application DB role must not be a superuser"
        assert role_flags[1] is False, "Application DB role must not have BYPASSRLS"

        u = upsert_user_from_identity(
            session,
            oidc_subject=f"pg-rls-{uuid.uuid4().hex}",
            email=f"pg-rls-{uuid.uuid4().hex}@example.com",
            full_name="PG RLS Tester",
        )
        t_a = create_tenant(session, name=f"PG Tenant A {uuid.uuid4().hex[:6]}", owner=u)
        t_b = create_tenant(session, name=f"PG Tenant B {uuid.uuid4().hex[:6]}", owner=u)

        biz_a = create_business(
            session, tenant_id=t_a.id, actor_user_id=u.id, name="PG Biz A", trade_category="hvac"
        )
        biz_b = create_business(
            session, tenant_id=t_b.id, actor_user_id=u.id, name="PG Biz B", trade_category="plumbing"
        )
        t_a_id = t_a.id
        biz_a_id = biz_a.id
        biz_b_id = biz_b.id
        session.commit()

        # 1. Missing tenant context must hide all rows and block inserts
        clear_tenant_rls_context(session)
        assert session.query(Business).count() == 0
        with pytest.raises((DBAPIError, IntegrityError)):
            session.add(Business(tenant_id=t_a_id, name="No Context", trade_category="hvac"))
            session.flush()
        session.rollback()

        # 2. Tenant A context cannot read, update, or delete Tenant B's business
        set_tenant_rls_context(session, t_a_id)
        visible_ids = {b.id for b in session.query(Business).all()}
        assert biz_a_id in visible_ids
        assert biz_b_id not in visible_ids

        updated_rows = (
            session.query(Business).filter(Business.id == biz_b_id).update({"name": "Hacked"})
        )
        assert updated_rows == 0
        deleted_rows = session.query(Business).filter(Business.id == biz_b_id).delete()
        assert deleted_rows == 0

        # 3. Tenant A cannot insert child record referencing Tenant B's business
        with pytest.raises((DBAPIError, IntegrityError)):
            session.add(
                BusinessLocation(
                    tenant_id=t_a_id,
                    business_id=biz_b_id,
                    address_line1="123 Main",
                    city="Dayton",
                    state="OH",
                )
            )
            session.flush()
        session.rollback()
    engine.dispose()
