# Truth Reconciliation Workflow (`Module F`)

- Statuses: `detected`, `under_review`, `awaiting_evidence`, `confirmed_drift`, `false_positive`, `change_proposed`, `approved`, `resolved`, `dismissed`.
- Authorized reviewers (`owner`/`admin`, `fact:verify`) review, confirm, or dismiss drift records with mandatory notes (`ReconciliationRecord` + `AuditEvent`).
- `POST /v1/drifts/{drift_id}/propose-fix` reuses Phase 2 `core.facts.changes.propose_change()` directly, linking `fact_change_id` on `ReconciliationRecord`.
- Verified facts are **never** automatically overwritten; applying a fix requires Phase 2 human approval (`change:approve`) and creates a new immutable `FactVersion`.
