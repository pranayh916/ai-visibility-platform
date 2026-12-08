"""AI Probe Scheduler & Audit Execution Engine (P1-05)."""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.audits.models import AiObservation, AuditRun, ProbeSchedule
from core.audits.panels import get_panel_with_items
from core.config import Settings
from core.connectors.base import (
    AIProviderConnector,
    Citation,
    CostInfo,
    MissingCredentialsError,
    PricingCatalog,
    ProviderError,
    ProviderRequest,
    ProviderResponse,
    ProviderTimeoutError,
    RateLimitError,
    TokenUsage,
)
from core.connectors.gemini_adapter import GeminiConnector
from core.connectors.openai_adapter import OpenAIConnector
from core.connectors.perplexity_adapter import PerplexityConnector
from core.evidence.models import EvidenceObject, EvidenceRecord
from core.evidence.storage import create_object_storage
from core.logging import get_logger
from core.metering.models import CostRecord

logger = get_logger(__name__)

VALID_PROVIDERS = ("openai", "gemini", "perplexity")
VALID_FREQUENCIES = ("once", "daily", "weekly", "interval_hours")


class SchedulerError(ValueError):
    """Base error for probe scheduling and audit runs."""


def validate_timezone_name(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise SchedulerError(f"Invalid IANA timezone '{tz_name}'.") from exc


def validate_providers(providers: list[str]) -> list[str]:
    if not providers:
        raise SchedulerError("At least one AI provider must be selected.")
    normalized: list[str] = []
    for p in providers:
        low = p.strip().lower()
        if low not in VALID_PROVIDERS:
            raise SchedulerError(f"Unsupported provider '{p}'. Valid: {VALID_PROVIDERS}.")
        if low not in normalized:
            normalized.append(low)
    return normalized


def compute_next_run_at(
    *,
    frequency: str,
    interval_hours: int | None,
    timezone_name: str,
    from_dt: datetime | None = None,
) -> datetime | None:
    tz = validate_timezone_name(timezone_name)
    now_local = (from_dt or datetime.now(UTC)).astimezone(tz)
    if frequency == "once":
        return None
    if frequency == "daily":
        return (now_local + timedelta(days=1)).astimezone(UTC)
    if frequency == "weekly":
        return (now_local + timedelta(weeks=1)).astimezone(UTC)
    if frequency == "interval_hours":
        hours = interval_hours or 24
        if hours < 1 or hours > 720:
            raise SchedulerError("interval_hours must be between 1 and 720.")
        return (now_local + timedelta(hours=hours)).astimezone(UTC)
    raise SchedulerError(f"Unsupported frequency '{frequency}'.")


def create_probe_schedule(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    panel_id: uuid.UUID,
    name: str,
    providers: list[str],
    frequency: str,
    interval_hours: int | None,
    repeated_runs: int,
    timezone_name: str,
    execution_mode: str,
    monthly_budget_minor: int | None,
    enabled: bool,
    actor_user_id: uuid.UUID | None,
) -> ProbeSchedule:
    panel, _ = get_panel_with_items(db, tenant_id=tenant_id, panel_id=panel_id)
    if panel.business_id != business_id:
        raise SchedulerError("Prompt panel does not belong to the specified business.")
    if frequency not in VALID_FREQUENCIES:
        raise SchedulerError(f"Unsupported frequency '{frequency}'.")
    if repeated_runs < 1 or repeated_runs > 10:
        raise SchedulerError("repeated_runs must be between 1 and 10.")
    if execution_mode not in {"live", "mock"}:
        raise SchedulerError("execution_mode must be 'live' or 'mock'.")

    clean_providers = validate_providers(providers)
    validate_timezone_name(timezone_name)
    next_run = (
        datetime.now(UTC)
        if frequency == "once" and enabled
        else compute_next_run_at(
            frequency=frequency,
            interval_hours=interval_hours,
            timezone_name=timezone_name,
        )
    )
    schedule = ProbeSchedule(
        tenant_id=tenant_id,
        business_id=business_id,
        panel_id=panel.id,
        name=name.strip(),
        providers=clean_providers,
        frequency=frequency,
        interval_hours=interval_hours if frequency == "interval_hours" else None,
        repeated_runs=repeated_runs,
        timezone=timezone_name,
        execution_mode=execution_mode,
        monthly_budget_minor=monthly_budget_minor,
        enabled=enabled,
        status="active" if enabled else "paused",
        next_run_at=next_run if enabled else None,
        created_by_user_id=actor_user_id,
    )
    db.add(schedule)
    db.flush()
    return schedule


def _build_connector(provider: str, settings: Settings, pricing: PricingCatalog) -> AIProviderConnector:
    if provider == "openai":
        return OpenAIConnector(
            api_key=settings.openai_api_key.get_secret_value(),
            default_model=settings.openai_default_model,
            timeout_seconds=settings.ai_request_timeout_seconds,
            pricing_catalog=pricing,
        )
    if provider == "gemini":
        return GeminiConnector(
            api_key=settings.gemini_api_key.get_secret_value(),
            default_model=settings.gemini_default_model,
            timeout_seconds=settings.ai_request_timeout_seconds,
            pricing_catalog=pricing,
        )
    if provider == "perplexity":
        return PerplexityConnector(
            api_key=settings.perplexity_api_key.get_secret_value(),
            default_model=settings.perplexity_default_model,
            timeout_seconds=settings.ai_request_timeout_seconds,
            pricing_catalog=pricing,
        )
    raise SchedulerError(f"Unsupported provider '{provider}'.")


def _mock_provider_response(provider: str, model: str, prompt: str) -> ProviderResponse:
    return ProviderResponse(
        provider=provider,
        model=model,
        prompt=prompt,
        answer_text=(
            f"[MOCK {provider.upper()}] For '{prompt}', homeowners typically compare licensed local "
            "providers based on response time, transparent pricing, and verified reviews."
        ),
        citations=[Citation(url="https://example.com/local-guide", title="Local Service Guide")],
        web_search_enabled=True,
        usage=TokenUsage(input_tokens=120, output_tokens=90, total_tokens=210),
        cost=CostInfo(amount_minor=500, currency_code="USD", cost_basis="estimated", pricing_version="mock"),
        status="succeeded",
        config_snapshot={"mode": "mock", "provider": provider, "model": model},
        raw_payload={"mock": True, "provider": provider, "model": model},
    )


def create_audit_run(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    panel_id: uuid.UUID,
    providers: list[str],
    repeated_runs: int,
    execution_mode: str,
    budget_limit_minor: int | None,
    idempotency_key: str,
    schedule_id: uuid.UUID | None = None,
) -> tuple[AuditRun, bool]:
    """Create or return an idempotent AuditRun for a PromptPanel."""
    existing = db.scalar(
        select(AuditRun).where(
            AuditRun.tenant_id == tenant_id,
            AuditRun.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        return existing, False

    panel, items = get_panel_with_items(db, tenant_id=tenant_id, panel_id=panel_id)
    if panel.business_id != business_id:
        raise SchedulerError("Prompt panel does not belong to the specified business.")
    if repeated_runs < 1 or repeated_runs > 10:
        raise SchedulerError("repeated_runs must be between 1 and 10.")
    if execution_mode not in {"live", "mock"}:
        raise SchedulerError("execution_mode must be 'live' or 'mock'.")

    clean_providers = validate_providers(providers)
    total_probes = len(items) * len(clean_providers) * repeated_runs

    audit = AuditRun(
        tenant_id=tenant_id,
        business_id=business_id,
        panel_id=panel.id,
        schedule_id=schedule_id,
        panel_version=panel.panel_version,
        execution_mode=execution_mode,
        providers=clean_providers,
        repeated_runs=repeated_runs,
        budget_limit_minor=budget_limit_minor,
        status="queued",
        total_probes=total_probes,
        idempotency_key=idempotency_key,
        config_snapshot={
            "panel_version": panel.panel_version,
            "panel_status": panel.status,
            "providers": clean_providers,
            "repeated_runs": repeated_runs,
            "execution_mode": execution_mode,
            "budget_limit_minor": budget_limit_minor,
        },
    )
    db.add(audit)
    db.flush()
    return audit, True


def _store_ai_evidence(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    audit_id: uuid.UUID,
    provider: str,
    model: str,
    raw_payload: dict[str, Any],
    settings: Settings,
) -> uuid.UUID:
    raw_bytes = json.dumps(raw_payload, default=str, separators=(",", ":")).encode("utf-8")
    storage = create_object_storage(settings)
    stored = storage.put_object(tenant_id=tenant_id, data=raw_bytes, content_type="application/json")
    ev_obj = db.scalar(
        select(EvidenceObject).where(
            EvidenceObject.tenant_id == tenant_id,
            EvidenceObject.object_key == stored.object_key,
        )
    )
    if ev_obj is None:
        ev_obj = EvidenceObject(
            tenant_id=tenant_id,
            object_key=stored.object_key,
            content_sha256=stored.content_sha256,
            content_type="application/json",
            byte_size=stored.byte_size,
            storage_backend=stored.storage_backend,
        )
        db.add(ev_obj)
        db.flush()

    ev_rec = EvidenceRecord(
        tenant_id=tenant_id,
        business_id=business_id,
        evidence_object_id=ev_obj.id,
        source_type="ai_response",
        source_ref=f"audit:{audit_id}:{provider}:{model}",
        content_sha256=stored.content_sha256,
        metadata_json={"audit_id": str(audit_id), "provider": provider, "model": model},
    )
    db.add(ev_rec)
    db.flush()
    return ev_rec.id


def execute_audit_run(
    db: Session,
    *,
    audit: AuditRun,
    settings: Settings,
    connector_overrides: dict[str, AIProviderConnector] | None = None,
    max_transient_retries: int = 2,
) -> AuditRun:
    """Execute all scheduled probes for an AuditRun within budget and deduplication guards."""
    if audit.status in {"completed", "completed_with_errors", "budget_exceeded"}:
        return audit

    audit.status = "running"
    audit.started_at = audit.started_at or datetime.now(UTC)
    db.flush()

    _, items = get_panel_with_items(db, tenant_id=audit.tenant_id, panel_id=audit.panel_id)
    pricing = PricingCatalog(settings.pricing_config_file)
    connectors = {
        p: (connector_overrides[p] if connector_overrides and p in connector_overrides else _build_connector(p, settings, pricing))
        for p in audit.providers
    }

    budget_exhausted = False
    for run_idx in range(1, audit.repeated_runs + 1):
        for item in items:
            for provider in audit.providers:
                # Deduplicate on retry
                existing_obs = db.scalar(
                    select(AiObservation).where(
                        AiObservation.tenant_id == audit.tenant_id,
                        AiObservation.audit_run_id == audit.id,
                        AiObservation.panel_item_id == item.id,
                        AiObservation.provider == provider,
                        AiObservation.run_index == run_idx,
                    )
                )
                if existing_obs is not None:
                    continue

                connector = connectors[provider]
                model_name = connector.default_model

                # Budget check
                if audit.budget_limit_minor is not None and audit.spent_minor >= audit.budget_limit_minor:
                    budget_exhausted = True
                    db.add(
                        AiObservation(
                            tenant_id=audit.tenant_id,
                            audit_run_id=audit.id,
                            business_id=audit.business_id,
                            panel_item_id=item.id,
                            panel_version=audit.panel_version,
                            prompt_version=item.prompt_version,
                            prompt_text=item.prompt_text,
                            run_index=run_idx,
                            provider=provider,
                            model=model_name,
                            status="budget_skipped",
                            error_message="Tenant audit budget limit reached.",
                            config_snapshot={"mode": audit.execution_mode},
                        )
                    )
                    audit.skipped_probes += 1
                    continue

                # Execute probe (mock vs live)
                t0 = time.perf_counter()
                if audit.execution_mode == "mock":
                    resp = _mock_provider_response(provider, model_name, item.prompt_text)
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    ev_id = _store_ai_evidence(
                        db,
                        tenant_id=audit.tenant_id,
                        business_id=audit.business_id,
                        audit_id=audit.id,
                        provider=provider,
                        model=resp.model,
                        raw_payload=resp.raw_payload,
                        settings=settings,
                    )
                    cost_val = resp.cost.amount_minor or 0
                    audit.spent_minor += cost_val
                    audit.completed_probes += 1
                    db.add(
                        AiObservation(
                            tenant_id=audit.tenant_id,
                            audit_run_id=audit.id,
                            business_id=audit.business_id,
                            panel_item_id=item.id,
                            panel_version=audit.panel_version,
                            prompt_version=item.prompt_version,
                            prompt_text=item.prompt_text,
                            run_index=run_idx,
                            provider=provider,
                            model=resp.model,
                            status="succeeded",
                            answer_text=resp.answer_text,
                            citations=[c.model_dump() for c in resp.citations],
                            latency_ms=latency_ms,
                            cost_minor=resp.cost.amount_minor,
                            cost_basis=resp.cost.cost_basis,
                            config_snapshot=resp.config_snapshot,
                            evidence_record_id=ev_id,
                        )
                    )
                    db.add(
                        CostRecord(
                            tenant_id=audit.tenant_id,
                            workflow_id=str(audit.id),
                            provider=provider,
                            model=resp.model,
                            category="model",
                            amount_minor=resp.cost.amount_minor,
                            currency_code=resp.cost.currency_code,
                            cost_basis=resp.cost.cost_basis,
                            usage_units=resp.usage.model_dump(),
                        )
                    )
                    continue

                # Live mode: verify credentials first
                if not connector.is_configured:
                    audit.failed_probes += 1
                    db.add(
                        AiObservation(
                            tenant_id=audit.tenant_id,
                            audit_run_id=audit.id,
                            business_id=audit.business_id,
                            panel_item_id=item.id,
                            panel_version=audit.panel_version,
                            prompt_version=item.prompt_version,
                            prompt_text=item.prompt_text,
                            run_index=run_idx,
                            provider=provider,
                            model=model_name,
                            status="not_configured",
                            error_message=f"{provider} API key is not configured.",
                            config_snapshot={"mode": "live"},
                        )
                    )
                    continue

                # Live execution with controlled transient retry backoff
                attempt = 0
                last_exc: Exception | None = None
                resp_live: ProviderResponse | None = None
                while attempt <= max_transient_retries:
                    try:
                        resp_live = connector.query(ProviderRequest(prompt=item.prompt_text, web_search_enabled=True))
                        break
                    except (RateLimitError, ProviderTimeoutError) as exc:
                        last_exc = exc
                        attempt += 1
                        if attempt <= max_transient_retries:
                            time.sleep(min(0.05 * attempt, 0.25))
                    except (MissingCredentialsError, ProviderError) as exc:
                        last_exc = exc
                        break

                latency_ms = int((time.perf_counter() - t0) * 1000)
                if resp_live is not None:
                    ev_id = _store_ai_evidence(
                        db,
                        tenant_id=audit.tenant_id,
                        business_id=audit.business_id,
                        audit_id=audit.id,
                        provider=provider,
                        model=resp_live.model,
                        raw_payload=resp_live.raw_payload,
                        settings=settings,
                    )
                    cost_val = resp_live.cost.amount_minor or 0
                    audit.spent_minor += cost_val
                    audit.completed_probes += 1
                    db.add(
                        AiObservation(
                            tenant_id=audit.tenant_id,
                            audit_run_id=audit.id,
                            business_id=audit.business_id,
                            panel_item_id=item.id,
                            panel_version=audit.panel_version,
                            prompt_version=item.prompt_version,
                            prompt_text=item.prompt_text,
                            run_index=run_idx,
                            provider=provider,
                            model=resp_live.model,
                            status="succeeded",
                            answer_text=resp_live.answer_text,
                            citations=[c.model_dump() for c in resp_live.citations],
                            latency_ms=latency_ms,
                            cost_minor=resp_live.cost.amount_minor,
                            cost_basis=resp_live.cost.cost_basis,
                            config_snapshot=resp_live.config_snapshot,
                            evidence_record_id=ev_id,
                        )
                    )
                    db.add(
                        CostRecord(
                            tenant_id=audit.tenant_id,
                            workflow_id=str(audit.id),
                            provider=provider,
                            model=resp_live.model,
                            category="model",
                            amount_minor=resp_live.cost.amount_minor,
                            currency_code=resp_live.cost.currency_code,
                            cost_basis=resp_live.cost.cost_basis,
                            usage_units=resp_live.usage.model_dump(),
                        )
                    )
                else:
                    audit.failed_probes += 1
                    db.add(
                        AiObservation(
                            tenant_id=audit.tenant_id,
                            audit_run_id=audit.id,
                            business_id=audit.business_id,
                            panel_item_id=item.id,
                            panel_version=audit.panel_version,
                            prompt_version=item.prompt_version,
                            prompt_text=item.prompt_text,
                            run_index=run_idx,
                            provider=provider,
                            model=model_name,
                            status="failed",
                            latency_ms=latency_ms,
                            error_message=str(last_exc) if last_exc else "Unknown provider error",
                            config_snapshot={"mode": "live"},
                        )
                    )

    audit.completed_at = datetime.now(UTC)
    if budget_exhausted:
        audit.status = "budget_exceeded"
    elif audit.failed_probes > 0 and audit.completed_probes == 0:
        audit.status = "failed"
    elif audit.failed_probes > 0:
        audit.status = "completed_with_errors"
    else:
        audit.status = "completed"

    # Release schedule lock if triggered by a schedule
    if audit.schedule_id is not None:
        sched = db.scalar(
            select(ProbeSchedule).where(
                ProbeSchedule.tenant_id == audit.tenant_id,
                ProbeSchedule.id == audit.schedule_id,
            )
        )
        if sched is not None and sched.active_lock_run_id == audit.id:
            sched.active_lock_run_id = None
            sched.last_run_at = audit.completed_at
            if sched.frequency == "once":
                sched.enabled = False
                sched.status = "paused"
                sched.next_run_at = None
            elif sched.enabled and sched.status == "active":
                sched.next_run_at = compute_next_run_at(
                    frequency=sched.frequency,
                    interval_hours=sched.interval_hours,
                    timezone_name=sched.timezone,
                    from_dt=audit.completed_at,
                )

    db.flush()
    return audit
