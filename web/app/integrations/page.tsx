"use client";

import React, { useEffect, useState } from "react";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { IntegrationStatusItem } from "@/types/api";

const STATUS_BADGE: Record<IntegrationStatusItem["status"], string> = {
  connected: "bg-emerald-100 text-emerald-800",
  configured_unverified: "bg-amber-100 text-amber-800",
  not_configured: "bg-slate-100 text-slate-700",
  unavailable: "bg-red-100 text-red-800",
};

export default function IntegrationsPage() {
  const { activeTenant } = useAuth();
  const [items, setItems] = useState<IntegrationStatusItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeTenant) return;
    setLoading(true);
    setError(null);
    apiClient
      .getIntegrationsStatus(activeTenant.id)
      .then((resp) => setItems(resp.items))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to fetch status."))
      .finally(() => setLoading(false));
  }, [activeTenant]);

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Integration Status</h1>
          <p className="mt-1 text-sm text-slate-600">
            Live verification status reported by the backend. Services are never shown as connected
            unless verified.
          </p>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="text-sm text-slate-500">Checking integrations...</div>
        ) : (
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
        )}
      </div>
    </DashboardShell>
  );
}
