"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { EvidenceRecordItem, FactCategory, FactItem } from "@/types/api";

const CATEGORIES: FactCategory[] = [
  "identity",
  "contact",
  "location",
  "products",
  "services",
  "products_services",
  "opening_hours",
  "pricing",
  "service_areas",
  "policies",
  "credentials",
  "additional",
];

const STATUS_BADGE: Record<string, string> = {
  verified: "bg-emerald-100 text-emerald-800",
  pending_verification: "bg-amber-100 text-amber-800",
  draft: "bg-slate-100 text-slate-700",
  rejected: "bg-red-100 text-red-800",
  needs_review: "bg-orange-100 text-orange-800",
  expired: "bg-rose-100 text-rose-800",
  disputed: "bg-purple-100 text-purple-800",
};

export default function BusinessFactVaultPage() {
  const params = useParams<{ id: string }>();
  const businessId = params.id;
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;

  const [facts, setFacts] = useState<FactItem[]>([]);
  const [evidence, setEvidence] = useState<EvidenceRecordItem[]>([]);
  const [categoryFilter, setCategoryFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [newCategory, setNewCategory] = useState<FactCategory>("contact");
  const [newKey, setNewKey] = useState("");
  const [newValue, setNewValue] = useState("");
  const [selectedEvidenceId, setSelectedEvidenceId] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadData = useCallback(async () => {
    if (!activeTenant || !businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [factRows, evRows] = await Promise.all([
        apiClient.listBusinessFacts(activeTenant.id, businessId, {
          category: categoryFilter || undefined,
          verificationStatus: statusFilter || undefined,
          search: search || undefined,
        }),
        apiClient.listBusinessEvidence(activeTenant.id, businessId),
      ]);
      setFacts(factRows);
      setEvidence(evRows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Fact Vault.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, businessId, categoryFilter, statusFilter, search]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreateFact = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !newKey.trim() || !newValue.trim()) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      await apiClient.createBusinessFact(activeTenant.id, businessId, {
        category: newCategory,
        fact_key: newKey.trim(),
        fact_value: newValue.trim(),
        evidence_ids: selectedEvidenceId ? [selectedEvidenceId] : [],
      });
      setNewKey("");
      setNewValue("");
      setNotice("Draft fact added to Fact Vault (v1).");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create fact.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitVerification = async (factId: string) => {
    if (!activeTenant) return;
    setError(null);
    setNotice(null);
    try {
      await apiClient.submitFactVerification(activeTenant.id, factId);
      setNotice("Fact submitted to Verification Center for human review.");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit for verification.");
    }
  };

  const handleRunComparison = async () => {
    if (!activeTenant) return;
    setError(null);
    setNotice(null);
    try {
      const res = await apiClient.compareBusinessFacts(activeTenant.id, businessId);
      setNotice(`Discrepancy check complete: ${res.findings_created} finding(s) created.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Business Fact Vault</h1>
            <p className="mt-1 text-sm text-slate-600">
              Canonical business facts, verification statuses, and versioned history.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <Link
              href={`/businesses/${businessId}/evidence`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
            >
              Evidence Library
            </Link>
            <Link
              href={`/businesses/${businessId}/findings`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
            >
              Findings
            </Link>
            <Link
              href={`/businesses/${businessId}/changes`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
            >
              Verified Fixes
            </Link>
            {canWrite && (
              <button
                type="button"
                onClick={handleRunComparison}
                className="rounded-lg bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500"
              >
                Run Completeness Check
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

        {canWrite && (
          <form
            onSubmit={handleCreateFact}
            className="bg-white border border-slate-200 rounded-xl p-5 grid grid-cols-1 md:grid-cols-5 gap-3 items-end"
          >
            <div>
              <label htmlFor="fact-cat" className="block text-xs font-medium text-slate-700">
                Category
              </label>
              <select
                id="fact-cat"
                value={newCategory}
                onChange={(e) => setNewCategory(e.target.value as FactCategory)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c.replace("_", " ")}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="fact-key" className="block text-xs font-medium text-slate-700">
                Fact Key
              </label>
              <input
                id="fact-key"
                required
                value={newKey}
                onChange={(e) => setNewKey(e.target.value)}
                placeholder="e.g. primary_phone"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label htmlFor="fact-val" className="block text-xs font-medium text-slate-700">
                Fact Value
              </label>
              <input
                id="fact-val"
                required
                value={newValue}
                onChange={(e) => setNewValue(e.target.value)}
                placeholder="Enter verified fact value"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label htmlFor="fact-ev" className="block text-xs font-medium text-slate-700">
                Supporting Evidence
              </label>
              <select
                id="fact-ev"
                value={selectedEvidenceId}
                onChange={(e) => setSelectedEvidenceId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              >
                <option value="">None (attach later)</option>
                {evidence.map((ev) => (
                  <option key={ev.id} value={ev.id}>
                    {ev.source_name || ev.original_filename || ev.source_ref}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <button
                type="submit"
                disabled={submitting}
                className="w-full rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {submitting ? "Saving..." : "Add Fact"}
              </button>
            </div>
          </form>
        )}

        {/* Filters */}
        <div className="flex flex-wrap gap-3">
          <input
            aria-label="Search facts"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search key or value..."
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs w-60"
          />
          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
          >
            <option value="">All Categories</option>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c.replace("_", " ")}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by verification status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
          >
            <option value="">All Statuses</option>
            <option value="draft">Draft</option>
            <option value="pending_verification">Pending Verification</option>
            <option value="verified">Verified</option>
            <option value="needs_review">Needs Review</option>
            <option value="rejected">Rejected</option>
            <option value="expired">Expired</option>
          </select>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading facts...</div>
          ) : facts.length === 0 ? (
            <div className="p-6 text-sm text-slate-500">No facts in the vault yet.</div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Key</th>
                  <th className="px-4 py-3">Value</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Version</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {facts.map((fact) => (
                  <tr key={fact.id}>
                    <td className="px-4 py-3 text-slate-600">{fact.category.replace("_", " ")}</td>
                    <td className="px-4 py-3 font-medium text-slate-900">
                      <Link href={`/facts/${fact.id}`} className="underline hover:text-indigo-700">
                        {fact.fact_key}
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-slate-700 max-w-md truncate">{fact.fact_value}</td>
                    <td className="px-4 py-3">
                      <span
                        className={`rounded-full px-2 py-0.5 font-medium ${
                          STATUS_BADGE[fact.verification_status] || "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {fact.verification_status.replace("_", " ")}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-slate-600">v{fact.current_version}</td>
                    <td className="px-4 py-3 text-right space-x-3">
                      <Link href={`/facts/${fact.id}`} className="text-slate-700 underline">
                        History
                      </Link>
                      {canWrite && fact.verification_status !== "pending_verification" && (
                        <button
                          type="button"
                          onClick={() => handleSubmitVerification(fact.id)}
                          className="text-indigo-700 underline"
                        >
                          Submit Review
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
