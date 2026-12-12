"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { useAuth } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";
import type { TestLabRunDetailResponse } from "@/types/api";

export default function TestLabRunDetailPage() {
  const params = useParams();
  const runId = String(params?.id || "");
  const { activeTenant } = useAuth();
  const [detail, setDetail] = useState<TestLabRunDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeTenant || !runId) return;
    setLoading(true);
    setError(null);
    apiClient
      .getTestLabRunDetail(activeTenant.id, runId)
      .then(setDetail)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load run detail."))
      .finally(() => setLoading(false));
  }, [activeTenant, runId]);

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <Link href="/test-lab" className="text-xs text-indigo-600 hover:underline">
              &larr; Back to Test Lab
            </Link>
            <h1 className="text-2xl font-semibold text-slate-900 mt-1">Test Lab Run Results</h1>
          </div>
        </div>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="text-sm text-slate-500">Loading run results...</div>
        ) : detail ? (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-xs text-slate-500">Execution</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">
                  {detail.run.execution_mode === "mock" ? "Deterministic mock" : `Live · ${detail.run.provider}`}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-xs text-slate-500">Status</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">{detail.run.status}</div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-xs text-slate-500">Overall Accuracy</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">
                  {detail.run.overall_accuracy_score !== null
                    ? `${Math.round(detail.run.overall_accuracy_score * 100)}%`
                    : "N/A"}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-xs text-slate-500">Fact Coverage</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">
                  {detail.run.fact_coverage_score !== null
                    ? `${Math.round(detail.run.fact_coverage_score * 100)}%`
                    : "N/A"}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-xs text-slate-500">Cost Basis</div>
                <div className="text-lg font-semibold text-slate-900 mt-1">
                  {detail.run.cost_basis}
                </div>
              </div>
            </div>

            {detail.results.length === 0 ? (
              <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-500">This run has no result records.</div>
            ) : <div className="space-y-4">
              {detail.results.map((r) => (
                <div key={r.id} className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="font-semibold text-slate-900">{r.question_text}</div>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-800">
                      {r.status}
                    </span>
                  </div>
                  {r.error_message ? (
                    <div className="rounded bg-red-50 p-2 text-xs text-red-700">
                      Provider Error: {r.error_message}
                    </div>
                  ) : (
                    <div className="rounded bg-slate-50 p-3 text-sm text-slate-800">
                      {r.agent_response_text}
                    </div>
                  )}
                  <div className="text-xs text-slate-600">
                    Evaluator: {r.evaluator_type} · Snapshot facts: {r.expected_facts_snapshot.length} · {r.evaluation_notes} | Matched: {r.matched_facts.length} | Missing:{" "}
                    {r.missing_facts.length} | Contradictions: {r.contradictions.length}
                  </div>
                </div>
              ))}
            </div>}
          </>
        ) : null}
      </div>
    </DashboardShell>
  );
}
