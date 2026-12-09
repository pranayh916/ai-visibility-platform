"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { VerificationReviewItem } from "@/types/api";

export default function VerificationCenterPage() {
  const { activeTenant } = useAuth();
  const canVerify = activeTenant ? ["owner", "admin"].includes(activeTenant.role) : false;

  const [reviews, setReviews] = useState<VerificationReviewItem[]>([]);
  const [statusFilter, setStatusFilter] = useState("pending");
  const [reasonById, setReasonById] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadQueue = useCallback(async () => {
    if (!activeTenant) return;
    setLoading(true);
    setError(null);
    try {
      const rows = await apiClient.listVerifications(
        activeTenant.id,
        statusFilter || undefined
      );
      setReviews(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load verification queue.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, statusFilter]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  const handleDecision = async (
    verificationId: string,
    action: "approve" | "reject" | "request_changes"
  ) => {
    if (!activeTenant) return;
    const reason = (reasonById[verificationId] || "").trim();
    if (reason.length < 3) {
      setError("Please enter a reviewer reason (at least 3 characters).");
      return;
    }
    setError(null);
    setNotice(null);
    try {
      if (action === "approve") {
        await apiClient.approveVerification(activeTenant.id, verificationId, reason);
      } else if (action === "reject") {
        await apiClient.rejectVerification(activeTenant.id, verificationId, reason);
      } else {
        await apiClient.requestVerificationChanges(activeTenant.id, verificationId, reason);
      }
      setNotice(`Verification decision (${action}) recorded.`);
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification action failed.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Verification Center</h1>
            <p className="mt-1 text-sm text-slate-600">
              Human-in-the-loop fact verification queue. Only authorized reviewers (Owner/Admin) may
              approve or reject facts.
            </p>
          </div>
          <select
            aria-label="Filter verification status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
          >
            <option value="pending">Pending</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="changes_requested">Changes Requested</option>
            <option value="">All</option>
          </select>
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

        {loading ? (
          <div className="text-sm text-slate-500">Loading verification queue...</div>
        ) : reviews.length === 0 ? (
          <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
            No verification requests in this state.
          </div>
        ) : (
          <div className="space-y-4">
            {reviews.map((rev) => (
              <div key={rev.id} className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <Link href={`/facts/${rev.fact_id}`} className="font-semibold text-slate-900 underline">
                      Fact {rev.fact_id.slice(0, 8)}... (v{rev.fact_version_number})
                    </Link>
                    <div className="text-slate-500 mt-0.5">
                      Submitted {new Date(rev.submitted_at).toLocaleString()} • Status: {rev.status}
                    </div>
                  </div>
                  {rev.ai_recommendation && (
                    <span className="rounded bg-indigo-50 px-2.5 py-1 text-indigo-800">
                      AI Advisory (Unverified): {rev.ai_recommendation}
                    </span>
                  )}
                </div>

                {rev.decision_reason && (
                  <div className="text-slate-600">Reviewer Reason: {rev.decision_reason}</div>
                )}

                {canVerify && rev.status === "pending" && (
                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
                    <input
                      aria-label={`Reviewer reason for ${rev.id}`}
                      value={reasonById[rev.id] || ""}
                      onChange={(e) =>
                        setReasonById((prev) => ({ ...prev, [rev.id]: e.target.value }))
                      }
                      placeholder="Enter mandatory review decision reason..."
                      className="flex-1 min-w-[220px] rounded-lg border border-slate-300 px-3 py-1.5"
                    />
                    <button
                      type="button"
                      onClick={() => handleDecision(rev.id, "approve")}
                      className="rounded-lg bg-emerald-600 px-3 py-1.5 font-medium text-white hover:bg-emerald-500"
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDecision(rev.id, "request_changes")}
                      className="rounded-lg bg-amber-600 px-3 py-1.5 font-medium text-white hover:bg-amber-500"
                    >
                      Request Evidence
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDecision(rev.id, "reject")}
                      className="rounded-lg bg-red-600 px-3 py-1.5 font-medium text-white hover:bg-red-500"
                    >
                      Reject
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </DashboardShell>
  );
}
