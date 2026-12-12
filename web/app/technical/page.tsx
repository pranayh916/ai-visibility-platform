"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { Business, TechnicalAudit, TechnicalFinding } from "@/types/api";

export default function TechnicalAuditPage() {
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [selectedBusinessId, setSelectedBusinessId] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [audits, setAudits] = useState<TechnicalAudit[]>([]);
  const [activeAudit, setActiveAudit] = useState<TechnicalAudit | null>(null);
  const [findings, setFindings] = useState<TechnicalFinding[]>([]);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const loadSequence = useRef(0);

  const loadBusinessTechnical = useCallback(
    async (tenantId: string, businessId: string) => {
      const sequence = ++loadSequence.current;
      setAudits([]);
      setFindings([]);
      setActiveAudit(null);
      setError(null);
      setLoading(Boolean(businessId));
      if (!businessId) return;
      try {
        const [auditList, openFindings] = await Promise.all([
          apiClient.listTechnicalAudits(tenantId, businessId),
          apiClient.listFindings(tenantId, { state: "open", businessId }),
        ]);
        if (sequence !== loadSequence.current) return;
        setAudits(auditList);
        setFindings(openFindings);
        if (auditList.length > 0) {
          const detail = await apiClient.getTechnicalAudit(tenantId, auditList[0].id);
          if (sequence !== loadSequence.current) return;
          setActiveAudit(detail);
        } else {
        setActiveAudit(null);
        }
      } catch (err) {
        if (sequence === loadSequence.current) {
          setError(err instanceof Error ? err.message : "Failed to load technical audits.");
        }
      } finally {
        if (sequence === loadSequence.current) setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!activeTenant) return;
    loadSequence.current += 1;
    setBusinesses([]);
    setSelectedBusinessId("");
    setWebsiteUrl("");
    setAudits([]);
    setFindings([]);
    setActiveAudit(null);
    setLoading(true);
    setError(null);
    const sequence = ++loadSequence.current;
    apiClient
      .listBusinesses(activeTenant.id)
      .then(async (list) => {
        if (sequence !== loadSequence.current) return;
        setBusinesses(list);
        if (list.length > 0) {
          const selected = list[0];
          setSelectedBusinessId(selected.id);
          setWebsiteUrl(selected.primary_website_url || "");
          await loadBusinessTechnical(activeTenant.id, selected.id);
        } else {
          setSelectedBusinessId("");
          setWebsiteUrl("");
        }
      })
      .catch((err) => {
        if (sequence === loadSequence.current) setError(err instanceof Error ? err.message : "Failed to load technical audits.");
      })
      .finally(() => setLoading(false));
  }, [activeTenant, loadBusinessTechnical]);

  const handleLaunchAudit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !selectedBusinessId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await apiClient.launchTechnicalAudit(activeTenant.id, {
        business_id: selectedBusinessId,
        website_url: websiteUrl.trim() || null,
        max_pages: 5,
      });
      setActiveAudit(created);
      setNotice(`Technical audit completed (${created.pages_scanned} pages scanned).`);
      await loadBusinessTechnical(activeTenant.id, selectedBusinessId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Technical audit failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleFindingAction = async (id: string, state: "resolved" | "dismissed") => {
    if (!activeTenant) return;
    try {
      await apiClient.updateFindingState(activeTenant.id, id, state);
      await loadBusinessTechnical(activeTenant.id, selectedBusinessId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update finding.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">
            Technical Website Auditor (P1-08)
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            SSRF-safe crawl checking AI bot rules (OAI-SearchBot, PerplexityBot, ClaudeBot,
            Google-Extended), JSON-LD structured data, and visible Q&amp;A content.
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
          <div className="text-sm text-slate-500">Loading technical audits...</div>
        ) : (
          <>
            <form
              onSubmit={handleLaunchAudit}
              className="bg-white border border-slate-200 rounded-xl p-5 flex flex-wrap items-end gap-3 text-xs"
            >
              <div>
                <label className="block text-slate-600 mb-1">Business</label>
                <select
                  aria-label="Select business"
                  value={selectedBusinessId}
                  onChange={async (e) => {
                    const id = e.target.value;
                    setSelectedBusinessId(id);
                    const b = businesses.find((x) => x.id === id);
                    setWebsiteUrl(b?.primary_website_url || "");
                    if (activeTenant) await loadBusinessTechnical(activeTenant.id, id);
                  }}
                  className="rounded-lg border border-slate-300 px-3 py-2"
                >
                  {businesses.length === 0 && <option value="">No businesses available</option>}
                  {businesses.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex-1 min-w-[240px]">
                <label className="block text-slate-600 mb-1">Website URL</label>
                <input
                  type="url"
                  aria-label="Website URL"
                  placeholder="https://example.com"
                  value={websiteUrl}
                  onChange={(e) => setWebsiteUrl(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              {canWrite && (
                <button
                  type="submit"
                  disabled={busy || !selectedBusinessId}
                  className="rounded-lg bg-slate-900 px-4 py-2 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {busy ? "Auditing..." : "Run Technical Audit"}
                </button>
              )}
            </form>

            {activeAudit && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-xs">
                  <div className="bg-white border border-slate-200 rounded-xl p-4">
                    <div className="text-slate-500">Status</div>
                    <div className="text-lg font-semibold text-slate-900 mt-1">
                      {activeAudit.status}
                    </div>
                  </div>
                  <div className="bg-white border border-slate-200 rounded-xl p-4">
                    <div className="text-slate-500">Pages Scanned</div>
                    <div className="text-lg font-semibold text-slate-900 mt-1">
                      {activeAudit.pages_scanned}
                    </div>
                  </div>
                  <div className="bg-white border border-slate-200 rounded-xl p-4">
                    <div className="text-slate-500">JSON-LD Types</div>
                    <div className="text-sm font-semibold text-slate-900 mt-1">
                      {activeAudit.json_ld_types.join(", ") || "None"}
                    </div>
                  </div>
                  <div className="bg-white border border-slate-200 rounded-xl p-4">
                    <div className="text-slate-500">Visible Q&amp;A</div>
                    <div className="text-lg font-semibold text-slate-900 mt-1">
                      {activeAudit.visible_qa_present ? "Detected" : "Not detected"}
                    </div>
                  </div>
                </div>

                <div className="bg-white border border-slate-200 rounded-xl p-5 text-xs space-y-2">
                  <div className="font-semibold text-slate-900">
                    Crawler Policies (robots.txt — Google-Extended reported separately from Googlebot)
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {Object.entries(activeAudit.bot_policies).map(([bot, policy]) => (
                      <span
                        key={bot}
                        className={`rounded-full px-2.5 py-1 font-medium ${
                          policy === "allowed"
                            ? "bg-emerald-100 text-emerald-800"
                            : policy === "blocked"
                              ? "bg-red-100 text-red-800"
                              : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {bot}: {policy}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {businesses.length === 0 && (
              <div className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-500">
                Add a business profile before running a technical audit.
              </div>
            )}

            <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
              <div className="px-4 py-3 border-b border-slate-200 font-semibold text-sm text-slate-900">
                Open Findings ({findings.length}) • Audit History ({audits.length})
              </div>
              {findings.length === 0 ? (
                <div className="p-6 text-xs text-slate-500">No open technical findings.</div>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-2">Severity</th>
                      <th className="px-4 py-2">Check</th>
                      <th className="px-4 py-2">Finding</th>
                      <th className="px-4 py-2">Affected URL</th>
                      <th className="px-4 py-2">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {findings.map((f) => (
                      <tr key={f.id}>
                        <td className="px-4 py-2 font-semibold uppercase">{f.severity}</td>
                        <td className="px-4 py-2">{f.check_name}</td>
                        <td className="px-4 py-2">
                          <div className="font-medium text-slate-900">{f.title}</div>
                          <div className="text-slate-500">{f.detail}</div>
                        </td>
                        <td className="px-4 py-2 max-w-xs truncate">{f.affected_url}</td>
                        <td className="px-4 py-2 space-x-2">
                          {canWrite && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleFindingAction(f.id, "resolved")}
                                className="text-emerald-700 hover:underline"
                              >
                                Resolve
                              </button>
                              <button
                                type="button"
                                onClick={() => handleFindingAction(f.id, "dismissed")}
                                className="text-slate-500 hover:underline"
                              >
                                Dismiss
                              </button>
                            </>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>
    </DashboardShell>
  );
}
