"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { ReconciliationItem } from "@/types/api";

export default function ReconciliationCenterPage() {
  const { activeTenant } = useAuth();
  const [items, setItems] = useState<ReconciliationItem[]>([]);
  const [decisionFilter, setDecisionFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeTenant) return;
    setLoading(true);
    setError(null);
    apiClient
      .listTenantReconciliations(activeTenant.id, decisionFilter || undefined)
      .then(setItems)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load reconciliations."))
      .finally(() => setLoading(false));
  }, [activeTenant, decisionFilter]);

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Reconciliation Center</h1>
            <p className="mt-1 text-sm text-slate-600">
              Audit trail of human drift reviews, false positives, and Phase 2 Verified Fix proposals.
            </p>
          </div>
          <select
            aria-label="Filter reconciliation decision"
            value={decisionFilter}
            onChange={(e) => setDecisionFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
          >
            <option value="">All Decisions</option>
            <option value="confirmed_drift">Confirmed Drift</option>
            <option value="change_proposed">Change Proposed</option>
            <option value="false_positive">False Positive</option>
            <option value="dismissed">Dismissed</option>
          </select>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading reconciliation history...</div>
          ) : items.length === 0 ? (
            <div className="p-6 text-sm text-slate-500">No reconciliation records yet.</div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Drift</th>
                  <th className="px-4 py-3">Decision</th>
                  <th className="px-4 py-3">Notes</th>
                  <th className="px-4 py-3">Phase 2 Fix</th>
                  <th className="px-4 py-3">Recorded</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {items.map((r) => (
                  <tr key={r.id}>
                    <td className="px-4 py-3">
                      <Link href={`/drifts/${r.drift_id}`} className="font-mono text-indigo-700 underline">
                        {r.drift_id.slice(0, 8)}...
                      </Link>
                    </td>
                    <td className="px-4 py-3 font-medium text-slate-900">{r.decision}</td>
                    <td className="px-4 py-3 text-slate-600">{r.notes}</td>
                    <td className="px-4 py-3">
                      {r.fact_change_id ? (
                        <Link
                          href={`/businesses/${r.business_id}/changes`}
                          className="text-emerald-700 underline"
                        >
                          View Fix
                        </Link>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-400">
                      {new Date(r.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </DashboardShell>
  );
}
