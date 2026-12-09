"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { BusinessFindingItem } from "@/types/api";

const SEVERITY_BADGE: Record<string, string> = {
  critical: "bg-red-100 text-red-800",
  high: "bg-orange-100 text-orange-800",
  medium: "bg-amber-100 text-amber-800",
  low: "bg-slate-100 text-slate-700",
};

export default function BusinessFindingsPage() {
  const params = useParams<{ id: string }>();
  const businessId = params.id;
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [findings, setFindings] = useState<BusinessFindingItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadFindings = useCallback(async () => {
    if (!activeTenant || !businessId) return;
    setLoading(true);
    setError(null);
    try {
      const rows = await apiClient.listBusinessFindings(activeTenant.id, businessId);
      setFindings(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load findings.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, businessId]);

  useEffect(() => {
    void loadFindings();
  }, [loadFindings]);

  const handleResolve = async (findingId: string, dismiss = false) => {
    if (!activeTenant) return;
    setError(null);
    try {
      if (dismiss) {
        await apiClient.dismissBusinessFinding(activeTenant.id, findingId, "Dismissed by reviewer.");
      } else {
        await apiClient.resolveBusinessFinding(activeTenant.id, findingId, "Resolved via Fact Vault update.");
      }
      setNotice(dismiss ? "Finding dismissed." : "Finding resolved.");
      await loadFindings();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Business Findings</h1>
            <p className="mt-1 text-sm text-slate-600">
              Evidence-backed discrepancies, missing core facts, and stale records requiring attention.
            </p>
          </div>
          <div className="flex gap-2 text-xs">
            <Link
              href={`/businesses/${businessId}/facts`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700"
            >
              Fact Vault
            </Link>
            <Link
              href={`/businesses/${businessId}/changes`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700"
            >
              Verified Fixes
            </Link>
          </div>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}
        {notice && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800">
            {notice}
          </div>
        )}

        <div className="space-y-3">
          {loading ? (
            <div className="text-sm text-slate-500">Loading findings...</div>
          ) : findings.length === 0 ? (
            <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
              No findings recorded for this business.
            </div>
          ) : (
            findings.map((f) => (
              <div key={f.id} className="bg-white border border-slate-200 rounded-xl p-5 text-xs space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-full px-2 py-0.5 font-semibold uppercase ${
                        SEVERITY_BADGE[f.severity] || "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {f.severity}
                    </span>
                    <span className="font-semibold text-slate-900">{f.finding_type}</span>
                    <span className="text-slate-500">({f.status})</span>
                  </div>
                  <span className="text-slate-400">{f.detection_source}</span>
                </div>
                <p className="text-slate-700">{f.description}</p>
                {f.recommended_action && (
                  <p className="text-slate-500">Recommended: {f.recommended_action}</p>
                )}
                {canWrite && f.status === "open" && (
                  <div className="pt-2 flex gap-3">
                    <button
                      type="button"
                      onClick={() => handleResolve(f.id, false)}
                      className="text-emerald-700 font-medium underline"
                    >
                      Mark Resolved
                    </button>
                    <button
                      type="button"
                      onClick={() => handleResolve(f.id, true)}
                      className="text-slate-600 underline"
                    >
                      Dismiss
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </DashboardShell>
  );
}
