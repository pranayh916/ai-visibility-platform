"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { ApiError, apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { AuditRun, ProbeSchedule, PromptPanel, PromptPanelItem } from "@/types/api";

export default function BusinessAuditStudioPage() {
  const params = useParams<{ id: string }>();
  const businessId = params?.id || "";
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [panels, setPanels] = useState<PromptPanel[]>([]);
  const [selectedPanelId, setSelectedPanelId] = useState<string>("");
  const [audits, setAudits] = useState<AuditRun[]>([]);
  const [schedules, setSchedules] = useState<ProbeSchedule[]>([]);

  const [reportingPeriod, setReportingPeriod] = useState("");
  const [panelFieldError, setPanelFieldError] = useState("");
  const [editingItem, setEditingItem] = useState<PromptPanelItem | null>(null);
  const [editPromptText, setEditPromptText] = useState("");
  const [editPromptType, setEditPromptType] = useState("question");
  const [editJourneyStage, setEditJourneyStage] = useState("awareness");

  // Launch Audit state
  const [selectedProviders, setSelectedProviders] = useState<string[]>(["gemini"]);
  const [repeatedRuns, setRepeatedRuns] = useState(1);
  const [executionMode, setExecutionMode] = useState<"live" | "mock">("mock");
  const [budgetLimit, setBudgetLimit] = useState<string>("50000");

  // Probe Schedule state
  const [schedName, setSchedName] = useState("Daily AI Visibility Probe");
  const [schedFrequency, setSchedFrequency] = useState("daily");
  const [schedIntervalHours, setSchedIntervalHours] = useState(12);
  const [schedTimezone, setSchedTimezone] = useState("UTC");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!activeTenant || !businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [panelList, auditList, scheduleList] = await Promise.all([
        apiClient.listPromptPanels(activeTenant.id, businessId),
        apiClient.listBusinessAudits(activeTenant.id, businessId),
        apiClient.listProbeSchedules(activeTenant.id, businessId),
      ]);
      setPanels(panelList);
      setAudits(auditList);
      setSchedules(scheduleList);
      if (panelList.length > 0) {
        setSelectedPanelId((prev) => prev || panelList[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit studio.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, businessId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const activePanel = panels.find((p) => p.id === selectedPanelId) || panels[0] || null;

  const handleGeneratePanel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !businessId) return;
    setBusy(true);
    setError(null);
    setPanelFieldError("");
    setNotice(null);
    try {
      const created = await apiClient.createPromptPanel(
        activeTenant.id,
        businessId,
        reportingPeriod
      );
      setSelectedPanelId(created.id);
      setNotice(`Generated 20-prompt panel v${created.panel_version} (${created.status}).`);
      await loadAll();
    } catch (err) {
      if (err instanceof ApiError && err.fieldErrors.reporting_period) {
        setPanelFieldError(err.fieldErrors.reporting_period);
      }
      setError(err instanceof Error ? err.message : "Failed to generate prompt panel.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !activePanel || !editingItem) return;
    if (editPromptText.trim().length < 10) {
      setError("Prompt text must be at least 10 characters.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await apiClient.updatePromptItem(activeTenant.id, activePanel.id, editingItem.id, {
        prompt_text: editPromptText.trim(),
        prompt_type: editPromptType,
        journey_stage: editJourneyStage,
      });
      setEditingItem(null);
      setNotice("Prompt updated.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update prompt.");
    } finally {
      setBusy(false);
    }
  };

  const handleFreezePanel = async () => {
    if (!activeTenant || !activePanel) return;
    setBusy(true);
    setError(null);
    try {
      await apiClient.freezePromptPanel(activeTenant.id, activePanel.id);
      setNotice(`Panel v${activePanel.panel_version} is now frozen and immutable.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to freeze panel.");
    } finally {
      setBusy(false);
    }
  };

  const handleRejectPanel = async () => {
    if (!activeTenant || !activePanel) return;
    setBusy(true);
    setError(null);
    try {
      await apiClient.rejectPromptPanel(activeTenant.id, activePanel.id);
      setNotice(`Panel v${activePanel.panel_version} was rejected.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reject panel.");
    } finally {
      setBusy(false);
    }
  };

  const handleNewVersion = async () => {
    if (!activeTenant || !activePanel) return;
    setBusy(true);
    setError(null);
    try {
      const created = await apiClient.newPromptPanelVersion(activeTenant.id, activePanel.id);
      setSelectedPanelId(created.id);
      setNotice(`Created new draft panel v${created.panel_version}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create new panel version.");
    } finally {
      setBusy(false);
    }
  };

  const toggleProvider = (prov: string) => {
    setSelectedProviders((prev) =>
      prev.includes(prov) ? prev.filter((p) => p !== prov) : [...prev, prov]
    );
  };

  const handleLaunchAudit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !activePanel || selectedProviders.length === 0) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const run = await apiClient.launchAudit(activeTenant.id, {
        business_id: businessId,
        panel_id: activePanel.id,
        providers: selectedProviders,
        repeated_runs: repeatedRuns,
        execution_mode: executionMode,
        budget_limit_minor: budgetLimit ? Number(budgetLimit) : null,
        run_async: false,
      });
      setNotice(`Audit run completed with status '${run.status}' (${run.completed_probes}/${run.total_probes} probes).`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to launch audit.");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !activePanel || selectedProviders.length === 0) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiClient.createProbeSchedule(activeTenant.id, {
        business_id: businessId,
        panel_id: activePanel.id,
        name: schedName,
        providers: selectedProviders,
        frequency: schedFrequency,
        interval_hours: schedFrequency === "interval_hours" ? schedIntervalHours : null,
        repeated_runs: repeatedRuns,
        timezone: schedTimezone,
        execution_mode: executionMode,
        monthly_budget_minor: budgetLimit ? Number(budgetLimit) : null,
        enabled: true,
      });
      setNotice("Probe schedule created.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create schedule.");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleSchedule = async (sched: ProbeSchedule) => {
    if (!activeTenant) return;
    try {
      await apiClient.updateProbeSchedule(activeTenant.id, sched.id, { enabled: !sched.enabled });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update schedule.");
    }
  };

  const handleCancelSchedule = async (schedId: string) => {
    if (!activeTenant) return;
    try {
      await apiClient.cancelProbeSchedule(activeTenant.id, schedId);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to cancel schedule.");
    }
  };

  const handleRunScheduleNow = async (schedId: string) => {
    if (!activeTenant) return;
    setBusy(true);
    try {
      await apiClient.runProbeScheduleNow(activeTenant.id, schedId);
      setNotice("Scheduled probe run executed.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run schedule.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Link href="/businesses" className="text-xs text-indigo-600 hover:underline">
              ← Back to Businesses
            </Link>
            <h1 className="text-2xl font-semibold text-slate-900 mt-1">
              Audit Studio: Prompt Panels & Probe Scheduler
            </h1>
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

        {loading ? (
          <div className="text-sm text-slate-500">Loading Audit Studio...</div>
        ) : (
          <>
            {/* P1-04: Prompt Panel Builder */}
            <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold text-slate-900">
                    Prompt Panel Builder (P1-04)
                  </h2>
                  <p className="text-xs text-slate-500">
                    20 business-specific prompts per reporting period. Frozen panels cannot be
                    modified; create a new version for changes.
                  </p>
                </div>
                {canWrite && (
                  <form onSubmit={handleGeneratePanel} className="flex items-center gap-2">
                    <input
                      type="month"
                      aria-label="Reporting period"
                      aria-invalid={Boolean(panelFieldError)}
                      aria-describedby={panelFieldError ? "reporting-period-error" : undefined}
                      required
                      value={reportingPeriod}
                      onChange={(e) => {
                        setReportingPeriod(e.target.value);
                        setPanelFieldError("");
                      }}
                      className="w-28 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                    />
                    {panelFieldError && (
                      <span id="reporting-period-error" className="text-xs text-red-700" role="alert">
                        Reporting period: {panelFieldError}
                      </span>
                    )}
                    <button
                      type="submit"
                      disabled={busy}
                      className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                    >
                      Generate 20-Prompt Panel
                    </button>
                  </form>
                )}
              </div>

              {panels.length === 0 ? (
                <p className="text-xs text-slate-500">No prompt panels created yet.</p>
              ) : (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
                    <div className="flex items-center gap-2 text-xs">
                      <span className="font-medium text-slate-700">Panel Version:</span>
                      <select
                        aria-label="Select prompt panel"
                        value={activePanel?.id || ""}
                        onChange={(e) => setSelectedPanelId(e.target.value)}
                        className="rounded-md border border-slate-300 px-2 py-1 text-xs"
                      >
                        {panels.map((p) => (
                          <option key={p.id} value={p.id}>
                            v{p.panel_version} — {p.reporting_period} ({p.status})
                          </option>
                        ))}
                      </select>
                    </div>
                    {canWrite && activePanel && (
                      <div className="flex gap-2">
                        {activePanel.status === "draft" && (
                          <>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={handleFreezePanel}
                              className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
                            >
                              Approve & Freeze Panel
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={handleRejectPanel}
                              className="rounded-lg border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
                            >
                              Reject Panel
                            </button>
                          </>
                        )}
                        <button
                          type="button"
                          disabled={busy}
                          onClick={handleNewVersion}
                          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Generate New Version
                        </button>
                      </div>
                    )}
                  </div>

                  {activePanel && (
                    <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-700">
                      <div className="font-semibold text-slate-900">Generation sources</div>
                      {activePanel.generation_metadata?.provider && (
                        <div className="mt-1">
                          Generated by {activePanel.generation_metadata.provider}
                          {activePanel.generation_metadata.model
                            ? ` (${activePanel.generation_metadata.model})`
                            : ""}
                        </div>
                      )}
                      <div className="mt-1">
                        {(activePanel.generation_metadata?.sources || ["business_profile"]).join(", ")}
                      </div>
                      <div className="mt-1">
                        GSC:{" "}
                        {activePanel.generation_metadata?.gsc_available
                          ? `${activePanel.generation_metadata.gsc_mode || "available"} data`
                          : "not available"}{" "}
                        · Website content:{" "}
                        {activePanel.generation_metadata?.website_context_available
                          ? "available"
                          : "not available"}
                      </div>
                      {activePanel.generation_metadata?.warnings?.map((warning) => (
                        <div key={warning} className="mt-1 text-amber-700">
                          {warning}
                        </div>
                      ))}
                    </div>
                  )}

                  {editingItem && (
                    <form
                      onSubmit={handleSaveItem}
                      className="rounded-lg border border-indigo-200 bg-indigo-50/40 p-4 space-y-3 text-xs"
                    >
                      <div className="font-semibold text-slate-900">
                        Editing Prompt #{editingItem.position}
                      </div>
                      <textarea
                        rows={2}
                        value={editPromptText}
                        onChange={(e) => setEditPromptText(e.target.value)}
                        className="w-full rounded border border-slate-300 p-2 text-xs"
                      />
                      <div className="flex flex-wrap gap-3">
                        <select
                          value={editPromptType}
                          onChange={(e) => setEditPromptType(e.target.value)}
                          className="rounded border border-slate-300 px-2 py-1"
                        >
                          <option value="question">question</option>
                          <option value="commercial">commercial</option>
                          <option value="problem">problem</option>
                          <option value="long_tail">long_tail</option>
                        </select>
                        <select
                          value={editJourneyStage}
                          onChange={(e) => setEditJourneyStage(e.target.value)}
                          className="rounded border border-slate-300 px-2 py-1"
                        >
                          <option value="awareness">awareness</option>
                          <option value="consideration">consideration</option>
                          <option value="decision">decision</option>
                          <option value="retention">retention</option>
                        </select>
                        <button
                          type="submit"
                          className="rounded bg-slate-900 px-3 py-1 text-white"
                        >
                          Save Prompt
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingItem(null)}
                          className="rounded border border-slate-300 px-3 py-1"
                        >
                          Cancel
                        </button>
                      </div>
                    </form>
                  )}

                  {activePanel && (
                    <div className="overflow-x-auto max-h-80 overflow-y-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-slate-200 text-slate-500">
                          <tr>
                            <th className="py-2 pr-2">#</th>
                            <th className="py-2 pr-3">Prompt</th>
                            <th className="py-2 pr-3">Type</th>
                            <th className="py-2 pr-3">Journey</th>
                            <th className="py-2">Action</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {activePanel.items.map((item) => (
                            <tr key={item.id}>
                              <td className="py-2 pr-2 text-slate-500">{item.position}</td>
                              <td className="py-2 pr-3 text-slate-900">{item.prompt_text}</td>
                              <td className="py-2 pr-3">{item.prompt_type}</td>
                              <td className="py-2 pr-3">{item.journey_stage}</td>
                              <td className="py-2">
                                {canWrite && activePanel.status === "draft" ? (
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setEditingItem(item);
                                      setEditPromptText(item.prompt_text);
                                      setEditPromptType(item.prompt_type);
                                      setEditJourneyStage(item.journey_stage);
                                    }}
                                    className="text-indigo-600 hover:underline"
                                  >
                                    Edit
                                  </button>
                                ) : (
                                  <span className="text-slate-400">Locked</span>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              )}
            </section>

            {/* P1-05: Launch Audit & Probe Scheduler */}
            {activePanel && (
              <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-5">
                <div>
                  <h2 className="text-lg font-semibold text-slate-900">
                    AI Probe Scheduler & Audit Launch (P1-05)
                  </h2>
                  <p className="text-xs text-slate-500">
                    Configure providers, repeated runs, mode (live vs mock), and budget caps.
                  </p>
                </div>

                {canWrite && (
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                    <form onSubmit={handleLaunchAudit} className="space-y-3 border border-slate-200 rounded-lg p-4 text-xs">
                      <div className="font-semibold text-slate-900">Run Immediate Audit</div>
                      <div className="flex flex-wrap gap-3">
                        {(["gemini", "openai", "perplexity"] as const).map((p) => (
                          <label key={p} className="flex items-center gap-1.5">
                            <input
                              type="checkbox"
                              checked={selectedProviders.includes(p)}
                              onChange={() => toggleProvider(p)}
                            />
                            <span className="capitalize">{p}</span>
                          </label>
                        ))}
                      </div>
                      <div className="grid grid-cols-3 gap-2">
                        <div>
                          <label className="block text-slate-600 mb-1">Runs (N)</label>
                          <input
                            type="number"
                            min={1}
                            max={10}
                            value={repeatedRuns}
                            onChange={(e) => setRepeatedRuns(Number(e.target.value))}
                            className="w-full rounded border border-slate-300 px-2 py-1"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-600 mb-1">Mode</label>
                          <select
                            aria-label="Execution mode"
                            value={executionMode}
                            onChange={(e) => setExecutionMode(e.target.value as "live" | "mock")}
                            className="w-full rounded border border-slate-300 px-2 py-1"
                          >
                            <option value="mock">Mock (Fixture)</option>
                            <option value="live">Live API</option>
                          </select>
                        </div>
                        <div>
                          <label className="block text-slate-600 mb-1">Budget (micro-USD)</label>
                          <input
                            type="number"
                            min={0}
                            value={budgetLimit}
                            onChange={(e) => setBudgetLimit(e.target.value)}
                            className="w-full rounded border border-slate-300 px-2 py-1"
                          />
                        </div>
                      </div>
                      <button
                        type="submit"
                        disabled={busy || selectedProviders.length === 0}
                        className="rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                      >
                        Launch Audit Now
                      </button>
                    </form>

                    <form onSubmit={handleCreateSchedule} className="space-y-3 border border-slate-200 rounded-lg p-4 text-xs">
                      <div className="font-semibold text-slate-900">Create Recurring Schedule</div>
                      <input
                        type="text"
                        aria-label="Schedule name"
                        value={schedName}
                        onChange={(e) => setSchedName(e.target.value)}
                        className="w-full rounded border border-slate-300 px-2 py-1"
                      />
                      <div className="grid grid-cols-3 gap-2">
                        <select
                          aria-label="Schedule frequency"
                          value={schedFrequency}
                          onChange={(e) => setSchedFrequency(e.target.value)}
                          className="rounded border border-slate-300 px-2 py-1"
                        >
                          <option value="once">once</option>
                          <option value="daily">daily</option>
                          <option value="weekly">weekly</option>
                          <option value="interval_hours">interval_hours</option>
                        </select>
                        {schedFrequency === "interval_hours" && (
                          <input
                            type="number"
                            min={1}
                            max={720}
                            value={schedIntervalHours}
                            onChange={(e) => setSchedIntervalHours(Number(e.target.value))}
                            className="rounded border border-slate-300 px-2 py-1"
                          />
                        )}
                        <input
                          type="text"
                          aria-label="Schedule timezone"
                          value={schedTimezone}
                          onChange={(e) => setSchedTimezone(e.target.value)}
                          className="rounded border border-slate-300 px-2 py-1"
                        />
                      </div>
                      <button
                        type="submit"
                        disabled={busy || selectedProviders.length === 0}
                        className="rounded-lg border border-slate-900 px-3 py-1.5 font-medium text-slate-900 hover:bg-slate-50 disabled:opacity-50"
                      >
                        Save Schedule
                      </button>
                    </form>
                  </div>
                )}

                {schedules.length > 0 && (
                  <div className="space-y-2 text-xs">
                    <h3 className="font-semibold text-slate-900">Configured Schedules</h3>
                    {schedules.map((s) => (
                      <div
                        key={s.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-3"
                      >
                        <div>
                          <span className="font-medium text-slate-900">{s.name}</span>{" "}
                          <span className="text-slate-500">
                            ({s.frequency}, {s.providers.join("+")}, {s.status}, tz={s.timezone})
                          </span>
                        </div>
                        {canWrite && s.status !== "cancelled" && (
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={() => handleToggleSchedule(s)}
                              className="text-indigo-600 hover:underline"
                            >
                              {s.enabled ? "Pause" : "Enable"}
                            </button>
                            <button
                              type="button"
                              onClick={() => handleRunScheduleNow(s.id)}
                              className="text-emerald-700 hover:underline"
                            >
                              Run Now
                            </button>
                            <button
                              type="button"
                              onClick={() => handleCancelSchedule(s.id)}
                              className="text-red-600 hover:underline"
                            >
                              Cancel
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {audits.length > 0 && (
                  <div className="space-y-2 text-xs">
                    <h3 className="font-semibold text-slate-900">Audit Execution History</h3>
                    {audits.map((a) => (
                      <div
                        key={a.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-3"
                      >
                        <div>
                          <span className="font-medium text-slate-900">
                            Panel v{a.panel_version} — {a.status}
                          </span>{" "}
                          <span className="text-slate-500">
                            ({a.completed_probes}/{a.total_probes} probes, mode={a.execution_mode},
                            spent={a.spent_minor} micro-USD)
                          </span>
                        </div>
                        <Link
                          href={`/audits/${a.id}`}
                          className="font-medium text-indigo-600 hover:underline"
                        >
                          View Progress & Observations →
                        </Link>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </DashboardShell>
  );
}
