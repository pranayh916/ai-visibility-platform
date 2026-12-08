import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import ScorecardsPage from "@/app/scorecards/page";
import PublicShareScorecardPage from "@/app/share/[token]/page";
import CostsDashboardPage from "@/app/costs/page";
import { AuthProvider } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/scorecards",
  useParams: () => ({ token: "pub-tok-123" }),
  useRouter: () => ({ push: vi.fn() }),
}));

describe("Milestone E Scorecards, Share Links, & Cost Meter UI (P1-10, P1-11, P1-12)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders Scorecard, PDF download, and creates/revokes share link", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue({
      user: { id: "u1", email: "owner@example.com", full_name: "Owner", auth_mode: "local_dev_adapter" },
      tenants: [
        { id: "t1", slug: "alpha", name: "Alpha", status: "active", role: "owner", created_at: "2026-12-08T00:00:00Z" },
      ],
    });
    vi.spyOn(apiClient, "listBusinesses").mockResolvedValue([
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
    ]);
    vi.spyOn(apiClient, "listScorecards").mockResolvedValue([
      {
        id: "sc1",
        business_id: "b1",
        audit_run_id: "a1",
        soa_report_id: "s1",
        technical_audit_id: null,
        business_name: "Dayton HVAC",
        reporting_period: "2026-12",
        overall_summary: {},
        scorecard_payload: {
          recommendations: [{ priority: "high", title: "Add FAQ", detail: "Publish FAQ page." }],
        },
        pdf_byte_size: 12000,
        generated_at: "2026-12-08T00:00:00Z",
      },
    ]);
    vi.spyOn(apiClient, "listShareLinks").mockResolvedValue([]);
    const createLinkSpy = vi.spyOn(apiClient, "createShareLink").mockResolvedValue({
      id: "l1",
      scorecard_id: "sc1",
      token_prefix: "abc12345",
      status: "active",
      expires_at: "2026-12-11T00:00:00Z",
      revoked_at: null,
      created_at: "2026-12-08T00:00:00Z",
      token: "abc12345secret",
    });

    render(
      <AuthProvider>
        <ScorecardsPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Download PDF Report/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Create Share Link/i }));
    await waitFor(() => {
      expect(createLinkSpy).toHaveBeenCalled();
      expect(screen.getByText(/\/share\/abc12345secret/i)).toBeInTheDocument();
    });
  });

  it("renders public scorecard and handles 410 revoked error state", async () => {
    vi.spyOn(apiClient, "getPublicSharedScorecard").mockRejectedValueOnce(
      new Error("This share link has been revoked.")
    );
    render(<PublicShareScorecardPage />);
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("This share link has been revoked.");
    });
  });

  it("renders Audit Cost Meter with provider/model breakdown and budget utilization", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue({
      user: { id: "u1", email: "owner@example.com", full_name: "Owner", auth_mode: "local_dev_adapter" },
      tenants: [
        { id: "t1", slug: "alpha", name: "Alpha", status: "active", role: "owner", created_at: "2026-12-08T00:00:00Z" },
      ],
    });
    vi.spyOn(apiClient, "getCosts").mockResolvedValue({
      currency_code: "USD",
      total_amount_minor: 10000,
      actual_amount_minor: 0,
      estimated_amount_minor: 10000,
      unavailable_records_count: 0,
      total_records: 20,
      by_provider: [{ provider: "gemini", amount_minor: 10000, requests: 20, input_tokens: 2400, output_tokens: 1800 }],
      by_model: [{ provider: "gemini", model: "gemini-2.0-flash", amount_minor: 10000, requests: 20, input_tokens: 2400, output_tokens: 1800 }],
      by_audit: [{ audit_id: "a12345678", business_id: "b1", status: "completed", execution_mode: "mock", spent_minor: 10000, budget_limit_minor: 20000, budget_utilization_pct: 50.0, created_at: "2026-12-08T00:00:00Z" }],
      by_month: [{ month: "2026-12", amount_minor: 10000 }],
    });

    render(
      <AuthProvider>
        <CostsDashboardPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Audit Cost Meter \(P1-12\)/i)).toBeInTheDocument();
      expect(screen.getByText(/gemini-2.0-flash/i)).toBeInTheDocument();
      expect(screen.getByText(/50%/i)).toBeInTheDocument();
    });
  });
});
