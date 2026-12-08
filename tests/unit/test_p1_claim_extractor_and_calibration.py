"""Unit & acceptance tests for P1-06 Claim Extractor (300-answer dataset) and structured validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.audits.claim_extractor import (
    ClaimExtractionError,
    extract_claims_deterministic,
    parse_structured_claim_json,
)


def test_p1_06_300_answer_dataset_field_accuracy_at_least_90_percent() -> None:
    data = json.loads(
        Path("fixtures/labelled_cases/p1_claim_extraction_300.json").read_text(encoding="utf-8")
    )
    assert data["provenance"] == "synthetic_generated_test_fixture"
    assert data["independently_human_reviewed"] is False
    cases = data["cases"]
    assert len(cases) == 300

    correct_fields = 0
    total_fields = 0
    for case in cases:
        out = extract_claims_deterministic(
            answer_text=case["answer_text"],
            target_business_name=case["target_business_name"],
        )
        exp = case["expected"]
        total_fields += 4
        if out.target_brand_mentioned == exp["target_brand_mentioned"]:
            correct_fields += 1
        if out.brand_role == exp["brand_role"]:
            correct_fields += 1
        if set(out.competitor_mentions) == set(exp["competitor_mentions"]):
            correct_fields += 1
        if set(out.services_claimed) == set(exp["services_claimed"]):
            correct_fields += 1

    accuracy = correct_fields / total_fields
    assert accuracy >= 0.90, f"Field accuracy {accuracy:.2%} < 90%"


def test_p1_06_rejects_malformed_json_and_invented_spans() -> None:
    with pytest.raises(ClaimExtractionError):
        parse_structured_claim_json("{not valid json", source_answer_text="hello")

    invented = json.dumps(
        {
            "target_brand_mentioned": True,
            "brand_role": "recommended_provider",
            "source_spans": [
                {"field": "target_brand", "quote": "Nonexistent Brand XYZ", "start": 0, "end": 10}
            ],
        }
    )
    with pytest.raises(ClaimExtractionError, match="Invented source span"):
        parse_structured_claim_json(invented, source_answer_text="Dayton HVAC offers furnace repair.")


def test_p1_06_handles_empty_answer_safely() -> None:
    out = extract_claims_deterministic(answer_text="   ", target_business_name="Dayton HVAC")
    assert out.target_brand_mentioned is False
    assert out.brand_role == "not_mentioned"
    assert out.source_spans == []
