import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import BusinessFactVaultPage from "@/app/businesses/[id]/facts/page";
import BusinessEvidencePage from "@/app/businesses/[id]/evidence/page";
import BusinessVerifiedFixesPage from "@/app/businesses/[id]/changes/page";
import { AuthProvider } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/businesses/biz-theo/facts",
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

describe("Milestone D Dynamic Fact Vault UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders expanded industry-neutral fact categories and neutral value placeholder", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue(OWNER_ME);
    vi.spyOn(apiClient, "listBusinessFacts").mockResolvedValue([
      {
        id: "f-prod-1",
        tenant_id: "t1",
        business_id: "biz-theo",
        category: "products",
        fact_key: "signature_brownies",
        fact_value: "Overload Brownie, Dutch Truffle Cake",
        structured_value: null,
        location_id: null,
        verification_status: "verified",
        current_version: 1,
        expires_at: null,
        next_review_at: null,
        created_by_user_id: "u1",
        verified_by_user_id: "u1",
        verified_at: "2026-12-10T00:00:00Z",
        ai_generated: false,
        source_notes: null,
        created_at: "2026-12-10T00:00:00Z",
        updated_at: "2026-12-10T00:00:00Z",
      },
    ]);
    vi.spyOn(apiClient, "listBusinessEvidence").mockResolvedValue([]);

    render(
      <AuthProvider>
        <BusinessFactVaultPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("signature_brownies")).toBeInTheDocument();
      expect(screen.getByText("Overload Brownie, Dutch Truffle Cake")).toBeInTheDocument();
    });

    // Verify expanded dynamic categories exist in the select options
    expect(screen.getAllByRole("option", { name: "products" }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole("option", { name: "services" }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole("option", { name: "opening hours" }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole("option", { name: "credentials" }).length).toBeGreaterThanOrEqual(1);

    // Verify Dayton phone placeholder was removed
    expect(screen.getByPlaceholderText("Enter verified fact value")).toBeInTheDocument();
    expect(screen.queryByPlaceholderText("(937) 555-0142")).not.toBeInTheDocument();
  });

  it("uses industry-neutral placeholders on Evidence and Verified Fixes pages", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue(OWNER_ME);
    vi.spyOn(apiClient, "listBusinessEvidence").mockResolvedValue([]);
    vi.spyOn(apiClient, "listBusinessChanges").mockResolvedValue([]);
    vi.spyOn(apiClient, "listBusinessFacts").mockResolvedValue([
      {
        id: "f-prod-1",
        tenant_id: "t1",
        business_id: "biz-theo",
        category: "products",
        fact_key: "signature_brownies",
        fact_value: "Overload Brownie",
        structured_value: null,
        location_id: null,
        verification_status: "verified",
        current_version: 1,
        expires_at: null,
        next_review_at: null,
        created_by_user_id: "u1",
        verified_by_user_id: "u1",
        verified_at: "2026-12-10T00:00:00Z",
        ai_generated: false,
        source_notes: null,
        created_at: "2026-12-10T00:00:00Z",
        updated_at: "2026-12-10T00:00:00Z",
      },
    ]);
    vi.spyOn(apiClient, "listBusinessFindings").mockResolvedValue([]);

    const { unmount } = render(
      <AuthProvider>
        <BusinessEvidencePage />
      </AuthProvider>
    );
    await waitFor(() => {
      expect(
        screen.getByPlaceholderText("e.g. Official Website or Registration Document")
      ).toBeInTheDocument();
    });
    expect(screen.queryByPlaceholderText("Ohio HVAC License")).not.toBeInTheDocument();
    unmount();

    render(
      <AuthProvider>
        <BusinessVerifiedFixesPage />
      </AuthProvider>
    );
    await waitFor(() => {
      expect(screen.getByPlaceholderText("Reason supported by evidence")).toBeInTheDocument();
    });
    expect(screen.queryByPlaceholderText("Updated per official license")).not.toBeInTheDocument();
  });
});
