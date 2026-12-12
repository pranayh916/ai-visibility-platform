"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { Business, Scorecard, ShareLink } from "@/types/api";

export default function ScorecardsPage() {
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [selectedBusinessId, setSelectedBusinessId] = useState("");
  const [scorecards, setScorecards] = useState<Scorecard[]>([]);
  const [activeScorecard, setActiveScorecard] = useState<Scorecard | null>(null);
  const [shareLinks, setShareLinks] = useState<ShareLink[]>([]);
  const [newShareUrl, setNewShareUrl] = useState<string | null>(null);
  const [expiresHours, setExpiresHours] = useState(72);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const loadSequence = useRef(0);

  const loadScorecards = useCallback(async (tenantId: string, businessId: string) => {
    const sequence = ++loadSequence.current;
    setScorecards([]);
    setActiveScorecard(null);
    setShareLinks([]);
    setNewShareUrl(null);
    if (!businessId) return;
    const list = await apiClient.listScorecards(tenantId, businessId);
    if (sequence !== loadSequence.current) return;
    setScorecards(list);
    if (list.length > 0) {
      setActiveScorecard(list[0]);
      const links = await apiClient.listShareLinks(tenantId, list[0].id);
      if (sequence !== loadSequence.current) return;
      setShareLinks(links);
    } else {
      setActiveScorecard(null);
      setShareLinks([]);
    }
  }, []);

  useEffect(() => {
    if (!activeTenant) return;
    loadSequence.current += 1;
    setBusinesses([]);
    setSelectedBusinessId("");
    setScorecards([]);
    setActiveScorecard(null);
    setShareLinks([]);
    setNewShareUrl(null);
    setLoading(true);
    setError(null);
    const sequence = ++loadSequence.current;
    apiClient
      .listBusinesses(activeTenant.id)
      .then(async (list) => {
        if (sequence !== loadSequence.current) return;
        setBusinesses(list);
        if (list.length > 0) {
          setSelectedBusinessId(list[0].id);
          await loadScorecards(activeTenant.id, list[0].id);
        } else {
          setSelectedBusinessId("");
        }
      })
      .catch((err) => {
        if (sequence === loadSequence.current) setError(err instanceof Error ? err.message : "Failed to load scorecards.");
      })
      .finally(() => setLoading(false));
  }, [activeTenant, loadScorecards]);

  const handleGenerate = async () => {
    if (!activeTenant || !selectedBusinessId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiClient.generateScorecard(activeTenant.id, { business_id: selectedBusinessId });
      setNotice("Scorecard & PDF report generated.");
      await loadScorecards(activeTenant.id, selectedBusinessId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate scorecard.");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateShareLink = async () => {
    if (!activeTenant || !activeScorecard) return;
    setBusy(true);
    setError(null);
    try {
      const link = await apiClient.createShareLink(
        activeTenant.id,
        activeScorecard.id,
        expiresHours
      );
      if (link.token && typeof window !== "undefined") {
        setNewShareUrl(`${window.location.origin}/share/${link.token}`);
      }
      const links = await apiClient.listShareLinks(activeTenant.id, activeScorecard.id);
      setShareLinks(links);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create share link.");
    } finally {
      setBusy(false);
    }
  };

  const handleRevoke = async (linkId: string) => {
    if (!activeTenant || !activeScorecard) return;
    try {
      await apiClient.revokeShareLink(activeTenant.id, linkId);
      const links = await apiClient.listShareLinks(activeTenant.id, activeScorecard.id);
      setShareLinks(links);
      setNotice("Share link revoked immediately.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revoke share link.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">
              AI Visibility Scorecards &amp; PDF Reports (P1-10 &amp; P1-11)
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Evidence-backed AI visibility scorecards, downloadable PDF reports (&lt;2 MB), and
              revocable public share links.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              aria-label="Select business"
              value={selectedBusinessId}
              disabled={businesses.length === 0}
              onChange={async (e) => {
                setSelectedBusinessId(e.target.value);
                if (activeTenant) await loadScorecards(activeTenant.id, e.target.value);
              }}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            >
              {businesses.length === 0 && <option value="">No businesses available</option>}
              {businesses.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
            {canWrite && (
              <button
                type="button"
                disabled={busy || !selectedBusinessId}
                onClick={handleGenerate}
                className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {busy ? "Generating..." : "Generate Scorecard & PDF"}
              </button>
            )}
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
          <div className="text-sm text-slate-500">Loading scorecards...</div>
        ) : businesses.length === 0 ? (
          <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
            Add a business before generating a scorecard.
          </div>
        ) : !activeScorecard ? (
          <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
            No scorecards generated yet for this business.
          </div>
        ) : (
          <div className="space-y-6">
            <div className="bg-white border border-slate-200 rounded-xl p-5 flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">
                  {activeScorecard.business_name} — {activeScorecard.reporting_period}
                </h2>
                <p className="text-xs text-slate-500">
                  Generated {new Date(activeScorecard.generated_at).toLocaleString()} •{" "}
                  {scorecards.length} historical scorecard(s) • PDF size:{" "}
                  {activeScorecard.pdf_byte_size
                    ? `${(activeScorecard.pdf_byte_size / 1024).toFixed(1)} KB`
                    : "—"}
                </p>
              </div>
              <a
                href={apiClient.getScorecardPdfUrl(activeScorecard.id)}
                target="_blank"
                rel="noreferrer"
                className="rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-500"
              >
                Download PDF Report
              </a>
            </div>

            {/* Recommendations */}
            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 text-xs">
              <h3 className="font-semibold text-sm text-slate-900">Prioritized Recommendations</h3>
              {((activeScorecard.scorecard_payload.recommendations as Array<{
                priority: string;
                title: string;
                detail: string;
              }>) || []).map((r, i) => (
                <div key={i} className="rounded-lg border border-slate-200 p-3">
                  <span className="font-semibold uppercase text-indigo-700">[{r.priority}]</span>{" "}
                  <span className="font-medium text-slate-900">{r.title}:</span> {r.detail}
                </div>
              ))}
            </div>

            {/* Revocable Share Links */}
            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="font-semibold text-sm text-slate-900">
                    Revocable Public Share Links (P1-11)
                  </h3>
                  <p className="text-slate-500">
                    Public links strip private tenant IDs, credentials, and internal evidence logs.
                  </p>
                </div>
                {canWrite && (
                  <div className="flex items-center gap-2">
                    <input
                      type="number"
                      min={1}
                      max={2160}
                      aria-label="Expiry hours"
                      value={expiresHours}
                      onChange={(e) => setExpiresHours(Number(e.target.value))}
                      className="w-20 rounded border border-slate-300 px-2 py-1"
                    />
                    <span className="text-slate-500">hrs</span>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handleCreateShareLink}
                      className="rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800"
                    >
                      Create Share Link
                    </button>
                  </div>
                )}
              </div>

              {newShareUrl && (
                <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-3 flex items-center justify-between gap-2">
                  <span className="font-mono text-indigo-900 break-all">{newShareUrl}</span>
                  <button
                    type="button"
                    onClick={() => navigator.clipboard?.writeText(newShareUrl)}
                    className="rounded bg-indigo-600 px-2.5 py-1 text-white shrink-0"
                  >
                    Copy Link
                  </button>
                </div>
              )}

              {shareLinks.length > 0 && (
                <table className="w-full text-left">
                  <thead className="border-b border-slate-200 text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">Token Prefix</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2 pr-3">Expires</th>
                      <th className="py-2">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {shareLinks.map((l) => (
                      <tr key={l.id}>
                        <td className="py-2 pr-3 font-mono">{l.token_prefix}...</td>
                        <td className="py-2 pr-3 font-medium">{l.status}</td>
                        <td className="py-2 pr-3">{new Date(l.expires_at).toLocaleString()}</td>
                        <td className="py-2">
                          {canWrite && l.status === "active" && (
                            <button
                              type="button"
                              onClick={() => handleRevoke(l.id)}
                              className="text-red-600 hover:underline"
                            >
                              Revoke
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
        )}
      </div>
    </DashboardShell>
  );
}
