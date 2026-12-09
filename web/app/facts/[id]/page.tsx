"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { FactDetailResponse, FactHistoryResponse } from "@/types/api";

export default function FactDetailPage() {
  const params = useParams<{ id: string }>();
  const factId = params.id;
  const { activeTenant } = useAuth();

  const [detail, setDetail] = useState<FactDetailResponse | null>(null);
  const [history, setHistory] = useState<FactHistoryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeTenant || !factId) return;
    setLoading(true);
    setError(null);
    Promise.all([
      apiClient.getFactDetail(activeTenant.id, factId),
      apiClient.getFactHistory(activeTenant.id, factId),
    ])
      .then(([d, h]) => {
        setDetail(d);
        setHistory(h);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load fact detail."))
      .finally(() => setLoading(false));
  }, [activeTenant, factId]);

  return (
    <DashboardShell>
      <div className="space-y-6">
        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading || !detail ? (
          <div className="text-sm text-slate-500">Loading fact detail...</div>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h1 className="text-2xl font-semibold text-slate-900">{detail.fact.fact_key}</h1>
                <p className="mt-1 text-sm text-slate-600">
                  Category: {detail.fact.category} • Version v{detail.fact.current_version} • Status:{" "}
                  <span className="font-medium text-slate-900">{detail.fact.verification_status}</span>
                </p>
              </div>
              <Link
                href={`/businesses/${detail.fact.business_id}/facts`}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
              >
                Back to Fact Vault
              </Link>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-2">
              <div className="text-xs font-semibold uppercase text-slate-500">Current Value</div>
              <div className="text-base text-slate-900">{detail.fact.fact_value}</div>
              {detail.fact.source_notes && (
                <div className="text-xs text-slate-500">Notes: {detail.fact.source_notes}</div>
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 text-xs">
              <h2 className="font-semibold text-sm text-slate-900">
                Supporting Evidence ({detail.evidence.length})
              </h2>
              {detail.evidence.length === 0 ? (
                <div className="text-slate-500">No evidence linked yet.</div>
              ) : (
                detail.evidence.map((ev) => (
                  <div key={ev.id} className="rounded border border-slate-200 p-3 flex justify-between">
                    <div>
                      <div className="font-medium text-slate-900">
                        {ev.source_name || ev.original_filename || ev.source_ref}
                      </div>
                      <div className="text-slate-500">
                        {ev.evidence_type} • SHA-256: {ev.content_sha256.slice(0, 12)}...
                      </div>
                    </div>
                    <span className="self-center rounded-full bg-slate-100 px-2 py-0.5 text-slate-700">
                      {ev.verification_status}
                    </span>
                  </div>
                ))
              )}
            </div>

            {history && (
              <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 text-xs">
                <h2 className="font-semibold text-sm text-slate-900">
                  Immutable Version History ({history.versions.length})
                </h2>
                {history.versions.map((v) => (
                  <div key={v.id} className="rounded border border-slate-200 p-3 space-y-1">
                    <div className="flex justify-between font-medium text-slate-900">
                      <span>
                        v{v.version_number} — {v.verification_status_at_version}
                      </span>
                      <span className="text-slate-400">{new Date(v.created_at).toLocaleString()}</span>
                    </div>
                    {v.previous_value && (
                      <div className="text-slate-500">Previous: {v.previous_value}</div>
                    )}
                    <div className="text-slate-800">New: {v.new_value}</div>
                    <div className="text-slate-500">Reason: {v.change_reason}</div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </DashboardShell>
  );
}
