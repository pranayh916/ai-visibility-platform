"""Phase 3 security, RBAC, cross-tenant isolation & live PostgreSQL 18 RLS tests under avp_app."""

from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from core.db import clear_tenant_rls_context, set_tenant_rls_context
from core.entities.service import create_business
from core.identity.models import Membership
from core.identity.rbac import RoleName
from core.identity.service import create_tenant, upsert_user_from_identity
from core.truth_sync.models import DriftRecord, TruthSource
from core.truth_sync.registry import register_truth_source


def _login(client: TestClient, email: str, name: str) -> str:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    return resp.json()["tenants"][0]["id"]


def test_phase3_rbac_and_cross_tenant_isolation(client: TestClient, db_session: Session) -> None:
    tenant_a = _login(client, "p3-sec-owner@example.com", "Owner A")
    hdr_a = {"X-Tenant-ID": tenant_a}
    biz_a = client.post(
        "/api/businesses", headers=hdr_a, json={"name": "Sec A HVAC", "trade_category": "hvac"}
    ).json()
    src_a = client.post(
        f"/v1/businesses/{biz_a['id']}/truth-sources",
        headers=hdr_a,
        json={"source_type": "official_website", "source_name": "Site A", "source_url": "https://a.example"},
    ).json()
    drift_a = DriftRecord(
        tenant_id=uuid.UUID(tenant_a),
        business_id=uuid.UUID(biz_a["id"]),
        fact_key="primary_phone",
        previous_value="111",
        newly_observed_value="222",
        drift_category="value_drift",
        severity="high",
        confidence=0.9,
    )
    db_session.add(drift_a)
    db_session.commit()

    # Tenant B cannot read Tenant A truth source or drift
    tenant_b = _login(client, "p3-sec-b@example.com", "User B")
    hdr_b = {"X-Tenant-ID": tenant_b}
    assert client.get(f"/v1/truth-sources/{src_a['id']}", headers=hdr_b).status_code == 404
    assert client.get(f"/v1/drifts/{drift_a.id}", headers=hdr_b).status_code == 404

    # Member in Tenant A cannot confirm/dismiss drift (requires fact:verify -> 403)
    _login(client, "p3-member@example.com", "Member A")
    m_user = upsert_user_from_identity(
        db_session,
        oidc_subject="dev-local:p3-member@example.com",
        email="p3-member@example.com",
        full_name="Member A",
    )
    db_session.add(
        Membership(
            tenant_id=uuid.UUID(tenant_a),
            user_id=m_user.id,
            role_name=RoleName.MEMBER.value,
            status="active",
        )
    )
    db_session.commit()
    assert (
        client.post(
            f"/v1/drifts/{drift_a.id}/confirm", headers=hdr_a, json={"notes": "Member attempt"}
        ).status_code
        == 403
    )

    # Viewer in Tenant A can read but cannot register truth sources (403)
    _login(client, "p3-viewer@example.com", "Viewer A")
    v_user = upsert_user_from_identity(
        db_session,
        oidc_subject="dev-local:p3-viewer@example.com",
        email="p3-viewer@example.com",
        full_name="Viewer A",
    )
    db_session.add(
        Membership(
            tenant_id=uuid.UUID(tenant_a),
            user_id=v_user.id,
            role_name=RoleName.VIEWER.value,
            status="active",
        )
    )
    db_session.commit()
    assert client.get(f"/v1/truth-sources/{src_a['id']}", headers=hdr_a).status_code == 200
    assert (
        client.post(
            f"/v1/businesses/{biz_a['id']}/truth-sources",
            headers=hdr_a,
            json={"source_type": "official_website", "source_name": "Viewer Fail"},
        ).status_code
        == 403
    )


def test_phase3_live_postgresql_rls_with_avp_app() -> None:
    pg_app_url = os.getenv("TEST_POSTGRES_APP_URL")
    if not pg_app_url:
        pytest.skip("Set TEST_POSTGRES_APP_URL to run live PostgreSQL Phase 3 RLS tests.")

    engine = create_engine(pg_app_url, future=True)
    with Session(engine) as session:
        role_flags = session.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
        assert role_flags[0] is False and role_flags[1] is False

        u = upsert_user_from_identity(
            session,
            oidc_subject=f"p3-rls-{uuid.uuid4().hex}",
            email=f"p3-rls-{uuid.uuid4().hex}@example.com",
            full_name="P3 RLS Tester",
        )
        t_a = create_tenant(session, name=f"P3 RLS A {uuid.uuid4().hex[:6]}", owner=u)
        t_b = create_tenant(session, name=f"P3 RLS B {uuid.uuid4().hex[:6]}", owner=u)
        t_a_id, t_b_id = t_a.id, t_b.id

        biz_a = create_business(
            session, tenant_id=t_a_id, actor_user_id=u.id, name=f"P3BizA-{uuid.uuid4().hex[:6]}", trade_category="hvac"
        )
        biz_b = create_business(
            session, tenant_id=t_b_id, actor_user_id=u.id, name=f"P3BizB-{uuid.uuid4().hex[:6]}", trade_category="plumbing"
        )
        biz_b_id = biz_b.id
        src_a = register_truth_source(
            session,
            tenant_id=t_a_id,
            business_id=biz_a.id,
            actor_user_id=u.id,
            source_type="official_website",
            source_name="PG Source A",
            source_url="https://a.example",
        )
        src_b = register_truth_source(
            session,
            tenant_id=t_b_id,
            business_id=biz_b_id,
            actor_user_id=u.id,
            source_type="official_website",
            source_name="PG Source B",
            source_url="https://b.example",
        )
        src_a_id, src_b_id = src_a.id, src_b.id
        session.commit()

        # Missing tenant context hides all TruthSource rows
        clear_tenant_rls_context(session)
        assert session.query(TruthSource).filter(TruthSource.id.in_([src_a_id, src_b_id])).count() == 0

        # Tenant A context sees only src_a and cannot insert DriftRecord for Tenant B
        set_tenant_rls_context(session, t_a_id)
        vis_ids = {s.id for s in session.query(TruthSource).all()}
        assert src_a_id in vis_ids and src_b_id not in vis_ids

        with pytest.raises((DBAPIError, IntegrityError)):
            session.add(
                DriftRecord(
                    tenant_id=t_b_id,
                    business_id=biz_b_id,
                    fact_key="primary_phone",
                    drift_category="value_drift",
                    severity="high",
                    confidence=0.9,
                )
            )
            session.flush()
        session.rollback()
    engine.dispose()
