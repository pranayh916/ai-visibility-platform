"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { MonitoringScheduleItem } from "@/types/api";

export default function MonitoringSettingsPage() {
  const params = useParams<{ id: string }>();
  const businessId = params.id;
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [schedule, setSchedule] = useState<MonitoringScheduleItem | null>(null);
  const [freqHours, setFreqHours] = useState(24);
  const [staleDays, setStaleDays] = useState(90);
  const [critThresh, setCritThresh] = useState(80);
  const [highThresh, setHighThresh] = useState(60);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!activeTenant || !businessId) return;
    setLoading(true);
    apiClient
      .getMonitoringSchedule(activeTenant.id, businessId)
      .then((s) => {
        setSchedule(s);
        setFreqHours(s.default_frequency_hours);
        setStaleDays(s.stale_review_days);
        setCritThresh(s.critical_threshold);
        setHighThresh(s.high_threshold);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load settings."))
      .finally(() => setLoading(false));
  }, [activeTenant, businessId]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await apiClient.startMonitoring(activeTenant.id, businessId, {
        default_frequency_hours: freqHours,
        stale_review_days: staleDays,
        critical_threshold: critThresh,
        high_threshold: highThresh,
      });
      setSchedule(updated);
      setNotice("Monitoring settings saved and schedule active.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings.");
    }
  };

  const handlePause = async () => {
    if (!activeTenant) return;
    try {
      const updated = await apiClient.pauseMonitoring(activeTenant.id, businessId);
      setSchedule(updated);
      setNotice("Monitoring paused for this business.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to pause monitoring.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6 max-w-2xl">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Monitoring Settings</h1>
            <p className="mt-1 text-sm text-slate-600">
              Configure monitoring frequency, pause/resume controls, and explainable drift thresholds.
            </p>
          </div>
          <Link
            href={`/businesses/${businessId}/truth-monitoring`}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
          >
            Monitoring Dashboard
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

        {loading || !schedule ? (
          <div className="text-sm text-slate-500">Loading settings...</div>
        ) : (
          <form onSubmit={handleSave} className="bg-white border border-slate-200 rounded-xl p-5 space-y-4 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-900">
                Status: {schedule.is_active ? "Active" : "Paused"}
              </span>
              {canWrite && schedule.is_active && (
                <button
                  type="button"
                  onClick={handlePause}
                  className="rounded-lg border border-red-300 px-3 py-1 text-red-700 hover:bg-red-50"
                >
                  Pause Monitoring
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label htmlFor="ms-freq" className="block font-medium text-slate-700">
                  Default Frequency (hours)
                </label>
                <input
                  id="ms-freq"
                  type="number"
                  min={1}
                  max={720}
                  value={freqHours}
                  onChange={(e) => setFreqHours(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div>
                <label htmlFor="ms-stale" className="block font-medium text-slate-700">
                  Stale Fact Review Window (days)
                </label>
                <input
                  id="ms-stale"
                  type="number"
                  min={1}
                  max={730}
                  value={staleDays}
                  onChange={(e) => setStaleDays(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div>
                <label htmlFor="ms-crit" className="block font-medium text-slate-700">
                  Critical Drift Score Threshold
                </label>
                <input
                  id="ms-crit"
                  type="number"
                  min={1}
                  max={100}
                  value={critThresh}
                  onChange={(e) => setCritThresh(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div>
                <label htmlFor="ms-high" className="block font-medium text-slate-700">
                  High Drift Score Threshold
                </label>
                <input
                  id="ms-high"
                  type="number"
                  min={1}
                  max={100}
                  value={highThresh}
                  onChange={(e) => setHighThresh(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
            </div>

            {canWrite && (
              <button
                type="submit"
                className="rounded-lg bg-slate-900 px-4 py-2 font-medium text-white hover:bg-slate-800"
              >
                Save &amp; Enable Monitoring
              </button>
            )}
          </form>
        )}
      </div>
    </DashboardShell>
  );
}
