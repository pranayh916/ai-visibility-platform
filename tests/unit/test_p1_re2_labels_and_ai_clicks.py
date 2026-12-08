"""Unit & acceptance tests for P1-02 (RE2 label library) and P1-03 (AI clicks CSV)."""

from __future__ import annotations

import importlib
import json
import sys
import time
from pathlib import Path

import pytest

from core.integrations.ai_clicks import CsvIngestionError, parse_metric_cell
from core.integrations.re2_labels import RE2LabelLibrary, UnsafeRegexError, validate_re2_pattern


def test_re2_rejects_invalid_lookarounds_and_backreferences() -> None:
    for bad in (
        r"(?=foo)bar",
        r"(?!foo)bar",
        r"(?<=foo)bar",
        r"(foo)\1",
        r"[unclosed",
        "",
    ):
        with pytest.raises(UnsafeRegexError):
            validate_re2_pattern(bad)
        with pytest.raises(UnsafeRegexError):
            RE2LabelLibrary(patterns={"custom": bad})


def test_re2_executes_nested_and_overlapping_quantifiers_in_linear_time() -> None:
    adversarial_input = ("a" * 5000) + "c"
    for pat in (r"(a|a)+b", r"(a+)+b", r"([a-z]+)*c"):
        compiled = validate_re2_pattern(pat)
        lib = RE2LabelLibrary(patterns={"adv": pat})
        t0 = time.perf_counter()
        assert bool(compiled.search(adversarial_input)) is ("c" in pat)
        out = lib.classify(adversarial_input)
        elapsed = time.perf_counter() - t0
        assert ("adv" in out.labels) is ("c" in pat)
        assert elapsed < 0.2, f"Pattern {pat} took {elapsed:.3f}s (expected linear-time RE2)"


def test_re2_fails_safely_without_stdlib_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "re2", None)
    sys.modules.pop("core.integrations.re2_labels", None)
    with pytest.raises(ImportError):
        importlib.import_module("core.integrations.re2_labels")
    # Restore module cleanly after test
    monkeypatch.undo()
    importlib.import_module("core.integrations.re2_labels")


def test_p1_02_200_query_synthetic_dataset_precision() -> None:
    dataset_path = Path("fixtures/labelled_cases/p1_query_labels_200.json")
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    assert data["provenance"] == "synthetic_generated_test_fixture"
    assert data["independently_human_reviewed"] is False
    cases = data["cases"]
    assert len(cases) >= 200

    lib = RE2LabelLibrary(excluding_regex=data["excluding_regex"])
    label_names = ("question", "commercial", "problem", "long_tail")
    tp = dict.fromkeys(label_names, 0)
    fp = dict.fromkeys(label_names, 0)
    brand_tp = 0
    brand_fp = 0

    for case in cases:
        out = lib.classify(case["query"])
        expected_labels = set(case["expected_labels"])
        predicted_labels = set(out.labels)

        if case["expected_excluded_by_brand"]:
            if out.excluded_by_brand:
                brand_tp += 1
        elif out.excluded_by_brand:
            brand_fp += 1

        for lbl in label_names:
            if lbl in predicted_labels:
                if lbl in expected_labels:
                    tp[lbl] += 1
                else:
                    fp[lbl] += 1

    for lbl in label_names:
        total_pred = tp[lbl] + fp[lbl]
        assert total_pred > 0, f"No predictions for label {lbl}"
        precision = tp[lbl] / total_pred
        assert precision >= 0.90, f"Label '{lbl}' precision {precision:.2%} < 90%"

    brand_precision = brand_tp / (brand_tp + brand_fp)
    assert brand_precision >= 0.90, f"Brand exclusion precision {brand_precision:.2%} < 90%"


def test_p1_03_missing_unavailable_suppressed_never_zero() -> None:
    assert parse_metric_cell("") == (None, "missing")
    assert parse_metric_cell(None) == (None, "missing")
    assert parse_metric_cell("suppressed") == (None, "suppressed")
    assert parse_metric_cell("<SUPPRESSED>") == (None, "suppressed")
    assert parse_metric_cell("N/A") == (None, "unavailable")
    assert parse_metric_cell("unavailable") == (None, "unavailable")
    assert parse_metric_cell("0") == (0, "present")
    assert parse_metric_cell("42") == (42, "present")

    with pytest.raises(CsvIngestionError):
        parse_metric_cell("-5")
    with pytest.raises(CsvIngestionError):
        parse_metric_cell("not-a-number")
