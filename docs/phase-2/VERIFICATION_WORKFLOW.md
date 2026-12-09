# Fact Verification Workflow (`Module C`)

## Supported Fact Statuses
`draft` → `pending_verification` → `verified` | `rejected` | `needs_review` | `expired` | `disputed`

## Rules
1. `POST /v1/facts/{fact_id}/submit-verification` checks completeness (non-empty value + at least one attached `FactSource` evidence record) and enqueues a `VerificationReview(status='pending')`.
2. AI may supply an advisory `ai_recommendation`, but **AI never approves facts**.
3. Only `owner` and `admin` (`fact:verify`) can execute:
   - `POST /v1/verifications/{id}/approve` → Fact becomes `verified` (`verified_by_user_id`, `verified_at`).
   - `POST /v1/verifications/{id}/reject` → Fact becomes `rejected`.
   - `POST /v1/verifications/{id}/request-changes` → Fact becomes `needs_review`.
4. Every decision requires a non-empty `reason` and creates a permanent `AuditEvent`.
5. `check_and_flag_expirations` marks expired evidence/facts and moves verified facts backed by expired evidence to `needs_review`.
