"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiClient, ApiError } from "@/lib/api";
import type { TenantSummary, User } from "@/types/api";

interface AuthContextValue {
  user: User | null;
  tenants: TenantSummary[];
  activeTenant: TenantSummary | null;
  loading: boolean;
  error: string | null;
  refreshAuth: () => Promise<void>;
  switchTenant: (tenantId: string) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const ACTIVE_TENANT_STORAGE_KEY = "avp_active_tenant_id";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [tenants, setTenants] = useState<TenantSummary[]>([]);
  const [activeTenantId, setActiveTenantId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refreshAuth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiClient.getMe();
      setUser(data.user);
      setTenants(data.tenants);
      const saved =
        typeof window !== "undefined" ? window.localStorage.getItem(ACTIVE_TENANT_STORAGE_KEY) : null;
      const matched = data.tenants.find((t) => t.id === saved) ?? data.tenants[0] ?? null;
      setActiveTenantId(matched?.id ?? null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setUser(null);
        setTenants([]);
        setActiveTenantId(null);
      } else {
        setError(err instanceof Error ? err.message : "Failed to load session.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshAuth();
  }, [refreshAuth]);

  const switchTenant = useCallback(
    (tenantId: string) => {
      if (tenants.some((t) => t.id === tenantId)) {
        setActiveTenantId(tenantId);
        if (typeof window !== "undefined") {
          window.localStorage.setItem(ACTIVE_TENANT_STORAGE_KEY, tenantId);
        }
      }
    },
    [tenants]
  );

  const logout = useCallback(async () => {
    await apiClient.logout();
    setUser(null);
    setTenants([]);
    setActiveTenantId(null);
    if (typeof window !== "undefined") {
      window.localStorage.removeItem(ACTIVE_TENANT_STORAGE_KEY);
    }
  }, []);

  const activeTenant = tenants.find((t) => t.id === activeTenantId) ?? null;

  return (
    <AuthContext.Provider
      value={{ user, tenants, activeTenant, loading, error, refreshAuth, switchTenant, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
