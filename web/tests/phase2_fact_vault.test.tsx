import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import BusinessFactVaultPage from "@/app/businesses/[id]/facts/page";
import VerificationCenterPage from "@/app/verification/page";
import BusinessVerifiedFixesPage from "@/app/businesses/[id]/changes/page";
import { AuthProvider } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/verification",
  useParams: () => ({ id: "biz-1" }),
  useRouter: () => ({ push: vi.fn() }),
}));

const OWNER_ME = {
  user: {
    id: "u1",
    email: "owner@example.com",
    full_name: "Owner User",
    auth_mode: "local_dev_adapter",
  },
  tenants: [
    {
      id: "t1",
      slug: "dayton-hq",
      name: "Dayton HQ",
      status: "active",
      role: "owner",
      created_at: "2026-12-09T00:00:00Z",
    },
  ],
};

const VIEWER_ME = {
  ...OWNER_ME,
  tenants: [{ ...OWNER_ME.tenants[0], role: "viewer" }],
};

describe("Phase 2 Fact Vault, Verification Center & Verified Fixes UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders Business Fact Vault, hides write controls for viewer, and shows facts", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue(VIEWER_ME);
    vi.spyOn(apiClient, "listBusinessFacts").mockResolvedValue([
      {
        id: "f1",
        tenant_id: "t1",
        business_id: "biz-1",
        category: "contact",
        fact_key: "primary_phone",
        fact_value: "(937) 555-0199",
        structured_value: null,
        location_id: null,
        verification_status: "verified",
        current_version: 2,
        expires_at: null,
        next_review_at: null,
        created_by_user_id: "u1",
        verified_by_user_id: "u1",
        verified_at: "2026-12-09T00:00:00Z",
        ai_generated: false,
        source_notes: null,
        created_at: "2026-12-09T00:00:00Z",
        updated_at: "2026-12-09T00:00:00Z",
      },
    ]);
    vi.spyOn(apiClient, "listBusinessEvidence").mockResolvedValue([]);

    render(
      <AuthProvider>
        <BusinessFactVaultPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("primary_phone")).toBeInTheDocument();
      expect(screen.getByText("(937) 555-0199")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /add fact/i })).not.toBeInTheDocument();
  });

  it("allows Owner in Verification Center to approve a pending fact review with reason", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue(OWNER_ME);
    vi.spyOn(apiClient, "listVerifications").mockResolvedValue([
      {
        id: "ver-1",
        tenant_id: "t1",
        business_id: "biz-1",
        fact_id: "fact-11111111",
        fact_version_number: 1,
        status: "pending",
        submitted_by_user_id: "u1",
        reviewer_user_id: null,
        decision_reason: null,
        ai_recommendation: "Matches license document",
        submitted_at: "2026-12-09T00:00:00Z",
        reviewed_at: null,
      },
    ]);
    const approveSpy = vi.spyOn(apiClient, "approveVerification").mockResolvedValue({
      id: "ver-1",
      tenant_id: "t1",
      business_id: "biz-1",
      fact_id: "fact-11111111",
      fact_version_number: 1,
      status: "approved",
      submitted_by_user_id: "u1",
      reviewer_user_id: "u1",
      decision_reason: "Verified against state license",
      ai_recommendation: "Matches license document",
      submitted_at: "2026-12-09T00:00:00Z",
      reviewed_at: "2026-12-09T00:01:00Z",
    });

    render(
      <AuthProvider>
        <VerificationCenterPage />
      </AuthProvider>
    );

    const input = await screen.findByLabelText(/reviewer reason for ver-1/i);
    fireEvent.change(input, { target: { value: "Verified against state license" } });
    fireEvent.click(screen.getByRole("button", { name: /^approve$/i }));

    await waitFor(() => {
      expect(approveSpy).toHaveBeenCalledWith("t1", "ver-1", "Verified against state license");
    });
  });

  it("renders Verified Fixes page with approve and apply actions for Owner", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue(OWNER_ME);
    vi.spyOn(apiClient, "listBusinessFacts").mockResolvedValue([]);
    vi.spyOn(apiClient, "listBusinessChanges").mockResolvedValue([
      {
        id: "chg-1",
        tenant_id: "t1",
        business_id: "biz-1",
        fact_id: "fact-22222222",
        related_finding_id: null,
        existing_value: "9am-5pm",
        proposed_value: "24/7 Emergency Service",
        proposed_structured_value: null,
        reason: "Updated hours on website",
        status: "approved",
        ai_suggested: false,
        created_by_user_id: "u1",
        reviewed_by_user_id: "u1",
        approval_reason: "Confirmed",
        rejection_reason: null,
        applied_version_number: null,
        created_at: "2026-12-09T00:00:00Z",
        reviewed_at: "2026-12-09T00:01:00Z",
        applied_at: null,
      },
    ]);
    const applySpy = vi.spyOn(apiClient, "applyFactChange").mockResolvedValue({
      id: "chg-1",
      tenant_id: "t1",
      business_id: "biz-1",
      fact_id: "fact-22222222",
      related_finding_id: null,
      existing_value: "9am-5pm",
      proposed_value: "24/7 Emergency Service",
      proposed_structured_value: null,
      reason: "Updated hours on website",
      status: "applied",
      ai_suggested: false,
      created_by_user_id: "u1",
      reviewed_by_user_id: "u1",
      approval_reason: "Confirmed",
      rejection_reason: null,
      applied_version_number: 2,
      created_at: "2026-12-09T00:00:00Z",
      reviewed_at: "2026-12-09T00:01:00Z",
      applied_at: "2026-12-09T00:02:00Z",
    });

    render(
      <AuthProvider>
        <BusinessVerifiedFixesPage />
      </AuthProvider>
    );

    const applyBtn = await screen.findByRole("button", { name: /apply approved fix/i });
    fireEvent.click(applyBtn);

    await waitFor(() => {
      expect(applySpy).toHaveBeenCalledWith("t1", "chg-1");
    });
  });
});
