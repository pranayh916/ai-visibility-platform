import type {
  AuthLoginResponse,
  AuthMeResponse,
  Business,
  BusinessCreateInput,
  BusinessUpdateInput,
  IntegrationsStatusResponse,
  TenantSummary,
} from "@/types/api";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit & { tenantId?: string } = {}
): Promise<T> {
  const { tenantId, headers, ...rest } = options;
  const reqHeaders: Record<string, string> = {
    "Content-Type": "application/json",
    ...(headers as Record<string, string> | undefined),
  };
  if (tenantId) {
    reqHeaders["X-Tenant-ID"] = tenantId;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: reqHeaders,
    credentials: "include",
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const apiClient = {
  getLoginUrl: () => request<AuthLoginResponse>("/api/auth/login"),
  completeLocalCallback: (code: string, devEmail?: string, devName?: string) => {
    const params = new URLSearchParams({ code });
    if (devEmail) params.set("dev_email", devEmail);
    if (devName) params.set("dev_name", devName);
    return request<AuthMeResponse>(`/api/auth/callback?${params.toString()}`);
  },
  getMe: () => request<AuthMeResponse>("/api/auth/me"),
  logout: () => request<void>("/api/auth/logout", { method: "POST" }),

  listTenants: () => request<TenantSummary[]>("/api/tenants"),
  createTenant: (name: string) =>
    request<TenantSummary>("/api/tenants", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),

  listBusinesses: (tenantId: string) =>
    request<Business[]>("/api/businesses", { tenantId }),
  createBusiness: (tenantId: string, data: BusinessCreateInput) =>
    request<Business>("/api/businesses", {
      method: "POST",
      tenantId,
      body: JSON.stringify(data),
    }),
  updateBusiness: (tenantId: string, businessId: string, data: BusinessUpdateInput) =>
    request<Business>(`/api/businesses/${businessId}`, {
      method: "PATCH",
      tenantId,
      body: JSON.stringify(data),
    }),

  getIntegrationsStatus: (tenantId: string) =>
    request<IntegrationsStatusResponse>("/api/integrations/status", { tenantId }),
};
