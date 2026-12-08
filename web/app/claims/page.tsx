"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { ExtractedClaim } from "@/types/api";

export default function ClaimsExplorerPage() {
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [claims, setClaims] = useState<ExtractedClaim[]>([]);
  const [providerFilter, setProviderFilter] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [searchText, setSearchText] = useState("");
  const [auditIdFilter, setAuditIdFilter] = useState<string | undefined>(undefined);
  const [selectedClaim, setSelectedClaim] = useState<ExtractedClaim | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const sp = new URLSearchParams(window.location.search);
      const aid = sp.get("audit_id") || undefined;
      setAuditIdFilter(aid);
    }
  }, []);

  const loadClaims = useCallback(async () => {
    if (!activeTenant) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiClient.listClaims(activeTenant.id, {
        auditId: auditIdFilter,
        provider: providerFilter || undefined,
        brandRole: roleFilter || undefined,
      });
      setClaims(data);
      if (data.length > 0) {
        setSelectedClaim((prev) => prev || data[0]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load claims.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, auditIdFilter, providerFilter, roleFilter]);

  useEffect(() => {
    void loadClaims();
  }, [loadClaims]);

  const handleApprove = async (claim: ExtractedClaim) => {
    if (!activeTenant) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await apiClient.adjudicateClaim(activeTenant.id, claim.id, {
        target_brand_mentioned: claim.target_brand_mentioned,
        brand_role: claim.brand_role,
        competitor_mentions: claim.competitor_mentions,
        services_claimed: claim.services_claimed,
        commercial_claims: claim.commercial_claims,
        factual_claims: claim.factual_claims,
      });
      setSelectedClaim(updated);
      setNotice("Claim adjudication recorded.");
      await loadClaims();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to adjudicate claim.");
    }
  };

  const filtered = claims.filter((c) => {
    if (!searchText.trim()) return true;
    const q = searchText.toLowerCase();
    return (
      c.provider.toLowerCase().includes(q) ||
      c.brand_role.toLowerCase().includes(q) ||
      c.competitor_mentions.some((m) => m.toLowerCase().includes(q)) ||
      c.services_claimed.some((s) => s.toLowerCase().includes(q))
    );
  });

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">AI Claim Explorer (P1-06)</h1>
          <p className="mt-1 text-sm text-slate-600">
            Structured brand, competitor, service, and factual claims with exact source spans linked
            to original AI observations.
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

        <div className="bg-white border border-slate-200 rounded-xl p-4 flex flex-wrap gap-3 text-xs">
          <input
            type="text"
            aria-label="Search claims"
            placeholder="Search competitors, services, roles..."
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 flex-1 min-w-[200px]"
          />
          <select
            aria-label="Filter by provider"
            value={providerFilter}
            onChange={(e) => setProviderFilter(e.target.value)}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5"
          >
            <option value="">All Providers</option>
            <option value="gemini">Gemini</option>
            <option value="openai">OpenAI</option>
            <option value="perplexity">Perplexity</option>
          </select>
          <select
            aria-label="Filter by brand role"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5"
          >
            <option value="">All Brand Roles</option>
            <option value="recommended_provider">recommended_provider</option>
            <option value="alternative_provider">alternative_provider</option>
            <option value="comparison_option">comparison_option</option>
            <option value="mentioned_without_recommendation">mentioned_without_recommendation</option>
            <option value="not_mentioned">not_mentioned</option>
          </select>
        </div>

        {loading ? (
          <div className="text-sm text-slate-500">Loading extracted claims...</div>
        ) : filtered.length === 0 ? (
          <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
            No extracted claims found. Launch an audit and run Extract Claims from the Audit detail
            page.
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="lg:col-span-2 bg-white border border-slate-200 rounded-xl overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-3">Provider</th>
                    <th className="px-4 py-3">Brand Role</th>
                    <th className="px-4 py-3">Competitors</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Adjudication</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {filtered.map((c) => (
                    <tr
                      key={c.id}
                      onClick={() => setSelectedClaim(c)}
                      className={`cursor-pointer hover:bg-slate-50 ${
                        selectedClaim?.id === c.id ? "bg-indigo-50/50" : ""
                      }`}
                    >
                      <td className="px-4 py-3 font-medium text-slate-900">
                        {c.provider} ({c.model})
                      </td>
                      <td className="px-4 py-3">{c.brand_role}</td>
                      <td className="px-4 py-3">
                        {c.competitor_mentions.length > 0 ? c.competitor_mentions.join(", ") : "—"}
                      </td>
                      <td className="px-4 py-3">{c.extraction_status}</td>
                      <td className="px-4 py-3">{c.adjudication_status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {selectedClaim && (
              <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4 text-xs">
                <div className="flex items-center justify-between">
                  <h2 className="font-semibold text-slate-900 text-sm">Claim & Evidence Detail</h2>
                  <Link
                    href={`/audits/${selectedClaim.audit_run_id}`}
                    className="text-indigo-600 hover:underline"
                  >
                    View Audit →
                  </Link>
                </div>
                <div>
                  <span className="text-slate-500">Target Brand Mentioned:</span>{" "}
                  <span className="font-semibold">
                    {selectedClaim.target_brand_mentioned ? "Yes" : "No"}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">Services:</span>{" "}
                  <span>{selectedClaim.services_claimed.join(", ") || "—"}</span>
                </div>
                <div>
                  <span className="text-slate-500">Parser:</span>{" "}
                  <span>
                    {selectedClaim.parser_version} ({selectedClaim.extraction_model})
                  </span>
                </div>
                <div>
                  <div className="text-slate-500 mb-1">Supporting Source Spans:</div>
                  {selectedClaim.source_spans.length === 0 ? (
                    <div className="text-slate-400">No source spans captured.</div>
                  ) : (
                    <ul className="space-y-1.5">
                      {selectedClaim.source_spans.map((sp, i) => (
                        <li key={i} className="rounded bg-slate-50 p-2 border border-slate-200">
                          <span className="font-semibold text-slate-700">[{sp.field}]</span> “
                          {sp.quote}” <span className="text-slate-400">({sp.start}..{sp.end})</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                {canWrite && (
                  <button
                    type="button"
                    onClick={() => handleApprove(selectedClaim)}
                    className="w-full rounded-lg bg-slate-900 px-3 py-2 font-medium text-white hover:bg-slate-800"
                  >
                    Approve Claim
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </DashboardShell>
  );
}
