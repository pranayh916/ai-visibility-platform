import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import IntegrationsPage from "@/app/integrations/page";
import { apiClient } from "@/lib/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/integrations",
  useRouter: () => ({ push: vi.fn() }),
}));

const authMock = vi.hoisted(() => ({ tenant: { id: "tenant-1", name: "Tenant", role: "owner" } }));
vi.mock("@/lib/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "user-1", email: "owner@example.com", full_name: "Owner" },
    tenants: [authMock.tenant],
    activeTenant: authMock.tenant,
    loading: false,
    switchTenant: vi.fn(),
    logout: vi.fn(),
  }),
}));

const business = {
  id: "business-1",
  tenant_id: "tenant-1",
  name: "Example Bakery",
  trade_category: "bakery",
  primary_website_url: "https://bakery.example",
  city: "Pune",
  state: "Maharashtra",
  country: "India",
  branches: [],
  products: [],
  services: ["Custom Cakes"],
  target_audience: null,
  service_areas: [],
  profile_version: 1,
  status: "active",
  created_at: "2026-12-11T00:00:00Z",
  updated_at: "2026-12-11T00:00:00Z",
};

const connection = {
  id: "connection-1",
  tenant_id: "tenant-1",
  business_id: "business-1",
  kind: "gsc",
  status: "connected",
  auth_mode: "oauth",
  scopes: ["https://www.googleapis.com/auth/webmasters.readonly"],
  selected_property_uri: "https://bakery.example/",
  available_properties: [{ siteUrl: "https://bakery.example/", permissionLevel: "siteOwner" }],
  last_synced_at: null,
  sync_cursor: {},
  data_completeness: "complete",
  last_error: null,
};

function mockIntegrationsApi() {
  vi.spyOn(apiClient, "getIntegrationsStatus").mockResolvedValue({ items: [] });
  vi.spyOn(apiClient, "listBusinesses").mockResolvedValue([business]);
  vi.spyOn(apiClient, "listGscConnections").mockResolvedValue([connection]);
  vi.spyOn(apiClient, "listClassifications").mockResolvedValue([]);
  vi.spyOn(apiClient, "listAiClickImports").mockResolvedValue([]);
  vi.spyOn(apiClient, "getGscMetrics").mockResolvedValue({
    connection_id: connection.id,
    property_uri: connection.selected_property_uri,
    auth_mode: "oauth",
    source_label: "LIVE DATA",
    data_completeness: "complete",
    total_clicks: 10,
    total_impressions: 100,
    row_count: 1,
    rows: [
      {
        id: "metric-1",
        metric_date: "2026-12-10",
        query: "custom cake Pune",
        landing_page: "https://bakery.example/cakes",
        clicks: 10,
        impressions: 100,
        ctr: 0.1,
        position: 2,
        data_completeness: "complete",
      },
    ],
  });
}

describe("Google Search Console OAuth UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState({}, "", "/integrations");
  });

  it("shows callback success and connected property, then disconnects", async () => {
    window.history.replaceState({}, "", "/integrations?gsc_status=connected&business_id=business-1");
    mockIntegrationsApi();
    const disconnect = vi
      .spyOn(apiClient, "disconnectGsc")
      .mockResolvedValue({ ...connection, status: "disconnected", selected_property_uri: null });

    render(<IntegrationsPage />);

    expect(await screen.findByText(/authorization succeeded/i)).toBeInTheDocument();
    expect(screen.getByText("https://bakery.example/")).toBeInTheDocument();
    expect(screen.getByText("custom cake Pune")).toBeInTheDocument();
    expect(screen.getByText("10.0%")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Disconnect GSC" }));
    await waitFor(() => expect(disconnect).toHaveBeenCalledWith("tenant-1", "connection-1"));
    expect(await screen.findByText(/local credentials were removed/i)).toBeInTheDocument();
  });

  it("shows OAuth cancellation without pretending a connection succeeded", async () => {
    window.history.replaceState({}, "", "/integrations?gsc_status=cancelled&business_id=business-1");
    mockIntegrationsApi();
    vi.spyOn(apiClient, "listGscConnections").mockResolvedValue([]);

    render(<IntegrationsPage />);

    expect(await screen.findByText(/authorization was cancelled/i)).toBeInTheDocument();
    expect(screen.getByText(/NOT CONNECTED/i)).toBeInTheDocument();
  });
});
