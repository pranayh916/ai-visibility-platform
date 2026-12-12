"""Phase 4 Test Lab: configuration, execution, evidence-based evaluation, and run comparison."""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.agent_layer.models import TestLabConfig, TestLabResult, TestLabRun
from core.agent_layer.read_service import get_verified_business_facts_for_agent
from core.config import Settings
from core.connectors.base import (
    AIProviderConnector,
    MissingCredentialsError,
    PricingCatalog,
    ProviderError,
    ProviderRequest,
    ProviderResponse,
)
from core.connectors.gemini_adapter import GeminiConnector
from core.connectors.openai_adapter import OpenAIConnector
from core.connectors.perplexity_adapter import PerplexityConnector
from core.db import set_tenant_rls_context
from core.entities.context import load_business_context
from core.entities.service import get_business
from core.identity.service import record_audit_event
from core.metering.models import CostRecord


class TestLabError(ValueError):
    """Domain error for Test Lab operations."""


VALID_PROVIDERS = frozenset({"openai", "gemini", "perplexity", "mock"})
VALID_MODES = frozenset({"live", "mock"})


def _digits_only(text: str) -> str:
    return re.sub(r"\D+", "", text)


def _meaningful_tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 2]


def _fact_matches_response(fact_key: str, expected_value: str, response_text: str) -> tuple[bool, str | None]:
    """Deterministic, type-aware check of whether response_text accurately states expected_value.

    Returns (matched, contradiction_detail).
    """
    resp_lower = response_text.lower()
    exp_clean = expected_value.strip()
    key_lower = fact_key.lower()

    if "phone" in key_lower or "tel" in key_lower:
        exp_digits = _digits_only(exp_clean)
        if exp_digits and len(exp_digits) >= 7:
            resp_digits = _digits_only(response_text)
            if exp_digits in resp_digits:
                return True, None
            # Check if response states a different phone-like digit sequence
            other_phones = [
                _digits_only(m)
                for m in re.findall(r"(?:\+?\d[\d\s().-]{6,}\d)", response_text)
            ]
            conflicting = [p for p in other_phones if len(p) >= 7 and p != exp_digits]
            if conflicting:
                return False, f"Expected phone '{exp_clean}', found '{conflicting[0]}'"
            return False, None

    if "email" in key_lower:
        exp_email = exp_clean.lower()
        if exp_email in resp_lower:
            return True, None
        other_emails = [e.lower() for e in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", response_text)]
        if other_emails and exp_email not in other_emails:
            return False, f"Expected email '{exp_clean}', found '{other_emails[0]}'"
        return False, None

    if exp_clean.lower() in resp_lower:
        return True, None

    exp_tokens = _meaningful_tokens(exp_clean)
    if len(exp_tokens) >= 2:
        resp_tokens = set(_meaningful_tokens(response_text))
        overlap = sum(1 for t in exp_tokens if t in resp_tokens)
        if overlap / len(exp_tokens) >= 0.8:
            return True, None

    return False, None


def evaluate_agent_response_against_facts(
    *,
    response_text: str,
    expected_facts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Explainable evidence-based evaluation of an agent response against verified facts."""
    if not expected_facts:
        return {
            "status": "passed" if response_text.strip() else "failed",
            "correctness_score": 1.0 if response_text.strip() else 0.0,
            "coverage_score": 1.0,
            "matched_facts": [],
            "missing_facts": [],
            "contradictions": [],
            "evaluation_notes": "No verified expected facts were scoped for this question.",
        }

    matched: list[dict[str, object]] = []
    missing: list[dict[str, object]] = []
    contradictions: list[dict[str, object]] = []

    for ef in expected_facts:
        fkey = str(ef.get("fact_key", ""))
        fval = str(ef.get("fact_value", ""))
        fid = str(ef.get("fact_id", ""))
        is_match, contradiction = _fact_matches_response(fkey, fval, response_text)
        if is_match:
            matched.append({"fact_id": fid, "fact_key": fkey, "fact_value": fval})
        else:
            missing.append({"fact_id": fid, "fact_key": fkey, "expected_value": fval})
            if contradiction:
                contradictions.append(
                    {"fact_id": fid, "fact_key": fkey, "detail": contradiction}
                )

    total = len(expected_facts)
    coverage = round(len(matched) / total, 4)
    penalty = min(1.0, len(contradictions) * 0.25)
    correctness = round(max(0.0, coverage - penalty), 4)

    if len(matched) == total and not contradictions:
        q_status = "passed"
    elif matched and not contradictions:
        q_status = "partial"
    elif matched and contradictions:
        q_status = "partial"
    else:
        q_status = "failed"

    notes = (
        f"Matched {len(matched)}/{total} verified facts; "
        f"missing {len(missing)}; contradictions {len(contradictions)}."
    )
    return {
        "status": q_status,
        "correctness_score": correctness,
        "coverage_score": coverage,
        "matched_facts": matched,
        "missing_facts": missing,
        "contradictions": contradictions,
        "evaluation_notes": notes,
    }


def create_test_lab_config(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    name: str,
    description: str | None = None,
    fact_categories: list[str] | None = None,
    questions: list[dict[str, object]] | None = None,
    provider: str = "mock",
    model_name: str | None = None,
    execution_mode: str = "mock",
    max_questions: int = 20,
) -> TestLabConfig:
    set_tenant_rls_context(db, tenant_id)
    if get_business(db, tenant_id=tenant_id, business_id=business_id) is None:
        raise TestLabError("Business not found.")
    if provider not in VALID_PROVIDERS:
        raise TestLabError(f"Unsupported provider '{provider}'.")
    if execution_mode not in VALID_MODES:
        raise TestLabError(f"Unsupported execution_mode '{execution_mode}'.")
    if execution_mode == "live" and provider == "mock":
        raise TestLabError("Live execution requires a configured live provider.")
    if not questions:
        raise TestLabError("At least one test question is required.")
    if max_questions < 1 or max_questions > 50:
        raise TestLabError("max_questions must be between 1 and 50.")

    normalized_questions: list[dict[str, object]] = []
    for idx, q in enumerate(questions[:max_questions], start=1):
        q_text = str(q.get("question_text", "")).strip()
        if len(q_text) < 3:
            raise TestLabError(f"Question {idx} text must be at least 3 characters.")
        raw_keys = q.get("expected_fact_keys")
        expected_keys_list = [str(k) for k in raw_keys] if isinstance(raw_keys, list) else []
        normalized_questions.append(
            {
                "id": str(q.get("id") or f"q{idx}"),
                "question_text": q_text,
                "expected_fact_keys": expected_keys_list,
            }
        )

    cfg = TestLabConfig(
        tenant_id=tenant_id,
        business_id=business_id,
        name=name.strip(),
        description=description.strip() if description else None,
        fact_categories=fact_categories or [],
        questions=normalized_questions,
        provider=provider,
        model_name=model_name,
        execution_mode=execution_mode,
        max_questions=max_questions,
        created_by_user_id=actor_user_id,
    )
    db.add(cfg)
    db.flush()
    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="test_lab.config_created",
        resource_type="test_lab_config",
        resource_id=str(cfg.id),
        details={"business_id": str(business_id), "provider": provider, "mode": execution_mode},
    )
    return cfg


def list_test_lab_configs(
    db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID
) -> list[TestLabConfig]:
    set_tenant_rls_context(db, tenant_id)
    return list(
        db.scalars(
            select(TestLabConfig)
            .where(TestLabConfig.tenant_id == tenant_id, TestLabConfig.business_id == business_id)
            .order_by(TestLabConfig.created_at.desc())
        ).all()
    )


def create_test_lab_run(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    config_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    idempotency_key: str,
) -> tuple[TestLabRun, bool]:
    set_tenant_rls_context(db, tenant_id)
    existing = db.scalar(
        select(TestLabRun).where(
            TestLabRun.tenant_id == tenant_id, TestLabRun.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        return existing, False

    cfg = db.scalar(
        select(TestLabConfig).where(
            TestLabConfig.tenant_id == tenant_id, TestLabConfig.id == config_id
        )
    )
    if cfg is None:
        raise TestLabError("Test Lab configuration not found.")

    run = TestLabRun(
        tenant_id=tenant_id,
        business_id=cfg.business_id,
        config_id=cfg.id,
        status="queued",
        provider=cfg.provider,
        model_name=cfg.model_name,
        execution_mode=cfg.execution_mode,
        total_questions=min(len(cfg.questions), cfg.max_questions),
        idempotency_key=idempotency_key,
        created_by_user_id=actor_user_id,
    )
    db.add(run)
    db.flush()
    return run, True


def _build_connector(provider: str, settings: Settings) -> AIProviderConnector | None:
    pricing = PricingCatalog(settings.pricing_config_file)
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
    return None


def _run_mock_agent(
    question_text: str, expected_facts: list[dict[str, Any]], business_name: str
) -> str:
    if not expected_facts:
        return f"No verified facts are currently available in the Agent Read Layer for {business_name}."
    facts_str = "; ".join(f"{f['fact_key']}: {f['fact_value']}" for f in expected_facts)
    return f"Based on verified Agent Read Layer data for {business_name} ({question_text}): {facts_str}."


def _load_all_verified_facts(
    db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID
) -> tuple[Any, list[Any]]:
    """Read all verified fact pages for internal Test Lab evaluation and generation."""
    first = get_verified_business_facts_for_agent(
        db, tenant_id=tenant_id, business_id=business_id, limit=100, offset=0, use_cache=False
    )
    if first is None:
        return None, []
    facts = list(first.facts)
    offset = len(facts)
    while offset < first.total_verified_facts:
        page = get_verified_business_facts_for_agent(
            db, tenant_id=tenant_id, business_id=business_id, limit=100, offset=offset, use_cache=False
        )
        if page is None or not page.facts:
            break
        facts.extend(page.facts)
        offset += len(page.facts)
    return first, facts


def execute_test_lab_run(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    run_id: uuid.UUID,
    settings: Settings,
    connector_override: AIProviderConnector | None = None,
) -> TestLabRun:
    set_tenant_rls_context(db, tenant_id)
    run = db.scalar(
        select(TestLabRun).where(TestLabRun.tenant_id == tenant_id, TestLabRun.id == run_id)
    )
    if run is None:
        raise TestLabError("Test Lab run not found.")
    if run.status in {"completed", "partial", "failed"}:
        return run

    cfg = db.scalar(
        select(TestLabConfig).where(
            TestLabConfig.tenant_id == tenant_id, TestLabConfig.id == run.config_id
        )
    )
    if cfg is None:
        raise TestLabError("Test Lab configuration not found.")

    run.status = "running"
    run.started_at = datetime.now(UTC)
    db.flush()

    agent_payload, all_verified_facts = _load_all_verified_facts(
        db, tenant_id=tenant_id, business_id=run.business_id
    )
    if agent_payload is None:
        run.status = "failed"
        run.error_summary = "Business not found."
        run.completed_at = datetime.now(UTC)
        db.flush()
        return run

    allowed_cats = {c.lower() for c in (cfg.fact_categories or [])}
    verified_pool = [
        f.model_dump(mode="json")
        for f in all_verified_facts
        if not allowed_cats or f.category.lower() in allowed_cats
    ]

    connector = connector_override
    if connector is None and run.execution_mode == "live" and run.provider != "mock":
        connector = _build_connector(run.provider, settings)

    questions = (cfg.questions or [])[: cfg.max_questions]
    completed = 0
    failed = 0
    acc_scores: list[float] = []
    cov_scores: list[float] = []
    total_cost = 0
    saw_cost = False
    cost_basis = "unavailable" if run.execution_mode == "live" else "mock"

    for q in questions:
        q_id = str(q.get("id", "q"))
        q_text = str(q.get("question_text", ""))
        raw_expected = q.get("expected_fact_keys")
        expected_keys = {str(k).lower() for k in raw_expected} if isinstance(raw_expected, list) else set()
        expected_facts = [
            f for f in verified_pool if not expected_keys or str(f["fact_key"]).lower() in expected_keys
        ]

        t0 = time.monotonic()
        raw_answer: str | None = None
        err_msg: str | None = None
        q_cost: int | None = None
        q_latency: int | None = None

        if run.execution_mode == "mock" or run.provider == "mock":
            raw_answer = _run_mock_agent(q_text, expected_facts, agent_payload.business_name)
            q_latency = int((time.monotonic() - t0) * 1000)
            q_cost = 0
            cost_basis = "mock"
        else:
            if connector is None or not connector.is_configured:
                err_msg = f"Provider '{run.provider}' is not configured (missing API key)."
            else:
                context_json = json.dumps(
                    [
                        {
                            "category": f["category"],
                            "fact_key": f["fact_key"],
                            "fact_value": f["fact_value"],
                        }
                        for f in verified_pool
                    ],
                    ensure_ascii=True,
                )
                prompt = (
                    f"You are answering a question about '{agent_payload.business_name}' using ONLY "
                    f"the verified facts below. Do not invent facts.\n\n"
                    f"VERIFIED FACTS:\n{context_json}\n\nQUESTION: {q_text}"
                )
                try:
                    resp: ProviderResponse = connector.query(
                        ProviderRequest(prompt=prompt, model=run.model_name, web_search_enabled=False)
                    )
                    raw_answer = resp.answer_text
                    q_latency = int((time.monotonic() - t0) * 1000)
                    q_cost = resp.cost.amount_minor
                    cost_basis = resp.cost.cost_basis
                    if run.model_name is None:
                        run.model_name = resp.model
                    if q_cost is not None:
                        total_cost += q_cost
                        saw_cost = True
                    db.add(
                        CostRecord(
                            tenant_id=tenant_id,
                            workflow_id=f"test_lab:{run.id}",
                            provider=resp.provider,
                            model=resp.model,
                            category="test_lab",
                            amount_minor=resp.cost.amount_minor,
                            currency_code=resp.cost.currency_code,
                            cost_basis=resp.cost.cost_basis,
                            usage_units=resp.usage.model_dump(),
                        )
                    )
                except (MissingCredentialsError, ProviderError) as exc:
                    err_msg = str(exc)
                    q_latency = int((time.monotonic() - t0) * 1000)

        if err_msg is not None or raw_answer is None:
            failed += 1
            db.add(
                TestLabResult(
                    tenant_id=tenant_id,
                    business_id=run.business_id,
                    run_id=run.id,
                    question_id=q_id,
                    question_text=q_text,
                    expected_fact_ids=[str(f["fact_id"]) for f in expected_facts],
                    expected_facts_snapshot=expected_facts,
                    agent_response_text=None,
                    status="error",
                    correctness_score=None,
                    coverage_score=None,
                    evaluation_notes="Provider execution failed; response not fabricated.",
                    provider_latency_ms=q_latency,
                    cost_minor=q_cost,
                    error_message=err_msg,
                )
            )
            continue

        ev = evaluate_agent_response_against_facts(
            response_text=raw_answer, expected_facts=expected_facts
        )
        completed += 1
        acc_scores.append(float(ev["correctness_score"]))
        cov_scores.append(float(ev["coverage_score"]))

        db.add(
            TestLabResult(
                tenant_id=tenant_id,
                business_id=run.business_id,
                run_id=run.id,
                question_id=q_id,
                question_text=q_text,
                expected_fact_ids=[str(f["fact_id"]) for f in expected_facts],
                expected_facts_snapshot=expected_facts,
                agent_response_text=raw_answer,
                status=str(ev["status"]),
                correctness_score=float(ev["correctness_score"]),
                coverage_score=float(ev["coverage_score"]),
                matched_facts=ev["matched_facts"],
                missing_facts=ev["missing_facts"],
                contradictions=ev["contradictions"],
                evaluation_notes=str(ev["evaluation_notes"]),
                provider_latency_ms=q_latency,
                cost_minor=q_cost,
            )
        )

    run.completed_questions = completed
    run.failed_questions = failed
    run.overall_accuracy_score = round(sum(acc_scores) / len(acc_scores), 4) if acc_scores else None
    run.fact_coverage_score = round(sum(cov_scores) / len(cov_scores), 4) if cov_scores else None
    run.total_cost_minor = total_cost if saw_cost else (0 if run.execution_mode == "mock" else None)
    run.cost_basis = cost_basis
    run.completed_at = datetime.now(UTC)
    if failed == 0:
        run.status = "completed"
    elif completed > 0:
        run.status = "partial"
    else:
        run.status = "failed"
        run.error_summary = "All test questions failed provider execution."
    db.flush()
    return run


def list_test_lab_runs(
    db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID
) -> list[TestLabRun]:
    set_tenant_rls_context(db, tenant_id)
    return list(
        db.scalars(
            select(TestLabRun)
            .where(TestLabRun.tenant_id == tenant_id, TestLabRun.business_id == business_id)
            .order_by(TestLabRun.created_at.desc())
        ).all()
    )


def get_test_lab_run_detail(
    db: Session, *, tenant_id: uuid.UUID, run_id: uuid.UUID
) -> tuple[TestLabRun, list[TestLabResult]] | None:
    set_tenant_rls_context(db, tenant_id)
    run = db.scalar(
        select(TestLabRun).where(TestLabRun.tenant_id == tenant_id, TestLabRun.id == run_id)
    )
    if run is None:
        return None
    results = list(
        db.scalars(
            select(TestLabResult)
            .where(TestLabResult.tenant_id == tenant_id, TestLabResult.run_id == run_id)
            .order_by(TestLabResult.created_at.asc())
        ).all()
    )
    return run, results


def compare_test_lab_runs(
    db: Session, *, tenant_id: uuid.UUID, run_a_id: uuid.UUID, run_b_id: uuid.UUID
) -> dict[str, Any]:
    """Compare two historical Test Lab runs for accuracy/coverage deltas and per-question changes."""
    det_a = get_test_lab_run_detail(db, tenant_id=tenant_id, run_id=run_a_id)
    det_b = get_test_lab_run_detail(db, tenant_id=tenant_id, run_id=run_b_id)
    if det_a is None or det_b is None:
        raise TestLabError("One or both Test Lab runs were not found.")
    run_a, res_a = det_a
    run_b, res_b = det_b

    acc_delta = (
        round((run_b.overall_accuracy_score or 0.0) - (run_a.overall_accuracy_score or 0.0), 4)
        if run_a.overall_accuracy_score is not None and run_b.overall_accuracy_score is not None
        else None
    )
    cov_delta = (
        round((run_b.fact_coverage_score or 0.0) - (run_a.fact_coverage_score or 0.0), 4)
        if run_a.fact_coverage_score is not None and run_b.fact_coverage_score is not None
        else None
    )

    map_a = {r.question_id: r for r in res_a}
    question_diffs: list[dict[str, Any]] = []
    for rb in res_b:
        ra = map_a.get(rb.question_id)
        question_diffs.append(
            {
                "question_id": rb.question_id,
                "question_text": rb.question_text,
                "run_a_status": ra.status if ra else None,
                "run_b_status": rb.status,
                "run_a_correctness": ra.correctness_score if ra else None,
                "run_b_correctness": rb.correctness_score,
            }
        )

    return {
        "run_a_id": str(run_a.id),
        "run_b_id": str(run_b.id),
        "accuracy_delta": acc_delta,
        "coverage_delta": cov_delta,
        "regression_detected": bool(
            (acc_delta is not None and acc_delta < 0)
            or any(
                d["run_a_status"] == "passed" and d["run_b_status"] != "passed"
                for d in question_diffs
            )
        ),
        "question_diffs": question_diffs,
    }


def generate_dynamic_test_questions(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    max_questions: int = 10,
) -> dict[str, Any]:
    """Generate business-specific Test Lab questions from BusinessContext & verified Fact Vault."""
    set_tenant_rls_context(db, tenant_id)
    biz_ctx = load_business_context(db, tenant_id=tenant_id, business_id=business_id)
    agent_payload, all_verified_facts = _load_all_verified_facts(
        db, tenant_id=tenant_id, business_id=business_id
    )
    if agent_payload is None or not agent_payload.facts:
        return {
            "business_id": str(business_id),
            "business_name": biz_ctx.name,
            "trade_category": biz_ctx.trade_category,
            "location_display": biz_ctx.location_display,
            "has_verified_facts": False,
            "verified_fact_count": 0,
            "questions": [],
            "message": (
                f"No verified facts exist for {biz_ctx.name} yet. "
                "Verify facts in the Fact Vault before generating tests."
            ),
        }

    by_category: dict[str, list[str]] = {}
    for f in all_verified_facts:
        by_category.setdefault(f.category, []).append(f.fact_key)

    loc_suffix = f" in {biz_ctx.location_display}" if biz_ctx.location_display else ""
    questions: list[dict[str, Any]] = []
    idx = 1
    for cat, keys in by_category.items():
        if len(questions) >= max_questions:
            break
        unique_keys = list(dict.fromkeys(keys))
        cat_label = cat.replace("_", " ")
        questions.append(
            {
                "id": f"q{idx}",
                "category": cat,
                "question_text": f"What are the verified {cat_label} details for {biz_ctx.name}{loc_suffix}?",
                "expected_fact_keys": unique_keys,
            }
        )
        idx += 1

    return {
        "business_id": str(business_id),
        "business_name": biz_ctx.name,
        "trade_category": biz_ctx.trade_category,
        "location_display": biz_ctx.location_display,
        "has_verified_facts": True,
        "verified_fact_count": agent_payload.total_verified_facts,
        "questions": questions,
        "message": f"Generated {len(questions)} dynamic test question(s) from {agent_payload.total_verified_facts} verified fact(s).",
    }
