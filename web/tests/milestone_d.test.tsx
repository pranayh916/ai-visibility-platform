import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import TechnicalAuditPage from "@/app/technical/page";
import ShareOfAnswersPage from "@/app/share-of-answers/page";
import { AuthProvider } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/technical",
  useRouter: () => ({ push: vi.fn() }),
}));

describe("Milestone D Technical Audit & Share-of-Answers UI (P1-08 & P1-09)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders Technical Audit bot policies and open findings", async () => {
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
        primary_website_url: "https://example-hvac.com",
        city: "Dayton",
        state: "OH",
        status: "active",
        created_at: "2026-12-08T00:00:00Z",
        updated_at: "2026-12-08T00:00:00Z",
      },
    ]);
    vi.spyOn(apiClient, "listTechnicalAudits").mockResolvedValue([
      {
        id: "ta1",
        business_id: "b1",
        website_url: "https://example-hvac.com",
        status: "completed",
        pages_scanned: 3,
        robots_present: true,
        robots_status_code: 200,
        bot_policies: { "Google-Extended": "blocked", Googlebot: "allowed" },
        sitemap_present: false,
        json_ld_types: ["LocalBusiness"],
        visible_qa_present: true,
        important_pages: [],
        summary_json: {},
        evidence_record_id: null,
        crawled_at: "2026-12-08T00:00:00Z",
        findings: [],
      },
    ]);
    vi.spyOn(apiClient, "getTechnicalAudit").mockResolvedValue({
      id: "ta1",
      business_id: "b1",
      website_url: "https://example-hvac.com",
      status: "completed",
      pages_scanned: 3,
      robots_present: true,
      robots_status_code: 200,
      bot_policies: { "Google-Extended": "blocked", Googlebot: "allowed" },
      sitemap_present: false,
      json_ld_types: ["LocalBusiness"],
      visible_qa_present: true,
      important_pages: [],
      summary_json: {},
      evidence_record_id: null,
      crawled_at: "2026-12-08T00:00:00Z",
      findings: [],
    });
    vi.spyOn(apiClient, "listFindings").mockResolvedValue([
      {
        id: "f1",
        technical_audit_id: "ta1",
        business_id: "b1",
        affected_url: "https://example-hvac.com/robots.txt",
        check_name: "robots_bot_google_extended",
        result_status: "warning",
        severity: "warning",
        state: "open",
        title: "Google-Extended is blocked in robots.txt",
        detail: "Separate from Googlebot.",
        evidence_excerpt: null,
        evidence_record_id: null,
        checked_at: "2026-12-08T00:00:00Z",
      },
    ]);

    render(
      <AuthProvider>
        <TechnicalAuditPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Google-Extended: blocked/i)).toBeInTheDocument();
      expect(screen.getByText(/Google-Extended is blocked in robots.txt/i)).toBeInTheDocument();
    });
  });

  it("renders Share-of-Answers with numerator, denominator, CI, and competitor comparison", async () => {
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
        primary_website_url: "https://example-hvac.com",
        city: "Dayton",
        state: "OH",
        status: "active",
        created_at: "2026-12-08T00:00:00Z",
        updated_at: "2026-12-08T00:00:00Z",
      },
    ]);
    vi.spyOn(apiClient, "listShareOfAnswers").mockResolvedValue([
      {
        id: "s1",
        business_id: "b1",
        audit_run_id: "a1",
        reporting_period: "2026-12",
        target_brand_name: "Dayton HVAC",
        total_observations: 20,
        eligible_observations: 20,
        unique_prompts: 20,
        repeated_runs: 1,
        exclusions_json: { failed: 0, not_configured: 0, budget_skipped: 0, skipped_empty: 0 },
        brand_mention_share: {
          numerator: 10,
          denominator: 20,
          unique_prompts: 20,
          share: 0.5,
          ci_low: 0.28,
          ci_high: 0.72,
          method: "clustered_prompt_se",
          insufficient_sample: false,
        },
        recommendation_share: {
          numerator: 4,
          denominator: 20,
          unique_prompts: 20,
          share: 0.2,
          ci_low: 0.05,
          ci_high: 0.35,
          method: "clustered_prompt_se",
          insufficient_sample: false,
        },
        competitor_shares: [
          {
            competitor_name: "Gem City Mechanical",
            numerator: 8,
            denominator: 20,
            unique_prompts: 20,
            share: 0.4,
            ci_low: 0.19,
            ci_high: 0.61,
            method: "clustered_prompt_se",
            insufficient_sample: false,
          },
        ],
        provider_breakdown: {},
        methodology: "Clustered SoA.",
        computed_at: "2026-12-08T00:00:00Z",
      },
    ]);

    render(
      <AuthProvider>
        <ShareOfAnswersPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/50.0% \(10\/20, 95% CI \[28.0%, 72.0%\]\)/i)).toBeInTheDocument();
      expect(screen.getByText(/Gem City Mechanical/i)).toBeInTheDocument();
    });
  });
});
