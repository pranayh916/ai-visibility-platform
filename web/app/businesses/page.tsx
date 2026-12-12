"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { Business } from "@/types/api";

const INDUSTRY_OPTIONS = [
  { value: "bakery", label: "Bakery / Patisserie" },
  { value: "education", label: "Education / School" },
  { value: "restaurant", label: "Restaurant / Cafe" },
  { value: "healthcare", label: "Healthcare / Clinic" },
  { value: "legal", label: "Legal Services" },
  { value: "retail", label: "Retail / E-commerce" },
  { value: "hvac", label: "HVAC" },
  { value: "plumbing", label: "Plumbing" },
  { value: "custom", label: "Other (Custom Industry)" },
];

function splitCsv(raw: string): string[] {
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export default function BusinessesPage() {
  const { activeTenant } = useAuth();
  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [tradeCategory, setTradeCategory] = useState("");
  const [customTrade, setCustomTrade] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [country, setCountry] = useState("");
  const [stateCode, setStateCode] = useState("");
  const [city, setCity] = useState("");
  const [branchesText, setBranchesText] = useState("");
  const [productsText, setProductsText] = useState("");
  const [servicesText, setServicesText] = useState("");
  const [targetAudience, setTargetAudience] = useState("");
  const [serviceAreasText, setServiceAreasText] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editWebsite, setEditWebsite] = useState("");
  const [editTrade, setEditTrade] = useState("");
  const [editCity, setEditCity] = useState("");
  const [editState, setEditState] = useState("");
  const [editCountry, setEditCountry] = useState("");
  const [editDescription, setEditDescription] = useState("");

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
    const resolvedTrade =
      tradeCategory === "custom" ? customTrade.trim().toLowerCase() : tradeCategory.trim();
    if (!resolvedTrade) {
      setError("Please select an industry or enter a custom industry.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await apiClient.createBusiness(activeTenant.id, {
        name: name.trim(),
        description: description.trim() || null,
        trade_category: resolvedTrade,
        primary_website_url: websiteUrl.trim() || null,
        city: city.trim() || null,
        state: stateCode.trim() || null,
        country: country.trim() || null,
        branches: splitCsv(branchesText),
        products: splitCsv(productsText),
        services: splitCsv(servicesText),
        target_audience: targetAudience.trim() || null,
        service_areas: splitCsv(serviceAreasText),
      });
      setName("");
      setDescription("");
      setTradeCategory("");
      setCustomTrade("");
      setWebsiteUrl("");
      setCity("");
      setStateCode("");
      setCountry("");
      setBranchesText("");
      setProductsText("");
      setServicesText("");
      setTargetAudience("");
      setServiceAreasText("");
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
        description: editDescription.trim() || null,
        trade_category: editTrade.trim() || undefined,
        city: editCity.trim() || null,
        state: editState.trim() || null,
        country: editCountry.trim() || null,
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
            Manage business profiles scoped to{" "}
            <span className="font-medium">{activeTenant?.name}</span>.
          </p>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700"
          >
            {error}
          </div>
        )}

        <form
          onSubmit={handleCreate}
          className="bg-white border border-slate-200 rounded-xl p-5 grid grid-cols-1 md:grid-cols-4 gap-3 items-end"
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
              placeholder="Enter business name"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="md:col-span-4">
            <label htmlFor="biz-description" className="block text-xs font-medium text-slate-700">
              Business Description
            </label>
            <textarea
              id="biz-description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={4000}
              rows={2}
              placeholder="Describe what the business offers and what makes it distinct"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="biz-trade" className="block text-xs font-medium text-slate-700">
              Industry / Category
            </label>
            <select
              id="biz-trade"
              required
              value={tradeCategory}
              onChange={(e) => setTradeCategory(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Select industry...</option>
              {INDUSTRY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
          {tradeCategory === "custom" ? (
            <div>
              <label htmlFor="biz-custom-trade" className="block text-xs font-medium text-slate-700">
                Custom Industry
              </label>
              <input
                id="biz-custom-trade"
                required
                value={customTrade}
                onChange={(e) => setCustomTrade(e.target.value)}
                placeholder="Enter industry or category"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          ) : (
            <div>
              <label htmlFor="biz-website" className="block text-xs font-medium text-slate-700">
                Website URL
              </label>
              <input
                id="biz-website"
                type="url"
                value={websiteUrl}
                onChange={(e) => setWebsiteUrl(e.target.value)}
                placeholder="https://your-business-domain"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          )}

          {tradeCategory === "custom" && (
            <div>
              <label htmlFor="biz-website-custom" className="block text-xs font-medium text-slate-700">
                Website URL
              </label>
              <input
                id="biz-website-custom"
                type="url"
                value={websiteUrl}
                onChange={(e) => setWebsiteUrl(e.target.value)}
                placeholder="https://your-business-domain"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          )}

          <div>
            <label htmlFor="biz-country" className="block text-xs font-medium text-slate-700">
              Country
            </label>
            <input
              id="biz-country"
              value={country}
              onChange={(e) => setCountry(e.target.value)}
              placeholder="Enter country"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="biz-state" className="block text-xs font-medium text-slate-700">
              State / Province
            </label>
            <input
              id="biz-state"
              value={stateCode}
              onChange={(e) => setStateCode(e.target.value)}
              placeholder="Enter state or province"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="biz-city" className="block text-xs font-medium text-slate-700">
              City
            </label>
            <input
              id="biz-city"
              value={city}
              onChange={(e) => setCity(e.target.value)}
              placeholder="Enter city"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="biz-audience" className="block text-xs font-medium text-slate-700">
              Target Audience
            </label>
            <input
              id="biz-audience"
              value={targetAudience}
              onChange={(e) => setTargetAudience(e.target.value)}
              placeholder="Describe the intended audience"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="biz-products" className="block text-xs font-medium text-slate-700">
              Products (comma-separated)
            </label>
            <input
              id="biz-products"
              value={productsText}
              onChange={(e) => setProductsText(e.target.value)}
              placeholder="Enter products offered"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="biz-services" className="block text-xs font-medium text-slate-700">
              Services (comma-separated)
            </label>
            <input
              id="biz-services"
              value={servicesText}
              onChange={(e) => setServicesText(e.target.value)}
              placeholder="Enter services provided"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="biz-branches" className="block text-xs font-medium text-slate-700">
              Branches (comma-separated)
            </label>
            <input
              id="biz-branches"
              value={branchesText}
              onChange={(e) => setBranchesText(e.target.value)}
              placeholder="Enter branch locations"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="biz-areas" className="block text-xs font-medium text-slate-700">
              Service Areas (comma-separated)
            </label>
            <input
              id="biz-areas"
              value={serviceAreasText}
              onChange={(e) => setServiceAreasText(e.target.value)}
              placeholder="Enter service areas"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="md:col-span-4 flex justify-end">
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {submitting ? "Adding..." : "Add Business"}
            </button>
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
                  <th className="px-4 py-3">Industry</th>
                  <th className="px-4 py-3">Location</th>
                  <th className="px-4 py-3">Website</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {businesses.map((biz) => (
                  <tr key={biz.id}>
                    <td className="px-4 py-3 font-medium text-slate-900">
                      {biz.name}
                      {biz.profile_version ? (
                        <span className="ml-2 text-[10px] text-slate-400">
                          v{biz.profile_version}
                        </span>
                      ) : null}
                    </td>
                    <td className="px-4 py-3 uppercase text-xs text-slate-600">
                      {editingId === biz.id ? (
                        <input
                          value={editTrade}
                          onChange={(e) => setEditTrade(e.target.value)}
                          className="rounded border border-slate-300 px-2 py-1 text-xs w-28"
                        />
                      ) : (
                        biz.trade_category
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {editingId === biz.id ? (
                        <div className="flex gap-1">
                          <input
                            value={editCity}
                            onChange={(e) => setEditCity(e.target.value)}
                            placeholder="City"
                            className="rounded border border-slate-300 px-2 py-1 text-xs w-24"
                          />
                          <input
                            value={editState}
                            onChange={(e) => setEditState(e.target.value)}
                            placeholder="State"
                            className="rounded border border-slate-300 px-2 py-1 text-xs w-24"
                          />
                          <input
                            value={editCountry}
                            onChange={(e) => setEditCountry(e.target.value)}
                            placeholder="Country"
                            className="rounded border border-slate-300 px-2 py-1 text-xs w-24"
                          />
                        </div>
                      ) : (
                        [biz.city, biz.state, biz.country].filter(Boolean).join(", ") || "Missing location"
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {editingId === biz.id ? (
                        <div className="space-y-1">
                          <input
                            value={editWebsite}
                            onChange={(e) => setEditWebsite(e.target.value)}
                            className="rounded border border-slate-300 px-2 py-1 text-xs w-full"
                            aria-label="Website URL"
                          />
                          <textarea
                            value={editDescription}
                            onChange={(e) => setEditDescription(e.target.value)}
                            maxLength={4000}
                            rows={2}
                            className="rounded border border-slate-300 px-2 py-1 text-xs w-full"
                            aria-label="Business description"
                            placeholder="Business description"
                          />
                        </div>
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
                            setEditTrade(biz.trade_category);
                            setEditCity(biz.city || "");
                            setEditState(biz.state || "");
                            setEditCountry(biz.country || "");
                            setEditDescription(biz.description || "");
                          }}
                          className="text-xs font-medium text-slate-700 underline"
                        >
                          Edit Profile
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
