"""End-to-end tests for Phase 3: Truth Sources, Conditional HTTP, Drift Detection, AI Truth Check, 7 Agents & Reconciliation."""

from __future__ import annotations

import uuid

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from browser.fetcher import SecureWebsiteFetcher
from core.audits.models import AiObservation, AuditRun, ExtractedClaim, PromptPanel
from core.facts.models import Fact
from core.metering.models import OutboxEvent
from core.truth_sync.agents import MasterOrchestrator
from core.truth_sync.ai_truth_check import run_ai_answer_truth_check
from core.truth_sync.models import DriftRecord
from core.truth_sync.monitoring import check_truth_source
from workers.celery_app import celery_app
from workers.tasks.truth_sync_tasks import run_business_truth_sync_task


def _login(client: TestClient, email: str, name: str) -> str:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    return resp.json()["tenants"][0]["id"]


def test_phase3_truth_sync_conditional_http_drift_reconciliation_and_agents(
    client: TestClient, db_session: Session
) -> None:
    tenant_id = _login(client, "p3-owner@dayton.example", "P3 Owner")
    headers = {"X-Tenant-ID": tenant_id}

    biz = client.post(
        "/api/businesses",
        headers=headers,
        json={"name": "Dayton Truth Plumbing", "trade_category": "plumbing", "city": "Dayton", "state": "OH"},
    ).json()
    bid = biz["id"]

    # Create & verify a Phase 2 Fact (`primary_phone` = "(937) 555-0100")
    ev = client.post(
        f"/v1/businesses/{bid}/evidence",
        headers=headers,
        json={"evidence_type": "official_website", "source_name": "Initial Site", "source_url": "https://dtp.example"},
    ).json()
    fact = client.post(
        f"/v1/businesses/{bid}/facts",
        headers=headers,
        json={
            "category": "contact",
            "fact_key": "primary_phone",
            "fact_value": "(937) 555-0100",
            "evidence_ids": [ev["id"]],
        },
    ).json()
    ver = client.post(f"/v1/facts/{fact['id']}/submit-verification", headers=headers).json()
    assert (
        client.post(
            f"/v1/verifications/{ver['id']}/approve",
            headers=headers,
            json={"reason": "Verified initial phone"},
        ).status_code
        == 200
    )

    # 1. SSRF URL blocked on Truth Source registration
    bad_src = client.post(
        f"/v1/businesses/{bid}/truth-sources",
        headers=headers,
        json={
            "source_type": "official_website",
            "source_name": "Metadata Attack",
            "source_url": "http://169.254.169.254/latest/meta-data/",
        },
    )
    assert bad_src.status_code == 400

    # Register valid Truth Source
    src = client.post(
        f"/v1/businesses/{bid}/truth-sources",
        headers=headers,
        json={
            "source_type": "official_website",
            "source_name": "Official Website",
            "source_url": "https://dtp.example/",
            "trust_classification": "primary",
            "authority_scopes": ["contact", "additional"],
        },
    ).json()
    src_id = uuid.UUID(src["id"])
    tid = uuid.UUID(tenant_id)

    # 2. First check -> content shows CHANGED phone "(937) 555-0199" + ETag "v1"
    state = {"mode": "changed_phone"}

    def _handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/robots.txt"):
            return httpx.Response(200, headers={"content-type": "text/plain"}, content=b"User-agent: *\nAllow: /\n")
        if state["mode"] == "not_modified":
            assert req.headers.get("if-none-match") in ('"v1"', '"v2"')
            return httpx.Response(304, headers={"ETag": req.headers.get("if-none-match", '"v1"')})
        if state["mode"] == "outage":
            return httpx.Response(503, headers={"content-type": "text/plain"}, content=b"Service Unavailable")
        if state["mode"] == "missing_phone":
            html = '<html><script type="application/ld+json">{"@type":"LocalBusiness","name":"Dayton Truth Plumbing"}</script></html>'
            return httpx.Response(200, headers={"content-type": "text/html", "ETag": '"v2"'}, content=html.encode())
        html = (
            '<html><script type="application/ld+json">'
            '{"@type":"LocalBusiness","name":"Dayton Truth Plumbing","telephone":"(937) 555-0199"}'
            "</script></html>"
        )
        return httpx.Response(200, headers={"content-type": "text/html", "ETag": '"v1"'}, content=html.encode())

    fetcher = SecureWebsiteFetcher(
        dns_resolver=lambda _h, _p: ["93.184.216.34"],
        transport=httpx.MockTransport(_handler),
    )

    run1 = check_truth_source(db_session, tenant_id=tid, source_id=src_id, fetcher=fetcher)
    db_session.commit()
    assert run1.status == "succeeded_changed"
    assert run1.drifts_detected == 1

    # Verified fact MUST NOT be automatically overwritten!
    refreshed_fact = db_session.get(Fact, uuid.UUID(fact["id"]))
    assert refreshed_fact is not None and refreshed_fact.fact_value == "(937) 555-0100"

    # 3. Conditional HTTP 304 Not Modified -> succeeded_unchanged, 0 new drifts
    state["mode"] = "not_modified"
    run2 = check_truth_source(db_session, tenant_id=tid, source_id=src_id, fetcher=fetcher)
    db_session.commit()
    assert run2.status == "succeeded_unchanged"
    assert run2.http_status_code == 304
    assert run2.drifts_detected == 0

    # 4. Source outage (HTTP 503) -> failed_fetch, NEVER creates missing_info drift!
    state["mode"] = "outage"
    run3 = check_truth_source(db_session, tenant_id=tid, source_id=src_id, fetcher=fetcher)
    db_session.commit()
    assert run3.status == "failed_fetch"
    assert run3.drifts_detected == 0

    # 5. Missing phone on next valid 200 snapshot -> creates missing_info drift
    state["mode"] = "missing_phone"
    run4 = check_truth_source(db_session, tenant_id=tid, source_id=src_id, fetcher=fetcher)
    db_session.commit()
    assert run4.status == "succeeded_changed"
    assert run4.drifts_detected == 1

    # 6. Inspect Drift Detail + Explainable Score + Human Reconciliation -> Phase 2 Verified Fix
    drifts = client.get(f"/v1/businesses/{bid}/drifts", headers=headers).json()
    value_drift = next(d for d in drifts if d["drift_category"] == "value_drift")
    detail = client.get(f"/v1/drifts/{value_drift['id']}", headers=headers).json()
    assert detail["score"]["total_score"] >= 60
    assert "customer_facing_impact" in detail["score"]["factors"]

    assert (
        client.post(
            f"/v1/drifts/{value_drift['id']}/confirm",
            headers=headers,
            json={"notes": "Confirmed new phone number on website"},
        ).status_code
        == 200
    )
    prop = client.post(
        f"/v1/drifts/{value_drift['id']}/propose-fix",
        headers=headers,
        json={"reason": "Update primary_phone via Phase 2 Verified Fixes"},
    )
    assert prop.status_code == 201
    assert prop.json()["fact_change_id"] is not None

    # Idempotent Outbox notifications were recorded
    assert db_session.query(OutboxEvent).filter_by(tenant_id=tid).count() >= 1

    # 7. AI Answer Truth Check against Phase 1 ExtractedClaim
    panel = PromptPanel(
        tenant_id=tid,
        business_id=uuid.UUID(bid),
        panel_name="P3 Test Panel",
        reporting_period="2026-Q4",
        trade_category="plumbing",
        panel_version=1,
    )
    db_session.add(panel)
    db_session.flush()
    audit = AuditRun(
        tenant_id=tid,
        business_id=uuid.UUID(bid),
        panel_id=panel.id,
        panel_version=1,
        execution_mode="fixture",
        providers=["openai"],
        idempotency_key="p3-test-audit-run",
    )
    db_session.add(audit)
    db_session.flush()
    obs = AiObservation(
        tenant_id=tid,
        audit_run_id=audit.id,
        business_id=uuid.UUID(bid),
        panel_version=1,
        prompt_version="v1",
        prompt_text="Phone number?",
        provider="openai",
        model="gpt-4o-mini",
        status="succeeded",
        answer_text="Call (937) 555-9999.",
    )
    db_session.add(obs)
    db_session.flush()
    db_session.add(
        ExtractedClaim(
            tenant_id=tid,
            business_id=uuid.UUID(bid),
            audit_run_id=audit.id,
            observation_id=obs.id,
            provider="openai",
            model="gpt-4o-mini",
            extraction_model="re2-v1",
            parser_version="v1",
            target_brand_mentioned=True,
            brand_role="recommended",
            factual_claims=["Call Dayton Truth Plumbing at (937) 555-9999."],
            citations=[{"url": "https://directory.example"}],
        )
    )
    db_session.commit()

    ai_drifts = run_ai_answer_truth_check(db_session, tenant_id=tid, business_id=uuid.UUID(bid))
    db_session.commit()
    assert len(ai_drifts) == 1
    assert ai_drifts[0].drift_category == "ai_answer_drift"

    # 8. Seven-Agent MasterOrchestrator & idempotent Celery task
    celery_app.conf.task_always_eager = True
    state["mode"] = "not_modified"
    orch_report = MasterOrchestrator().run_business_truth_sync(
        db_session, tenant_id=tid, business_id=uuid.UUID(bid), fetcher=fetcher
    )
    db_session.commit()
    assert orch_report.agent == "MasterOrchestrator"
    assert orch_report.reconciliation.pending_reconciliation_count >= 1

    # Pause source so Celery task runs without live network
    client.patch(f"/v1/truth-sources/{src['id']}", headers=headers, json={"is_enabled": False})
    cel_res = run_business_truth_sync_task.apply(
        kwargs={"tenant_id": tenant_id, "business_id": bid, "idempotency_key": "p3-sync-001"}
    ).get()
    assert cel_res["deduplicated"] is False
    cel_dup = run_business_truth_sync_task.apply(
        kwargs={"tenant_id": tenant_id, "business_id": bid, "idempotency_key": "p3-sync-001"}
    ).get()
    assert cel_dup["deduplicated"] is True
    assert db_session.query(DriftRecord).filter_by(tenant_id=tid).count() >= 3
