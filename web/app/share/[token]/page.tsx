"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { apiClient } from "@/lib/api";
import type { PublicScorecard } from "@/types/api";

export default function PublicShareScorecardPage() {
  const params = useParams<{ token: string }>();
  const token = params?.token || "";
  const [data, setData] = useState<PublicScorecard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    apiClient
      .getPublicSharedScorecard(token)
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Share link unavailable."))
      .finally(() => setLoading(false));
  }, [token]);

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-slate-600 text-sm">
        Loading shared scorecard...
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 p-6">
        <div role="alert" className="max-w-md w-full bg-white border border-red-200 rounded-xl p-6 text-center">
          <h1 className="text-lg font-semibold text-slate-900">Shared Scorecard Unavailable</h1>
          <p className="mt-2 text-sm text-red-700">{error || "Link is invalid, expired, or revoked."}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 p-6">
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="bg-white border border-slate-200 rounded-xl p-6">
          <div className="text-xs uppercase text-slate-500 font-medium">
            Public AI Visibility Scorecard (Read-Only)
          </div>
          <h1 className="text-2xl font-semibold text-slate-900 mt-1">{data.business_name}</h1>
          <p className="text-xs text-slate-500 mt-1">
            {[data.city, data.state].filter(Boolean).join(", ")} • Reporting Period:{" "}
            {data.reporting_period}
          </p>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-6 space-y-3 text-xs">
          <h2 className="text-sm font-semibold text-slate-900">Recommendations</h2>
          {data.recommendations.map((r, idx) => (
            <div key={idx} className="rounded-lg border border-slate-200 p-3">
              <span className="font-semibold uppercase">[{r.priority}]</span> {r.title}: {r.detail}
            </div>
          ))}
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-6 space-y-2 text-xs text-slate-600">
          <p>
            <strong>Methodology:</strong> {data.methodology}
          </p>
          <p>
            <strong>Limitations:</strong> {data.limitations}
          </p>
        </div>
      </div>
    </div>
  );
}
