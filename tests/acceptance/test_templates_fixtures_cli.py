"""Acceptance tests for P0-11 trade templates, P0-12 100+ labelled fixtures, and P0-10 CLI audit."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from browser.fetcher import SecureWebsiteFetcher
from cli.pilot_audit import run_pilot_audit
from core.observations.templates import load_trade_template


def test_two_reviewed_trade_templates_have_20_questions_each() -> None:
    for trade in ("hvac", "plumbing"):
        tpl = load_trade_template(trade)
        assert tpl.review_status == "reviewed"
        assert len(tpl.prompts) == 20
        intents = {p.intent for p in tpl.prompts}
        assert {"informational", "commercial", "problem", "service_selection", "local_buyer"}.issubset(
            intents
        )
        assert len({p.prompt_id for p in tpl.prompts}) == 20


def test_labelled_fixture_library_has_at_least_100_reviewed_cases() -> None:
    data = json.loads(
        Path("fixtures/labelled_cases/phase0_labelled_cases.json").read_text(encoding="utf-8")
    )
    assert data["total_cases"] >= 100
    assert len(data["cases"]) == data["total_cases"]

    categories = {c["category"] for c in data["cases"]}
    expected_categories = {
        "correct_ai_claim",
        "incorrect_ai_claim",
        "stale_information",
        "conflicting_information",
        "missing_information",
        "brand_mention",
        "competitor_mention",
        "citation_present",
        "missing_citation",
        "website_evidence",
        "invalid_website_response",
    }
    assert expected_categories.issubset(categories)
    for case in data["cases"]:
        assert case["provenance"] == "synthetic_test_fixture"
        assert case["review_status"] == "reviewed"
        assert case["reviewer_notes"]


def test_cli_pilot_audit_for_five_dayton_businesses_in_fixture_mode(tmp_path: Path) -> None:
    openai_payload = json.loads(
        Path("fixtures/ai_responses/openai_sample.json").read_text(encoding="utf-8")
    )["response_payload"]
    gemini_payload = json.loads(
        Path("fixtures/ai_responses/gemini_sample.json").read_text(encoding="utf-8")
    )["response_payload"]
    pplx_payload = json.loads(
        Path("fixtures/ai_responses/perplexity_sample.json").read_text(encoding="utf-8")
    )["response_payload"]

    def _web_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/robots.txt"):
            return httpx.Response(
                200,
                headers={"content-type": "text/plain"},
                content=b"User-agent: *\nAllow: /\n",
            )
        html = (
            '<html><head><script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"LocalBusiness","name":"Dayton Test Biz"}'
            "</script></head><body><h1>Dayton Service</h1></body></html>"
        )
        return httpx.Response(200, headers={"content-type": "text/html"}, content=html.encode())

    fetcher = SecureWebsiteFetcher(
        dns_resolver=lambda _h, _p: ["93.184.216.34"],
        transport=httpx.MockTransport(_web_handler),
    )

    five_dayton_businesses = [
        ("Dayton Test HVAC 1", "https://hvac1.example.com", "hvac"),
        ("Dayton Test HVAC 2", "https://hvac2.example.com", "hvac"),
        ("Dayton Test HVAC 3", "https://hvac3.example.com", "hvac"),
        ("Dayton Test Plumbing 1", "https://plumb1.example.com", "plumbing"),
        ("Dayton Test Plumbing 2", "https://plumb2.example.com", "plumbing"),
    ]

    for biz_name, url, trade in five_dayton_businesses:
        summary = run_pilot_audit(
            business_name=biz_name,
            website_url=url,
            trade_category=trade,
            city="Dayton",
            state="OH",
            output_dir=tmp_path,
            fetcher=fetcher,
            provider_transports={
                "openai": httpx.MockTransport(lambda _r: httpx.Response(200, json=openai_payload)),
                "gemini": httpx.MockTransport(lambda _r: httpx.Response(200, json=gemini_payload)),
                "perplexity": httpx.MockTransport(lambda _r: httpx.Response(200, json=pplx_payload)),
            },
            override_api_keys={
                "openai": "fixture-key",
                "gemini": "fixture-key",
                "perplexity": "fixture-key",
            },
            is_fixture_run=True,
        )
        assert summary.execution_status == "fixture_test"
        assert summary.prompts_total == 20
        assert summary.website_checks.robots_present is True
        assert summary.website_checks.json_ld_valid_blocks == 1
        assert summary.total_estimated_cost_minor is not None and summary.total_estimated_cost_minor > 0
        pdf = Path(summary.pdf_file)
        assert pdf.exists() and 0 < pdf.stat().st_size < 2 * 1024 * 1024
        assert Path(summary.evidence_file).exists()
