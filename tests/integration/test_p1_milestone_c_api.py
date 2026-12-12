"""Integration tests for Phase 1 Milestone C APIs (P1-06 Claims & P1-07 Calibration)."""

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


def test_p1_06_and_p1_07_workflow_and_tenant_isolation(client: TestClient) -> None:
    t1, b1 = _setup_tenant_and_business(
        client, email="mc1@example.com", tenant_name="MC Tenant 1", biz_name="Dayton Comfort HVAC"
    )
    headers1 = {"X-Tenant-ID": t1}

    # Create panel + launch mock audit
    panel = client.post(
        f"/v1/businesses/{b1}/prompt-panels",
        headers=headers1,
        json={"reporting_period": "2026-12"},
    ).json()
    audit = client.post(
        "/v1/audits",
        headers={**headers1, "Idempotency-Key": "mc-audit-1"},
        json={
            "business_id": b1,
            "panel_id": panel["id"],
            "providers": ["gemini"],
            "repeated_runs": 1,
            "execution_mode": "mock",
            "run_async": False,
        },
    ).json()

    # Extract claims (idempotent)
    ext1 = client.post(f"/v1/audits/{audit['id']}/extract-claims", headers=headers1)
    assert ext1.status_code == 200
    claims = ext1.json()
    assert len(claims) == 20
    assert all(c["extraction_status"] == "succeeded" for c in claims)

    ext2 = client.post(f"/v1/audits/{audit['id']}/extract-claims", headers=headers1)
    assert ext2.status_code == 200
    assert [c["id"] for c in ext2.json()] == [c["id"] for c in claims]

    # Filter & adjudicate
    listed = client.get(f"/v1/claims?audit_id={audit['id']}&provider=gemini", headers=headers1)
    assert listed.status_code == 200
    assert len(listed.json()) == 20

    adj = client.patch(
        f"/v1/claims/{claims[0]['id']}/adjudicate",
        headers=headers1,
        json={
            "target_brand_mentioned": True,
            "brand_role": "recommended_provider",
            "competitor_mentions": [],
            "services_claimed": ["furnace repair"],
            "commercial_claims": [],
            "factual_claims": [],
        },
    )
    assert adj.status_code == 200
    assert adj.json()["adjudication_status"] == "corrected"

    # P1-07: Load sample calibration dataset & evaluate
    sample_resp = client.post("/v1/calibration/datasets/load-sample", headers=headers1)
    assert sample_resp.status_code == 201
    ds = sample_resp.json()
    assert ds["provenance"] == "synthetic_sample"
    assert ds["independently_human_reviewed"] is False

    eval_resp = client.get(f"/v1/calibration/datasets/{ds['id']}", headers=headers1)
    assert eval_resp.status_code == 200
    ev = eval_resp.json()
    assert ev["sample_size"] == 6
    assert ev["mention_agreement_count"] == 5
    assert ev["mention_agreement_rate"] == 0.8333
    assert ev["role_agreement_count"] == 4
    assert ev["role_agreement_rate"] == 0.6667

    # Reject synthetic_sample marked independently_human_reviewed=True
    bad_ds = client.post(
        "/v1/calibration/datasets",
        headers=headers1,
        json={
            "name": "Bad Provenance",
            "version": "v1",
            "provenance": "synthetic_sample",
            "independently_human_reviewed": True,
            "methodology": "Synthetic comparison test methodology.",
            "limitations": "Synthetic limitations description.",
            "pairs": [
                {
                    "provider": "gemini",
                    "model": "gemini-2.0-flash",
                    "prompt_text": "Test prompt text?",
                    "observed_on": "2026-12-01",
                    "api_brand_mentioned": True,
                    "consumer_brand_mentioned": True,
                    "api_brand_role": "recommended_provider",
                    "consumer_brand_role": "recommended_provider",
                }
            ],
        },
    )
    assert bad_ds.status_code == 400

    # Cross-tenant isolation
    t2, _b2 = _setup_tenant_and_business(
        client, email="mc2@example.com", tenant_name="MC Tenant 2", biz_name="Other HVAC"
    )
    assert client.get("/v1/claims", headers={"X-Tenant-ID": t2}).json() == []
    assert client.get("/v1/calibration/datasets", headers={"X-Tenant-ID": t2}).json() == []
    assert client.get(f"/v1/calibration/datasets/{ds['id']}", headers={"X-Tenant-ID": t2}).status_code == 404
