"use client";

import React, { useState } from "react";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";

export default function SettingsPage() {
  const { user, activeTenant, refreshAuth } = useAuth();
  const [newTenantName, setNewTenantName] = useState("");
  const [creating, setCreating] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleCreateTenant = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTenantName.trim()) return;
    setCreating(true);
    setError(null);
    setMessage(null);
    try {
      const created = await apiClient.createTenant(newTenantName.trim());
      setNewTenantName("");
      await refreshAuth();
      setMessage(`Created tenant "${created.name}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create tenant.");
    } finally {
      setCreating(false);
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6 max-w-2xl">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Settings</h1>
          <p className="mt-1 text-sm text-slate-600">
            Account profile, tenant workspace details, and security configuration. API secrets are
            never exposed to the browser.
          </p>
        </div>

        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-2">
          <h2 className="text-sm font-semibold text-slate-900">User Profile</h2>
          <div className="text-sm text-slate-700">Name: {user?.full_name}</div>
          <div className="text-sm text-slate-700">Email: {user?.email}</div>
          <div className="text-xs text-slate-500">Auth mode: {user?.auth_mode}</div>
        </section>

        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-2">
          <h2 className="text-sm font-semibold text-slate-900">Active Tenant</h2>
          <div className="text-sm text-slate-700">Name: {activeTenant?.name}</div>
          <div className="text-sm text-slate-700">Slug: {activeTenant?.slug}</div>
          <div className="text-sm text-slate-700">Your Role: {activeTenant?.role}</div>
        </section>

        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
          <h2 className="text-sm font-semibold text-slate-900">Create Additional Tenant</h2>
          {message && <div className="text-xs text-emerald-700">{message}</div>}
          {error && <div className="text-xs text-red-700">{error}</div>}
          <form onSubmit={handleCreateTenant} className="flex gap-2">
            <input
              value={newTenantName}
              onChange={(e) => setNewTenantName(e.target.value)}
              placeholder="New tenant workspace name"
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={creating}
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {creating ? "Creating..." : "Create"}
            </button>
          </form>
        </section>
      </div>
    </DashboardShell>
  );
}
