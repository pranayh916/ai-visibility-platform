"""Security, RBAC, and live PostgreSQL 18 RLS tests for Phase 4."""

from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from core.agent_layer.credentials import authenticate_agent_key, create_agent_credential, reset_rate_limits
from core.agent_layer.models import AgentAccessLog, AgentCredential, TestLabConfig, TestLabResult, TestLabRun
from core.db import set_tenant_rls_context
from core.entities.service import create_business
from core.identity.models import Membership
from core.identity.service import create_tenant, upsert_user_from_identity


def _login(client: TestClient, email: str, name: str) -> str:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    return resp.json()["tenants"][0]["id"]


def test_phase4_cross_tenant_and_rbac_isolation(client: TestClient, db_session: Session) -> None:
    reset_rate_limits()
    t1 = _login(client, "p4-sec-a@example.com", "Tenant A")
    h1 = {"X-Tenant-ID": t1}

    b1 = client.post("/api/businesses", headers=h1, json={"name": "Biz A", "trade_category": "hvac"}).json()
    b1_other = client.post("/api/businesses", headers=h1, json={"name": "Biz A2", "trade_category": "hvac"}).json()
    cred = client.post(
        "/v1/agent-credentials",
        headers=h1,
        json={"name": "Biz A Key", "business_id": b1["id"]},
    ).json()
    key_a = cred["plaintext_key"]

    cfg = client.post(
        f"/v1/businesses/{b1['id']}/test-lab/configs",
        headers=h1,
        json={"name": "A Suite", "questions": [{"question_text": "Name?", "expected_fact_keys": ["brand_name"]}]},
    ).json()
    run = client.post(f"/v1/test-lab/configs/{cfg['id']}/runs", headers=h1).json()

    t2 = _login(client, "p4-sec-b@example.com", "Tenant B")
    h2 = {"X-Tenant-ID": t2}
    b2 = client.post("/api/businesses", headers=h2, json={"name": "Biz B", "trade_category": "hvac"}).json()

    # Tenant A key cannot read Tenant B's business OR another business in Tenant A
    assert client.get(f"/v1/agent/businesses/{b2['id']}/facts", headers={"X-Agent-Key": key_a}).status_code == 403
    assert client.get(f"/v1/agent/businesses/{b1_other['id']}/facts", headers={"X-Agent-Key": key_a}).status_code == 403

    # Tenant B cannot list/revoke Tenant A's credentials or read Tenant A's Test Lab runs
    assert client.get("/v1/agent-credentials", headers=h2).json() == []
    assert client.post(f"/v1/agent-credentials/{cred['id']}/revoke", headers=h2).status_code == 404
    assert client.get(f"/v1/test-lab/runs/{run['id']}", headers=h2).status_code == 404

    # Viewer cannot create credentials or Test Lab configs
    viewer_id = _login(client, "p4-viewer@example.com", "Viewer")
    _ = viewer_id
    viewer = upsert_user_from_identity(db_session, oidc_subject="dev-p4-viewer", email="p4-viewer@example.com", full_name="Viewer")
    db_session.add(Membership(tenant_id=uuid.UUID(t1), user_id=viewer.id, role_name="viewer"))
    db_session.commit()

    # Switch viewer session to t1
    client.get("/api/auth/callback", params={"code": "dev-local-code", "dev_email": "p4-viewer@example.com", "dev_name": "Viewer"})
    assert client.post("/v1/agent-credentials", headers=h1, json={"name": "Nope"}).status_code == 403
    assert (
        client.post(
            f"/v1/businesses/{b1['id']}/test-lab/configs",
            headers=h1,
            json={"name": "Nope", "questions": [{"question_text": "Nope?", "expected_fact_keys": []}]},
        ).status_code
        == 403
    )


def test_phase4_live_postgresql_rls_with_avp_app() -> None:
    pg_url = os.getenv("TEST_POSTGRES_APP_URL")
    if not pg_url:
        pytest.skip("TEST_POSTGRES_APP_URL not set; skipping live PostgreSQL RLS test.")

    reset_rate_limits()
    engine = create_engine(pg_url, future=True)
    with Session(engine) as db:
        u1 = upsert_user_from_identity(db, oidc_subject=f"p4-rls-1-{uuid.uuid4()}", email=f"p4a-{uuid.uuid4()}@x.test", full_name="A")
        u2 = upsert_user_from_identity(db, oidc_subject=f"p4-rls-2-{uuid.uuid4()}", email=f"p4b-{uuid.uuid4()}@x.test", full_name="B")
        t1 = create_tenant(db, name="P4 RLS A", owner=u1)
        t2 = create_tenant(db, name="P4 RLS B", owner=u2)

        t1_id = t1.id
        t2_id = t2.id
        set_tenant_rls_context(db, t1_id)
        b1 = create_business(db, tenant_id=t1_id, actor_user_id=u1.id, name="P4 Biz A", trade_category="hvac")
        b1_id = b1.id
        cred1, raw1 = create_agent_credential(db, tenant_id=t1_id, actor_user_id=u1.id, name="PG Key A", business_id=b1_id)
        cfg1 = TestLabConfig(tenant_id=t1_id, business_id=b1_id, name="PG Suite A", questions=[{"id": "q1", "question_text": "Hi?"}])
        db.add(cfg1)
        db.flush()
        run1 = TestLabRun(
            tenant_id=t1_id, business_id=b1_id, config_id=cfg1.id, status="completed", provider="mock", idempotency_key=f"pg-{uuid.uuid4()}"
        )
        db.add(run1)
        db.flush()
        db.add(TestLabResult(tenant_id=t1_id, business_id=b1_id, run_id=run1.id, question_id="q1", question_text="Hi?", status="passed"))
        db.add(AgentAccessLog(tenant_id=t1_id, business_id=b1_id, credential_id=cred1.id, endpoint="/v1/agent/test", status_code=200))
        db.commit()

        # SECURITY DEFINER resolver works under avp_app and binds RLS to t1
        auth = authenticate_agent_key(db, raw_key=raw1, requested_business_id=b1_id)
        assert auth.tenant_id == t1_id

        # Switching to Tenant B hides all 5 Phase 4 tables under FORCE ROW LEVEL SECURITY
        set_tenant_rls_context(db, t2_id)
        assert db.scalars(select(AgentCredential)).all() == []
        assert db.scalars(select(AgentAccessLog)).all() == []
        assert db.scalars(select(TestLabConfig)).all() == []
        assert db.scalars(select(TestLabRun)).all() == []
        assert db.scalars(select(TestLabResult)).all() == []
