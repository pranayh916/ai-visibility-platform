"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { AuditRun } from "@/types/api";

export default function AuditDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const auditId = params?.id || "";
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;
  const [audit, setAudit] = useState<AuditRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [extracting, setExtracting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeTenant || !auditId) return;
    setLoading(true);
    apiClient
      .getAudit(activeTenant.id, auditId)
      .then(setAudit)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load audit."))
      .finally(() => setLoading(false));
  }, [activeTenant, auditId]);

  const handleExtractClaims = async () => {
    if (!activeTenant || !auditId) return;
    setExtracting(true);
    setError(null);
    try {
      await apiClient.extractAuditClaims(activeTenant.id, auditId);
      router.push(`/claims?audit_id=${auditId}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to extract claims.");
    } finally {
      setExtracting(false);
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Link href="/businesses" className="text-xs text-indigo-600 hover:underline">
              ← Back to Businesses
            </Link>
            <h1 className="text-2xl font-semibold text-slate-900 mt-1">
              Audit Progress & Observations
            </h1>
          </div>
          <div className="flex gap-2">
            {canWrite && (
              <button
                type="button"
                disabled={extracting}
                onClick={handleExtractClaims}
                className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {extracting ? "Extracting..." : "Extract Claims (P1-06)"}
              </button>
            )}
            <Link
              href={`/claims?audit_id=${auditId}`}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              View Claims →
            </Link>
          </div>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading || !audit ? (
          <div className="text-sm text-slate-500">{loading ? "Loading audit..." : "Not found."}</div>
        ) : (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-xs">
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Status</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">{audit.status}</div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Probes Completed</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">
                  {audit.completed_probes} / {audit.total_probes}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Failed / Skipped</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">
                  {audit.failed_probes} / {audit.skipped_probes}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Cost Spent (micro-USD)</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">{audit.spent_minor}</div>
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-3">Run</th>
                    <th className="px-4 py-3">Provider / Model</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Prompt</th>
                    <th className="px-4 py-3">Answer / Error</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {audit.observations.map((obs) => (
                    <tr key={obs.id}>
                      <td className="px-4 py-3">#{obs.run_index}</td>
                      <td className="px-4 py-3 font-medium text-slate-900">
                        {obs.provider} ({obs.model})
                      </td>
                      <td className="px-4 py-3">{obs.status}</td>
                      <td className="px-4 py-3 max-w-xs truncate">{obs.prompt_text}</td>
                      <td className="px-4 py-3 max-w-md truncate text-slate-600">
                        {obs.answer_text || obs.error_message || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </DashboardShell>
  );
}
