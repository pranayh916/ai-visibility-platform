"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";

export default function LoginPage() {
  const router = useRouter();
  const { refreshAuth } = useAuth();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [authMode, setAuthMode] = useState<string | null>(null);

  const handleOidcLogin = async () => {
    setLoading(true);
    setError(null);
    try {
      const loginInfo = await apiClient.getLoginUrl();
      setAuthMode(loginInfo.auth_mode);
      if (loginInfo.auth_mode === "oidc") {
        window.location.href = loginInfo.authorization_url;
        return;
      }
      // Explicitly labeled local development auth adapter
      await apiClient.completeLocalCallback("dev-local-code");
      await refreshAuth();
      router.push("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 px-4">
      <div className="max-w-md w-full bg-white border border-slate-200 rounded-xl shadow-sm p-8">
        <h1 className="text-2xl font-semibold text-slate-900">AI Visibility Platform</h1>
        <p className="mt-2 text-sm text-slate-600">
          Sign in with your organization identity provider to manage businesses and audit readiness.
        </p>

        {error && (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
          >
            {error}
          </div>
        )}

        {authMode === "local_dev_adapter" && (
          <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
            Local development authentication adapter active (OIDC_ENABLED=false). Do not use in
            staging or production.
          </div>
        )}

        <button
          type="button"
          onClick={handleOidcLogin}
          disabled={loading}
          className="mt-6 w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {loading ? "Signing in..." : "Sign in with OIDC"}
        </button>
      </div>
    </div>
  );
}
