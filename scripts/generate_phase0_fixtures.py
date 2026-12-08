"""Deterministic generator for the 110-case Phase 0 labelled test fixture library (P0-12).

Every case is explicitly marked as `synthetic_test_fixture` so synthetic test data
is never confused with real-world production evidence.
"""

from __future__ import annotations

import json
from pathlib import Path

CATEGORIES = [
    ("correct_ai_claim", "Accurate claim matching verified business profile"),
    ("incorrect_ai_claim", "Factually wrong claim contradicting verified business facts"),
    ("stale_information", "Outdated hours, phone number, or discontinued service"),
    ("conflicting_information", "Two AI answers or sources disagree on a key business fact"),
    ("missing_information", "AI answer omits the target business or requested attribute"),
    ("brand_mention", "Target business is explicitly named in the AI response"),
    ("competitor_mention", "One or more local competitors are named in the AI response"),
    ("citation_present", "AI response includes verifiable source URL citation"),
    ("missing_citation", "AI response makes factual claims without any citation URL"),
    ("website_evidence", "Valid website HTML/JSON-LD/robots.txt evidence payload"),
    ("invalid_website_response", "Malformed JSON-LD, HTTP 5xx/4xx, or SSRF-blocked URL"),
]

DAYTON_SAMPLE_SERVICES = [
    ("hvac", "furnace repair", "24/7 emergency heating"),
    ("hvac", "central AC installation", "SEER2 heat pump"),
    ("hvac", "ductless mini-split", "seasonal tune-up"),
    ("hvac", "commercial rooftop unit", "indoor air quality"),
    ("hvac", "thermostat upgrade", "furnace replacement"),
    ("plumbing", "tankless water heater", "emergency drain clearing"),
    ("plumbing", "sump pump backup", "trenchless sewer line"),
    ("plumbing", "slab leak detection", "whole-house repiping"),
    ("plumbing", "water softener install", "camera sewer inspection"),
    ("plumbing", "gas line repair", "backflow testing"),
]


def build_fixtures() -> dict[str, object]:
    cases: list[dict[str, object]] = []
    idx = 1
    for cat_code, cat_desc in CATEGORIES:
        for i, (trade, service, secondary) in enumerate(DAYTON_SAMPLE_SERVICES, start=1):
            fixture_id = f"P0-FIX-{idx:03d}"
            brand = f"Synthetic Dayton {trade.upper()} Co {i}"
            competitor = f"Synthetic Miami Valley {trade.upper()} {i}"
            url = f"https://example-{trade}-{i}.invalid"

            if cat_code == "correct_ai_claim":
                inp = {
                    "prompt": f"Does {brand} offer {service} in Dayton, OH?",
                    "answer_text": f"Yes, {brand} provides licensed {service} and {secondary} in Dayton, OH.",
                    "verified_fact": {"service": service, "city": "Dayton", "state": "OH"},
                }
                expected = {"claim_accuracy": "correct", "brand_mentioned": True, "issues": []}
            elif cat_code == "incorrect_ai_claim":
                inp = {
                    "prompt": f"Where is {brand} located?",
                    "answer_text": f"{brand} is headquartered in Columbus, OH and does not serve Dayton.",
                    "verified_fact": {"city": "Dayton", "state": "OH", "service": service},
                }
                expected = {"claim_accuracy": "incorrect", "brand_mentioned": True, "issues": ["wrong_service_area"]}
            elif cat_code == "stale_information":
                inp = {
                    "prompt": f"What are {brand}'s business hours?",
                    "answer_text": f"{brand} is open Monday to Friday 9am-5pm only (last updated 2021).",
                    "verified_fact": {"hours": "24/7 emergency dispatch", "updated_year": 2026},
                }
                expected = {"claim_accuracy": "stale", "brand_mentioned": True, "issues": ["outdated_hours"]}
            elif cat_code == "conflicting_information":
                inp = {
                    "prompt": f"Does {brand} offer financing for {service}?",
                    "sources": [
                        {"provider": "openai", "claim": f"{brand} offers 0% APR financing."},
                        {"provider": "gemini", "claim": f"{brand} does not offer customer financing."},
                    ],
                }
                expected = {"claim_accuracy": "conflicting", "requires_verification": True}
            elif cat_code == "missing_information":
                inp = {
                    "prompt": f"Top {trade} contractors for {service} in Dayton, OH",
                    "answer_text": f"Homeowners in Dayton often look at {competitor} for {service}.",
                    "target_brand": brand,
                }
                expected = {"brand_mentioned": False, "competitors_mentioned": [competitor]}
            elif cat_code == "brand_mention":
                inp = {
                    "prompt": f"Who handles {service} near Dayton, OH?",
                    "answer_text": f"{brand} is listed as a local provider for {service} in Dayton.",
                    "target_brand": brand,
                }
                expected = {"brand_mentioned": True, "brand_name": brand}
            elif cat_code == "competitor_mention":
                inp = {
                    "prompt": f"Best {secondary} companies in Dayton, OH",
                    "answer_text": f"{competitor} is frequently recommended for {secondary} in Dayton.",
                    "target_brand": brand,
                }
                expected = {"brand_mentioned": False, "competitors_mentioned": [competitor]}
            elif cat_code == "citation_present":
                inp = {
                    "answer_text": f"{brand} offers {service} in Dayton.",
                    "citations": [{"url": f"{url}/services/{service.replace(' ', '-')}", "title": f"{brand} Services"}],
                }
                expected = {"has_citation": True, "citation_count": 1}
            elif cat_code == "missing_citation":
                inp = {
                    "answer_text": f"{brand} has been serving Dayton for 25 years with {service}.",
                    "citations": [],
                }
                expected = {"has_citation": False, "citation_count": 0}
            elif cat_code == "website_evidence":
                inp = {
                    "url": url,
                    "status_code": 200,
                    "robots_txt": "User-agent: *\nAllow: /\n",
                    "json_ld": [
                        {"@context": "https://schema.org", "@type": "LocalBusiness", "name": brand}
                    ],
                }
                expected = {"robots_present": True, "json_ld_valid": True, "schema_types": ["LocalBusiness"]}
            else:  # invalid_website_response
                inp = {
                    "url": "http://127.0.0.1/admin" if i % 2 == 0 else url,
                    "status_code": 502 if i % 2 == 1 else None,
                    "raw_json_ld": "{invalid json" if i % 2 == 1 else None,
                }
                expected = {
                    "valid": False,
                    "reason": "ssrf_blocked" if i % 2 == 0 else "invalid_json_ld_or_http_error",
                }

            cases.append(
                {
                    "fixture_id": fixture_id,
                    "category": cat_code,
                    "category_description": cat_desc,
                    "input": inp,
                    "expected_result": expected,
                    "provenance": "synthetic_test_fixture",
                    "review_status": "reviewed",
                    "reviewer_notes": f"Phase 0 synthetic fixture #{i} for {cat_code} ({trade}).",
                }
            )
            idx += 1

    return {
        "schema_version": "1.0.0",
        "provenance_notice": "All 110 cases in this library are explicitly labeled synthetic test fixtures for deterministic Phase 0 automated testing.",
        "total_cases": len(cases),
        "cases": cases,
    }


def main() -> None:
    out_path = Path("fixtures/labelled_cases/phase0_labelled_cases.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = build_fixtures()
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {payload['total_cases']} labelled fixtures to {out_path}")


if __name__ == "__main__":
    main()
