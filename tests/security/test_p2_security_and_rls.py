"""Phase 2 security, RBAC (Viewer/Member/Admin), cross-tenant isolation & live PostgreSQL RLS tests."""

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
from core.facts.models import FactChange, FactVersion
from core.facts.vault import create_fact
from core.identity.models import Membership
from core.identity.rbac import RoleName
from core.identity.service import create_tenant, upsert_user_from_identity


def _login(client: TestClient, email: str, name: str) -> str:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    return resp.json()["tenants"][0]["id"]


def test_phase2_rbac_and_cross_tenant_isolation(client: TestClient, db_session: Session) -> None:
    tenant_a = _login(client, "p2-sec-owner@example.com", "Owner A")
    hdr_a = {"X-Tenant-ID": tenant_a}

    biz_a = client.post(
        "/api/businesses",
        headers=hdr_a,
        json={"name": "Tenant A Heating", "trade_category": "hvac"},
    ).json()
    ev_a = client.post(
        f"/v1/businesses/{biz_a['id']}/evidence",
        headers=hdr_a,
        json={"evidence_type": "official_website", "source_name": "Site", "source_url": "https://a.example"},
    ).json()
    fact_a = client.post(
        f"/v1/businesses/{biz_a['id']}/facts",
        headers=hdr_a,
        json={
            "category": "contact",
            "fact_key": "primary_phone",
            "fact_value": "555-0101",
            "evidence_ids": [ev_a["id"]],
        },
    ).json()
    ver_a = client.post(f"/v1/facts/{fact_a['id']}/submit-verification", headers=hdr_a).json()
    chg_a = client.post(
        f"/v1/businesses/{biz_a['id']}/changes",
        headers=hdr_a,
        json={"fact_id": fact_a["id"], "proposed_value": "555-0199", "reason": "Update phone"},
    ).json()

    # Tenant B user cannot read or approve Tenant A resources
    tenant_b = _login(client, "p2-sec-b@example.com", "User B")
    hdr_b = {"X-Tenant-ID": tenant_b}
    assert client.get(f"/v1/facts/{fact_a['id']}", headers=hdr_b).status_code == 404
    assert client.get(f"/v1/evidence/{ev_a['id']}", headers=hdr_b).status_code == 404
    assert (
        client.post(
            f"/v1/changes/{chg_a['id']}/approve", headers=hdr_b, json={"reason": "Cross-tenant hack"}
        ).status_code
        == 404
    )

    # Add a MEMBER to Tenant A: can create draft fact, CANNOT approve verification or change (403)
    _login(client, "p2-member@example.com", "Member A")
    member_user = upsert_user_from_identity(
        db_session,
        oidc_subject="dev-local:p2-member@example.com",
        email="p2-member@example.com",
        full_name="Member A",
    )
    db_session.add(
        Membership(
            tenant_id=uuid.UUID(tenant_a),
            user_id=member_user.id,
            role_name=RoleName.MEMBER.value,
            status="active",
        )
    )
    db_session.commit()

    assert (
        client.post(
            f"/v1/verifications/{ver_a['id']}/approve",
            headers=hdr_a,
            json={"reason": "Member trying to approve"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/v1/changes/{chg_a['id']}/approve",
            headers=hdr_a,
            json={"reason": "Member trying to approve change"},
        ).status_code
        == 403
    )

    # Add a VIEWER to Tenant A: can read, CANNOT create facts or approve anything (403)
    _login(client, "p2-viewer@example.com", "Viewer A")
    viewer_user = upsert_user_from_identity(
        db_session,
        oidc_subject="dev-local:p2-viewer@example.com",
        email="p2-viewer@example.com",
        full_name="Viewer A",
    )
    db_session.add(
        Membership(
            tenant_id=uuid.UUID(tenant_a),
            user_id=viewer_user.id,
            role_name=RoleName.VIEWER.value,
            status="active",
        )
    )
    db_session.commit()

    assert client.get(f"/v1/facts/{fact_a['id']}", headers=hdr_a).status_code == 200
    assert (
        client.post(
            f"/v1/businesses/{biz_a['id']}/facts",
            headers=hdr_a,
            json={"category": "contact", "fact_key": "email", "fact_value": "v@example.com"},
        ).status_code
        == 403
    )


def test_phase2_live_postgresql_rls_with_avp_app() -> None:
    pg_app_url = os.getenv("TEST_POSTGRES_APP_URL")
    if not pg_app_url:
        pytest.skip("Set TEST_POSTGRES_APP_URL to run live PostgreSQL Phase 2 RLS tests.")

    engine = create_engine(pg_app_url, future=True)
    with Session(engine) as session:
        role_flags = session.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
        assert role_flags[0] is False and role_flags[1] is False

        u = upsert_user_from_identity(
            session,
            oidc_subject=f"p2-rls-{uuid.uuid4().hex}",
            email=f"p2-rls-{uuid.uuid4().hex}@example.com",
            full_name="P2 RLS Tester",
        )
        t_a = create_tenant(session, name=f"P2 RLS A {uuid.uuid4().hex[:6]}", owner=u)
        t_b = create_tenant(session, name=f"P2 RLS B {uuid.uuid4().hex[:6]}", owner=u)
        t_a_id = t_a.id
        t_b_id = t_b.id

        biz_a = create_business(
            session, tenant_id=t_a_id, actor_user_id=u.id, name=f"BizA-{uuid.uuid4().hex[:6]}", trade_category="hvac"
        )
        biz_b = create_business(
            session, tenant_id=t_b_id, actor_user_id=u.id, name=f"BizB-{uuid.uuid4().hex[:6]}", trade_category="plumbing"
        )
        fact_a = create_fact(
            session,
            tenant_id=t_a_id,
            business_id=biz_a.id,
            actor_user_id=u.id,
            category="contact",
            fact_key="primary_phone",
            fact_value="937-555-1111",
        )
        fact_b = create_fact(
            session,
            tenant_id=t_b_id,
            business_id=biz_b.id,
            actor_user_id=u.id,
            category="contact",
            fact_key="primary_phone",
            fact_value="937-555-2222",
        )
        fact_a_id = fact_a.id
        fact_b_id = fact_b.id
        biz_b_id = biz_b.id
        session.commit()

        # Missing tenant context hides all Phase 2 rows
        clear_tenant_rls_context(session)
        assert session.query(FactVersion).filter(FactVersion.fact_id.in_([fact_a_id, fact_b_id])).count() == 0

        # Tenant A context sees only Tenant A versions & cannot insert FactChange for Tenant B fact
        set_tenant_rls_context(session, t_a_id)
        vis_versions = {v.fact_id for v in session.query(FactVersion).all()}
        assert fact_a_id in vis_versions
        assert fact_b_id not in vis_versions

        with pytest.raises((DBAPIError, IntegrityError)):
            session.add(
                FactChange(
                    tenant_id=t_b_id,
                    business_id=biz_b_id,
                    fact_id=fact_b_id,
                    existing_value="x",
                    proposed_value="y",
                    reason="cross-tenant insert attempt",
                )
            )
            session.flush()
        session.rollback()
    engine.dispose()
