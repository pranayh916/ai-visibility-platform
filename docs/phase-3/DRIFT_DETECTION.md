# Drift Detection & Explainable Scoring (`Module D & E`)

## Drift Categories
- `value_drift`: Verified fact value differs from high-confidence source observation.
- `missing_info`: Fact key present in previous valid snapshot disappeared from a subsequent valid snapshot.
- `conflicting_info`: Conflicting values across monitored sources.
- `stale_info`: Verified fact exceeded business `stale_review_days` threshold.
- `unsupported_info`: Verified fact lacks supporting `FactSource` evidence.
- `ai_answer_drift`: Phase 1 `ExtractedClaim` conflicts with a verified Phase 2 `Fact`.

## Explainable Scoring Formula (`drift-score-v1`, 0–100)
Stored per drift in `drift_scores.factors_json`:
1. `customer_facing_impact` (0–25)
2. `fact_importance` (0–20)
3. `source_reliability` (0–20)
4. `confidence_factor` (0–15)
5. `conflicting_sources_factor` (0–10)
6. `unresolved_duration_factor` (0–10)

Severity maps transparently via `MonitoringSchedule` thresholds (`critical >= 80`, `high >= 60`, `medium >= 40`, `low >= 20`, `informational < 20`).
