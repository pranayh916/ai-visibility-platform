"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { DriftDetailResponse } from "@/types/api";

export default function DriftDetailPage() {
  const params = useParams<{ id: string }>();
  const driftId = params.id;
  const { activeTenant } = useAuth();
  const canVerify = activeTenant ? ["owner", "admin"].includes(activeTenant.role) : false;
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [detail, setDetail] = useState<DriftDetailResponse | null>(null);
  const [notes, setNotes] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    if (!activeTenant || !driftId) return;
    setLoading(true);
    setError(null);
    try {
      setDetail(await apiClient.getDriftDetail(activeTenant.id, driftId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load drift detail.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, driftId]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  const handleAction = async (action: "confirm" | "dismiss" | "false_positive" | "propose_fix") => {
    if (!activeTenant) return;
    const reason = notes.trim() || "Reviewed via Drift Details";
    setError(null);
    setNotice(null);
    try {
      if (action === "confirm") {
        await apiClient.confirmDrift(activeTenant.id, driftId, reason);
        setNotice("Drift confirmed.");
      } else if (action === "dismiss") {
        await apiClient.dismissDrift(activeTenant.id, driftId, reason, false);
        setNotice("Drift dismissed.");
      } else if (action === "false_positive") {
        await apiClient.dismissDrift(activeTenant.id, driftId, reason, true);
        setNotice("Marked as false positive.");
      } else {
        await apiClient.proposeFixFromDrift(activeTenant.id, driftId, reason);
        setNotice("Phase 2 Verified Fix proposal created (requires human approval).");
      }
      setNotes("");
      await loadDetail();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reconciliation action failed.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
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

        {loading || !detail ? (
          <div className="text-sm text-slate-500">Loading drift detail...</div>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h1 className="text-2xl font-semibold text-slate-900">
                  Drift: {detail.drift.fact_key} ({detail.drift.drift_category})
                </h1>
                <p className="mt-1 text-sm text-slate-600">
                  Severity: <span className="font-semibold uppercase">{detail.drift.severity}</span> •
                  Status: {detail.drift.status} • Confidence {(detail.drift.confidence * 100).toFixed(0)}%
                </p>
              </div>
              <Link
                href={`/businesses/${detail.drift.business_id}/drifts`}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
              >
                Back to Drift Center
              </Link>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="bg-white border border-slate-200 rounded-xl p-5">
                <div className="uppercase text-slate-400">Previous Verified Value</div>
                <div className="mt-2 text-sm text-slate-900">{detail.drift.previous_value || "—"}</div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-5">
                <div className="uppercase text-slate-400">Newly Observed Value</div>
                <div className="mt-2 text-sm font-medium text-amber-800">
                  {detail.drift.newly_observed_value || "Missing"}
                </div>
              </div>
            </div>

            {detail.score && (
              <div className="bg-white border border-slate-200 rounded-xl p-5 text-xs space-y-2">
                <h2 className="font-semibold text-sm text-slate-900">
                  Explainable Priority Score: {detail.score.total_score}/100 ({detail.score.formula_version})
                </h2>
                <pre className="bg-slate-50 rounded p-3 overflow-x-auto text-[11px] text-slate-700">
                  {JSON.stringify(detail.score.factors, null, 2)}
                </pre>
              </div>
            )}

            {detail.drift.ai_explanation && (
              <div className="bg-indigo-50 border border-indigo-200 rounded-xl p-4 text-xs text-indigo-900">
                <span className="font-semibold">AI Advisory Explanation:</span>{" "}
                {detail.drift.ai_explanation}
              </div>
            )}

            {(canVerify || canWrite) && (
              <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 text-xs">
                <h2 className="font-semibold text-sm text-slate-900">Human Reconciliation Actions</h2>
                <input
                  aria-label="Reconciliation notes"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Enter reviewer notes or fix justification..."
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
                <div className="flex flex-wrap gap-2">
                  {canVerify && (
                    <>
                      <button
                        type="button"
                        onClick={() => handleAction("confirm")}
                        className="rounded-lg bg-amber-600 px-3 py-1.5 font-medium text-white"
                      >
                        Confirm Drift
                      </button>
                      <button
                        type="button"
                        onClick={() => handleAction("false_positive")}
                        className="rounded-lg bg-slate-600 px-3 py-1.5 font-medium text-white"
                      >
                        False Positive
                      </button>
                      <button
                        type="button"
                        onClick={() => handleAction("dismiss")}
                        className="rounded-lg border border-slate-300 px-3 py-1.5 font-medium text-slate-700"
                      >
                        Dismiss
                      </button>
                    </>
                  )}
                  {canWrite && detail.drift.fact_id && detail.drift.newly_observed_value && (
                    <button
                      type="button"
                      onClick={() => handleAction("propose_fix")}
                      className="rounded-lg bg-indigo-600 px-3 py-1.5 font-medium text-white"
                    >
                      Propose Phase 2 Verified Fix
                    </button>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </DashboardShell>
  );
}
