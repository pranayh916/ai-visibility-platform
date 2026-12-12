# Milestone F — Phase 4 Static Data Audit

Audit updated: 2026-12-10

## Scope

Inspected Agent Read services and routes, Test Lab services, workers, API types/client, Test Lab pages, and Phase 4 tests. Existing Milestone A–E working-tree edits were preserved.

## Findings and Resolution

| Finding | Resolution | Status |
|---|---|---|
| Agent Read omitted BusinessContext location/country and active Truth Sync drift alerts. | Added profile location/country and active drift alerts with source references and observed values. Verified values remain separately represented. | Resolved |
| Fact and drift transitions could leave cached Agent Read payloads stale. | Cache is invalidated on Fact updates, Truth Sync detection/reconciliation transitions, verification, and expiration. Cache lifetime is capped by the earliest returned fact expiry. | Resolved |
| Test Lab required manually authored questions and comparison omitted a regression flag. | Added tenant-scoped question generation from all pages of verified facts and a `regression_detected` comparison field. | Resolved |
| Test Lab UI used phone/address defaults and did not explain mock provenance clearly. | Removed fixed question/key defaults. UI generates questions from backend facts, requires generated questions before saving, surfaces empty-fact messaging, and labels deterministic mock/live execution and snapshot/evaluator details. | Resolved |
| `live` execution with provider `mock` could return a deterministic answer labeled live. | Reject this configuration; live provider runs with missing credentials remain failed with no fabricated answer. | Resolved |

## Verification Notes

- Dynamic business-specific question generation and custom categories use verified Fact Vault facts only.
- Test Lab now pages through all verified facts for generating questions and taking run snapshots.
- No schema migration was needed.
- See `MILESTONE_F_IMPLEMENTATION_REPORT.md` for commands and test outcomes.
