import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import TruthSourcesPage from "@/app/businesses/[id]/truth-sources/page";
import { AuthProvider } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/businesses/biz-theo/truth-sources",
  useParams: () => ({ id: "biz-theo" }),
  useRouter: () => ({ push: vi.fn() }),
}));

const OWNER_ME = {
  user: {
    id: "u1",
    email: "owner@theobroma.example",
    full_name: "Bakery Owner",
    auth_mode: "local_dev_adapter",
  },
  tenants: [
    {
      id: "t1",
      slug: "pune-bakery",
      name: "Pune Bakery Group",
      status: "active",
      role: "owner",
      created_at: "2026-12-09T00:00:00Z",
    },
  ],
};

describe("Milestone E Dynamic Truth Sync UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders industry-neutral URL placeholder and live truth sources", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue(OWNER_ME);
    vi.spyOn(apiClient, "listTruthSources").mockResolvedValue([
      {
        id: "ts-1",
        tenant_id: "t1",
        business_id: "biz-theo",
        source_type: "official_website",
        source_name: "Theobroma Pune Website",
        source_url: "https://theobroma.example",
        source_ownership: "business_owned",
        trust_classification: "primary",
        authority_scopes: ["identity", "products"],
        monitoring_frequency_hours: 12,
        is_enabled: true,
        status: "active",
        http_etag: '"v1"',
        http_last_modified: null,
        last_content_hash: "abc123",
        last_checked_at: "2026-12-10T10:00:00Z",
        last_successful_check_at: "2026-12-10T10:00:00Z",
        last_error: null,
        created_at: "2026-12-10T09:00:00Z",
      },
    ]);

    render(
      <AuthProvider>
        <TruthSourcesPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Theobroma Pune Website")).toBeInTheDocument();
      expect(screen.getByText("https://theobroma.example")).toBeInTheDocument();
    });
    expect(screen.getByPlaceholderText("https://your-business-domain")).toBeInTheDocument();
    expect(screen.queryByPlaceholderText("https://example.com")).not.toBeInTheDocument();
  });
});
