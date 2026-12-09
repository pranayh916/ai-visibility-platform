# Business Fact Vault (`Module A & D`)

## Categories
- `identity` (legal name, brand name, description, website, industry, category, year established, registration)
- `contact` (primary phone, email, contact page, social profiles)
- `location` (country, state, city, street address, postal code, branches, service areas — supports optional `location_id`)
- `products_services` (product/service names, descriptions, pricing, availability, operating areas)
- `policies` (return, refund, cancellation, warranty, payment methods, delivery, booking)
- `additional` (business hours, holidays, FAQs, certifications, licenses, awards, specializations)

## Immutable Versioning
- Every creation writes `FactVersion` v1 (`previous_value=NULL`).
- Every update via `PATCH /v1/facts/{id}` or applied Verified Fix increments `current_version` and inserts a new `FactVersion` with old/new values, `change_reason`, `changed_by_user_id`, and `evidence_ids_snapshot`.
- Editing a `verified` fact's value automatically transitions it to `needs_review` so stale verifications are never silently preserved.
