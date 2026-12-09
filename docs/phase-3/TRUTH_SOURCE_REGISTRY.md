# Truth Source Registry (`Module A`)

- Supported types: `official_website`, `location_page`, `uploaded_document`, `authorized_api`, `approved_profile`, `other`.
- Ownership: `business_owned`, `third_party_approved`, `regulator`.
- Trust classifications: `primary`, `high`, `medium`, `advisory`, evaluated in context of `authority_scopes` via `evaluate_source_authority(source, fact_category)`.
- Every URL is validated against SSRF policies on registration and re-validated on every fetch and redirect hop.
- Supports pause/resume (`is_enabled`), monitoring frequency (1–720 hours), and tracks `http_etag`, `http_last_modified`, `last_content_hash`, `last_checked_at`, `last_successful_check_at`, and `last_error`.
