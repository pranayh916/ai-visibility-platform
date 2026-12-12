"""Integration tests for Phase 1 Milestone B APIs (P1-04 Prompt Panels & P1-05 Probe Scheduler)."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _setup_tenant_and_business(
    client: TestClient, *, email: str, tenant_name: str, biz_name: str
) -> tuple[str, str]:
    cb = client.get(
        "/api/auth/callback",
        params={"code": f"code-{email}", "dev_email": email, "dev_name": "Tester"},
    )
    assert cb.status_code == 200
    t_resp = client.post("/api/tenants", json={"name": tenant_name})
    assert t_resp.status_code == 201
    tenant_id = t_resp.json()["id"]

    b_resp = client.post(
        "/api/businesses",
        headers={"X-Tenant-ID": tenant_id},
        json={
            "name": biz_name,
            "trade_category": "hvac",
            "city": "Dayton",
            "state": "OH",
            "services": ["Furnace Repair"],
        },
    )
    assert b_resp.status_code == 201
    return tenant_id, b_resp.json()["id"]


def test_p1_04_prompt_panel_lifecycle_freeze_and_versioning(client: TestClient) -> None:
    t1, b1 = _setup_tenant_and_business(
        client, email="panel@example.com", tenant_name="Panel Tenant", biz_name="Panel HVAC"
    )
    headers = {"X-Tenant-ID": t1}

    # Generate 20-prompt panel
    create_resp = client.post(
        f"/v1/businesses/{b1}/prompt-panels",
        headers=headers,
        json={"reporting_period": "2026-12"},
    )
    assert create_resp.status_code == 201
    panel = create_resp.json()
    assert panel["panel_version"] == 1
    assert panel["status"] == "draft"
    assert len(panel["items"]) == 20
    panel_id = panel["id"]
    first_item_id = panel["items"][0]["id"]

    # Edit draft prompt
    edit_resp = client.patch(
        f"/v1/prompt-panels/{panel_id}/items/{first_item_id}",
        headers=headers,
        json={"prompt_text": "Updated HVAC emergency repair prompt in Dayton, OH?"},
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["is_edited"] is True

    # Freeze panel
    freeze_resp = client.post(f"/v1/prompt-panels/{panel_id}/freeze", headers=headers)
    assert freeze_resp.status_code == 200
    assert freeze_resp.json()["status"] == "frozen"
    assert freeze_resp.json()["frozen_at"] is not None

    # Attempting to modify a frozen panel must fail with 409 Conflict
    blocked_resp = client.patch(
        f"/v1/prompt-panels/{panel_id}/items/{first_item_id}",
        headers=headers,
        json={"prompt_text": "Should be rejected because panel is frozen"},
    )
    assert blocked_resp.status_code == 409

    # Create new version from frozen panel
    ver2_resp = client.post(f"/v1/prompt-panels/{panel_id}/new-version", headers=headers)
    assert ver2_resp.status_code == 201
    ver2 = ver2_resp.json()
    assert ver2["panel_version"] == 2
    assert ver2["status"] == "draft"
    assert ver2["parent_panel_id"] == panel_id
    assert len(ver2["items"]) == 20

    # List panels preserves both v1 and v2
    list_resp = client.get(f"/v1/businesses/{b1}/prompt-panels", headers=headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 2


def test_p1_05_audit_execution_budget_idempotency_and_schedules(client: TestClient) -> None:
    t1, b1 = _setup_tenant_and_business(
        client, email="sched@example.com", tenant_name="Sched Tenant", biz_name="Sched HVAC"
    )
    headers = {"X-Tenant-ID": t1}

    panel_resp = client.post(
        f"/v1/businesses/{b1}/prompt-panels",
        headers=headers,
        json={"reporting_period": "2026-12"},
    )
    panel_id = panel_resp.json()["id"]

    # 1. Mock audit with repeated_runs=2 and budget cap (1000 micro-USD -> 2 probes * 500, rest skipped)
    audit_resp = client.post(
        "/v1/audits",
        headers={**headers, "Idempotency-Key": "audit-budget-test-1"},
        json={
            "business_id": b1,
            "panel_id": panel_id,
            "providers": ["gemini"],
            "repeated_runs": 2,
            "execution_mode": "mock",
            "budget_limit_minor": 1000,
            "run_async": False,
        },
    )
    assert audit_resp.status_code == 201
    audit = audit_resp.json()
    assert audit["total_probes"] == 40
    assert audit["completed_probes"] == 2
    assert audit["skipped_probes"] == 38
    assert audit["spent_minor"] == 1000
    assert audit["status"] == "budget_exceeded"

    # Idempotency check returns same audit without re-executing
    idem_resp = client.post(
        "/v1/audits",
        headers={**headers, "Idempotency-Key": "audit-budget-test-1"},
        json={
            "business_id": b1,
            "panel_id": panel_id,
            "providers": ["gemini"],
            "repeated_runs": 2,
            "execution_mode": "mock",
            "budget_limit_minor": 1000,
            "run_async": False,
        },
    )
    assert idem_resp.status_code == 201
    assert idem_resp.json()["id"] == audit["id"]

    # 2. Live audit with unconfigured provider (perplexity) truthfully records not_configured
    live_resp = client.post(
        "/v1/audits",
        headers={**headers, "Idempotency-Key": "audit-live-unconfigured-1"},
        json={
            "business_id": b1,
            "panel_id": panel_id,
            "providers": ["perplexity"],
            "repeated_runs": 1,
            "execution_mode": "live",
            "run_async": False,
        },
    )
    assert live_resp.status_code == 201
    live_audit = live_resp.json()
    assert live_audit["failed_probes"] == 20
    assert all(o["status"] == "not_configured" for o in live_audit["observations"])

    # 3. Schedule validation (invalid timezone -> 400)
    bad_sched = client.post(
        "/v1/probe-schedules",
        headers=headers,
        json={
            "business_id": b1,
            "panel_id": panel_id,
            "name": "Bad TZ",
            "providers": ["gemini"],
            "frequency": "daily",
            "timezone": "Invalid/Zone",
            "execution_mode": "mock",
        },
    )
    assert bad_sched.status_code == 400

    # Valid schedule -> pause -> run-now -> cancel
    sched_resp = client.post(
        "/v1/probe-schedules",
        headers=headers,
        json={
            "business_id": b1,
            "panel_id": panel_id,
            "name": "Daily Mock Probe",
            "providers": ["gemini"],
            "frequency": "daily",
            "timezone": "America/New_York",
            "execution_mode": "mock",
            "enabled": True,
        },
    )
    assert sched_resp.status_code == 201
    sched_id = sched_resp.json()["id"]

    pause_resp = client.patch(
        f"/v1/probe-schedules/{sched_id}",
        headers=headers,
        json={"enabled": False},
    )
    assert pause_resp.status_code == 200
    assert pause_resp.json()["status"] == "paused"

    run_now = client.post(f"/v1/probe-schedules/{sched_id}/run-now", headers=headers)
    assert run_now.status_code == 200
    assert run_now.json()["completed_probes"] == 20

    cancel_resp = client.delete(f"/v1/probe-schedules/{sched_id}", headers=headers)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    # 4. Cross-tenant isolation
    t2, _b2 = _setup_tenant_and_business(
        client, email="sched2@example.com", tenant_name="Sched Tenant 2", biz_name="Other HVAC"
    )
    assert client.get(f"/v1/prompt-panels/{panel_id}", headers={"X-Tenant-ID": t2}).status_code == 404
    assert client.get(f"/v1/audits/{audit['id']}", headers={"X-Tenant-ID": t2}).status_code == 404
    assert client.get("/v1/probe-schedules", headers={"X-Tenant-ID": t2}).json() == []
