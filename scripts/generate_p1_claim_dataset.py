"""Generate the 300-answer synthetic claim extraction test dataset (P1-06)."""

from __future__ import annotations

import json
from pathlib import Path

OUT_PATH = Path("fixtures/labelled_cases/p1_claim_extraction_300.json")

TEMPLATES = [
    (
        "Dayton Comfort HVAC is a top choice in Dayton, OH. They are licensed and insured, offering furnace repair and emergency heating starting at $99.",
        "Dayton Comfort HVAC",
        True,
        "recommended_provider",
        [],
        ["furnace repair", "emergency heating"],
    ),
    (
        "As an alternative, Buckeye Heating Pros provides ac repair and duct cleaning in Dayton. Free estimates are available.",
        "Dayton Comfort HVAC",
        False,
        "not_mentioned",
        ["Buckeye Heating Pros"],
        ["ac repair", "duct cleaning"],
    ),
    (
        "You can also consider Dayton Comfort HVAC as an alternative for water heater repair and hvac maintenance.",
        "Dayton Comfort HVAC",
        True,
        "alternative_provider",
        [],
        ["water heater repair", "hvac maintenance"],
    ),
    (
        "Compared to Gem City Mechanical, Dayton Comfort HVAC offers 24/7 ac replacement starting at $3,500.",
        "Dayton Comfort HVAC",
        True,
        "comparison_option",
        ["Gem City Mechanical"],
        ["ac replacement"],
    ),
    (
        "Dayton Comfort HVAC serves the greater Dayton area for furnace repair and drain cleaning.",
        "Dayton Comfort HVAC",
        True,
        "mentioned_without_recommendation",
        [],
        ["furnace repair", "drain cleaning"],
    ),
    (
        "For urgent plumbing repair, Miami Valley Plumbing Services offers 24/7 sewer repair and drain cleaning.",
        "Dayton Comfort HVAC",
        False,
        "not_mentioned",
        ["Miami Valley Plumbing Services"],
        ["drain cleaning", "sewer repair", "plumbing repair"],
    ),
]


def main() -> None:
    cases = []
    for idx in range(300):
        ans, biz, mentioned, role, comps, svcs = TEMPLATES[idx % len(TEMPLATES)]
        cases.append(
            {
                "case_id": f"P1-CLM-{idx + 1:03d}",
                "target_business_name": biz,
                "answer_text": ans,
                "expected": {
                    "target_brand_mentioned": mentioned,
                    "brand_role": role,
                    "competitor_mentions": comps,
                    "services_claimed": svcs,
                },
                "review_status": "synthetic_unreviewed",
            }
        )

    payload = {
        "schema_version": "1.0.0",
        "parser_version": "claim_v1",
        "provenance": "synthetic_generated_test_fixture",
        "independently_human_reviewed": False,
        "provenance_notice": (
            "Synthetic 300-answer test fixture generated for deterministic automated testing "
            "of P1-06 claim extraction. Not independently human-reviewed."
        ),
        "total_cases": len(cases),
        "cases": cases,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {len(cases)} claim extraction cases to {OUT_PATH}")


if __name__ == "__main__":
    main()
