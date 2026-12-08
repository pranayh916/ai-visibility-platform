import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import ClaimsExplorerPage from "@/app/claims/page";
import CalibrationPage from "@/app/calibration/page";
import { AuthProvider } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/claims",
  useRouter: () => ({ push: vi.fn() }),
}));

describe("Milestone C Claims & Calibration UI (P1-06 & P1-07)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders Claim Explorer, filters, displays source spans, and approves claim", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue({
      user: { id: "u1", email: "owner@example.com", full_name: "Owner", auth_mode: "local_dev_adapter" },
      tenants: [
        { id: "t1", slug: "alpha", name: "Alpha", status: "active", role: "owner", created_at: "2026-12-08T00:00:00Z" },
      ],
    });
    vi.spyOn(apiClient, "listClaims").mockResolvedValue([
      {
        id: "c1",
        business_id: "b1",
        audit_run_id: "a1",
        observation_id: "o1",
        provider: "gemini",
        model: "gemini-2.0-flash",
        extraction_model: "deterministic-re2-claim-v1",
        parser_version: "claim_v1",
        target_brand_mentioned: true,
        brand_role: "recommended_provider",
        competitor_mentions: ["Gem City Mechanical"],
        services_claimed: ["furnace repair"],
        commercial_claims: [],
        factual_claims: [],
        citations: [],
        source_spans: [{ field: "service", quote: "furnace repair", start: 12, end: 26 }],
        extraction_status: "succeeded",
        error_message: null,
        adjudication_status: "auto",
        adjudicated_at: null,
        created_at: "2026-12-08T00:00:00Z",
      },
    ]);
    const adjSpy = vi.spyOn(apiClient, "adjudicateClaim").mockResolvedValue({
      id: "c1",
      business_id: "b1",
      audit_run_id: "a1",
      observation_id: "o1",
      provider: "gemini",
      model: "gemini-2.0-flash",
      extraction_model: "deterministic-re2-claim-v1",
      parser_version: "claim_v1",
      target_brand_mentioned: true,
      brand_role: "recommended_provider",
      competitor_mentions: ["Gem City Mechanical"],
      services_claimed: ["furnace repair"],
      commercial_claims: [],
      factual_claims: [],
      citations: [],
      source_spans: [{ field: "service", quote: "furnace repair", start: 12, end: 26 }],
      extraction_status: "succeeded",
      error_message: null,
      adjudication_status: "reviewed",
      adjudicated_at: "2026-12-08T00:00:00Z",
      created_at: "2026-12-08T00:00:00Z",
    });

    render(
      <AuthProvider>
        <ClaimsExplorerPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/AI Claim Explorer \(P1-06\)/i)).toBeInTheDocument();
      expect(screen.getByText(/Gem City Mechanical/i)).toBeInTheDocument();
      expect(screen.getByText(/\[service\]/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Approve Claim/i }));
    await waitFor(() => expect(adjSpy).toHaveBeenCalled());
  });

  it("renders Calibration Set with provenance and agreement rates", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue({
      user: { id: "u2", email: "viewer@example.com", full_name: "Viewer", auth_mode: "local_dev_adapter" },
      tenants: [
        { id: "t1", slug: "alpha", name: "Alpha", status: "active", role: "viewer", created_at: "2026-12-08T00:00:00Z" },
      ],
    });
    vi.spyOn(apiClient, "listCalibrationDatasets").mockResolvedValue([
      {
        id: "d1",
        name: "Phase 1 API vs Consumer-Surface Calibration Sample",
        version: "v1",
        provenance: "synthetic_sample",
        independently_human_reviewed: false,
        methodology: "Compares API vs consumer.",
        limitations: "Synthetic sample.",
        created_at: "2026-12-08T00:00:00Z",
      },
    ]);
    vi.spyOn(apiClient, "getCalibrationEvaluation").mockResolvedValue({
      dataset: {
        id: "d1",
        name: "Phase 1 API vs Consumer-Surface Calibration Sample",
        version: "v1",
        provenance: "synthetic_sample",
        independently_human_reviewed: false,
        methodology: "Compares API vs consumer.",
        limitations: "Synthetic sample.",
        created_at: "2026-12-08T00:00:00Z",
      },
      sample_size: 6,
      mention_agreement_count: 5,
      mention_agreement_rate: 0.8333,
      role_agreement_count: 4,
      role_agreement_rate: 0.6667,
      per_provider: {},
      pairs: [],
    });

    render(
      <AuthProvider>
        <CalibrationPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/83.3%/i)).toBeInTheDocument();
      expect(screen.getByText(/Provenance: synthetic_sample/i)).toBeInTheDocument();
      expect(screen.getByText(/Not Independently Human-Reviewed/i)).toBeInTheDocument();
    });
    // Viewer cannot load sample dataset
    expect(screen.queryByRole("button", { name: /Load Sample Calibration Set/i })).not.toBeInTheDocument();
  });
});
