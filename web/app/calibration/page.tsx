"use client";

import React, { useCallback, useEffect, useState } from "react";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { CalibrationDatasetSummary, CalibrationEvaluation } from "@/types/api";

export default function CalibrationPage() {
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [datasets, setDatasets] = useState<CalibrationDatasetSummary[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [evaluation, setEvaluation] = useState<CalibrationEvaluation | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDatasets = useCallback(async () => {
    if (!activeTenant) return;
    setLoading(true);
    setError(null);
    try {
      const list = await apiClient.listCalibrationDatasets(activeTenant.id);
      setDatasets(list);
      if (list.length > 0) {
        const targetId = selectedId || list[0].id;
        setSelectedId(targetId);
        const ev = await apiClient.getCalibrationEvaluation(activeTenant.id, targetId);
        setEvaluation(ev);
      } else {
        setEvaluation(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load calibration datasets.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, selectedId]);

  useEffect(() => {
    void loadDatasets();
  }, [loadDatasets]);

  const handleLoadSample = async () => {
    if (!activeTenant) return;
    setBusy(true);
    setError(null);
    try {
      const ds = await apiClient.loadSampleCalibration(activeTenant.id);
      setSelectedId(ds.id);
      await loadDatasets();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load sample calibration dataset.");
    } finally {
      setBusy(false);
    }
  };

  const handleSelectDataset = async (id: string) => {
    setSelectedId(id);
    if (!activeTenant || !id) return;
    try {
      const ev = await apiClient.getCalibrationEvaluation(activeTenant.id, id);
      setEvaluation(ev);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to evaluate dataset.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">
              Consumer-Surface Calibration Set (P1-07)
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Compares API responses against consumer-surface observations with explicit sample size,
              provenance, and methodology limitations.
            </p>
          </div>
          {canWrite && (
            <button
              type="button"
              disabled={busy}
              onClick={handleLoadSample}
              className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Load Sample Calibration Set
            </button>
          )}
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="text-sm text-slate-500">Loading calibration datasets...</div>
        ) : !evaluation ? (
          <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
            No calibration datasets loaded yet.
          </div>
        ) : (
          <div className="space-y-6">
            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <select
                  aria-label="Select calibration dataset"
                  value={selectedId}
                  onChange={(e) => handleSelectDataset(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                >
                  {datasets.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name} ({d.version})
                    </option>
                  ))}
                </select>
                <div className="flex gap-2">
                  <span className="rounded-full bg-amber-100 text-amber-800 px-2.5 py-0.5 font-medium">
                    Provenance: {evaluation.dataset.provenance}
                  </span>
                  <span className="rounded-full bg-slate-100 text-slate-700 px-2.5 py-0.5 font-medium">
                    {evaluation.dataset.independently_human_reviewed
                      ? "Human Reviewed"
                      : "Not Independently Human-Reviewed"}
                  </span>
                </div>
              </div>
              <p className="text-slate-600">
                <strong>Methodology:</strong> {evaluation.dataset.methodology}
              </p>
              <p className="text-slate-600">
                <strong>Limitations:</strong> {evaluation.dataset.limitations}
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Sample Size</div>
                <div className="text-xl font-semibold text-slate-900 mt-1">
                  {evaluation.sample_size} pairs
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Brand Mention Agreement Rate</div>
                <div className="text-xl font-semibold text-slate-900 mt-1">
                  {evaluation.mention_agreement_rate !== null
                    ? `${(evaluation.mention_agreement_rate * 100).toFixed(1)}%`
                    : "—"}{" "}
                  ({evaluation.mention_agreement_count}/{evaluation.sample_size})
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="text-slate-500">Brand Role Agreement Rate</div>
                <div className="text-xl font-semibold text-slate-900 mt-1">
                  {evaluation.role_agreement_rate !== null
                    ? `${(evaluation.role_agreement_rate * 100).toFixed(1)}%`
                    : "—"}{" "}
                  ({evaluation.role_agreement_count}/{evaluation.sample_size})
                </div>
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-3">Provider</th>
                    <th className="px-4 py-3">Prompt</th>
                    <th className="px-4 py-3">API Surface</th>
                    <th className="px-4 py-3">Consumer Surface</th>
                    <th className="px-4 py-3">Agreement</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {evaluation.pairs.map((p) => (
                    <tr key={p.id}>
                      <td className="px-4 py-3 font-medium text-slate-900">
                        {p.provider} ({p.model})
                      </td>
                      <td className="px-4 py-3 max-w-xs truncate">{p.prompt_text}</td>
                      <td className="px-4 py-3">
                        {p.api_brand_mentioned ? p.api_brand_role : "not_mentioned"}
                      </td>
                      <td className="px-4 py-3">
                        {p.consumer_brand_mentioned ? p.consumer_brand_role : "not_mentioned"}
                      </td>
                      <td className="px-4 py-3">
                        {p.agreement_match ? "Match" : "Diverged"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </DashboardShell>
  );
}
