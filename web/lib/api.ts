import type {
  AiClickImport,
  AuthLoginResponse,
  AuthMeResponse,
  Business,
  BusinessCreateInput,
  BusinessUpdateInput,
  GscConnection,
  GscConnectResponse,
  GscMetricsSummary,
  IntegrationsStatusResponse,
  ProbeSchedule,
  PromptPanel,
  PromptPanelItem,
  QueryClassification,
  TenantSummary,
  AuditRun,
  CalibrationDatasetSummary,
  CalibrationEvaluation,
  CostSummary,
  ExtractedClaim,
  PublicScorecard,
  Scorecard,
  ShareLink,
  ShareOfAnswersReport,
  TechnicalAudit,
  TechnicalFinding,
  BusinessFindingItem,
  EvidenceRecordItem,
  FactCategory,
  FactChangeItem,
  FactDetailResponse,
  FactHistoryResponse,
  FactItem,
  FactVersionItem,
  VerificationReviewItem,
  CheckRunItem,
  DriftDetailResponse,
  DriftRecordItem,
  FactObservationItem,
  MonitoringScheduleItem,
  ReconciliationItem,
  TruthSourceItem,
} from "@/types/api";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  fieldErrors: Record<string, string>;
  constructor(status: number, message: string, fieldErrors: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

async function request<T>(
  path: string,
  options: RequestInit & { tenantId?: string } = {}
): Promise<T> {
  const { tenantId, headers, ...rest } = options;
  const reqHeaders: Record<string, string> = {
    "Content-Type": "application/json",
    ...(headers as Record<string, string> | undefined),
  };
  if (tenantId) {
    reqHeaders["X-Tenant-ID"] = tenantId;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: reqHeaders,
    credentials: "include",
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    let fieldErrors: Record<string, string> = {};
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body?.detail)) {
        fieldErrors = Object.fromEntries(
          body.detail
            .filter((item: unknown) => typeof item === "object" && item !== null)
            .map((item: { loc?: unknown[]; msg?: unknown }) => {
              const loc = Array.isArray(item.loc) ? item.loc.filter((part) => part !== "body") : [];
              return [loc.join(".") || "request", typeof item.msg === "string" ? item.msg : "Invalid value"];
            })
        );
        detail = Object.entries(fieldErrors).map(([field, message]) => `${field}: ${message}`).join("; ") || detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, detail, fieldErrors);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const apiClient = {
  getLoginUrl: () => request<AuthLoginResponse>("/api/auth/login"),
  completeLocalCallback: (code: string, devEmail?: string, devName?: string) => {
    const params = new URLSearchParams({ code });
    if (devEmail) params.set("dev_email", devEmail);
    if (devName) params.set("dev_name", devName);
    return request<AuthMeResponse>(`/api/auth/callback?${params.toString()}`);
  },
  getMe: () => request<AuthMeResponse>("/api/auth/me"),
  logout: () => request<void>("/api/auth/logout", { method: "POST" }),

  listTenants: () => request<TenantSummary[]>("/api/tenants"),
  createTenant: (name: string) =>
    request<TenantSummary>("/api/tenants", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),

  listBusinesses: (tenantId: string) =>
    request<Business[]>("/api/businesses", { tenantId }),
  createBusiness: (tenantId: string, data: BusinessCreateInput) =>
    request<Business>("/api/businesses", {
      method: "POST",
      tenantId,
      body: JSON.stringify(data),
    }),
  updateBusiness: (tenantId: string, businessId: string, data: BusinessUpdateInput) =>
    request<Business>(`/api/businesses/${businessId}`, {
      method: "PATCH",
      tenantId,
      body: JSON.stringify(data),
    }),

  getIntegrationsStatus: (tenantId: string) =>
    request<IntegrationsStatusResponse>("/api/integrations/status", { tenantId }),

  // Phase 1 Milestone A: GSC, RE2 Labels, AI Clicks
  connectGsc: (tenantId: string, businessId: string, mode: "auto" | "oauth" | "mock" = "auto") =>
    request<GscConnectResponse>("/v1/integrations/gsc/connect", {
      method: "POST",
      tenantId,
      body: JSON.stringify({ business_id: businessId, mode }),
    }),
  listGscConnections: (tenantId: string, businessId?: string) => {
    const qs = businessId ? `?business_id=${encodeURIComponent(businessId)}` : "";
    return request<GscConnection[]>(`/v1/integrations/gsc/connections${qs}`, { tenantId });
  },
  selectGscProperty: (tenantId: string, connectionId: string, propertyUri: string) =>
    request<GscConnection>(`/v1/integrations/gsc/${connectionId}/property`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ property_uri: propertyUri }),
    }),
  syncGsc: (tenantId: string, connectionId: string) =>
    request<GscConnection>(`/v1/integrations/gsc/${connectionId}/sync`, {
      method: "POST",
      tenantId,
    }),
  disconnectGsc: (tenantId: string, connectionId: string) =>
    request<GscConnection>(`/v1/integrations/gsc/${connectionId}/disconnect`, {
      method: "POST",
      tenantId,
    }),
  getGscMetrics: (tenantId: string, connectionId: string) =>
    request<GscMetricsSummary>(`/v1/integrations/gsc/${connectionId}/metrics`, { tenantId }),

  classifyQueries: (
    tenantId: string,
    businessId: string,
    queries: string[],
    excludingRegex?: string
  ) =>
    request<QueryClassification[]>("/v1/labels/classify", {
      method: "POST",
      tenantId,
      body: JSON.stringify({
        business_id: businessId,
        queries,
        excluding_regex: excludingRegex || null,
      }),
    }),
  listClassifications: (tenantId: string, businessId: string) =>
    request<QueryClassification[]>(
      `/v1/labels/classifications?business_id=${encodeURIComponent(businessId)}`,
      { tenantId }
    ),
  reviewClassification: (
    tenantId: string,
    classificationId: string,
    labels: string[],
    excludedByBrand: boolean
  ) =>
    request<QueryClassification>(`/v1/labels/classifications/${classificationId}`, {
      method: "PATCH",
      tenantId,
      body: JSON.stringify({ labels, excluded_by_brand: excludedByBrand }),
    }),

  importAiClicksCsv: (
    tenantId: string,
    payload: {
      business_id: string;
      filename: string;
      csv_content: string;
      import_version: string;
      column_mapping: Record<string, string>;
    }
  ) =>
    request<AiClickImport>("/v1/ai-clicks/import", {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  listAiClickImports: (tenantId: string, businessId: string) =>
    request<AiClickImport[]>(
      `/v1/ai-clicks/imports?business_id=${encodeURIComponent(businessId)}`,
      { tenantId }
    ),

  // Phase 1 Milestone B: Prompt Panels & Probe Scheduler
  createPromptPanel: (
    tenantId: string,
    businessId: string,
    reportingPeriod: string,
    panelName?: string
  ) =>
    request<PromptPanel>(`/v1/businesses/${businessId}/prompt-panels`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ reporting_period: reportingPeriod, panel_name: panelName || null }),
    }),
  listPromptPanels: (tenantId: string, businessId: string) =>
    request<PromptPanel[]>(`/v1/businesses/${businessId}/prompt-panels`, { tenantId }),
  updatePromptItem: (
    tenantId: string,
    panelId: string,
    itemId: string,
    data: { prompt_text?: string; prompt_type?: string; journey_stage?: string }
  ) =>
    request<PromptPanelItem>(`/v1/prompt-panels/${panelId}/items/${itemId}`, {
      method: "PATCH",
      tenantId,
      body: JSON.stringify(data),
    }),
  freezePromptPanel: (tenantId: string, panelId: string) =>
    request<PromptPanel>(`/v1/prompt-panels/${panelId}/freeze`, {
      method: "POST",
      tenantId,
    }),
  rejectPromptPanel: (tenantId: string, panelId: string) =>
    request<PromptPanel>(`/v1/prompt-panels/${panelId}/reject`, {
      method: "POST",
      tenantId,
    }),
  newPromptPanelVersion: (tenantId: string, panelId: string) =>
    request<PromptPanel>(`/v1/prompt-panels/${panelId}/new-version`, {
      method: "POST",
      tenantId,
    }),

  launchAudit: (
    tenantId: string,
    payload: {
      business_id: string;
      panel_id: string;
      providers: string[];
      repeated_runs: number;
      execution_mode: "live" | "mock";
      budget_limit_minor?: number | null;
      run_async?: boolean;
    }
  ) =>
    request<AuditRun>("/v1/audits", {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  getAudit: (tenantId: string, auditId: string) =>
    request<AuditRun>(`/v1/audits/${auditId}`, { tenantId }),
  listBusinessAudits: (tenantId: string, businessId: string) =>
    request<AuditRun[]>(`/v1/businesses/${businessId}/audits`, { tenantId }),

  createProbeSchedule: (
    tenantId: string,
    payload: {
      business_id: string;
      panel_id: string;
      name: string;
      providers: string[];
      frequency: string;
      interval_hours?: number | null;
      repeated_runs: number;
      timezone: string;
      execution_mode: "live" | "mock";
      monthly_budget_minor?: number | null;
      enabled: boolean;
    }
  ) =>
    request<ProbeSchedule>("/v1/probe-schedules", {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  listProbeSchedules: (tenantId: string, businessId?: string) => {
    const qs = businessId ? `?business_id=${encodeURIComponent(businessId)}` : "";
    return request<ProbeSchedule[]>(`/v1/probe-schedules${qs}`, { tenantId });
  },
  updateProbeSchedule: (
    tenantId: string,
    scheduleId: string,
    payload: { enabled?: boolean; frequency?: string }
  ) =>
    request<ProbeSchedule>(`/v1/probe-schedules/${scheduleId}`, {
      method: "PATCH",
      tenantId,
      body: JSON.stringify(payload),
    }),
  cancelProbeSchedule: (tenantId: string, scheduleId: string) =>
    request<ProbeSchedule>(`/v1/probe-schedules/${scheduleId}`, {
      method: "DELETE",
      tenantId,
    }),
  runProbeScheduleNow: (tenantId: string, scheduleId: string) =>
    request<AuditRun>(`/v1/probe-schedules/${scheduleId}/run-now`, {
      method: "POST",
      tenantId,
    }),

  // Phase 1 Milestone C: Claims & Consumer Calibration
  extractAuditClaims: (tenantId: string, auditId: string) =>
    request<ExtractedClaim[]>(`/v1/audits/${auditId}/extract-claims`, {
      method: "POST",
      tenantId,
    }),
  listClaims: (
    tenantId: string,
    filters?: { auditId?: string; provider?: string; brandRole?: string }
  ) => {
    const params = new URLSearchParams();
    if (filters?.auditId) params.set("audit_id", filters.auditId);
    if (filters?.provider) params.set("provider", filters.provider);
    if (filters?.brandRole) params.set("brand_role", filters.brandRole);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<ExtractedClaim[]>(`/v1/claims${qs}`, { tenantId });
  },
  adjudicateClaim: (
    tenantId: string,
    claimId: string,
    payload: {
      target_brand_mentioned: boolean;
      brand_role: string;
      competitor_mentions: string[];
      services_claimed: string[];
      commercial_claims: string[];
      factual_claims: string[];
    }
  ) =>
    request<ExtractedClaim>(`/v1/claims/${claimId}/adjudicate`, {
      method: "PATCH",
      tenantId,
      body: JSON.stringify(payload),
    }),
  loadSampleCalibration: (tenantId: string) =>
    request<CalibrationDatasetSummary>("/v1/calibration/datasets/load-sample", {
      method: "POST",
      tenantId,
    }),
  listCalibrationDatasets: (tenantId: string) =>
    request<CalibrationDatasetSummary[]>("/v1/calibration/datasets", { tenantId }),
  getCalibrationEvaluation: (tenantId: string, datasetId: string) =>
    request<CalibrationEvaluation>(`/v1/calibration/datasets/${datasetId}`, { tenantId }),

  // Phase 1 Milestone D: Technical Audit & Share-of-Answers
  launchTechnicalAudit: (
    tenantId: string,
    payload: { business_id: string; website_url?: string | null; max_pages?: number }
  ) =>
    request<TechnicalAudit>("/v1/technical-audits", {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  listTechnicalAudits: (tenantId: string, businessId?: string) => {
    const qs = businessId ? `?business_id=${encodeURIComponent(businessId)}` : "";
    return request<TechnicalAudit[]>(`/v1/technical-audits${qs}`, { tenantId });
  },
  getTechnicalAudit: (tenantId: string, auditId: string) =>
    request<TechnicalAudit>(`/v1/technical-audits/${auditId}`, { tenantId }),
  listFindings: (tenantId: string, filters?: { state?: string; businessId?: string }) => {
    const params = new URLSearchParams();
    if (filters?.state) params.set("state", filters.state);
    if (filters?.businessId) params.set("business_id", filters.businessId);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<TechnicalFinding[]>(`/v1/findings${qs}`, { tenantId });
  },
  updateFindingState: (tenantId: string, findingId: string, state: "open" | "resolved" | "dismissed") =>
    request<TechnicalFinding>(`/v1/findings/${findingId}`, {
      method: "PATCH",
      tenantId,
      body: JSON.stringify({ state }),
    }),
  computeShareOfAnswers: (
    tenantId: string,
    payload: {
      business_id: string;
      audit_run_id?: string | null;
      reporting_period?: string | null;
      execution_mode?: "live" | "mock";
      provider?: string | null;
    }
  ) =>
    request<ShareOfAnswersReport>("/v1/share-of-answers", {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  listShareOfAnswers: (
    tenantId: string,
    businessId?: string,
    executionMode?: "live" | "mock",
    reportingPeriod?: string
  ) => {
    const params = new URLSearchParams();
    if (businessId) params.set("business_id", businessId);
    if (executionMode) params.set("execution_mode", executionMode);
    if (reportingPeriod) params.set("reporting_period", reportingPeriod);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<ShareOfAnswersReport[]>(`/v1/share-of-answers${qs}`, { tenantId });
  },

  // Phase 1 Milestone E: Scorecards, Share Links, Costs
  generateScorecard: (
    tenantId: string,
    payload: { business_id: string; audit_run_id?: string | null; reporting_period?: string | null }
  ) =>
    request<Scorecard>("/v1/scorecards", {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  listScorecards: (tenantId: string, businessId?: string) => {
    const qs = businessId ? `?business_id=${encodeURIComponent(businessId)}` : "";
    return request<Scorecard[]>(`/v1/scorecards${qs}`, { tenantId });
  },
  getScorecardPdfUrl: (scorecardId: string) =>
    `${API_BASE}/v1/scorecards/${scorecardId}?format=pdf`,
  createShareLink: (tenantId: string, scorecardId: string, expiresInHours = 72) =>
    request<ShareLink>("/v1/share-links", {
      method: "POST",
      tenantId,
      body: JSON.stringify({ scorecard_id: scorecardId, expires_in_hours: expiresInHours }),
    }),
  listShareLinks: (tenantId: string, scorecardId?: string) => {
    const qs = scorecardId ? `?scorecard_id=${encodeURIComponent(scorecardId)}` : "";
    return request<ShareLink[]>(`/v1/share-links${qs}`, { tenantId });
  },
  revokeShareLink: (tenantId: string, shareLinkId: string) =>
    request<ShareLink>(`/v1/share-links/${shareLinkId}`, {
      method: "DELETE",
      tenantId,
    }),
  getPublicSharedScorecard: (token: string) =>
    request<PublicScorecard>(`/v1/public/share/${encodeURIComponent(token)}`),
  getCosts: (
    tenantId: string,
    filters?: { businessId?: string; provider?: string; model?: string }
  ) => {
    const params = new URLSearchParams();
    if (filters?.businessId) params.set("business_id", filters.businessId);
    if (filters?.provider) params.set("provider", filters.provider);
    if (filters?.model) params.set("model", filters.model);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<CostSummary>(`/v1/costs${qs}`, { tenantId });
  },

  // --- Phase 2: Business Fact Vault, Evidence, Verification, Findings & Verified Fixes ---
  listBusinessFacts: (
    tenantId: string,
    businessId: string,
    filters?: { category?: string; verificationStatus?: string; search?: string }
  ) => {
    const params = new URLSearchParams();
    if (filters?.category) params.set("category", filters.category);
    if (filters?.verificationStatus) params.set("verification_status", filters.verificationStatus);
    if (filters?.search) params.set("search", filters.search);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<FactItem[]>(`/v1/businesses/${businessId}/facts${qs}`, { tenantId });
  },
  createBusinessFact: (
    tenantId: string,
    businessId: string,
    payload: {
      category: FactCategory;
      fact_key: string;
      fact_value: string;
      source_notes?: string | null;
      evidence_ids?: string[];
    }
  ) =>
    request<FactItem>(`/v1/businesses/${businessId}/facts`, {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  getFactDetail: (tenantId: string, factId: string) =>
    request<FactDetailResponse>(`/v1/facts/${factId}`, { tenantId }),
  updateFact: (
    tenantId: string,
    factId: string,
    payload: { change_reason: string; fact_value?: string; category?: FactCategory; evidence_ids?: string[] }
  ) =>
    request<FactItem>(`/v1/facts/${factId}`, {
      method: "PATCH",
      tenantId,
      body: JSON.stringify(payload),
    }),
  getFactVersions: (tenantId: string, factId: string) =>
    request<FactVersionItem[]>(`/v1/facts/${factId}/versions`, { tenantId }),
  getFactHistory: (tenantId: string, factId: string) =>
    request<FactHistoryResponse>(`/v1/facts/${factId}/history`, { tenantId }),
  compareBusinessFacts: (tenantId: string, businessId: string) =>
    request<{ findings_created: number; finding_ids: string[] }>(
      `/v1/businesses/${businessId}/facts/compare`,
      { method: "POST", tenantId }
    ),

  listBusinessEvidence: (
    tenantId: string,
    businessId: string,
    filters?: { verificationStatus?: string; search?: string }
  ) => {
    const params = new URLSearchParams();
    if (filters?.verificationStatus) params.set("verification_status", filters.verificationStatus);
    if (filters?.search) params.set("search", filters.search);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<EvidenceRecordItem[]>(`/v1/businesses/${businessId}/evidence${qs}`, { tenantId });
  },
  createBusinessEvidence: (
    tenantId: string,
    businessId: string,
    payload: {
      evidence_type: string;
      source_name: string;
      source_url?: string | null;
      notes?: string | null;
    }
  ) =>
    request<EvidenceRecordItem>(`/v1/businesses/${businessId}/evidence`, {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  uploadBusinessEvidence: (
    tenantId: string,
    businessId: string,
    payload: {
      filename: string;
      content_type: string;
      content_base64: string;
      evidence_type?: string;
      source_name?: string;
      notes?: string;
    }
  ) =>
    request<EvidenceRecordItem>(`/v1/businesses/${businessId}/evidence/upload`, {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  reviewEvidence: (
    tenantId: string,
    evidenceId: string,
    decision: "verified" | "rejected" | "expired",
    notes: string
  ) =>
    request<EvidenceRecordItem>(`/v1/evidence/${evidenceId}/review`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ decision, notes }),
    }),

  submitFactVerification: (tenantId: string, factId: string) =>
    request<VerificationReviewItem>(`/v1/facts/${factId}/submit-verification`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({}),
    }),
  listVerifications: (tenantId: string, status?: string) => {
    const qs = status ? `?status=${encodeURIComponent(status)}` : "";
    return request<VerificationReviewItem[]>(`/v1/verifications${qs}`, { tenantId });
  },
  approveVerification: (tenantId: string, verificationId: string, reason: string) =>
    request<VerificationReviewItem>(`/v1/verifications/${verificationId}/approve`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ reason }),
    }),
  rejectVerification: (tenantId: string, verificationId: string, reason: string) =>
    request<VerificationReviewItem>(`/v1/verifications/${verificationId}/reject`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ reason }),
    }),
  requestVerificationChanges: (tenantId: string, verificationId: string, reason: string) =>
    request<VerificationReviewItem>(`/v1/verifications/${verificationId}/request-changes`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ reason }),
    }),

  listBusinessFindings: (tenantId: string, businessId: string, filters?: { status?: string; severity?: string }) => {
    const params = new URLSearchParams();
    if (filters?.status) params.set("status", filters.status);
    if (filters?.severity) params.set("severity", filters.severity);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<BusinessFindingItem[]>(`/v1/businesses/${businessId}/findings${qs}`, { tenantId });
  },
  resolveBusinessFinding: (tenantId: string, findingId: string, resolutionNotes: string) =>
    request<BusinessFindingItem>(`/v1/findings/${findingId}/resolve`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ resolution_notes: resolutionNotes }),
    }),
  dismissBusinessFinding: (tenantId: string, findingId: string, resolutionNotes: string) =>
    request<BusinessFindingItem>(`/v1/findings/${findingId}/dismiss`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ resolution_notes: resolutionNotes }),
    }),

  listBusinessChanges: (tenantId: string, businessId: string, status?: string) => {
    const qs = status ? `?status=${encodeURIComponent(status)}` : "";
    return request<FactChangeItem[]>(`/v1/businesses/${businessId}/changes${qs}`, { tenantId });
  },
  proposeFactChange: (
    tenantId: string,
    businessId: string,
    payload: { fact_id: string; proposed_value: string; reason: string; related_finding_id?: string | null }
  ) =>
    request<FactChangeItem>(`/v1/businesses/${businessId}/changes`, {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  approveFactChange: (tenantId: string, changeId: string, reason: string) =>
    request<FactChangeItem>(`/v1/changes/${changeId}/approve`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ reason }),
    }),
  rejectFactChange: (tenantId: string, changeId: string, reason: string) =>
    request<FactChangeItem>(`/v1/changes/${changeId}/reject`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ reason }),
    }),
  applyFactChange: (tenantId: string, changeId: string) =>
    request<FactChangeItem>(`/v1/changes/${changeId}/apply`, {
      method: "POST",
      tenantId,
    }),

  // --- Phase 3: Truth Sync & Drift Detection ---
  listTruthSources: (tenantId: string, businessId: string) =>
    request<TruthSourceItem[]>(`/v1/businesses/${businessId}/truth-sources`, { tenantId }),
  createTruthSource: (
    tenantId: string,
    businessId: string,
    payload: {
      source_type: string;
      source_name: string;
      source_url?: string | null;
      trust_classification?: string;
      monitoring_frequency_hours?: number;
    }
  ) =>
    request<TruthSourceItem>(`/v1/businesses/${businessId}/truth-sources`, {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  updateTruthSource: (
    tenantId: string,
    sourceId: string,
    payload: { is_enabled?: boolean; monitoring_frequency_hours?: number; trust_classification?: string }
  ) =>
    request<TruthSourceItem>(`/v1/truth-sources/${sourceId}`, {
      method: "PATCH",
      tenantId,
      body: JSON.stringify(payload),
    }),
  checkTruthSourceNow: (tenantId: string, sourceId: string) =>
    request<CheckRunItem>(`/v1/truth-sources/${sourceId}/check`, { method: "POST", tenantId }),

  getMonitoringSchedule: (tenantId: string, businessId: string) =>
    request<MonitoringScheduleItem>(`/v1/businesses/${businessId}/monitoring`, { tenantId }),
  startMonitoring: (
    tenantId: string,
    businessId: string,
    settings?: Partial<MonitoringScheduleItem>
  ) =>
    request<MonitoringScheduleItem>(`/v1/businesses/${businessId}/monitoring/start`, {
      method: "POST",
      tenantId,
      body: JSON.stringify(settings || {}),
    }),
  pauseMonitoring: (tenantId: string, businessId: string) =>
    request<MonitoringScheduleItem>(`/v1/businesses/${businessId}/monitoring/pause`, {
      method: "POST",
      tenantId,
    }),
  listMonitoringRuns: (tenantId: string, businessId?: string) => {
    const qs = businessId ? `?business_id=${encodeURIComponent(businessId)}` : "";
    return request<CheckRunItem[]>(`/v1/monitoring/runs${qs}`, { tenantId });
  },
  listFactObservations: (tenantId: string, businessId: string) =>
    request<FactObservationItem[]>(`/v1/businesses/${businessId}/observations`, { tenantId }),

  listDrifts: (
    tenantId: string,
    businessId: string,
    filters?: { severity?: string; driftCategory?: string; status?: string }
  ) => {
    const params = new URLSearchParams();
    if (filters?.severity) params.set("severity", filters.severity);
    if (filters?.driftCategory) params.set("drift_category", filters.driftCategory);
    if (filters?.status) params.set("status", filters.status);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<DriftRecordItem[]>(`/v1/businesses/${businessId}/drifts${qs}`, { tenantId });
  },
  getDriftDetail: (tenantId: string, driftId: string) =>
    request<DriftDetailResponse>(`/v1/drifts/${driftId}`, { tenantId }),
  confirmDrift: (tenantId: string, driftId: string, notes: string) =>
    request<ReconciliationItem>(`/v1/drifts/${driftId}/confirm`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ notes }),
    }),
  dismissDrift: (tenantId: string, driftId: string, notes: string, falsePositive = false) =>
    request<ReconciliationItem>(`/v1/drifts/${driftId}/dismiss`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ notes, false_positive: falsePositive }),
    }),
  proposeFixFromDrift: (tenantId: string, driftId: string, reason: string, proposedValue?: string) =>
    request<ReconciliationItem>(`/v1/drifts/${driftId}/propose-fix`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ reason, proposed_value: proposedValue || null }),
    }),
  listTenantReconciliations: (tenantId: string, decision?: string) => {
    const qs = decision ? `?decision=${encodeURIComponent(decision)}` : "";
    return request<ReconciliationItem[]>(`/v1/reconciliation${qs}`, { tenantId });
  },

  // Phase 4: Agent Read Layer & Test Lab
  listAgentCredentials: (tenantId: string) =>
    request<import("@/types/api").AgentCredentialItem[]>("/v1/agent-credentials", { tenantId }),
  createAgentCredential: (
    tenantId: string,
    payload: {
      name: string;
      business_id?: string | null;
      rate_limit_per_minute?: number;
      expires_in_days?: number;
    }
  ) =>
    request<import("@/types/api").AgentCredentialCreateResult>("/v1/agent-credentials", {
      method: "POST",
      tenantId,
      body: JSON.stringify(payload),
    }),
  revokeAgentCredential: (tenantId: string, credentialId: string) =>
    request<import("@/types/api").AgentCredentialItem>(
      `/v1/agent-credentials/${credentialId}/revoke`,
      { method: "POST", tenantId }
    ),
  listAgentAccessLogs: (tenantId: string) =>
    request<import("@/types/api").AgentAccessLogItem[]>("/v1/agent-access-logs", { tenantId }),

  listTestLabConfigs: (tenantId: string, businessId: string) =>
    request<import("@/types/api").TestLabConfigItem[]>(
      `/v1/businesses/${businessId}/test-lab/configs`,
      { tenantId }
    ),
  generateTestLabQuestions: (tenantId: string, businessId: string) =>
    request<import("@/types/api").TestLabGeneratedQuestionsResponse>(
      `/v1/businesses/${businessId}/test-lab/generate-questions`,
      { method: "POST", tenantId }
    ),
  createTestLabConfig: (
    tenantId: string,
    businessId: string,
    payload: {
      name: string;
      description?: string;
      fact_categories: string[];
      questions: Array<{ id?: string; question_text: string; expected_fact_keys: string[] }>;
      provider: "openai" | "gemini" | "perplexity" | "mock";
      execution_mode: "live" | "mock";
    }
  ) =>
    request<import("@/types/api").TestLabConfigItem>(
      `/v1/businesses/${businessId}/test-lab/configs`,
      { method: "POST", tenantId, body: JSON.stringify(payload) }
    ),
  startTestLabRun: (tenantId: string, configId: string, executeAsync = false) =>
    request<import("@/types/api").TestLabRunItem>(`/v1/test-lab/configs/${configId}/runs`, {
      method: "POST",
      tenantId,
      body: JSON.stringify({ execute_async: executeAsync }),
    }),
  listTestLabRuns: (tenantId: string, businessId: string) =>
    request<import("@/types/api").TestLabRunItem[]>(
      `/v1/businesses/${businessId}/test-lab/runs`,
      { tenantId }
    ),
  getTestLabRunDetail: (tenantId: string, runId: string) =>
    request<import("@/types/api").TestLabRunDetailResponse>(`/v1/test-lab/runs/${runId}`, {
      tenantId,
    }),
  compareTestLabRuns: (tenantId: string, runAId: string, runBId: string) =>
    request<import("@/types/api").TestLabCompareResponse>(
      `/v1/test-lab/runs/compare?run_a=${encodeURIComponent(runAId)}&run_b=${encodeURIComponent(runBId)}`,
      { tenantId }
    ),
};
