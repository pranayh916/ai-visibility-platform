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

from core.audits.calibration import load_sample_calibration_dataset
from core.audits.models import (
    AuditRun,
    CalibrationDataset,
    CalibrationPair,
    ExtractedClaim,
    ProbeSchedule,
    PromptPanel,
    Scorecard,
    ShareLink,
    ShareOfAnswersReport,
    TechnicalAuditRun,
    TechnicalFinding,
)
from core.audits.panels import create_prompt_panel_for_business
from core.audits.scorecard import generate_scorecard
from core.audits.share_links import create_share_link, resolve_public_share_scorecard
from core.audits.share_of_answers import compute_and_store_share_of_answers
from core.config import get_settings
from core.db import clear_tenant_rls_context, set_tenant_rls_context
from core.entities.models import Business, BusinessLocation
from core.entities.service import create_business, get_business, list_businesses
from core.identity.service import create_tenant, upsert_user_from_identity
from core.integrations.gsc import connect_gsc_mock
from core.integrations.models import IntegrationConnection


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
        t_b_id = t_b.id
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

        # 4. Milestone A tables (e.g., integration_connections) enforce RLS
        set_tenant_rls_context(session, t_a_id)
        conn_a = connect_gsc_mock(session, tenant_id=t_a_id, business_id=biz_a_id)
        conn_a_id = conn_a.id
        session.commit()

        set_tenant_rls_context(session, t_b_id)
        assert session.query(IntegrationConnection).filter(IntegrationConnection.id == conn_a_id).count() == 0

        # 5. Milestone B tables (prompt_panels, probe_schedules, audit_runs) enforce RLS
        set_tenant_rls_context(session, t_a_id)
        biz_a_obj = session.get(Business, biz_a_id)
        assert biz_a_obj is not None
        panel_a = create_prompt_panel_for_business(
            session,
            tenant_id=t_a_id,
            business=biz_a_obj,
            actor_user_id=u.id,
            reporting_period="2026-12",
        )
        panel_a_id = panel_a.id
        session.commit()

        set_tenant_rls_context(session, t_b_id)
        assert session.query(PromptPanel).filter(PromptPanel.id == panel_a_id).count() == 0
        assert session.query(ProbeSchedule).count() == 0
        assert session.query(AuditRun).count() == 0

        # 6. Milestone C tables (extracted_claims, calibration_datasets, calibration_pairs) enforce RLS
        set_tenant_rls_context(session, t_a_id)
        ds_a = load_sample_calibration_dataset(session, tenant_id=t_a_id, actor_user_id=u.id)
        ds_a_id = ds_a.id
        session.commit()

        set_tenant_rls_context(session, t_b_id)
        assert session.query(CalibrationDataset).filter(CalibrationDataset.id == ds_a_id).count() == 0
        assert session.query(CalibrationPair).count() == 0
        assert session.query(ExtractedClaim).count() == 0

        # 7. Milestone D tables (technical_audit_runs, technical_findings, share_of_answers_reports) enforce RLS
        set_tenant_rls_context(session, t_a_id)
        soa_a = compute_and_store_share_of_answers(session, tenant_id=t_a_id, business_id=biz_a_id)
        soa_a_id = soa_a.id
        session.commit()

        set_tenant_rls_context(session, t_b_id)
        assert session.query(ShareOfAnswersReport).filter(ShareOfAnswersReport.id == soa_a_id).count() == 0
        assert session.query(TechnicalAuditRun).count() == 0
        assert session.query(TechnicalFinding).count() == 0

        # 8. Milestone E tables (scorecards, share_links) enforce RLS + public resolve works
        set_tenant_rls_context(session, t_a_id)
        sc_a = generate_scorecard(
            session,
            tenant_id=t_a_id,
            business_id=biz_a_id,
            actor_user_id=u.id,
            settings=get_settings(),
        )
        sc_a_id = sc_a.id
        _link_a, pub_tok = create_share_link(
            session,
            tenant_id=t_a_id,
            scorecard_id=sc_a_id,
            expires_in_hours=24,
            actor_user_id=u.id,
        )
        session.commit()

        set_tenant_rls_context(session, t_b_id)
        assert session.query(Scorecard).filter(Scorecard.id == sc_a_id).count() == 0
        assert session.query(ShareLink).count() == 0

        clear_tenant_rls_context(session)
        pub_dto = resolve_public_share_scorecard(session, token=pub_tok)
        assert pub_dto["business_name"] == "PG Biz A"
    engine.dispose()
