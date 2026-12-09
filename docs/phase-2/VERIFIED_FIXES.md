# Verified Fixes & Change Management (`Module F`)

## Lifecycle
`pending_review` → `approved` | `rejected` → `applied`

## Guardrails
- Any `member`, `admin`, or `owner` (`fact:write`) can propose a correction (`POST /v1/businesses/{id}/changes`) capturing `existing_value`, `proposed_value`, `reason`, optional `related_finding_id`, and `evidence_ids`.
- Only `owner` or `admin` (`change:approve`) can approve, reject, or apply a change.
- Applying an unapproved change is rejected (`HTTP 400`).
- `POST /v1/changes/{id}/apply`:
  1. Updates the canonical `Fact` value and increments `current_version`.
  2. Inserts an immutable `FactVersion` preserving the old value.
  3. Attaches any change-level evidence to `fact_sources`.
  4. Marks any linked `BusinessFinding` as `resolved`.
  5. Records a permanent `AuditEvent`.
- **Never** automatically publishes changes to external websites or third-party profiles.
