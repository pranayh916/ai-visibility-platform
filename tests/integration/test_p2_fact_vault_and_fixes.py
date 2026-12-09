"""End-to-end API integration tests for Phase 2: Fact Vault, Versioning, Evidence, Verification, Findings & Verified Fixes."""

from __future__ import annotations

import base64

from fastapi.testclient import TestClient


def _login(client: TestClient, email: str, name: str) -> tuple[str, dict]:
    resp = client.get(
        "/api/auth/callback",
        params={"code": "dev-local-code", "dev_email": email, "dev_name": name},
    )
    assert resp.status_code == 200
    data = resp.json()
    return data["tenants"][0]["id"], data


def test_phase2_full_fact_vault_evidence_verification_and_fixes_lifecycle(
    client: TestClient,
) -> None:
    tenant_id, _ = _login(client, "p2-owner@dayton.example", "P2 Owner")
    headers = {"X-Tenant-ID": tenant_id}

    # 1. Create business
    biz = client.post(
        "/api/businesses",
        headers=headers,
        json={"name": "Gem City HVAC", "trade_category": "hvac", "city": "Dayton", "state": "OH"},
    ).json()
    bid = biz["id"]

    # 2. Upload file evidence (must start unverified) & download it back
    payload_bytes = b"Ohio HVAC Contractor License #OH-12345"
    ev_resp = client.post(
        f"/v1/businesses/{bid}/evidence/upload",
        headers=headers,
        json={
            "filename": "../../etc/ohio_license.txt",
            "content_type": "text/plain",
            "content_base64": base64.b64encode(payload_bytes).decode("ascii"),
            "evidence_type": "license_certification",
            "source_name": "Ohio License Document",
        },
    )
    assert ev_resp.status_code == 201
    ev = ev_resp.json()
    assert ev["verification_status"] == "unverified"
    assert "/" not in ev["original_filename"] and ".." not in ev["original_filename"]

    dl = client.get(f"/v1/evidence/{ev['id']}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.content == payload_bytes

    # Review evidence as Owner -> verified
    rev_ev = client.post(
        f"/v1/evidence/{ev['id']}/review",
        headers=headers,
        json={"decision": "verified", "notes": "Confirmed with Ohio eLicense portal."},
    )
    assert rev_ev.status_code == 200
    assert rev_ev.json()["verification_status"] == "verified"

    # 3. Create Fact with idempotency key -> v1 draft
    f1 = client.post(
        f"/v1/businesses/{bid}/facts",
        headers={**headers, "Idempotency-Key": "fact-create-1"},
        json={
            "category": "contact",
            "fact_key": "primary_phone",
            "fact_value": "(937) 555-0100",
            "evidence_ids": [ev["id"]],
        },
    )
    assert f1.status_code == 201
    fact = f1.json()
    assert fact["verification_status"] == "draft"
    assert fact["current_version"] == 1

    # Duplicate idempotency key returns identical fact
    f1_dup = client.post(
        f"/v1/businesses/{bid}/facts",
        headers={**headers, "Idempotency-Key": "fact-create-1"},
        json={
            "category": "contact",
            "fact_key": "primary_phone",
            "fact_value": "(937) 555-0100",
            "evidence_ids": [ev["id"]],
        },
    )
    assert f1_dup.status_code == 201
    assert f1_dup.json()["id"] == fact["id"]

    # 4. Submit for verification -> approve as human Owner -> fact becomes verified
    sub = client.post(f"/v1/facts/{fact['id']}/submit-verification", headers=headers)
    assert sub.status_code == 201
    ver_id = sub.json()["id"]

    appr = client.post(
        f"/v1/verifications/{ver_id}/approve",
        headers=headers,
        json={"reason": "Phone number matches verified official document."},
    )
    assert appr.status_code == 200
    assert appr.json()["status"] == "approved"

    detail = client.get(f"/v1/facts/{fact['id']}", headers=headers).json()
    assert detail["fact"]["verification_status"] == "verified"
    assert len(detail["evidence"]) == 1

    # 5. Create evidence-backed finding & propose a Verified Fix (Change)
    finding = client.post(
        f"/v1/businesses/{bid}/findings",
        headers=headers,
        json={
            "finding_type": "outdated_phone",
            "description": "AI responses list old phone number.",
            "severity": "high",
            "related_fact_id": fact["id"],
            "evidence_ids": [ev["id"]],
        },
    ).json()

    chg = client.post(
        f"/v1/businesses/{bid}/changes",
        headers=headers,
        json={
            "fact_id": fact["id"],
            "proposed_value": "(937) 555-0199",
            "reason": "Updated dispatch phone line",
            "related_finding_id": finding["id"],
            "evidence_ids": [ev["id"]],
        },
    ).json()
    assert chg["status"] == "pending_review"

    # Applying BEFORE approval must fail (400)
    bad_apply = client.post(f"/v1/changes/{chg['id']}/apply", headers=headers)
    assert bad_apply.status_code == 400

    # Approve then apply -> creates v2, updates Fact, resolves linked Finding
    assert (
        client.post(
            f"/v1/changes/{chg['id']}/approve",
            headers=headers,
            json={"reason": "Confirmed new dispatch phone."},
        ).status_code
        == 200
    )
    applied = client.post(f"/v1/changes/{chg['id']}/apply", headers=headers)
    assert applied.status_code == 200
    assert applied.json()["status"] == "applied"
    assert applied.json()["applied_version_number"] == 2

    # 6. Verify immutable version history preserves v1 and v2 + audit events
    versions = client.get(f"/v1/facts/{fact['id']}/versions", headers=headers).json()
    assert len(versions) == 2
    assert versions[0]["version_number"] == 2
    assert versions[0]["previous_value"] == "(937) 555-0100"
    assert versions[0]["new_value"] == "(937) 555-0199"
    assert versions[1]["version_number"] == 1

    hist = client.get(f"/v1/facts/{fact['id']}/history", headers=headers).json()
    assert len(hist["audit_events"]) >= 2

    # Linked finding was automatically resolved when verified fix was applied
    findings = client.get(f"/v1/businesses/{bid}/findings", headers=headers).json()
    assert findings[0]["status"] == "resolved"
