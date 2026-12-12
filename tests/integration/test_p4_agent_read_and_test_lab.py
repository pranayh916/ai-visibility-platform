"""Integration tests for Phase 4: Controlled Agent Read Layer & Test Lab."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.agent_layer.credentials import reset_rate_limits
from core.agent_layer.models import AgentCredential, TestLabRun
from core.facts.vault import create_fact
from core.truth_sync.models import DriftRecord
from workers.celery_app import celery_app
from workers.tasks.agent_lab_tasks import run_test_lab_task


def _login(client: TestClient, email: str, name: str) -> str:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    return resp.json()["tenants"][0]["id"]


def test_phase4_agent_read_layer_credentials_trust_filtering_and_test_lab(
    client: TestClient, db_session: Session
) -> None:
    reset_rate_limits()
    tenant_id = _login(client, "p4-owner@dayton.example", "P4 Owner")
    tid = uuid.UUID(tenant_id)
    headers = {"X-Tenant-ID": tenant_id}

    biz = client.post(
        "/api/businesses",
        headers=headers,
        json={"name": "Dayton Agent Plumbing", "trade_category": "plumbing", "city": "Dayton", "state": "OH"},
    ).json()
    bid = biz["id"]

    # Attach verified evidence and verified fact
    ev = client.post(
        f"/v1/businesses/{bid}/evidence",
        headers=headers,
        json={"evidence_type": "official_website", "source_name": "Official Site", "source_url": "https://dap.example"},
    ).json()
    f_phone = client.post(
        f"/v1/businesses/{bid}/facts",
        headers=headers,
        json={
            "category": "contact",
            "fact_key": "primary_phone",
            "fact_value": "(937) 555-0144",
            "evidence_ids": [ev["id"]],
        },
    ).json()
    ver = client.post(f"/v1/facts/{f_phone['id']}/submit-verification", headers=headers).json()
    assert (
        client.post(
            f"/v1/verifications/{ver['id']}/approve",
            headers=headers,
            json={"reason": "Confirmed official phone"},
        ).status_code
        == 200
    )

    db_session.add(
        DriftRecord(
            tenant_id=tid,
            business_id=uuid.UUID(bid),
            fact_id=uuid.UUID(f_phone["id"]),
            fact_key="primary_phone",
            previous_value="(937) 555-0144",
            newly_observed_value="(937) 555-0199",
            source_references=[{"source_url": "https://dap.example/contact"}],
            drift_category="value_changed",
            status="detected",
        )
    )
    db_session.commit()

    # Also add an unverified AI-generated draft and an expired fact (must NOT be exposed as verified)
    client.post(
        f"/v1/businesses/{bid}/facts",
        headers=headers,
        json={"category": "policies", "fact_key": "warranty", "fact_value": "Unverified Draft Warranty"},
    )
    create_fact(
        db_session,
        tenant_id=tid,
        business_id=uuid.UUID(bid),
        actor_user_id=uuid.UUID(f_phone["created_by_user_id"]),
        category="additional",
        fact_key="old_promo",
        fact_value="Expired 2020 Promo",
        expires_at=datetime.now(UTC) - timedelta(days=2),
    )
    db_session.commit()

    # Discovery endpoint
    disc = client.get("/v1/agent/discovery")
    assert disc.status_code == 200
    assert disc.json()["schema_version"] == "2026-12-01"

    # Issue Agent Credential (plaintext returned once, never stored in plaintext)
    cred_res = client.post(
        "/v1/agent-credentials",
        headers=headers,
        json={"name": "Dayton Support Agent", "business_id": bid, "rate_limit_per_minute": 3},
    )
    assert cred_res.status_code == 201
    cred_body = cred_res.json()
    raw_key = cred_body["plaintext_key"]
    assert raw_key.startswith("avp_ag_")

    stored = db_session.get(AgentCredential, uuid.UUID(cred_body["id"]))
    assert stored is not None and stored.key_hash != raw_key

    listed = client.get("/v1/agent-credentials", headers=headers).json()
    assert "plaintext_key" not in listed[0]

    # Agent reads verified facts
    read1 = client.get(
        f"/v1/agent/businesses/{bid}/facts",
        headers={"Authorization": f"Bearer {raw_key}"},
    )
    assert read1.status_code == 200
    data1 = read1.json()
    assert data1["returned_count"] == 1
    assert data1["facts"][0]["fact_key"] == "primary_phone"
    assert data1["facts"][0]["fact_value"] == "(937) 555-0144"
    assert len(data1["missing_or_unverified_keys"]) == 2  # warranty (draft) + old_promo (expired)
    assert data1["facts"][0]["evidence_refs"][0]["source_name"] == "Official Site"
    assert data1["location_display"] == "Dayton, OH"
    assert data1["country"] is None
    drift_alert = next(a for a in data1["conflict_alerts"] if a["category"] == "truth_sync")
    assert drift_alert["distinct_verified_values"] == []
    assert drift_alert["observed_values"] == ["(937) 555-0144", "(937) 555-0199"]
    assert drift_alert["source_references"][0]["source_url"] == "https://dap.example/contact"

    generated = client.post(f"/v1/businesses/{bid}/test-lab/generate-questions", headers=headers)
    assert generated.status_code == 200
    assert generated.json()["has_verified_facts"] is True
    assert generated.json()["questions"][0]["expected_fact_keys"] == ["primary_phone"]
    assert "Dayton Agent Plumbing" in generated.json()["questions"][0]["question_text"]

    # Access log recorded
    logs = client.get("/v1/agent-access-logs", headers=headers).json()
    assert len(logs) >= 1 and logs[0]["fact_count_returned"] == 1

    # Rate limit enforced on 4th request within 60s (limit=3)
    assert client.get(f"/v1/agent/businesses/{bid}/facts", headers={"X-Agent-Key": raw_key}).status_code == 200
    assert client.get(f"/v1/agent/businesses/{bid}/facts", headers={"X-Agent-Key": raw_key}).status_code == 200
    assert client.get(f"/v1/agent/businesses/{bid}/facts", headers={"X-Agent-Key": raw_key}).status_code == 429

    # Revoke credential -> 403 immediately
    reset_rate_limits()
    other_biz = client.post(
        "/api/businesses",
        headers=headers,
        json={"name": "Other Tenant Business", "trade_category": "custom"},
    ).json()
    assert client.get(
        f"/v1/agent/businesses/{other_biz['id']}/facts", headers={"X-Agent-Key": raw_key}
    ).status_code == 403
    assert client.get(
        f"/v1/agent/businesses/{bid}/facts", headers={"X-Agent-Key": "avp_ag_invalid"}
    ).status_code == 403
    rev = client.post(f"/v1/agent-credentials/{cred_body['id']}/revoke", headers=headers)
    assert rev.status_code == 200 and rev.json()["status"] == "revoked"
    assert client.get(f"/v1/agent/businesses/{bid}/facts", headers={"X-Agent-Key": raw_key}).status_code == 403

    # Test Lab: create config & run mock evaluation
    cfg = client.post(
        f"/v1/businesses/{bid}/test-lab/configs",
        headers=headers,
        json={
            "name": "Phone Verification Suite",
            "fact_categories": ["contact"],
            "questions": [
                {"id": "q1", "question_text": "What is the phone number?", "expected_fact_keys": ["primary_phone"]}
            ],
            "provider": "mock",
            "execution_mode": "mock",
        },
    ).json()

    run1 = client.post(f"/v1/test-lab/configs/{cfg['id']}/runs", headers=headers).json()
    assert run1["status"] == "completed"
    assert run1["overall_accuracy_score"] == 1.0
    assert run1["fact_coverage_score"] == 1.0

    det1 = client.get(f"/v1/test-lab/runs/{run1['id']}", headers=headers).json()
    assert det1["results"][0]["matched_facts"][0]["fact_key"] == "primary_phone"

    # Re-run preserves history & supports comparison
    run2 = client.post(f"/v1/test-lab/configs/{cfg['id']}/runs", headers=headers).json()
    assert run2["id"] != run1["id"]
    cmp = client.get(f"/v1/test-lab/runs/compare?run_a={run1['id']}&run_b={run2['id']}", headers=headers).json()
    assert cmp["accuracy_delta"] == 0.0
    assert cmp["regression_detected"] is False

    invalid_live_mock = client.post(
        f"/v1/businesses/{bid}/test-lab/configs",
        headers=headers,
        json={
            "name": "Invalid Mock Live Suite",
            "questions": [{"question_text": "Check verified details?", "expected_fact_keys": ["primary_phone"]}],
            "provider": "mock",
            "execution_mode": "live",
        },
    )
    assert invalid_live_mock.status_code == 400

    # Unconfigured live provider fails transparently (never fabricates answer)
    live_cfg = client.post(
        f"/v1/businesses/{bid}/test-lab/configs",
        headers=headers,
        json={
            "name": "Live Missing Key Suite",
            "fact_categories": ["contact"],
            "questions": [{"id": "q1", "question_text": "Phone?", "expected_fact_keys": ["primary_phone"]}],
            "provider": "openai",
            "execution_mode": "live",
        },
    ).json()
    live_run = client.post(f"/v1/test-lab/configs/{live_cfg['id']}/runs", headers=headers).json()
    assert live_run["status"] == "failed"
    assert live_run["failed_questions"] == 1
    live_det = client.get(f"/v1/test-lab/runs/{live_run['id']}", headers=headers).json()
    assert live_det["results"][0]["agent_response_text"] is None
    assert "not configured" in (live_det["results"][0]["error_message"] or "")

    # Celery task execution + idempotent deduplication
    celery_app.conf.task_always_eager = True
    queued = TestLabRun(
        tenant_id=tid,
        business_id=uuid.UUID(bid),
        config_id=uuid.UUID(cfg["id"]),
        status="queued",
        provider="mock",
        execution_mode="mock",
        total_questions=1,
        idempotency_key="tl-celery-001",
    )
    db_session.add(queued)
    db_session.commit()

    cel1 = run_test_lab_task.apply(
        kwargs={"tenant_id": tenant_id, "run_id": str(queued.id), "idempotency_key": "tl-celery-001"}
    ).get()
    assert cel1["deduplicated"] is False and cel1["status"] == "completed"
    cel2 = run_test_lab_task.apply(
        kwargs={"tenant_id": tenant_id, "run_id": str(queued.id), "idempotency_key": "tl-celery-001"}
    ).get()
    assert cel2["deduplicated"] is True
