"use client";

import React, { useCallback, useEffect, useState } from "react";
import { DashboardShell } from "@/components/DashboardShell";
import { useAuth } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";
import type { AgentAccessLogItem, AgentCredentialItem, Business } from "@/types/api";

export default function AgentAccessPage() {
  const { activeTenant } = useAuth();
  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [credentials, setCredentials] = useState<AgentCredentialItem[]>([]);
  const [logs, setLogs] = useState<AgentAccessLogItem[]>([]);
  const [name, setName] = useState("");
  const [businessId, setBusinessId] = useState("");
  const [rateLimit, setRateLimit] = useState(60);
  const [createdKey, setCreatedKey] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const canManage = activeTenant ? activeTenant.role !== "viewer" : false;

  const loadData = useCallback(async () => {
    if (!activeTenant) return;
    setLoading(true);
    setError(null);
    try {
      const [bizRows, credRows, logRows] = await Promise.all([
        apiClient.listBusinesses(activeTenant.id),
        apiClient.listAgentCredentials(activeTenant.id),
        apiClient.listAgentAccessLogs(activeTenant.id),
      ]);
      setBusinesses(bizRows);
      setCredentials(credRows);
      setLogs(logRows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Agent Read Layer data.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !canManage) return;
    if (name.trim().length < 2) {
      setError("Credential name must be at least 2 characters.");
      return;
    }
    setSubmitting(true);
    setError(null);
    setCreatedKey(null);
    try {
      const res = await apiClient.createAgentCredential(activeTenant.id, {
        name: name.trim(),
        business_id: businessId || null,
        rate_limit_per_minute: rateLimit,
        expires_in_days: 90,
      });
      setCreatedKey(res.plaintext_key);
      setName("");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create credential.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRevoke = async (credId: string) => {
    if (!activeTenant || !canManage) return;
    setError(null);
    try {
      await apiClient.revokeAgentCredential(activeTenant.id, credId);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revoke credential.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Controlled Agent Read Layer</h1>
          <p className="text-sm text-slate-600 mt-1">
            Issue revocable, tenant-scoped API keys for external AI agents to read only
            human-verified, non-expired business facts.
          </p>
        </div>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {createdKey && (
          <div className="rounded-xl border border-emerald-300 bg-emerald-50 p-4">
            <div className="text-sm font-semibold text-emerald-900">
              Agent API Key Created (copy now — shown once):
            </div>
            <code className="mt-2 block break-all rounded bg-white px-3 py-2 text-xs text-slate-900 border border-emerald-200">
              {createdKey}
            </code>
          </div>
        )}

        {canManage && (
          <form
            onSubmit={handleCreate}
            className="bg-white border border-slate-200 rounded-xl p-5 space-y-4"
          >
            <h2 className="text-base font-semibold text-slate-900">Create Agent Credential</h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Credential Name
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Support Assistant Agent"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  required
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Business Scope
                </label>
                <select
                  value={businessId}
                  onChange={(e) => setBusinessId(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="">All tenant businesses</option>
                  {businesses.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Rate Limit (req / min)
                </label>
                <input
                  type="number"
                  min={1}
                  max={6000}
                  value={rateLimit}
                  onChange={(e) => setRateLimit(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {submitting ? "Creating..." : "Create Agent Key"}
            </button>
          </form>
        )}

        <div className="bg-white border border-slate-200 rounded-xl p-5">
          <h2 className="text-base font-semibold text-slate-900 mb-3">Issued Agent Keys</h2>
          {loading ? (
            <div className="text-sm text-slate-500">Loading credentials...</div>
          ) : credentials.length === 0 ? (
            <div className="text-sm text-slate-500">No agent credentials issued yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
                    <th className="py-2 pr-4">Name</th>
                    <th className="py-2 pr-4">Prefix</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4">Rate Limit</th>
                    <th className="py-2 pr-4">Last Used</th>
                    <th className="py-2">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {credentials.map((c) => (
                    <tr key={c.id} className="border-b border-slate-100">
                      <td className="py-2.5 pr-4 font-medium text-slate-900">{c.name}</td>
                      <td className="py-2.5 pr-4 font-mono text-xs">{c.key_prefix}...</td>
                      <td className="py-2.5 pr-4">
                        <span
                          className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                            c.status === "active"
                              ? "bg-emerald-100 text-emerald-800"
                              : "bg-slate-200 text-slate-700"
                          }`}
                        >
                          {c.status}
                        </span>
                      </td>
                      <td className="py-2.5 pr-4">{c.rate_limit_per_minute}/min</td>
                      <td className="py-2.5 pr-4 text-xs text-slate-500">
                        {c.last_used_at ? new Date(c.last_used_at).toLocaleString() : "Never"}
                      </td>
                      <td className="py-2.5">
                        {canManage && c.status === "active" && (
                          <button
                            onClick={() => handleRevoke(c.id)}
                            className="text-xs font-medium text-red-600 hover:underline"
                          >
                            Revoke
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-5">
          <h2 className="text-base font-semibold text-slate-900 mb-3">Recent Agent Read Access Logs</h2>
          {logs.length === 0 ? (
            <div className="text-sm text-slate-500">No agent read requests recorded yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
                    <th className="py-2 pr-4">Timestamp</th>
                    <th className="py-2 pr-4">Endpoint</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4">Facts Returned</th>
                    <th className="py-2">Latency</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map((l) => (
                    <tr key={l.id} className="border-b border-slate-100">
                      <td className="py-2 pr-4 text-xs text-slate-500">
                        {new Date(l.created_at).toLocaleString()}
                      </td>
                      <td className="py-2 pr-4 font-mono text-xs">{l.endpoint}</td>
                      <td className="py-2 pr-4">{l.status_code}</td>
                      <td className="py-2 pr-4">{l.fact_count_returned}</td>
                      <td className="py-2">{l.latency_ms} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </DashboardShell>
  );
}
