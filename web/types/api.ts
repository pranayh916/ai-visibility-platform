export interface User {
  id: string;
  email: string;
  full_name: string;
  auth_mode: "oidc" | "local_dev_adapter" | string;
}

export interface TenantSummary {
  id: string;
  slug: string;
  name: string;
  status: string;
  role: "owner" | "admin" | "member" | "viewer" | string;
  created_at: string;
}

export interface AuthMeResponse {
  user: User;
  tenants: TenantSummary[];
}

export interface AuthLoginResponse {
  authorization_url: string;
  state: string;
  auth_mode: "oidc" | "local_dev_adapter";
}

export interface Business {
  id: string;
  tenant_id: string;
  name: string;
  trade_category: string;
  description?: string | null;
  primary_website_url: string | null;
  city: string | null;
  state: string | null;
  country?: string | null;
  branches?: string[];
  products?: string[];
  services?: string[];
  target_audience?: string | null;
  service_areas?: string[];
  profile_version?: number;
  status: "active" | "archived" | string;
  created_at: string;
  updated_at: string;
}

export interface BusinessCreateInput {
  name: string;
  trade_category: string;
  description?: string | null;
  primary_website_url?: string | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
  branches?: string[];
  products?: string[];
  services?: string[];
  target_audience?: string | null;
  service_areas?: string[];
}

export interface BusinessUpdateInput {
  name?: string;
  trade_category?: string;
  description?: string | null;
  primary_website_url?: string | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
  branches?: string[];
  products?: string[];
  services?: string[];
  target_audience?: string | null;
  service_areas?: string[];
  status?: "active" | "archived";
}

export interface IntegrationStatusItem {
  name: string;
  configured: boolean;
  status: "connected" | "configured_unverified" | "not_configured" | "unavailable";
  detail: string;
}

export interface IntegrationsStatusResponse {
  items: IntegrationStatusItem[];
}

export interface GscProperty {
  siteUrl: string;
  permissionLevel: string;
}

export interface GscConnection {
  id: string;
  tenant_id: string;
  business_id: string;
  kind: string;
  status: string;
  auth_mode: string;
  scopes: string[];
  selected_property_uri: string | null;
  available_properties: GscProperty[];
  last_synced_at: string | null;
  sync_cursor: Record<string, unknown>;
  data_completeness: string;
  last_error: string | null;
}

export interface GscConnectResponse {
  kind: string;
  mode: string;
  auth_url: string | null;
  connection: GscConnection | null;
}

export interface GscMetricRow {
  id: string;
  metric_date: string;
  query: string;
  landing_page: string;
  clicks: number;
  impressions: number;
  ctr: number;
  position: number;
  data_completeness: string;
}

export interface GscMetricsSummary {
  connection_id: string;
  property_uri: string | null;
  auth_mode: "mock" | "oauth" | string;
  source_label: "MOCK DATA" | "LIVE DATA" | string;
  data_completeness: string;
  total_clicks: number;
  total_impressions: number;
  row_count: number;
  empty_state_message?: string | null;
  rows: GscMetricRow[];
}

export interface QueryClassification {
  id: string;
  business_id: string;
  query_text: string;
  labels: string[];
  excluded_by_brand: boolean;
  rule_version: string;
  review_status: string;
  reviewed_at: string | null;
}

export interface AiClickRow {
  id: string;
  query_group: string;
  provider: string | null;
  metric_date: string | null;
  ai_clicks: number | null;
  ai_clicks_state: "present" | "missing" | "unavailable" | "suppressed" | string;
  impressions: number | null;
  impressions_state: "present" | "missing" | "unavailable" | "suppressed" | string;
}

export interface AiClickImport {
  id: string;
  business_id: string;
  source_type: string;
  import_version: string;
  filename: string;
  content_sha256: string;
  row_count: number;
  status: string;
  created_at: string;
  rows: AiClickRow[];
}

export interface PromptPanelItem {
  id: string;
  position: number;
  prompt_code: string;
  prompt_text: string;
  prompt_type: "question" | "commercial" | "problem" | "long_tail" | string;
  journey_stage: "awareness" | "consideration" | "decision" | "retention" | string;
  intent: string;
  location_context: string;
  tags: string[];
  prompt_version: string;
  is_edited: boolean;
}

export interface PromptPanel {
  id: string;
  tenant_id: string;
  business_id: string;
  panel_name: string;
  reporting_period: string;
  panel_version: number;
  status: "draft" | "frozen" | "superseded" | string;
  trade_category: string;
  template_version: string;
  generation_metadata?: {
    generator?: string;
    provider?: string;
    model?: string;
    generated_at?: string;
    token_usage?: { input_tokens?: number | null; output_tokens?: number | null; total_tokens?: number | null };
    estimated_cost?: { amount_minor?: number | null; currency_code?: string; cost_basis?: string };
    retry_count?: number;
    profile_version?: number;
    sources?: string[];
    gsc_available?: boolean;
    gsc_mode?: "mock" | "oauth" | null;
    website_context_available?: boolean;
    website_url_available?: boolean;
    warnings?: string[];
  };
  parent_panel_id: string | null;
  frozen_at: string | null;
  created_at: string;
  items: PromptPanelItem[];
}

export interface AiObservation {
  id: string;
  panel_item_id: string | null;
  panel_version: number;
  prompt_version: string;
  prompt_text: string;
  run_index: number;
  surface: string;
  provider: string;
  model: string;
  status: string;
  answer_text: string | null;
  citations: Array<{ url: string; title?: string | null }>;
  latency_ms: number | null;
  cost_minor: number | null;
  cost_basis: string;
  evidence_record_id: string | null;
  error_message: string | null;
  observed_at: string;
}

export interface AuditRun {
  id: string;
  tenant_id: string;
  business_id: string;
  panel_id: string;
  schedule_id: string | null;
  panel_version: number;
  execution_mode: "live" | "mock" | string;
  providers: string[];
  repeated_runs: number;
  budget_limit_minor: number | null;
  spent_minor: number;
  status: string;
  total_probes: number;
  completed_probes: number;
  failed_probes: number;
  skipped_probes: number;
  config_snapshot: Record<string, unknown>;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  observations: AiObservation[];
}

export interface ProbeSchedule {
  id: string;
  tenant_id: string;
  business_id: string;
  panel_id: string;
  name: string;
  providers: string[];
  frequency: "once" | "daily" | "weekly" | "interval_hours" | string;
  interval_hours: number | null;
  repeated_runs: number;
  timezone: string;
  execution_mode: "live" | "mock" | string;
  monthly_budget_minor: number | null;
  enabled: boolean;
  status: "active" | "paused" | "cancelled" | string;
  next_run_at: string | null;
  last_run_at: string | null;
  active_lock_run_id: string | null;
  created_at: string;
}

export interface ExtractedClaim {
  id: string;
  business_id: string;
  audit_run_id: string;
  observation_id: string;
  provider: string;
  model: string;
  extraction_model: string;
  parser_version: string;
  target_brand_mentioned: boolean;
  brand_role: string;
  competitor_mentions: string[];
  services_claimed: string[];
  commercial_claims: string[];
  factual_claims: string[];
  citations: Array<{ url: string; title?: string | null }>;
  source_spans: Array<{ field: string; quote: string; start: number; end: number }>;
  extraction_status: string;
  error_message: string | null;
  adjudication_status: string;
  adjudicated_at: string | null;
  created_at: string;
}

export interface CalibrationDatasetSummary {
  id: string;
  name: string;
  version: string;
  provenance: string;
  independently_human_reviewed: boolean;
  methodology: string;
  limitations: string;
  created_at: string;
}

export interface CalibrationPair {
  id: string;
  provider: string;
  model: string;
  prompt_text: string;
  panel_version: number;
  observed_on: string;
  api_brand_mentioned: boolean;
  consumer_brand_mentioned: boolean;
  api_brand_role: string;
  consumer_brand_role: string;
  agreement_match: boolean;
  review_status: string;
  notes: string | null;
}

export interface CalibrationEvaluation {
  dataset: CalibrationDatasetSummary;
  sample_size: number;
  mention_agreement_count: number;
  mention_agreement_rate: number | null;
  role_agreement_count: number;
  role_agreement_rate: number | null;
  per_provider: Record<
    string,
    {
      sample_size: number;
      mention_matches: number;
      role_matches: number;
      mention_agreement_rate: number | null;
      role_agreement_rate: number | null;
    }
  >;
  pairs: CalibrationPair[];
}

export interface TechnicalFinding {
  id: string;
  technical_audit_id: string;
  business_id: string;
  affected_url: string;
  check_name: string;
  result_status: string;
  severity: "error" | "warning" | "info" | string;
  state: "open" | "resolved" | "dismissed" | string;
  title: string;
  detail: string;
  evidence_excerpt: string | null;
  evidence_record_id: string | null;
  checked_at: string;
}

export interface TechnicalAudit {
  id: string;
  business_id: string;
  website_url: string;
  status: string;
  pages_scanned: number;
  robots_present: boolean;
  robots_status_code: number | null;
  bot_policies: Record<string, string>;
  sitemap_present: boolean;
  json_ld_types: string[];
  visible_qa_present: boolean;
  important_pages: string[];
  summary_json: Record<string, unknown>;
  evidence_record_id: string | null;
  crawled_at: string;
  findings: TechnicalFinding[];
}

export interface SoaMetric {
  numerator: number;
  denominator: number;
  unique_prompts: number;
  share: number | null;
  ci_low: number | null;
  ci_high: number | null;
  method: string;
  insufficient_sample: boolean;
}

export interface ShareOfAnswersReport {
  id: string;
  business_id: string;
  audit_run_id: string | null;
  reporting_period: string;
  execution_mode?: "live" | "mock";
  target_brand_name: string;
  total_observations: number;
  eligible_observations: number;
  unique_prompts: number;
  repeated_runs: number;
  exclusions_json: Record<string, number>;
  brand_mention_share: SoaMetric;
  recommendation_share: SoaMetric;
  competitor_shares: Array<SoaMetric & { competitor_name: string }>;
  provider_breakdown: Record<
    string,
    { brand_mention_share: SoaMetric; recommendation_share: SoaMetric }
  >;
  methodology: string;
  computed_at: string;
}

export interface Scorecard {
  id: string;
  business_id: string;
  audit_run_id: string | null;
  soa_report_id: string | null;
  technical_audit_id: string | null;
  business_name: string;
  reporting_period: string;
  overall_summary: Record<string, unknown>;
  scorecard_payload: Record<string, unknown>;
  pdf_byte_size: number | null;
  generated_at: string;
}

export interface ShareLink {
  id: string;
  scorecard_id: string;
  token_prefix: string;
  status: "active" | "expired" | "revoked" | string;
  expires_at: string;
  revoked_at: string | null;
  created_at: string;
  token?: string | null;
}

export interface PublicScorecard {
  business_name: string;
  trade_category: string | null;
  city: string | null;
  state: string | null;
  reporting_period: string;
  generated_at: string | null;
  share_of_answers: Record<string, unknown>;
  competitor_comparisons: Array<SoaMetric & { competitor_name: string }>;
  provider_comparisons: Record<string, unknown>;
  recommendations: Array<{ priority: string; title: string; detail: string }>;
  methodology: string;
  limitations: string;
}

export interface CostSummary {
  currency_code: string;
  total_amount_minor: number;
  actual_amount_minor: number;
  estimated_amount_minor: number;
  unavailable_records_count: number;
  total_records: number;
  by_provider: Array<{
    provider: string;
    amount_minor: number;
    requests: number;
    input_tokens: number;
    output_tokens: number;
  }>;
  by_model: Array<{
    model: string;
    provider: string;
    amount_minor: number;
    requests: number;
    input_tokens: number;
    output_tokens: number;
  }>;
  by_audit: Array<{
    audit_id: string;
    business_id: string;
    status: string;
    execution_mode: string;
    spent_minor: number;
    budget_limit_minor: number | null;
    budget_utilization_pct: number | null;
    created_at: string;
  }>;
  by_month: Array<{ month: string; amount_minor: number }>;
}


// --- Phase 2: Business Fact Vault, Evidence, Verification, Findings & Verified Fixes ---

export type FactCategory = string;

export type FactVerificationStatus =
  | "draft"
  | "pending_verification"
  | "verified"
  | "rejected"
  | "needs_review"
  | "expired"
  | "disputed";

export interface FactItem {
  id: string;
  tenant_id: string;
  business_id: string;
  category: FactCategory | string;
  fact_key: string;
  fact_value: string;
  structured_value: Record<string, unknown> | null;
  location_id: string | null;
  verification_status: FactVerificationStatus | string;
  current_version: number;
  expires_at: string | null;
  next_review_at: string | null;
  created_by_user_id: string | null;
  verified_by_user_id: string | null;
  verified_at: string | null;
  ai_generated: boolean;
  source_notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface FactVersionItem {
  id: string;
  fact_id: string;
  version_number: number;
  fact_key: string;
  category: string;
  previous_value: string | null;
  new_value: string;
  previous_structured_value: Record<string, unknown> | null;
  new_structured_value: Record<string, unknown> | null;
  verification_status_at_version: string;
  change_reason: string;
  changed_by_user_id: string | null;
  evidence_ids_snapshot: string[];
  created_at: string;
}

export interface EvidenceRecordItem {
  id: string;
  tenant_id: string;
  business_id: string | null;
  evidence_object_id: string | null;
  evidence_type: string;
  source_name: string | null;
  source_ref: string;
  original_filename: string | null;
  content_sha256: string;
  verification_status: "unverified" | "verified" | "rejected" | "expired" | string;
  uploaded_by_user_id: string | null;
  reviewed_by_user_id: string | null;
  reviewed_at: string | null;
  expires_at: string | null;
  last_checked_at: string | null;
  notes: string | null;
  collected_at: string;
}

export interface FactDetailResponse {
  fact: FactItem;
  evidence: EvidenceRecordItem[];
}

export interface FactHistoryResponse {
  versions: FactVersionItem[];
  verifications: Array<{
    id: string;
    fact_version_number: number;
    status: string;
    decision_reason: string | null;
    submitted_at: string;
    reviewed_at: string | null;
  }>;
  changes: Array<{
    id: string;
    existing_value: string;
    proposed_value: string;
    status: string;
    reason: string;
    applied_version_number: number | null;
    created_at: string;
  }>;
  audit_events: Array<{
    id: string;
    event_type: string;
    details: Record<string, unknown>;
    created_at: string;
  }>;
}

export interface VerificationReviewItem {
  id: string;
  tenant_id: string;
  business_id: string;
  fact_id: string;
  fact_version_number: number;
  status: "pending" | "approved" | "rejected" | "changes_requested" | string;
  submitted_by_user_id: string | null;
  reviewer_user_id: string | null;
  decision_reason: string | null;
  ai_recommendation: string | null;
  submitted_at: string;
  reviewed_at: string | null;
}

export interface BusinessFindingItem {
  id: string;
  tenant_id: string;
  business_id: string;
  related_fact_id: string | null;
  finding_type: string;
  description: string;
  severity: "low" | "medium" | "high" | "critical" | string;
  status: "open" | "in_progress" | "awaiting_review" | "resolved" | "dismissed" | string;
  detection_source: string;
  recommended_action: string | null;
  resolution_notes: string | null;
  resolved_by_user_id: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface FactChangeItem {
  id: string;
  tenant_id: string;
  business_id: string;
  fact_id: string;
  related_finding_id: string | null;
  existing_value: string;
  proposed_value: string;
  proposed_structured_value: Record<string, unknown> | null;
  reason: string;
  status: "draft" | "pending_review" | "approved" | "rejected" | "applied" | "cancelled" | string;
  ai_suggested: boolean;
  created_by_user_id: string | null;
  reviewed_by_user_id: string | null;
  approval_reason: string | null;
  rejection_reason: string | null;
  applied_version_number: number | null;
  created_at: string;
  reviewed_at: string | null;
  applied_at: string | null;
}


// --- Phase 3: Truth Sync & Drift Detection ---

export interface TruthSourceItem {
  id: string;
  tenant_id: string;
  business_id: string;
  source_type: string;
  source_name: string;
  source_url: string | null;
  source_ownership: string;
  trust_classification: string;
  authority_scopes: string[];
  monitoring_frequency_hours: number;
  is_enabled: boolean;
  status: string;
  http_etag: string | null;
  http_last_modified: string | null;
  last_content_hash: string | null;
  last_checked_at: string | null;
  last_successful_check_at: string | null;
  last_error: string | null;
  created_at: string;
}

export interface MonitoringScheduleItem {
  id: string;
  business_id: string;
  is_active: boolean;
  default_frequency_hours: number;
  stale_review_days: number;
  min_confidence_for_drift: number;
  critical_threshold: number;
  high_threshold: number;
  medium_threshold: number;
  notify_on_critical: boolean;
  notify_on_high: boolean;
  notify_on_source_failure: boolean;
  next_run_at: string | null;
}

export interface CheckRunItem {
  id: string;
  business_id: string;
  truth_source_id: string;
  snapshot_id: string | null;
  status: string;
  http_status_code: number | null;
  observations_created: number;
  drifts_detected: number;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
}

export interface FactObservationItem {
  id: string;
  business_id: string;
  related_fact_id: string | null;
  truth_source_id: string | null;
  snapshot_id: string | null;
  fact_category: string;
  fact_key: string;
  observed_value: string | null;
  observation_type: string;
  extraction_method: string;
  ai_provider: string | null;
  ai_model: string | null;
  confidence_score: number;
  review_status: string;
  observed_at: string;
}

export interface DriftRecordItem {
  id: string;
  business_id: string;
  fact_id: string | null;
  observation_id: string | null;
  fact_key: string;
  previous_value: string | null;
  newly_observed_value: string | null;
  source_references: Array<Record<string, unknown>>;
  drift_category: string;
  severity: "informational" | "low" | "medium" | "high" | "critical" | string;
  confidence: number;
  status: string;
  recommended_action: string | null;
  ai_explanation: string | null;
  first_detected_at: string;
  last_detected_at: string;
}

export interface ReconciliationItem {
  id: string;
  business_id: string;
  drift_id: string;
  fact_change_id: string | null;
  decision: string;
  reviewer_user_id: string | null;
  notes: string;
  created_at: string;
}

export interface DriftDetailResponse {
  drift: DriftRecordItem;
  score: {
    total_score: number;
    computed_severity: string;
    factors: Record<string, unknown>;
    formula_version: string;
  } | null;
  reconciliations: ReconciliationItem[];
}

export interface AgentCredentialItem {
  id: string;
  tenant_id: string;
  business_id: string | null;
  name: string;
  key_prefix: string;
  scopes: string[];
  rate_limit_per_minute: number;
  status: string;
  expires_at: string | null;
  revoked_at: string | null;
  last_used_at: string | null;
  created_at: string;
}

export interface AgentCredentialCreateResult extends AgentCredentialItem {
  plaintext_key: string;
}

export interface AgentAccessLogItem {
  id: string;
  tenant_id: string;
  business_id: string | null;
  credential_id: string | null;
  endpoint: string;
  http_method: string;
  status_code: number;
  fact_count_returned: number;
  requested_categories: string[];
  latency_ms: number;
  created_at: string;
}

export interface TestLabConfigItem {
  id: string;
  tenant_id: string;
  business_id: string;
  name: string;
  description: string | null;
  fact_categories: string[];
  questions: Array<{ id: string; question_text: string; expected_fact_keys: string[] }>;
  provider: string;
  model_name: string | null;
  execution_mode: string;
  max_questions: number;
  created_at: string;
}

export interface TestLabRunItem {
  id: string;
  tenant_id: string;
  business_id: string;
  config_id: string;
  status: string;
  provider: string;
  model_name: string | null;
  execution_mode: string;
  total_questions: number;
  completed_questions: number;
  failed_questions: number;
  overall_accuracy_score: number | null;
  fact_coverage_score: number | null;
  total_cost_minor: number | null;
  cost_basis: string;
  error_summary: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface TestLabResultItem {
  id: string;
  question_id: string;
  question_text: string;
  expected_fact_ids: string[];
  expected_facts_snapshot: Array<Record<string, unknown>>;
  agent_response_text: string | null;
  status: string;
  correctness_score: number | null;
  coverage_score: number | null;
  matched_facts: Array<Record<string, unknown>>;
  missing_facts: Array<Record<string, unknown>>;
  contradictions: Array<Record<string, unknown>>;
  evaluation_notes: string | null;
  evaluator_type: string;
  provider_latency_ms: number | null;
  cost_minor: number | null;
  error_message: string | null;
}

export interface TestLabRunDetailResponse {
  run: TestLabRunItem;
  results: TestLabResultItem[];
}

export interface TestLabCompareResponse {
  run_a_id: string;
  run_b_id: string;
  accuracy_delta: number | null;
  coverage_delta: number | null;
  regression_detected: boolean;
  question_diffs: Array<{
    question_id: string;
    question_text: string;
    run_a_status: string | null;
    run_b_status: string;
    run_a_correctness: number | null;
    run_b_correctness: number | null;
  }>;
}

export interface TestLabGeneratedQuestionsResponse {
  business_id: string;
  business_name: string;
  trade_category: string;
  location_display: string | null;
  has_verified_facts: boolean;
  verified_fact_count: number;
  questions: Array<{
    id: string;
    category: string;
    question_text: string;
    expected_fact_keys: string[];
  }>;
  message: string;
}
