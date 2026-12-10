"""Unit tests for Phase 2 AI Fact Intelligence (SSRF + unverified drafts) and Celery tasks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy.orm import Session

from browser.fetcher import SecureWebsiteFetcher
from browser.policies import SSRFBlockedError
from core.entities.service import create_business
from core.facts.ai_intelligence import extract_facts_assisted
from core.facts.models import Fact
from core.facts.vault import create_fact
from core.identity.service import create_tenant, upsert_user_from_identity
from workers.celery_app import celery_app
from workers.tasks.fact_tasks import (
    check_fact_expirations_task,
    generate_discrepancy_findings_task,
)


def test_ai_fact_extraction_preserves_evidence_marks_unverified_and_enforces_ssrf(
    db_session: Session,
) -> None:
    user = upsert_user_from_identity(
        db_session, oidc_subject="ai-ext-u", email="ai-ext@example.com", full_name="AI Tester"
    )
    tenant = create_tenant(db_session, name="AI Extract Tenant", owner=user)
    biz = create_business(
        db_session, tenant_id=tenant.id, actor_user_id=user.id, name="Dayton Air", trade_category="hvac"
    )
    db_session.commit()

    html = (
        '<html><head><script type="application/ld+json">'
        '{"@context":"https://schema.org","@type":"LocalBusiness","name":"Dayton Air",'
        '"telephone":"(937) 555-0188","openingHours":"Mo-Su 00:00-23:59"}'
        "</script></head><body>Dayton Air</body></html>"
    )

    def _handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/robots.txt"):
            return httpx.Response(200, headers={"content-type": "text/plain"}, content=b"User-agent: *\nAllow: /\n")
        return httpx.Response(200, headers={"content-type": "text/html"}, content=html.encode())

    fetcher = SecureWebsiteFetcher(
        dns_resolver=lambda _h, _p: ["93.184.216.34"],
        transport=httpx.MockTransport(_handler),
    )

    result = extract_facts_assisted(
        db_session,
        tenant_id=tenant.id,
        business_id=biz.id,
        actor_user_id=user.id,
        website_url="https://daytonair.example.com/",
        fetcher=fetcher,
        persist_as_drafts=True,
    )
    db_session.commit()

    assert len(result.created_fact_ids) == 3
    for fid in result.created_fact_ids:
        fact = db_session.get(Fact, fid)
        assert fact is not None
        assert fact.ai_generated is True
        assert fact.verification_status == "draft"  # NEVER auto-approved

    # SSRF protection blocks internal metadata URL
    with pytest.raises(SSRFBlockedError):
        extract_facts_assisted(
            db_session,
            tenant_id=tenant.id,
            business_id=biz.id,
            actor_user_id=user.id,
            website_url="http://169.254.169.254/latest/meta-data/",
            fetcher=fetcher,
        )


def test_phase2_celery_expiration_and_findings_tasks(db_session: Session) -> None:
    celery_app.conf.task_always_eager = True
    user = upsert_user_from_identity(
        db_session, oidc_subject="cel-p2", email="cel-p2@example.com", full_name="Celery P2"
    )
    tenant = create_tenant(db_session, name="Celery P2 Tenant", owner=user)
    biz = create_business(
        db_session, tenant_id=tenant.id, actor_user_id=user.id, name="Miami Plumbing", trade_category="plumbing"
    )
    create_fact(
        db_session,
        tenant_id=tenant.id,
        business_id=biz.id,
        actor_user_id=user.id,
        category="additional",
        fact_key="ohio_license",
        fact_value="OH-999",
        expires_at=datetime.now(UTC) - timedelta(days=1),
    )
    db_session.commit()

    exp_res = check_fact_expirations_task.apply(
        kwargs={"tenant_id": str(tenant.id), "idempotency_key": "exp-001"}
    ).get()
    assert exp_res["expired_facts"] == 1
    assert exp_res["deduplicated"] is False

    # Idempotency check
    exp_dup = check_fact_expirations_task.apply(
        kwargs={"tenant_id": str(tenant.id), "idempotency_key": "exp-001"}
    ).get()
    assert exp_dup["deduplicated"] is True

    find_res = generate_discrepancy_findings_task.apply(
        kwargs={
            "tenant_id": str(tenant.id),
            "business_id": str(biz.id),
            "actor_user_id": str(user.id),
            "idempotency_key": "find-001",
        }
    ).get()
    assert find_res["findings_created"] >= 4  # missing core keys + expired fact


def test_visible_html_extraction_without_jsonld_and_beat_dispatcher(
    db_session, monkeypatch
) -> None:
    from core.facts.ai_intelligence import extract_candidates_from_html
    from workers.celery_app import celery_app
    from workers.tasks.fact_tasks import dispatch_fact_expirations

    html = """
    <html>
      <head>
        <link rel="canonical" href="https://ordinary-plumbing.example/" />
        <script>var secret = "ignore script text";</script>
      </head>
      <body>
        <h1>Ordinary Plumbing Co</h1>
        <p>Unrelated blog paragraph that should not become a business fact.</p>
        <a href="tel:+1-555-0199">Call us</a>
        <a href="mailto:hello@ordinary-plumbing.example">Email us</a>
        <address>420 Oak St, Dayton, OH 45402</address>
      </body>
    </html>
    """
    cands = extract_candidates_from_html(html)
    by_key = {c.fact_key: c for c in cands}
    assert by_key["brand_name"].fact_value == "Ordinary Plumbing Co"
    assert by_key["primary_phone"].fact_value == "+1-555-0199"
    assert by_key["primary_email"].fact_value == "hello@ordinary-plumbing.example"
    assert by_key["street_address"].fact_value == "420 Oak St, Dayton, OH 45402"
    assert by_key["website"].fact_value == "https://ordinary-plumbing.example/"
    assert all("blog paragraph" not in c.fact_value for c in cands)

    assert "daily-fact-expiration-check" in (celery_app.conf.beat_schedule or {})

    user = upsert_user_from_identity(
        db_session, oidc_subject="beat-p2", email="beatp2@example.com", full_name="Beat P2"
    )
    tenant = create_tenant(db_session, name="Beat P2 Tenant", owner=user)
    biz = create_business(
        db_session, tenant_id=tenant.id, actor_user_id=user.id, name="Beat P2 Biz", trade_category="plumbing"
    )
    create_fact(
        db_session,
        tenant_id=tenant.id,
        business_id=biz.id,
        actor_user_id=user.id,
        category="policies",
        fact_key="license_number",
        fact_value="OH-EXP",
        expires_at=datetime.now(UTC) - timedelta(hours=2),
    )
    db_session.commit()

    dispatched_calls: list[dict[str, str]] = []
    monkeypatch.setattr(
        "workers.tasks.fact_tasks.check_fact_expirations_task.delay",
        lambda **kwargs: dispatched_calls.append(kwargs),
    )
    res = dispatch_fact_expirations.apply().get()
    assert res["dispatched"] >= 1
    assert any(c["tenant_id"] == str(tenant.id) for c in dispatched_calls)
