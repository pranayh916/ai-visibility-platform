# Milestone B — Database Baseline & Inspection Resolution

Date: 2026-12-10
Database: `ai_visibility_dev` (role: `avp_app`, PostgreSQL 18)
Alembic Revision: `0010_p4_agent_cred_resolver (head)`

## 1. Root Cause of Milestone A Inspection Errors
During Milestone A, initial ad-hoc SQL queries exited with code `1` because:
1. A PowerShell inline string had unescaped quotes.
2. Column names were guessed (`mention_share`, `excluded_observations`, `report_json`, `payload_json`) instead of matching the actual ORM columns on `share_of_answers_reports` (`exclusions_json`, `brand_mention_share`, `recommendation_share`).
3. `Business` did not yet have a `country` column (`country` only existed on `business_locations`).

All queries were re-run cleanly via SQLAlchemy ORM with `set_tenant_rls_context()` and exited with code `0`.

## 2. Verified Database State (`ai_visibility_dev`)
- **Tenant:** `4fbd9045-b06e-432f-aefd-f1a4a15353b8` (`Local Dev User's Workspace`, slug `local-dev-user-s-workspace`)
- **Businesses (`2`):**
  1. `e03c6450-9070-4391-a919-0e141e591419` — `ABC School` | `trade_category='hvac'` | `city='Pune'` | `state='OH'` | `primary_website_url='https://www.w3schools.com/?utm_source=chatgpt.com'`
  2. `71645f62-a650-41c1-8d32-20fb426cffd8` — `Theobroma` | `trade_category='hvac'` | `city='Pune'` | `state='Maharashtra'` | `primary_website_url='https://theobroma.in/?utm_source'`
- **Prompt Panels (`4`):**
  - `Theobroma`: `v1` (`draft`), `v2` (`frozen`), `v3` (`draft`) — all `trade='hvac'`, `period='2026-12'`
  - `ABC School`: `v1` (`draft`) — `trade='hvac'`, `period='2026-12'`
- **Audit Runs (`4`):**
  - `ABC School`: `4fc1051e...` (`completed`, `mock`, `20/20` probes)
  - `Theobroma`: `5a1201eb...` (`completed`, `mock`, `20/20`), `5943f309...` (`failed`, `live`, `0/200` completed, `200` failed), `2b3996f8...` (`completed`, `mock`, `20/20`)
- **AI Observations Breakdown:**
  - `ABC School`: `gemini` `succeeded`: `20`
  - `Theobroma`: `gemini` `succeeded`: `40` (from the 2 `mock` audits), `gemini` `failed`: `100`, `openai` `not_configured`: `100`
- **Share-of-Answers Reports:**
  - `Theobroma` (`period='all'`): `40/240` eligible/total, `exclusions={'failed': 100, 'not_configured': 100, 'budget_skipped': 0, 'skipped_empty': 0}`, `brand_mention_share=2/40 (5.0%)`, `recommendation_share=0/40 (0.0%)`.
  - `ABC School` (`period='all'`): `20/20` eligible/total, `brand_mention_share=1/20 (5.0%)`, `recommendation_share=0/20 (0.0%)`.
- **Facts (`facts` table):** `0` rows (`[]`).
