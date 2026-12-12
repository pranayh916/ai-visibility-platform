"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { Business, IntegrationStatusItem } from "@/types/api";

export default function OverviewPage() {
  const { user, activeTenant } = useAuth();
  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [integrations, setIntegrations] = useState<IntegrationStatusItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeTenant) return;
    let cancelled = false;
    setLoading(true);
    setError(null);

    Promise.all([
      apiClient.listBusinesses(activeTenant.id),
      apiClient.getIntegrationsStatus(activeTenant.id),
    ])
      .then(([bizList, intResp]) => {
        if (!cancelled) {
          setBusinesses(bizList);
          setIntegrations(intResp.items);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load workspace overview.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeTenant]);

  const configuredProviders = integrations.filter(
    (i) => ["OpenAI", "Google Gemini", "Perplexity"].includes(i.name) && i.configured
  ).length;
  const dbConnected = integrations.some((i) => i.name === "PostgreSQL" && i.status === "connected");

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">
            Welcome{user ? `, ${user.full_name}` : ""}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Active tenant:{" "}
            <span className="font-medium text-slate-900">
              {activeTenant?.name ?? "None selected"}
            </span>{" "}
            {activeTenant ? `(role: ${activeTenant.role})` : ""}
          </p>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="text-sm text-slate-500">Loading real-time workspace status...</div>
        ) : error ? (
          <div className="rounded-lg border border-slate-200 bg-white p-5 text-sm text-slate-600">
            Workspace status is unavailable until the API connection is restored.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="bg-white border border-slate-200 rounded-xl p-5">
              <div className="text-xs font-medium uppercase text-slate-500">Business Setup</div>
              <div className="mt-2 text-2xl font-semibold text-slate-900">{businesses.length}</div>
              <p className="mt-1 text-xs text-slate-600">
                {businesses.length > 0
                  ? "Businesses registered in this tenant."
                  : "No businesses configured yet."}
              </p>
              <Link href="/businesses" className="mt-3 inline-block text-xs font-medium text-slate-900 underline">
                Manage businesses
              </Link>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5">
              <div className="text-xs font-medium uppercase text-slate-500">AI Provider Config</div>
              <div className="mt-2 text-2xl font-semibold text-slate-900">
                {configuredProviders} / 3
              </div>
              <p className="mt-1 text-xs text-slate-600">
                OpenAI, Gemini, and Perplexity keys configured in environment.
              </p>
              <Link href="/integrations" className="mt-3 inline-block text-xs font-medium text-slate-900 underline">
                View integration status
              </Link>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5">
              <div className="text-xs font-medium uppercase text-slate-500">Audit Readiness</div>
              <div className="mt-2 text-lg font-semibold text-slate-900">
                {dbConnected && businesses.length > 0 && configuredProviders > 0
                  ? "Ready for CLI Pilot Audit"
                  : "Setup Incomplete"}
              </div>
              <p className="mt-1 text-xs text-slate-600">
                Requires connected database, at least one business, and configured AI provider key(s).
              </p>
            </div>
          </div>
        )}
      </div>
    </DashboardShell>
  );
}
