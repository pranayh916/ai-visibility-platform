"use client";

import React, { useEffect, useState } from "react";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { CostSummary } from "@/types/api";

function formatMicroUsd(minor: number): string {
  return `$${(minor / 1_000_000).toFixed(4)} (${minor} micro-USD)`;
}

export default function CostsDashboardPage() {
  const { activeTenant } = useAuth();
  const [costs, setCosts] = useState<CostSummary | null>(null);
  const [providerFilter, setProviderFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeTenant) return;
    setLoading(true);
    setError(null);
    apiClient
      .getCosts(activeTenant.id, { provider: providerFilter || undefined })
      .then(setCosts)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load costs."))
      .finally(() => setLoading(false));
  }, [activeTenant, providerFilter]);

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Audit Cost Meter (P1-12)</h1>
            <p className="mt-1 text-sm text-slate-600">
              Tracks actual, estimated, and unavailable provider costs in integer micro-USD without
              double-counting retries.
            </p>
          </div>
          <select
            aria-label="Filter by provider"
            value={providerFilter}
            onChange={(e) => setProviderFilter(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
          >
            <option value="">All Providers</option>
            <option value="gemini">Gemini</option>
            <option value="openai">OpenAI</option>
            <option value="perplexity">Perplexity</option>
          </select>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="text-sm text-slate-500">Loading cost telemetry...</div>
        ) : !costs ? (
          <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
            Cost telemetry is unavailable until a successful API response is received.
          </div>
        ) : (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4 text-xs">
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Total Recorded Spend</div>
                <div className="text-sm font-semibold text-slate-900 mt-1">
                  {formatMicroUsd(costs.total_amount_minor)}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Actual Provider-Reported</div>
                <div className="text-sm font-semibold text-slate-900 mt-1">
                  {formatMicroUsd(costs.actual_amount_minor)}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Estimated (Pricing Catalog)</div>
                <div className="text-sm font-semibold text-slate-900 mt-1">
                  {formatMicroUsd(costs.estimated_amount_minor)}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Unavailable Cost Records</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">
                  {costs.unavailable_records_count}
                </div>
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
              <div className="px-4 py-3 border-b border-slate-200 font-semibold text-sm text-slate-900">
                Spend by Provider &amp; Model
              </div>
              {costs.by_model.length === 0 ? (
                <div className="p-4 text-xs text-slate-500">No cost records yet.</div>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-2">Provider</th>
                      <th className="px-4 py-2">Model</th>
                      <th className="px-4 py-2">Requests</th>
                      <th className="px-4 py-2">Tokens (In / Out)</th>
                      <th className="px-4 py-2">Spend</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {costs.by_model.map((m) => (
                      <tr key={`${m.provider}-${m.model}`}>
                        <td className="px-4 py-2 font-medium text-slate-900">{m.provider}</td>
                        <td className="px-4 py-2">{m.model}</td>
                        <td className="px-4 py-2">{m.requests}</td>
                        <td className="px-4 py-2">
                          {m.input_tokens} / {m.output_tokens}
                        </td>
                        <td className="px-4 py-2">{formatMicroUsd(m.amount_minor)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
              <div className="px-4 py-3 border-b border-slate-200 font-semibold text-sm text-slate-900">
                Audit Budget Utilization
              </div>
              {costs.by_audit.length === 0 ? (
                <div className="p-4 text-xs text-slate-500">No audit runs recorded yet.</div>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-2">Audit ID</th>
                      <th className="px-4 py-2">Mode / Status</th>
                      <th className="px-4 py-2">Spent (micro-USD)</th>
                      <th className="px-4 py-2">Budget Limit</th>
                      <th className="px-4 py-2">Utilization</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {costs.by_audit.map((a) => (
                      <tr key={a.audit_id}>
                        <td className="px-4 py-2 font-mono">{a.audit_id.slice(0, 8)}...</td>
                        <td className="px-4 py-2">
                          {a.execution_mode} / {a.status}
                        </td>
                        <td className="px-4 py-2">{a.spent_minor}</td>
                        <td className="px-4 py-2">{a.budget_limit_minor ?? "Unlimited"}</td>
                        <td className="px-4 py-2">
                          {a.budget_utilization_pct !== null ? `${a.budget_utilization_pct}%` : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        )}
      </div>
    </DashboardShell>
  );
}
