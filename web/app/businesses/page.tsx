"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { Business } from "@/types/api";

export default function BusinessesPage() {
  const { activeTenant } = useAuth();
  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [tradeCategory, setTradeCategory] = useState("hvac");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [city, setCity] = useState("Dayton");
  const [stateCode, setStateCode] = useState("OH");
  const [submitting, setSubmitting] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editWebsite, setEditWebsite] = useState("");

  const loadBusinesses = useCallback(async () => {
    if (!activeTenant) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiClient.listBusinesses(activeTenant.id);
      setBusinesses(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load businesses.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant]);

  useEffect(() => {
    void loadBusinesses();
  }, [loadBusinesses]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !name.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await apiClient.createBusiness(activeTenant.id, {
        name: name.trim(),
        trade_category: tradeCategory,
        primary_website_url: websiteUrl.trim() || null,
        city: city.trim() || null,
        state: stateCode.trim() || null,
      });
      setName("");
      setWebsiteUrl("");
      await loadBusinesses();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create business.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveEdit = async (businessId: string) => {
    if (!activeTenant) return;
    setError(null);
    try {
      await apiClient.updateBusiness(activeTenant.id, businessId, {
        primary_website_url: editWebsite.trim() || null,
      });
      setEditingId(null);
      await loadBusinesses();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update business.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Businesses</h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage businesses scoped to <span className="font-medium">{activeTenant?.name}</span>.
          </p>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        <form
          onSubmit={handleCreate}
          className="bg-white border border-slate-200 rounded-xl p-5 grid grid-cols-1 md:grid-cols-5 gap-3 items-end"
        >
          <div className="md:col-span-2">
            <label htmlFor="biz-name" className="block text-xs font-medium text-slate-700">
              Business Name
            </label>
            <input
              id="biz-name"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Buckeye Comfort HVAC"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="biz-trade" className="block text-xs font-medium text-slate-700">
              Trade
            </label>
            <select
              id="biz-trade"
              value={tradeCategory}
              onChange={(e) => setTradeCategory(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="hvac">HVAC</option>
              <option value="plumbing">Plumbing</option>
            </select>
          </div>
          <div>
            <label htmlFor="biz-website" className="block text-xs font-medium text-slate-700">
              Website URL
            </label>
            <input
              id="biz-website"
              type="url"
              value={websiteUrl}
              onChange={(e) => setWebsiteUrl(e.target.value)}
              placeholder="https://example.com"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {submitting ? "Adding..." : "Add Business"}
            </button>
          </div>
          <div className="md:col-span-2">
            <label htmlFor="biz-city" className="block text-xs font-medium text-slate-700">
              City
            </label>
            <input
              id="biz-city"
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="biz-state" className="block text-xs font-medium text-slate-700">
              State
            </label>
            <input
              id="biz-state"
              value={stateCode}
              onChange={(e) => setStateCode(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </form>

        <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading businesses...</div>
          ) : businesses.length === 0 ? (
            <div className="p-6 text-sm text-slate-500">
              No businesses added yet for this tenant. Add your first business above.
            </div>
          ) : (
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">Trade</th>
                  <th className="px-4 py-3">Location</th>
                  <th className="px-4 py-3">Website</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {businesses.map((biz) => (
                  <tr key={biz.id}>
                    <td className="px-4 py-3 font-medium text-slate-900">{biz.name}</td>
                    <td className="px-4 py-3 uppercase text-xs text-slate-600">{biz.trade_category}</td>
                    <td className="px-4 py-3 text-slate-600">
                      {[biz.city, biz.state].filter(Boolean).join(", ") || "—"}
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {editingId === biz.id ? (
                        <input
                          value={editWebsite}
                          onChange={(e) => setEditWebsite(e.target.value)}
                          className="rounded border border-slate-300 px-2 py-1 text-xs w-full"
                        />
                      ) : (
                        biz.primary_website_url || "—"
                      )}
                    </td>
                    <td className="px-4 py-3 text-right space-x-3">
                      <Link
                        href={`/businesses/${biz.id}`}
                        className="text-xs font-medium text-indigo-600 hover:underline"
                      >
                        Audit Studio
                      </Link>
                      <Link
                        href={`/businesses/${biz.id}/facts`}
                        className="text-xs font-medium text-emerald-700 hover:underline"
                      >
                        Fact Vault
                      </Link>
                      <Link
                        href={`/businesses/${biz.id}/drifts`}
                        className="text-xs font-medium text-amber-700 hover:underline"
                      >
                        Truth Sync
                      </Link>
                      {editingId === biz.id ? (
                        <button
                          type="button"
                          onClick={() => handleSaveEdit(biz.id)}
                          className="text-xs font-medium text-slate-900 underline"
                        >
                          Save
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => {
                            setEditingId(biz.id);
                            setEditWebsite(biz.primary_website_url || "");
                          }}
                          className="text-xs font-medium text-slate-700 underline"
                        >
                          Edit Website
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
