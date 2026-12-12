"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DashboardShell } from "@/components/DashboardShell";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import type { EvidenceRecordItem } from "@/types/api";

export default function BusinessEvidencePage() {
  const params = useParams<{ id: string }>();
  const businessId = params.id;
  const { activeTenant } = useAuth();
  const canWrite = activeTenant ? activeTenant.role !== "viewer" : false;
  const canVerify = activeTenant ? ["owner", "admin"].includes(activeTenant.role) : false;

  const [items, setItems] = useState<EvidenceRecordItem[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [evidenceType, setEvidenceType] = useState("official_website");
  const [sourceName, setSourceName] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadEvidence = useCallback(async () => {
    if (!activeTenant || !businessId) return;
    setLoading(true);
    setError(null);
    try {
      const rows = await apiClient.listBusinessEvidence(activeTenant.id, businessId, {
        search: search || undefined,
      });
      setItems(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evidence.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, businessId, search]);

  useEffect(() => {
    void loadEvidence();
  }, [loadEvidence]);

  const handleAddEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !sourceName.trim()) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      await apiClient.createBusinessEvidence(activeTenant.id, businessId, {
        evidence_type: evidenceType,
        source_name: sourceName.trim(),
        source_url: sourceUrl.trim() || null,
      });
      setSourceName("");
      setSourceUrl("");
      setNotice("Evidence added as unverified (requires human review).");
      await loadEvidence();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add evidence.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !activeTenant) return;
    setError(null);
    setNotice(null);
    try {
      const arrayBuf = await file.arrayBuffer();
      const bytes = new Uint8Array(arrayBuf);
      let binary = "";
      bytes.forEach((b) => {
        binary += String.fromCharCode(b);
      });
      const contentBase64 = btoa(binary);
      await apiClient.uploadBusinessEvidence(activeTenant.id, businessId, {
        filename: file.name,
        content_type: file.type || "application/octet-stream",
        content_base64: contentBase64,
        evidence_type: "uploaded_file",
        source_name: file.name,
      });
      setNotice(`Uploaded "${file.name}" securely as unverified evidence.`);
      await loadEvidence();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    }
  };

  const handleReview = async (evidenceId: string, decision: "verified" | "rejected") => {
    if (!activeTenant) return;
    setError(null);
    try {
      await apiClient.reviewEvidence(
        activeTenant.id,
        evidenceId,
        decision,
        decision === "verified" ? "Verified against primary source." : "Rejected during human review."
      );
      setNotice(`Evidence marked as ${decision}.`);
      await loadEvidence();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Review action failed.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Evidence Library</h1>
            <p className="mt-1 text-sm text-slate-600">
              Tenant-isolated supporting documents and URLs. Uploaded evidence always starts unverified.
            </p>
          </div>
          <Link
            href={`/businesses/${businessId}/facts`}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
          >
            Back to Fact Vault
          </Link>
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
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <form
              onSubmit={handleAddEvidence}
              className="lg:col-span-2 bg-white border border-slate-200 rounded-xl p-5 grid grid-cols-1 md:grid-cols-4 gap-3 items-end"
            >
              <div>
                <label htmlFor="ev-type" className="block text-xs font-medium text-slate-700">
                  Type
                </label>
                <select
                  id="ev-type"
                  value={evidenceType}
                  onChange={(e) => setEvidenceType(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                >
                  <option value="official_website">Official Website</option>
                  <option value="license_certification">License / Certification</option>
                  <option value="registration_document">Registration Document</option>
                  <option value="official_profile">Official Profile</option>
                  <option value="business_document">Business Document</option>
                </select>
              </div>
              <div>
                <label htmlFor="ev-name" className="block text-xs font-medium text-slate-700">
                  Source Name
                </label>
                <input
                  id="ev-name"
                  required
                  value={sourceName}
                  onChange={(e) => setSourceName(e.target.value)}
                  placeholder="e.g. Official Website or Registration Document"
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label htmlFor="ev-url" className="block text-xs font-medium text-slate-700">
                  Source URL
                </label>
                <input
                  id="ev-url"
                  type="url"
                  value={sourceUrl}
                  onChange={(e) => setSourceUrl(e.target.value)}
                  placeholder="https://your-business-domain/document"
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <button
                type="submit"
                disabled={submitting}
                className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
              >
                {submitting ? "Adding..." : "Add Source"}
              </button>
            </form>

            <div className="bg-white border border-slate-200 rounded-xl p-5 flex flex-col justify-between">
              <div>
                <div className="text-xs font-semibold text-slate-900">Upload Document / Image</div>
                <p className="text-xs text-slate-500 mt-1">PDF, PNG, JPEG, WebP, TXT, JSON (max 10 MB)</p>
              </div>
              <input
                aria-label="Upload evidence file"
                type="file"
                onChange={handleFileUpload}
                className="mt-3 text-xs text-slate-600"
              />
            </div>
          </div>
        )}

        <input
          aria-label="Search evidence"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search evidence by name or filename..."
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs w-72"
        />

        <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading evidence...</div>
          ) : items.length === 0 ? (
            <div className="p-6 text-sm text-slate-500">No evidence records yet.</div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Source</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">SHA-256</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Review</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {items.map((ev) => (
                  <tr key={ev.id}>
                    <td className="px-4 py-3 font-medium text-slate-900">
                      {ev.source_name || ev.original_filename || ev.source_ref}
                    </td>
                    <td className="px-4 py-3 text-slate-600">{ev.evidence_type}</td>
                    <td className="px-4 py-3 font-mono text-slate-500">
                      {ev.content_sha256.slice(0, 12)}...
                    </td>
                    <td className="px-4 py-3">
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                        {ev.verification_status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right space-x-2">
                      {canVerify && ev.verification_status === "unverified" && (
                        <>
                          <button
                            type="button"
                            onClick={() => handleReview(ev.id, "verified")}
                            className="text-emerald-700 underline"
                          >
                            Verify
                          </button>
                          <button
                            type="button"
                            onClick={() => handleReview(ev.id, "rejected")}
                            className="text-red-600 underline"
                          >
                            Reject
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
      </div>
    </DashboardShell>
  );
}
