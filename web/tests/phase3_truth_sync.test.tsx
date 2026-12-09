import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import TruthSourcesPage from "@/app/businesses/[id]/truth-sources/page";
import DriftDetailPage from "@/app/drifts/[id]/page";
import { AuthProvider } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/reconciliation",
  useParams: () => ({ id: "biz-1" }),
  useRouter: () => ({ push: vi.fn() }),
}));

const OWNER_ME = {
  user: { id: "u1", email: "owner@example.com", full_name: "Owner", auth_mode: "local_dev_adapter" },
  tenants: [
    { id: "t1", slug: "hq", name: "HQ", status: "active", role: "owner", created_at: "2026-12-09T00:00:00Z" },
  ],
};

const VIEWER_ME = {
  ...OWNER_ME,
  tenants: [{ ...OWNER_ME.tenants[0], role: "viewer" }],
};

describe("Phase 3 Truth Sync & Drift Detection UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders Truth Sources and hides register button for viewer role", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue(VIEWER_ME);
    vi.spyOn(apiClient, "listTruthSources").mockResolvedValue([
      {
        id: "src-1",
        tenant_id: "t1",
        business_id: "biz-1",
        source_type: "official_website",
        source_name: "Official Dayton HVAC Site",
        source_url: "https://daytonhvac.example",
        source_ownership: "business_owned",
        trust_classification: "primary",
        authority_scopes: ["contact"],
        monitoring_frequency_hours: 24,
        is_enabled: true,
        status: "active",
        http_etag: '"v1"',
        http_last_modified: null,
        last_content_hash: "abc123",
        last_checked_at: "2026-12-09T00:00:00Z",
        last_successful_check_at: "2026-12-09T00:00:00Z",
        last_error: null,
        created_at: "2026-12-09T00:00:00Z",
      },
    ]);

    render(
      <AuthProvider>
        <TruthSourcesPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Official Dayton HVAC Site")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /register source/i })).not.toBeInTheDocument();
  });

  it("renders Drift Detail with explainable score and triggers Propose Phase 2 Verified Fix", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue(OWNER_ME);
    vi.spyOn(apiClient, "getDriftDetail").mockResolvedValue({
      drift: {
        id: "drift-1",
        business_id: "biz-1",
        fact_id: "fact-1",
        observation_id: "obs-1",
        fact_key: "primary_phone",
        previous_value: "(937) 555-0100",
        newly_observed_value: "(937) 555-0199",
        source_references: [],
        drift_category: "value_drift",
        severity: "critical",
        confidence: 0.9,
        status: "detected",
        recommended_action: "Confirm phone change",
        ai_explanation: "Phone changed on official site",
        first_detected_at: "2026-12-09T00:00:00Z",
        last_detected_at: "2026-12-09T00:00:00Z",
      },
      score: {
        total_score: 85,
        computed_severity: "critical",
        factors: { customer_facing_impact: 25, fact_importance: 20 },
        formula_version: "drift-score-v1",
      },
      reconciliations: [],
    });
    const proposeSpy = vi.spyOn(apiClient, "proposeFixFromDrift").mockResolvedValue({
      id: "rec-1",
      business_id: "biz-1",
      drift_id: "drift-1",
      fact_change_id: "chg-1",
      decision: "change_proposed",
      reviewer_user_id: "u1",
      notes: "Confirmed new phone",
      created_at: "2026-12-09T00:01:00Z",
    });

    render(
      <AuthProvider>
        <DriftDetailPage />
      </AuthProvider>
    );

    const btn = await screen.findByRole("button", { name: /propose phase 2 verified fix/i });
    expect(screen.getByText(/Explainable Priority Score: 85\/100/i)).toBeInTheDocument();
    fireEvent.click(btn);

    await waitFor(() => {
      expect(proposeSpy).toHaveBeenCalled();
    });
  });
});
