"use client";

import React, { useCallback, useEffect, useState } from "react";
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
  const [reports, setReports] = useState<ShareOfAnswersReport[]>([]);
  const [activeReport, setActiveReport] = useState<ShareOfAnswersReport | null>(null);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadReports = useCallback(async (tenantId: string, businessId: string) => {
    if (!businessId) return;
    const list = await apiClient.listShareOfAnswers(tenantId, businessId);
    setReports(list);
    setActiveReport(list[0] || null);
  }, []);

  useEffect(() => {
    if (!activeTenant) return;
    setLoading(true);
    apiClient
      .listBusinesses(activeTenant.id)
      .then(async (list) => {
        setBusinesses(list);
        if (list.length > 0) {
          setSelectedBusinessId(list[0].id);
          await loadReports(activeTenant.id, list[0].id);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load SoA reports."))
      .finally(() => setLoading(false));
  }, [activeTenant, loadReports]);

  const handleComputeSoa = async () => {
    if (!activeTenant || !selectedBusinessId) return;
    setBusy(true);
    setError(null);
    try {
      const rep = await apiClient.computeShareOfAnswers(activeTenant.id, {
        business_id: selectedBusinessId,
      });
      setActiveReport(rep);
      await loadReports(activeTenant.id, selectedBusinessId);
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
          <div className="flex items-center gap-2">
            <select
              aria-label="Select business"
              value={selectedBusinessId}
              onChange={async (e) => {
                setSelectedBusinessId(e.target.value);
                if (activeTenant) await loadReports(activeTenant.id, e.target.value);
              }}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            >
              {businesses.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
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

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="text-sm text-slate-500">Loading Share-of-Answers reports...</div>
        ) : !activeReport ? (
          <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
            No Share-of-Answers reports computed yet for this business.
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
