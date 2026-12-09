"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { FactChangeItem, FactItem } from "@/types/api";

export default function BusinessVerifiedFixesPage() {
  const params = useParams<{ id: string }>();
  const businessId = params.id;
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;
  const canApprove = activeTenant ? ["owner", "admin"].includes(activeTenant.role) : false;

  const [changes, setChanges] = useState<FactChangeItem[]>([]);
  const [facts, setFacts] = useState<FactItem[]>([]);
  const [selectedFactId, setSelectedFactId] = useState("");
  const [proposedValue, setProposedValue] = useState("");
  const [reason, setReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!activeTenant || !businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [cRows, fRows] = await Promise.all([
        apiClient.listBusinessChanges(activeTenant.id, businessId),
        apiClient.listBusinessFacts(activeTenant.id, businessId),
      ]);
      setChanges(cRows);
      setFacts(fRows);
      if (fRows.length > 0 && !selectedFactId) {
        setSelectedFactId(fRows[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load changes.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, businessId, selectedFactId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handlePropose = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !selectedFactId || !proposedValue.trim() || !reason.trim()) return;
    setError(null);
    setNotice(null);
    try {
      await apiClient.proposeFactChange(activeTenant.id, businessId, {
        fact_id: selectedFactId,
        proposed_value: proposedValue.trim(),
        reason: reason.trim(),
      });
      setProposedValue("");
      setReason("");
      setNotice("Correction proposal submitted for human approval.");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to propose change.");
    }
  };

  const handleAction = async (changeId: string, action: "approve" | "reject" | "apply") => {
    if (!activeTenant) return;
    setError(null);
    setNotice(null);
    try {
      if (action === "approve") {
        await apiClient.approveFactChange(activeTenant.id, changeId, "Approved after evidence check.");
      } else if (action === "reject") {
        await apiClient.rejectFactChange(activeTenant.id, changeId, "Rejected during review.");
      } else {
        await apiClient.applyFactChange(activeTenant.id, changeId);
      }
      setNotice(`Change ${action} succeeded.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} change.`);
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Verified Fixes &amp; Changes</h1>
            <p className="mt-1 text-sm text-slate-600">
              Propose, review, approve, and apply fact corrections with full version history. External
              publishing is never triggered automatically.
            </p>
          </div>
          <Link
            href={`/businesses/${businessId}/facts`}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
          >
            Back to Fact Vault
          </Link>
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

        {canWrite && facts.length > 0 && (
          <form
            onSubmit={handlePropose}
            className="bg-white border border-slate-200 rounded-xl p-5 grid grid-cols-1 md:grid-cols-4 gap-3 items-end"
          >
            <div>
              <label htmlFor="chg-fact" className="block text-xs font-medium text-slate-700">
                Target Fact
              </label>
              <select
                id="chg-fact"
                value={selectedFactId}
                onChange={(e) => setSelectedFactId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              >
                {facts.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.fact_key} ({f.fact_value.slice(0, 30)})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="chg-val" className="block text-xs font-medium text-slate-700">
                Proposed Value
              </label>
              <input
                id="chg-val"
                required
                value={proposedValue}
                onChange={(e) => setProposedValue(e.target.value)}
                placeholder="Corrected value"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label htmlFor="chg-reason" className="block text-xs font-medium text-slate-700">
                Reason
              </label>
              <input
                id="chg-reason"
                required
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Updated per official license"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <button
              type="submit"
              className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
            >
              Propose Fix
            </button>
          </form>
        )}

        <div className="space-y-3">
          {loading ? (
            <div className="text-sm text-slate-500">Loading change proposals...</div>
          ) : changes.length === 0 ? (
            <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
              No correction proposals yet.
            </div>
          ) : (
            changes.map((c) => (
              <div key={c.id} className="bg-white border border-slate-200 rounded-xl p-5 text-xs space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Link href={`/facts/${c.fact_id}`} className="font-semibold text-slate-900 underline">
                    Fact {c.fact_id.slice(0, 8)}...
                  </Link>
                  <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-800">
                    {c.status}
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 bg-slate-50 rounded-lg p-3">
                  <div>
                    <div className="text-[11px] uppercase text-slate-400">Existing Value</div>
                    <div className="text-slate-700 line-through">{c.existing_value}</div>
                  </div>
                  <div>
                    <div className="text-[11px] uppercase text-slate-400">Proposed Value</div>
                    <div className="font-medium text-emerald-800">{c.proposed_value}</div>
                  </div>
                </div>
                <div className="text-slate-600">Reason: {c.reason}</div>
                {canApprove && c.status === "pending_review" && (
                  <div className="pt-2 flex gap-3">
                    <button
                      type="button"
                      onClick={() => handleAction(c.id, "approve")}
                      className="rounded bg-emerald-600 px-3 py-1 text-white font-medium"
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      onClick={() => handleAction(c.id, "reject")}
                      className="rounded bg-red-600 px-3 py-1 text-white font-medium"
                    >
                      Reject
                    </button>
                  </div>
                )}
                {canApprove && c.status === "approved" && (
                  <div className="pt-2">
                    <button
                      type="button"
                      onClick={() => handleAction(c.id, "apply")}
                      className="rounded bg-indigo-600 px-3 py-1 text-white font-medium"
                    >
                      Apply Approved Fix (Creates New Version)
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
