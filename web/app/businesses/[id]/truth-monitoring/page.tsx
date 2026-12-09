"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type {
  CheckRunItem,
  FactObservationItem,
  MonitoringScheduleItem,
  TruthSourceItem,
} from "@/types/api";

export default function TruthMonitoringDashboardPage() {
  const params = useParams<{ id: string }>();
  const businessId = params.id;
  const { activeTenant } = useAuth();

  const [sources, setSources] = useState<TruthSourceItem[]>([]);
  const [schedule, setSchedule] = useState<MonitoringScheduleItem | null>(null);
  const [runs, setRuns] = useState<CheckRunItem[]>([]);
  const [observations, setObservations] = useState<FactObservationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeTenant || !businessId) return;
    setLoading(true);
    Promise.all([
      apiClient.listTruthSources(activeTenant.id, businessId),
      apiClient.getMonitoringSchedule(activeTenant.id, businessId),
      apiClient.listMonitoringRuns(activeTenant.id, businessId),
      apiClient.listFactObservations(activeTenant.id, businessId),
    ])
      .then(([s, sc, r, o]) => {
        setSources(s);
        setSchedule(sc);
        setRuns(r);
        setObservations(o);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load monitoring data."))
      .finally(() => setLoading(false));
  }, [activeTenant, businessId]);

  const activeSources = sources.filter((s) => s.is_enabled).length;
  const failedRuns = runs.filter((r) => r.status.startsWith("failed") || r.status === "blocked_ssrf").length;

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Truth Monitoring Dashboard</h1>
            <p className="mt-1 text-sm text-slate-600">
              Active sources, recent monitoring runs, failed checks, and latest unverified observations.
            </p>
          </div>
          <div className="flex gap-2 text-xs">
            <Link
              href={`/businesses/${businessId}/truth-sources`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700"
            >
              Truth Sources
            </Link>
            <Link
              href={`/businesses/${businessId}/drifts`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700"
            >
              Drift Center
            </Link>
            <Link
              href={`/businesses/${businessId}/monitoring-settings`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700"
            >
              Settings
            </Link>
          </div>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="text-sm text-slate-500">Loading monitoring telemetry...</div>
        ) : (
          <>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4 text-xs">
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Monitoring Status</div>
                <div className="mt-1 text-base font-semibold text-slate-900">
                  {schedule?.is_active ? "Active" : "Paused"}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Active Sources</div>
                <div className="mt-1 text-base font-semibold text-slate-900">
                  {activeSources} / {sources.length}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Failed Check Runs</div>
                <div className="mt-1 text-base font-semibold text-slate-900">{failedRuns}</div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Observations Recorded</div>
                <div className="mt-1 text-base font-semibold text-slate-900">{observations.length}</div>
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 text-xs">
              <h2 className="font-semibold text-sm text-slate-900">Recent Check Runs</h2>
              {runs.length === 0 ? (
                <div className="text-slate-500">No monitoring runs executed yet.</div>
              ) : (
                runs.slice(0, 10).map((r) => (
                  <div key={r.id} className="flex justify-between border-b border-slate-100 pb-2">
                    <span>
                      {r.status} (HTTP {r.http_status_code ?? "—"}) • {r.observations_created} obs,{" "}
                      {r.drifts_detected} drifts
                    </span>
                    <span className="text-slate-400">{new Date(r.started_at).toLocaleString()}</span>
                  </div>
                ))
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 text-xs">
              <h2 className="font-semibold text-sm text-slate-900">Recent Observations</h2>
              {observations.length === 0 ? (
                <div className="text-slate-500">No observations recorded yet.</div>
              ) : (
                observations.slice(0, 10).map((o) => (
                  <div key={o.id} className="flex justify-between border-b border-slate-100 pb-2">
                    <span>
                      <span className="font-medium text-slate-900">{o.fact_key}</span> (
                      {o.observation_type}): {o.observed_value || "missing"}
                    </span>
                    <span className="text-slate-500">conf {o.confidence_score.toFixed(2)}</span>
                  </div>
                ))
              )}
            </div>
          </>
        )}
      </div>
    </DashboardShell>
  );
}
