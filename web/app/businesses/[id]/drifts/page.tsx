"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { DriftRecordItem } from "@/types/api";

const SEV_BADGE: Record<string, string> = {
  critical: "bg-red-100 text-red-800",
  high: "bg-orange-100 text-orange-800",
  medium: "bg-amber-100 text-amber-800",
  low: "bg-slate-100 text-slate-700",
  informational: "bg-sky-100 text-sky-800",
};

export default function BusinessDriftsPage() {
  const params = useParams<{ id: string }>();
  const businessId = params.id;
  const { activeTenant } = useAuth();

  const [drifts, setDrifts] = useState<DriftRecordItem[]>([]);
  const [severity, setSeverity] = useState("");
  const [category, setCategory] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDrifts = useCallback(async () => {
    if (!activeTenant || !businessId) return;
    setLoading(true);
    setError(null);
    try {
      setDrifts(
        await apiClient.listDrifts(activeTenant.id, businessId, {
          severity: severity || undefined,
          driftCategory: category || undefined,
        })
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load drifts.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, businessId, severity, category]);

  useEffect(() => {
    void loadDrifts();
  }, [loadDrifts]);

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Drift Center</h1>
            <p className="mt-1 text-sm text-slate-600">
              Detected discrepancies between verified Fact Vault records, monitored sources, and AI
              answers.
            </p>
          </div>
          <div className="flex gap-2 text-xs">
            <Link
              href={`/businesses/${businessId}/truth-sources`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700"
            >
              Truth Sources
            </Link>
            <Link
              href={`/businesses/${businessId}/truth-monitoring`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700"
            >
              Monitoring
            </Link>
            <Link
              href={`/businesses/${businessId}/monitoring-settings`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700"
            >
              Settings
            </Link>
          </div>
        </div>

        <div className="flex flex-wrap gap-3 text-xs">
          <select
            aria-label="Filter drift severity"
            value={severity}
            onChange={(e) => setSeverity(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5"
          >
            <option value="">All Severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
            <option value="informational">Informational</option>
          </select>
          <select
            aria-label="Filter drift category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5"
          >
            <option value="">All Categories</option>
            <option value="value_drift">Value Drift</option>
            <option value="missing_info">Missing Info</option>
            <option value="conflicting_info">Conflicting Info</option>
            <option value="stale_info">Stale Info</option>
            <option value="unsupported_info">Unsupported Info</option>
            <option value="ai_answer_drift">AI Answer Drift</option>
          </select>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        <div className="space-y-3">
          {loading ? (
            <div className="text-sm text-slate-500">Loading drifts...</div>
          ) : drifts.length === 0 ? (
            <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
              No drift records detected for this filter.
            </div>
          ) : (
            drifts.map((d) => (
              <div key={d.id} className="bg-white border border-slate-200 rounded-xl p-5 text-xs space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-full px-2 py-0.5 font-semibold uppercase ${
                        SEV_BADGE[d.severity] || "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {d.severity}
                    </span>
                    <Link href={`/drifts/${d.id}`} className="font-semibold text-slate-900 underline">
                      {d.fact_key} — {d.drift_category}
                    </Link>
                    <span className="text-slate-500">({d.status})</span>
                  </div>
                  <span className="text-slate-500">Confidence {(d.confidence * 100).toFixed(0)}%</span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 bg-slate-50 rounded-lg p-3">
                  <div>
                    <div className="text-[11px] uppercase text-slate-400">Verified Value</div>
                    <div className="text-slate-700">{d.previous_value || "—"}</div>
                  </div>
                  <div>
                    <div className="text-[11px] uppercase text-slate-400">Newly Observed</div>
                    <div className="font-medium text-amber-800">{d.newly_observed_value || "Missing"}</div>
                  </div>
                </div>
                <div className="flex justify-end">
                  <Link href={`/drifts/${d.id}`} className="text-indigo-700 font-medium underline">
                    Inspect &amp; Reconcile →
                  </Link>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </DashboardShell>
  );
}
