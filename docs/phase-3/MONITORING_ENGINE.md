# Automated Truth Monitoring Engine (`Module B & C`)

- Uses `SecureWebsiteFetcher.fetch(..., respect_robots=True, if_none_match=..., if_modified_since=...)`.
- Avoids redundant downloads/extraction on `HTTP 304 Not Modified` or unchanged normalized SHA-256 content hashes (`status='succeeded_unchanged'`).
- On content change: archives raw evidence (`EvidenceRecord`), writes an immutable `SourceSnapshot`, extracts structured attributes, and creates unverified `FactObservation` records (`new_fact`, `changed_fact`, `missing_fact`, `conflicting_fact`, `unchanged_fact`, `uncertain_fact`).
- Failed fetches (`HTTP 4xx/5xx`, timeouts, network errors, SSRF blocks) record `SourceCheckRun(status='failed_fetch'|'blocked_ssrf')` and **never** generate `missing_info` drift.
