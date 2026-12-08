"""Unit & acceptance tests for P1-08 Technical Auditor (30-site set) and P1-09 Share-of-Answers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.audits.share_of_answers import compute_clustered_metric
from core.audits.technical_auditor import inspect_html_technical_signals, parse_robots_bot_policies


def test_p1_08_30_site_technical_audit_fixture_set() -> None:
    data = json.loads(
        Path("fixtures/labelled_cases/p1_technical_sites_30.json").read_text(encoding="utf-8")
    )
    sites = data["sites"]
    assert len(sites) == 30

    for site in sites:
        robots_txt = site["robots_txt"] if site["robots_status"] == 200 else None
        policies = parse_robots_bot_policies(robots_txt, base_url=site["url"])
        signals = inspect_html_technical_signals(site["html"], url=site["url"])

        exp = site["expected"]
        assert policies["Google-Extended"] == exp["google_extended_policy"], site["site_id"]
        assert (len(signals["json_ld_errors"]) > 0) is exp["has_json_ld_error"], site["site_id"]
        assert signals["visible_qa_present"] is exp["visible_qa_present"], site["site_id"]


def test_p1_09_soa_zero_denominator_and_clustered_ci() -> None:
    empty = compute_clustered_metric([])
    assert empty["denominator"] == 0
    assert empty["share"] is None
    assert empty["insufficient_sample"] is True

    # 6 unique prompts, 4 repeated runs each (3 prompts all 1s, 3 prompts all 0s -> share = 0.5)
    clusters = [[1, 1, 1, 1], [1, 1, 1, 1], [1, 1, 1, 1], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]]
    res = compute_clustered_metric(clusters)
    assert res["numerator"] == 12
    assert res["denominator"] == 24
    assert res["unique_prompts"] == 6
    assert res["share"] == pytest.approx(0.5)
    assert res["method"] == "clustered_prompt_se"
    assert res["insufficient_sample"] is False
    # Clustered SE = sqrt((6 * 0.25) / (6 * 5)) = sqrt(0.05) ~= 0.2236 -> CI [0.0617, 0.9383]
    assert res["ci_low"] < 0.15
    assert res["ci_high"] > 0.85
