"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { Business, ShareOfAnswersReport, SoaMetric } from "@/types/api";

function formatShareWithCi(m: SoaMetric): string {
  if (m.share === null || m.denominator === 0) {
    return "N/A (0/0)";
  }
  const pct = (m.share * 100).toFixed(1);
  const low = m.ci_low !== null ? (m.ci_low * 100).toFixed(1) : "—";
  const high = m.ci_high !== null ? (m.ci_high * 100).toFixed(1) : "—";
  return `${pct}% (${m.numerator}/${m.denominator}, 95% CI [${low}%, ${high}%])`;
}

export default function ShareOfAnswersPage() {
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [selectedBusinessId, setSelectedBusinessId] = useState("");
  const [executionMode, setExecutionMode] = useState<"live" | "mock">("live");
  const [reportingPeriod, setReportingPeriod] = useState("");
  const [providerFilter, setProviderFilter] = useState("");
  const [reports, setReports] = useState<ShareOfAnswersReport[]>([]);
  const [activeReport, setActiveReport] = useState<ShareOfAnswersReport | null>(null);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const loadSequence = useRef(0);

  const loadReports = useCallback(
    async (tenantId: string, businessId: string, mode: "live" | "mock", period?: string) => {
      const sequence = ++loadSequence.current;
      if (!businessId) return;
      const list = await apiClient.listShareOfAnswers(
        tenantId,
        businessId,
        mode,
        period?.trim() || undefined
      );
      if (sequence !== loadSequence.current) return;
      setReports(list);
      setActiveReport(list[0] || null);
    },
    []
  );

  useEffect(() => {
    if (!activeTenant) return;
    loadSequence.current += 1;
    setBusinesses([]);
    setSelectedBusinessId("");
    setReports([]);
    setActiveReport(null);
    setLoading(true);
    setError(null);
    const sequence = ++loadSequence.current;
    apiClient
      .listBusinesses(activeTenant.id)
      .then((list) => {
        if (sequence !== loadSequence.current) return;
        setBusinesses(list);
        if (list.length > 0) {
          setSelectedBusinessId((current) => list.some((business) => business.id === current) ? current : list[0].id);
        } else {
          setSelectedBusinessId("");
          setReports([]);
          setActiveReport(null);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (sequence === loadSequence.current) {
          setError(err instanceof Error ? err.message : "Failed to load SoA reports.");
          setLoading(false);
        }
      });
  }, [activeTenant]);

  useEffect(() => {
    if (!activeTenant || !selectedBusinessId) return;
    setReports([]);
    setActiveReport(null);
    setLoading(true);
    setError(null);
    loadReports(activeTenant.id, selectedBusinessId, executionMode, reportingPeriod)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load SoA reports."))
      .finally(() => setLoading(false));
  }, [activeTenant, selectedBusinessId, executionMode, reportingPeriod, loadReports]);

  const handleComputeSoa = async () => {
    if (!activeTenant || !selectedBusinessId) return;
    setBusy(true);
    setError(null);
    try {
      const rep = await apiClient.computeShareOfAnswers(activeTenant.id, {
        business_id: selectedBusinessId,
        reporting_period: reportingPeriod.trim() || null,
        execution_mode: executionMode,
        provider: providerFilter || null,
      });
      setActiveReport(rep);
      await loadReports(activeTenant.id, selectedBusinessId, executionMode, reportingPeriod);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compute Share of Answers.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">
              Share-of-Answers Dashboard (P1-09)
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Deterministic mention and recommendation shares with clustered repeated-run uncertainty
              intervals and explicit exclusions.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Select business"
              value={selectedBusinessId}
              disabled={businesses.length === 0}
              onChange={(e) => setSelectedBusinessId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            >
              {businesses.length === 0 && <option value="">No businesses available</option>}
              {businesses.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
            <select
              aria-label="Execution mode"
              value={executionMode}
              onChange={(e) => setExecutionMode(e.target.value as "live" | "mock")}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            >
              <option value="live">Live Observations Only</option>
              <option value="mock">Mock Testing View</option>
            </select>
            <select
              aria-label="AI Provider"
              value={providerFilter}
              onChange={(e) => setProviderFilter(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            >
              <option value="">All Providers</option>
              <option value="gemini">Gemini</option>
              <option value="openai">OpenAI</option>
              <option value="perplexity">Perplexity</option>
            </select>
            <input
              aria-label="Reporting period"
              value={reportingPeriod}
              onChange={(e) => setReportingPeriod(e.target.value)}
              placeholder="Period (e.g. 2026-12)"
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs w-36"
            />
            {canWrite && (
              <button
                type="button"
                disabled={busy || !selectedBusinessId}
                onClick={handleComputeSoa}
                className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {busy ? "Computing..." : "Compute Share of Answers"}
              </button>
            )}
          </div>
        </div>

        {(executionMode === "mock" || activeReport?.execution_mode === "mock") && (
          <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs font-medium text-amber-900">
            MOCK TESTING VIEW — These metrics are derived from simulated mock probes and are isolated from live customer reporting.
          </div>
        )}

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="text-sm text-slate-500">Loading Share-of-Answers reports...</div>
        ) : businesses.length === 0 ? (
          <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
            Add a business before computing Share of Answers.
          </div>
        ) : !activeReport || (executionMode === "live" && activeReport.eligible_observations === 0) ? (
          <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-600 space-y-2">
            <div>
              {executionMode === "mock"
                ? "No mock observations are available for this business and reporting period. Run a mock audit to generate a test report."
                : "No live AI observations are available for this business and reporting period. Run a live audit to generate this report."}
            </div>
            {activeReport && activeReport.total_observations > 0 && (
              <div className="text-xs text-slate-500">
                Recorded exclusions: failed={activeReport.exclusions_json.failed ?? 0}, not_configured=
                {activeReport.exclusions_json.not_configured ?? 0}, budget_skipped=
                {activeReport.exclusions_json.budget_skipped ?? 0}, skipped_empty=
                {activeReport.exclusions_json.skipped_empty ?? 0}
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-6">
            {activeReport.brand_mention_share.insufficient_sample && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                Insufficient sample warning: fewer than 5 unique prompts or eligible observations.
                Avoid drawing strong conclusions until more prompts are audited.
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="bg-white border border-slate-200 rounded-xl p-5">
                <div className="text-slate-500">Target Brand Mention Share</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">
                  {formatShareWithCi(activeReport.brand_mention_share)}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-5">
                <div className="text-slate-500">Recommendation Share (Recommended Provider Role)</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">
                  {formatShareWithCi(activeReport.recommendation_share)}
                </div>
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 text-xs space-y-2">
              <div className="font-semibold text-slate-900">
                Sample &amp; Exclusions ({reports.length} historical snapshots)
              </div>
              <div className="text-slate-600">
                Eligible observations: <strong>{activeReport.eligible_observations}</strong> /{" "}
                {activeReport.total_observations} • Unique prompts:{" "}
                <strong>{activeReport.unique_prompts}</strong> • Repeated runs:{" "}
                <strong>{activeReport.repeated_runs}</strong>
              </div>
              <div className="text-slate-500">
                Exclusions: failed={activeReport.exclusions_json.failed ?? 0}, not_configured=
                {activeReport.exclusions_json.not_configured ?? 0}, budget_skipped=
                {activeReport.exclusions_json.budget_skipped ?? 0}, skipped_empty=
                {activeReport.exclusions_json.skipped_empty ?? 0}
              </div>
              <div className="text-slate-500">
                <strong>Methodology:</strong> {activeReport.methodology}
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
              <div className="px-4 py-3 border-b border-slate-200 font-semibold text-sm text-slate-900">
                Competitor Share Comparison
              </div>
              {activeReport.competitor_shares.length === 0 ? (
                <div className="p-4 text-xs text-slate-500">No competitor mentions recorded.</div>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-2">Competitor</th>
                      <th className="px-4 py-2">Share (Numerator / Denominator &amp; 95% CI)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {activeReport.competitor_shares.map((c) => (
                      <tr key={c.competitor_name}>
                        <td className="px-4 py-2 font-medium text-slate-900">{c.competitor_name}</td>
                        <td className="px-4 py-2">{formatShareWithCi(c)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
              <div className="px-4 py-3 border-b border-slate-200 font-semibold text-sm text-slate-900">
                Provider &amp; Surface Breakdown
              </div>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-2">Surface : Provider</th>
                    <th className="px-4 py-2">Brand Mention Share</th>
                    <th className="px-4 py-2">Recommendation Share</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {Object.entries(activeReport.provider_breakdown).map(([key, val]) => (
                    <tr key={key}>
                      <td className="px-4 py-2 font-medium text-slate-900">{key}</td>
                      <td className="px-4 py-2">{formatShareWithCi(val.brand_mention_share)}</td>
                      <td className="px-4 py-2">{formatShareWithCi(val.recommendation_share)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </DashboardShell>
  );
}
