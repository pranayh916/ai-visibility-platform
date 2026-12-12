"use client";

import React, { useCallback, useEffect, useState } from "react";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type {
  AiClickImport,
  Business,
  GscConnection,
  GscMetricsSummary,
  IntegrationStatusItem,
  QueryClassification,
} from "@/types/api";

const STATUS_BADGE: Record<IntegrationStatusItem["status"], string> = {
  connected: "bg-emerald-100 text-emerald-800",
  configured_unverified: "bg-amber-100 text-amber-800",
  not_configured: "bg-slate-100 text-slate-700",
  unavailable: "bg-red-100 text-red-800",
};

const FORMAT_EXAMPLE_CSV = `query_group,provider,metric_date,ai_clicks,impressions
brand_questions,gemini,2026-12-01,18,240
service_pricing,openai,2026-12-01,suppressed,110
local_queries,perplexity,2026-12-01,,95`;

export default function IntegrationsPage() {
  const { activeTenant } = useAuth();
  const [items, setItems] = useState<IntegrationStatusItem[]>([]);
  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [selectedBusinessId, setSelectedBusinessId] = useState<string>("");
  const [gscConn, setGscConn] = useState<GscConnection | null>(null);
  const [gscMetrics, setGscMetrics] = useState<GscMetricsSummary | null>(null);
  const [classifications, setClassifications] = useState<QueryClassification[]>([]);
  const [aiImports, setAiImports] = useState<AiClickImport[]>([]);

  const [queryInput, setQueryInput] = useState("");
  const [excludingRegex, setExcludingRegex] = useState("");
  const [csvText, setCsvText] = useState("");
  const [importVersion, setImportVersion] = useState("v1");

  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadBusinessData = useCallback(
    async (tenantId: string, businessId: string) => {
      if (!businessId) return;
      const [conns, labels, imports] = await Promise.all([
        apiClient.listGscConnections(tenantId, businessId),
        apiClient.listClassifications(tenantId, businessId),
        apiClient.listAiClickImports(tenantId, businessId),
      ]);
      const activeConn = conns[0] || null;
      setGscConn(activeConn);
      setClassifications(labels);
      setAiImports(imports);
      if (activeConn) {
        const metrics = await apiClient.getGscMetrics(tenantId, activeConn.id);
        setGscMetrics(metrics);
      } else {
        setGscMetrics(null);
      }
    },
    []
  );

  useEffect(() => {
    if (!activeTenant) return;
    setLoading(true);
    setError(null);
    Promise.all([
      apiClient.getIntegrationsStatus(activeTenant.id),
      apiClient.listBusinesses(activeTenant.id),
    ])
      .then(async ([statusResp, bizList]) => {
        setItems(statusResp.items);
        setBusinesses(bizList);
        const callbackParams = new URLSearchParams(window.location.search);
        const callbackStatus = callbackParams.get("gsc_status");
        const callbackBusinessId = callbackParams.get("business_id");
        const callbackBusiness = bizList.find((business) => business.id === callbackBusinessId);
        const selectedId = callbackBusiness?.id || bizList[0]?.id;
        if (callbackStatus) {
          const callbackError = callbackParams.get("gsc_error");
          if (callbackStatus === "connected") {
            setNotice("Google Search Console authorization succeeded. Select a verified property to sync data.");
          } else if (callbackStatus === "cancelled") {
            setError("Google Search Console authorization was cancelled.");
          } else {
            setError(callbackError || "Google Search Console authorization failed. Please try again.");
          }
          window.history.replaceState({}, "", window.location.pathname);
        }
        if (selectedId) {
          setSelectedBusinessId(selectedId);
          await loadBusinessData(activeTenant.id, selectedId);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to fetch status."))
      .finally(() => setLoading(false));
  }, [activeTenant, loadBusinessData]);

  const handleBusinessChange = async (bizId: string) => {
    setSelectedBusinessId(bizId);
    if (!activeTenant || !bizId) return;
    setError(null);
    try {
      await loadBusinessData(activeTenant.id, bizId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load business integration data.");
    }
  };

  const handleConnectGsc = async (mode: "oauth" | "mock") => {
    if (!activeTenant || !selectedBusinessId) return;
    setBusyAction("gsc_connect");
    setError(null);
    setNotice(null);
    try {
      const resp = await apiClient.connectGsc(activeTenant.id, selectedBusinessId, mode);
      if (resp.auth_url) {
        window.location.href = resp.auth_url;
        return;
      }
      setNotice("Connected synthetic mock Search Console data for this business.");
      await loadBusinessData(activeTenant.id, selectedBusinessId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect GSC.");
    } finally {
      setBusyAction(null);
    }
  };

  const selectedBusiness = businesses.find((business) => business.id === selectedBusinessId);
  const gscState =
    busyAction === "gsc_sync"
      ? "SYNC IN PROGRESS"
      : gscConn?.status === "mock_connected"
        ? "MOCK DATA"
        : gscConn?.status === "connected"
          ? "LIVE DATA"
          : gscConn?.status === "error"
            ? "SYNC FAILED"
            : gscConn?.status === "expired"
              ? "CONNECTION FAILED"
              : "NOT CONNECTED";

  const handleSelectProperty = async (propertyUri: string) => {
    if (!activeTenant || !gscConn) return;
    setBusyAction("gsc_property");
    setError(null);
    try {
      const updated = await apiClient.selectGscProperty(activeTenant.id, gscConn.id, propertyUri);
      setGscConn(updated);
      setNotice(`Selected GSC property: ${propertyUri}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to select property.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleSyncGsc = async () => {
    if (!activeTenant || !gscConn) return;
    setBusyAction("gsc_sync");
    setError(null);
    setNotice(null);
    try {
      await apiClient.syncGsc(activeTenant.id, gscConn.id);
      await loadBusinessData(activeTenant.id, selectedBusinessId);
      setNotice("90-day Google Search Console sync completed.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to sync GSC.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleDisconnectGsc = async () => {
    if (!activeTenant || !gscConn) return;
    setBusyAction("gsc_disconnect");
    setError(null);
    setNotice(null);
    try {
      const disconnected = await apiClient.disconnectGsc(activeTenant.id, gscConn.id);
      setGscConn(disconnected);
      setGscMetrics(null);
      setNotice(
        disconnected.last_error || "Google Search Console was disconnected and local credentials were removed."
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to disconnect Google Search Console.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleClassify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !selectedBusinessId) return;
    const queries = queryInput
      .split("\n")
      .map((q) => q.trim())
      .filter(Boolean);
    if (queries.length === 0) return;

    setBusyAction("classify");
    setError(null);
    setNotice(null);
    try {
      await apiClient.classifyQueries(activeTenant.id, selectedBusinessId, queries, excludingRegex);
      await loadBusinessData(activeTenant.id, selectedBusinessId);
      setNotice(`Classified ${queries.length} queries with RE2 rules.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Query classification failed.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleMarkReviewed = async (row: QueryClassification) => {
    if (!activeTenant) return;
    try {
      await apiClient.reviewClassification(
        activeTenant.id,
        row.id,
        row.labels,
        row.excluded_by_brand
      );
      await loadBusinessData(activeTenant.id, selectedBusinessId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to review classification.");
    }
  };

  const handleImportCsv = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !selectedBusinessId) return;
    setBusyAction("csv_import");
    setError(null);
    setNotice(null);
    try {
      await apiClient.importAiClicksCsv(activeTenant.id, {
        business_id: selectedBusinessId,
        filename: `ai_clicks_${importVersion}.csv`,
        csv_content: csvText,
        import_version: importVersion,
        column_mapping: {
          query_group: "query_group",
          provider: "provider",
          metric_date: "metric_date",
          ai_clicks: "ai_clicks",
          impressions: "impressions",
        },
      });
      await loadBusinessData(activeTenant.id, selectedBusinessId);
      setNotice("AI clicks CSV ingested with missing/suppressed states preserved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV import failed.");
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-8">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Integrations & Search Data</h1>
          <p className="mt-1 text-sm text-slate-600">
            Live verification status, Google Search Console 90-day sync, RE2 query classification,
            and AI clicks CSV ingestion.
          </p>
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
          <div className="text-sm text-slate-500">Checking integrations...</div>
        ) : (
          <>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {items.map((item) => (
                <div key={item.name} className="bg-white border border-slate-200 rounded-xl p-5">
                  <div className="flex items-center justify-between">
                    <h2 className="font-semibold text-slate-900">{item.name}</h2>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${STATUS_BADGE[item.status]}`}
                    >
                      {item.status.replace("_", " ")}
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-slate-600">{item.detail}</p>
                </div>
              ))}
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold text-slate-900">Business Workspace</h2>
                  <p className="text-xs text-slate-500">
                    Select a business to manage Search Console, RE2 query labels, and AI clicks.
                  </p>
                </div>
                <select
                  aria-label="Select business"
                  value={selectedBusinessId}
                  onChange={(e) => handleBusinessChange(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  {businesses.length === 0 && <option value="">No businesses yet</option>}
                  {businesses.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.trade_category})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {selectedBusinessId && (
              <>
                {/* P1-01: Google Search Console */}
                <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold text-slate-900">
                        Google Search Console (P1-01)
                      </h2>
                      <p className="text-xs text-slate-500">
                        Read-only scope (webmasters.readonly) • 90-day query & landing-page sync
                      </p>
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={busyAction !== null}
                        onClick={() => handleConnectGsc("oauth")}
                        className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                      >
                        Connect GSC (OAuth)
                      </button>
                      <button
                        type="button"
                        disabled={busyAction !== null}
                        onClick={() => handleConnectGsc("mock")}
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        Use Explicit Mock Data
                      </button>
                    </div>
                  </div>

                  {gscConn ? (
                    <div className="space-y-4 border-t border-slate-100 pt-4">
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="rounded-full bg-slate-900 px-2.5 py-1 font-semibold text-white">
                          {gscState}
                        </span>
                        <span className="text-slate-600">
                          {selectedBusiness?.name || "Selected business"}
                        </span>
                      </div>
                      {gscConn.selected_property_uri && (
                        <div className="text-xs text-slate-600">
                          Connected property: <span className="font-medium">{gscConn.selected_property_uri}</span>
                        </div>
                      )}
                      <div>
                        <button
                          type="button"
                          disabled={busyAction !== null || gscConn.status === "disconnected"}
                          onClick={handleDisconnectGsc}
                          className="rounded-md border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50 disabled:opacity-50"
                        >
                          Disconnect GSC
                        </button>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
                        <div className="rounded-lg bg-slate-50 p-3">
                          <div className="text-slate-500">Status</div>
                          <div className="font-semibold text-slate-900 mt-0.5">
                            {gscConn.status} ({gscConn.auth_mode})
                          </div>
                        </div>
                        <div className="rounded-lg bg-slate-50 p-3">
                          <div className="text-slate-500">Data Completeness</div>
                          <div className="font-semibold text-slate-900 mt-0.5">
                            {gscConn.data_completeness}
                          </div>
                        </div>
                        <div className="rounded-lg bg-slate-50 p-3">
                          <div className="text-slate-500">Last Synced</div>
                          <div className="font-semibold text-slate-900 mt-0.5">
                            {gscConn.last_synced_at
                              ? new Date(gscConn.last_synced_at).toLocaleString()
                              : "Never"}
                          </div>
                        </div>
                        <div className="rounded-lg bg-slate-50 p-3 flex items-center justify-between">
                          <div>
                            <div className="text-slate-500">Synced Rows</div>
                            <div className="font-semibold text-slate-900 mt-0.5">
                              {gscMetrics?.row_count ?? 0}
                            </div>
                          </div>
                          <button
                            type="button"
                            disabled={busyAction !== null || !gscConn.selected_property_uri}
                            onClick={handleSyncGsc}
                            className="rounded-md bg-indigo-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-indigo-500"
                          >
                            Sync 90d
                          </button>
                        </div>
                      </div>

                      {gscConn.available_properties.length > 0 && (
                        <div className="flex items-center gap-2 text-xs">
                          <span className="text-slate-600 font-medium">Property:</span>
                          <select
                            aria-label="Select GSC property"
                            value={gscConn.selected_property_uri || ""}
                            onChange={(e) => handleSelectProperty(e.target.value)}
                            className="rounded-md border border-slate-300 px-2 py-1 text-xs"
                          >
                            {gscConn.available_properties.map((p) => (
                              <option key={p.siteUrl} value={p.siteUrl}>
                                {p.siteUrl} ({p.permissionLevel})
                              </option>
                            ))}
                          </select>
                        </div>
                      )}

                      {gscMetrics && gscMetrics.rows.length > 0 && (
                        <div className="overflow-x-auto">
                          <div className="mb-2 text-xs font-semibold text-slate-700">
                            {gscMetrics.source_label} — displayed rows are{" "}
                            {gscMetrics.auth_mode === "mock" ? "synthetic" : "retrieved from Google"}.
                          </div>
                          <table className="w-full text-left text-xs">
                            <thead className="border-b border-slate-200 text-slate-500">
                              <tr>
                                <th className="py-2 pr-3">Date</th>
                                <th className="py-2 pr-3">Query</th>
                                <th className="py-2 pr-3">Landing Page</th>
                                <th className="py-2 pr-3">Clicks</th>
                                <th className="py-2 pr-3">Impr.</th>
                                <th className="py-2 pr-3">CTR</th>
                                <th className="py-2">Pos.</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100">
                              {gscMetrics.rows.slice(0, 10).map((row) => (
                                <tr key={row.id}>
                                  <td className="py-2 pr-3">{row.metric_date}</td>
                                  <td className="py-2 pr-3 font-medium text-slate-900">{row.query}</td>
                                  <td className="py-2 pr-3 text-slate-600 truncate max-w-xs">
                                    {row.landing_page}
                                  </td>
                                  <td className="py-2 pr-3">{row.clicks}</td>
                                  <td className="py-2 pr-3">{row.impressions}</td>
                                  <td className="py-2 pr-3">{(row.ctr * 100).toFixed(1)}%</td>
                                  <td className="py-2">{row.position.toFixed(1)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                      {gscMetrics && gscMetrics.rows.length === 0 && (
                        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                          NO DATA AVAILABLE.{" "}
                          {gscMetrics.empty_state_message ||
                            gscConn.last_error ||
                            "Add the business website and at least one product or service, then sync again."}
                        </div>
                      )}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">
                      NOT CONNECTED. Choose OAuth for a verified Google property or explicit mock
                      data for testing.
                    </p>
                  )}
                </section>

                {/* P1-02: RE2 Query Label Library */}
                <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
                  <div>
                    <h2 className="text-lg font-semibold text-slate-900">
                      RE2 Query Classification (P1-02)
                    </h2>
                    <p className="text-xs text-slate-500">
                      Linear-time RE2-safe rules: question, commercial, problem, long_tail, and brand
                      exclusion.
                    </p>
                  </div>
                  <form onSubmit={handleClassify} className="space-y-3">
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs font-medium text-slate-700 mb-1">
                          Queries (one per line)
                        </label>
                        <textarea
                          rows={4}
                          value={queryInput}
                          onChange={(e) => setQueryInput(e.target.value)}
                          className="w-full rounded-lg border border-slate-300 p-2 text-xs font-mono"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-slate-700 mb-1">
                          Brand Exclusion Regex (excludingRegex)
                        </label>
                        <input
                          type="text"
                          value={excludingRegex}
                          onChange={(e) => setExcludingRegex(e.target.value)}
                          className="w-full rounded-lg border border-slate-300 p-2 text-xs font-mono"
                        />
                        <button
                          type="submit"
                          disabled={busyAction !== null}
                          className="mt-3 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
                        >
                          Classify Queries
                        </button>
                      </div>
                    </div>
                  </form>

                  {classifications.length > 0 && (
                    <div className="overflow-x-auto border-t border-slate-100 pt-3">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-slate-200 text-slate-500">
                          <tr>
                            <th className="py-2 pr-3">Query</th>
                            <th className="py-2 pr-3">Labels</th>
                            <th className="py-2 pr-3">Brand Excluded</th>
                            <th className="py-2 pr-3">Review</th>
                            <th className="py-2">Action</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {classifications.slice(0, 15).map((c) => (
                            <tr key={c.id}>
                              <td className="py-2 pr-3 font-medium text-slate-900">{c.query_text}</td>
                              <td className="py-2 pr-3">
                                {c.labels.length > 0 ? c.labels.join(", ") : "—"}
                              </td>
                              <td className="py-2 pr-3">{c.excluded_by_brand ? "Yes" : "No"}</td>
                              <td className="py-2 pr-3">{c.review_status}</td>
                              <td className="py-2">
                                <button
                                  type="button"
                                  onClick={() => handleMarkReviewed(c)}
                                  className="text-indigo-600 hover:underline"
                                >
                                  Approve
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>

                {/* P1-03: AI Clicks CSV Ingestion */}
                <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
                  <div>
                    <h2 className="text-lg font-semibold text-slate-900">
                      AI Clicks & Query Groups Ingestion (P1-03)
                    </h2>
                    <p className="text-xs text-slate-500">
                      Versioned CSV ingestion. Missing, unavailable, and suppressed values are never
                      converted to zero.
                    </p>
                  </div>
                  <form onSubmit={handleImportCsv} className="space-y-3">
                    <div className="flex items-center gap-3">
                      <label className="text-xs font-medium text-slate-700">Import Version:</label>
                      <input
                        type="text"
                        value={importVersion}
                        onChange={(e) => setImportVersion(e.target.value)}
                        className="w-28 rounded-lg border border-slate-300 px-2 py-1 text-xs"
                      />
                    </div>
                    <textarea
                      rows={4}
                      value={csvText}
                      onChange={(e) => setCsvText(e.target.value)}
                      placeholder="Paste CSV rows: query_group,provider,metric_date,ai_clicks,impressions"
                      className="w-full rounded-lg border border-slate-300 p-2 text-xs font-mono"
                    />
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="submit"
                        disabled={busyAction !== null}
                        className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
                      >
                        Import CSV
                      </button>
                      <button
                        type="button"
                        onClick={() => setCsvText(FORMAT_EXAMPLE_CSV)}
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Insert CSV Format Example
                      </button>
                    </div>
                  </form>

                  {aiImports.length > 0 && (
                    <div className="space-y-3 border-t border-slate-100 pt-3">
                      {aiImports.slice(0, 3).map((imp) => (
                        <div key={imp.id} className="rounded-lg border border-slate-200 p-3 text-xs">
                          <div className="flex justify-between font-medium text-slate-900">
                            <span>
                              {imp.filename} ({imp.import_version})
                            </span>
                            <span>{imp.row_count} rows</span>
                          </div>
                          <div className="mt-2 overflow-x-auto">
                            <table className="w-full text-left">
                              <thead className="text-slate-500">
                                <tr>
                                  <th className="py-1 pr-3">Query Group</th>
                                  <th className="py-1 pr-3">Provider</th>
                                  <th className="py-1 pr-3">AI Clicks</th>
                                  <th className="py-1">Impressions</th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-slate-100">
                                {imp.rows.map((r) => (
                                  <tr key={r.id}>
                                    <td className="py-1 pr-3">{r.query_group}</td>
                                    <td className="py-1 pr-3">{r.provider ?? "—"}</td>
                                    <td className="py-1 pr-3">
                                      {r.ai_clicks_state === "present"
                                        ? r.ai_clicks
                                        : `[${r.ai_clicks_state}]`}
                                    </td>
                                    <td className="py-1">
                                      {r.impressions_state === "present"
                                        ? r.impressions
                                        : `[${r.impressions_state}]`}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              </>
            )}
          </>
        )}
      </div>
    </DashboardShell>
  );
}
