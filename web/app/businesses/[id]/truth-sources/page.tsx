"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { TruthSourceItem } from "@/types/api";

export default function TruthSourcesPage() {
  const params = useParams<{ id: string }>();
  const businessId = params.id;
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [sources, setSources] = useState<TruthSourceItem[]>([]);
  const [sourceName, setSourceName] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [sourceType, setSourceType] = useState("official_website");
  const [trust, setTrust] = useState("primary");
  const [freqHours, setFreqHours] = useState(24);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadSources = useCallback(async () => {
    if (!activeTenant || !businessId) return;
    setLoading(true);
    setError(null);
    try {
      setSources(await apiClient.listTruthSources(activeTenant.id, businessId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load truth sources.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, businessId]);

  useEffect(() => {
    void loadSources();
  }, [loadSources]);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !sourceName.trim()) return;
    setError(null);
    setNotice(null);
    try {
      await apiClient.createTruthSource(activeTenant.id, businessId, {
        source_type: sourceType,
        source_name: sourceName.trim(),
        source_url: sourceUrl.trim() || null,
        trust_classification: trust,
        monitoring_frequency_hours: freqHours,
      });
      setSourceName("");
      setSourceUrl("");
      setNotice("Truth source registered for monitoring.");
      await loadSources();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to register source.");
    }
  };

  const handleToggle = async (src: TruthSourceItem) => {
    if (!activeTenant) return;
    try {
      await apiClient.updateTruthSource(activeTenant.id, src.id, { is_enabled: !src.is_enabled });
      setNotice(src.is_enabled ? "Source paused." : "Source resumed.");
      await loadSources();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update source.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Truth Sources</h1>
            <p className="mt-1 text-sm text-slate-600">
              Authorized websites, location pages, and profiles monitored for business fact drift.
            </p>
          </div>
          <div className="flex gap-2 text-xs">
            <Link
              href={`/businesses/${businessId}/truth-monitoring`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700"
            >
              Monitoring Dashboard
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
        {notice && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800">
            {notice}
          </div>
        )}

        {canWrite && (
          <form
            onSubmit={handleRegister}
            className="bg-white border border-slate-200 rounded-xl p-5 grid grid-cols-1 md:grid-cols-6 gap-3 items-end text-xs"
          >
            <div>
              <label htmlFor="ts-type" className="block font-medium text-slate-700">
                Type
              </label>
              <select
                id="ts-type"
                value={sourceType}
                onChange={(e) => setSourceType(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2"
              >
                <option value="official_website">Official Website</option>
                <option value="location_page">Location Page</option>
                <option value="approved_profile">Approved Profile</option>
                <option value="authorized_api">Authorized API</option>
              </select>
            </div>
            <div>
              <label htmlFor="ts-name" className="block font-medium text-slate-700">
                Name
              </label>
              <input
                id="ts-name"
                required
                value={sourceName}
                onChange={(e) => setSourceName(e.target.value)}
                placeholder="Main Website"
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2"
              />
            </div>
            <div className="md:col-span-2">
              <label htmlFor="ts-url" className="block font-medium text-slate-700">
                URL
              </label>
              <input
                id="ts-url"
                type="url"
                value={sourceUrl}
                onChange={(e) => setSourceUrl(e.target.value)}
                placeholder="https://your-business-domain"
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2"
              />
            </div>
            <div>
              <label htmlFor="ts-trust" className="block font-medium text-slate-700">
                Trust / Freq (h)
              </label>
              <div className="mt-1 flex gap-1">
                <select
                  id="ts-trust"
                  value={trust}
                  onChange={(e) => setTrust(e.target.value)}
                  className="w-1/2 rounded-lg border border-slate-300 px-2 py-2"
                >
                  <option value="primary">Primary</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="advisory">Advisory</option>
                </select>
                <input
                  type="number"
                  min={1}
                  max={720}
                  value={freqHours}
                  onChange={(e) => setFreqHours(Number(e.target.value))}
                  className="w-1/2 rounded-lg border border-slate-300 px-2 py-2"
                />
              </div>
            </div>
            <button
              type="submit"
              className="rounded-lg bg-slate-900 px-3 py-2 font-medium text-white hover:bg-slate-800"
            >
              Register Source
            </button>
          </form>
        )}

        <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading truth sources...</div>
          ) : sources.length === 0 ? (
            <div className="p-6 text-sm text-slate-500">No truth sources registered yet.</div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Source</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Trust</th>
                  <th className="px-4 py-3">Freq</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {sources.map((s) => (
                  <tr key={s.id}>
                    <td className="px-4 py-3 font-medium text-slate-900">
                      <div>{s.source_name}</div>
                      <div className="text-[11px] text-slate-500">{s.source_url || "—"}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{s.source_type}</td>
                    <td className="px-4 py-3 text-slate-600">{s.trust_classification}</td>
                    <td className="px-4 py-3 text-slate-600">{s.monitoring_frequency_hours}h</td>
                    <td className="px-4 py-3">
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                        {s.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      {canWrite && (
                        <button
                          type="button"
                          onClick={() => handleToggle(s)}
                          className="text-indigo-700 underline"
                        >
                          {s.is_enabled ? "Pause" : "Resume"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </DashboardShell>
  );
}
