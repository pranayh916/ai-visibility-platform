export interface User {
  id: string;
  email: string;
  full_name: string;
  auth_mode: "oidc" | "local_dev_adapter" | string;
}

export interface TenantSummary {
  id: string;
  slug: string;
  name: string;
  status: string;
  role: "owner" | "admin" | "member" | "viewer" | string;
  created_at: string;
}

export interface AuthMeResponse {
  user: User;
  tenants: TenantSummary[];
}

export interface AuthLoginResponse {
  authorization_url: string;
  state: string;
  auth_mode: "oidc" | "local_dev_adapter";
}

export interface Business {
  id: string;
  tenant_id: string;
  name: string;
  trade_category: string;
  primary_website_url: string | null;
  city: string | null;
  state: string | null;
  status: "active" | "archived" | string;
  created_at: string;
  updated_at: string;
}

export interface BusinessCreateInput {
  name: string;
  trade_category: string;
  primary_website_url?: string | null;
  city?: string | null;
  state?: string | null;
}

export interface BusinessUpdateInput {
  name?: string;
  trade_category?: string;
  primary_website_url?: string | null;
  city?: string | null;
  state?: string | null;
  status?: "active" | "archived";
}

export interface IntegrationStatusItem {
  name: string;
  configured: boolean;
  status: "connected" | "configured_unverified" | "not_configured" | "unavailable";
  detail: string;
}

export interface IntegrationsStatusResponse {
  items: IntegrationStatusItem[];
}
