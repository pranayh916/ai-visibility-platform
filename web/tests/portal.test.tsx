import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import LoginPage from "@/app/login/page";
import OverviewPage from "@/app/page";
import { AuthProvider } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ push: vi.fn() }),
}));

describe("Phase 0 Portal Foundation", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders OIDC login button and handles auth error state", async () => {
    vi.spyOn(apiClient, "getMe").mockRejectedValue(new Error("unauthenticated"));
    vi.spyOn(apiClient, "getLoginUrl").mockRejectedValue(new Error("OIDC provider unavailable"));

    render(
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    );

    const btn = screen.getByRole("button", { name: /sign in with oidc/i });
    fireEvent.click(btn);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("OIDC provider unavailable");
    });
  });

  it("switches active tenant and reloads real business & integration counts", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue({
      user: {
        id: "u1",
        email: "owner@example.com",
        full_name: "Test Owner",
        auth_mode: "local_dev_adapter",
      },
      tenants: [
        { id: "t1", slug: "tenant-a", name: "Tenant Alpha", status: "active", role: "owner", created_at: "2026-12-08T00:00:00Z" },
        { id: "t2", slug: "tenant-b", name: "Tenant Beta", status: "active", role: "admin", created_at: "2026-12-08T00:00:00Z" },
      ],
    });
    const listBiz = vi.spyOn(apiClient, "listBusinesses").mockImplementation(async (tid) =>
      tid === "t1"
        ? [
            {
              id: "b1",
              tenant_id: "t1",
              name: "Dayton HVAC",
              trade_category: "hvac",
              primary_website_url: "https://example.com",
              city: "Dayton",
              state: "OH",
              status: "active",
              created_at: "2026-12-08T00:00:00Z",
              updated_at: "2026-12-08T00:00:00Z",
            },
          ]
        : []
    );
    vi.spyOn(apiClient, "getIntegrationsStatus").mockResolvedValue({
      items: [
        { name: "PostgreSQL", configured: true, status: "connected", detail: "OK" },
        { name: "OpenAI", configured: false, status: "not_configured", detail: "Missing key" },
      ],
    });

    render(
      <AuthProvider>
        <OverviewPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Welcome, Test Owner/i)).toBeInTheDocument();
      expect(screen.getByText("1")).toBeInTheDocument();
    });

    const switcher = screen.getByLabelText("Active tenant");
    fireEvent.change(switcher, { target: { value: "t2" } });

    await waitFor(() => {
      expect(listBiz).toHaveBeenCalledWith("t2");
      expect(screen.getByText("0")).toBeInTheDocument();
    });
  });
});
