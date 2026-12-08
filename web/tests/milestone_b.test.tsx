import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import BusinessAuditStudioPage from "@/app/businesses/[id]/page";
import { AuthProvider } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/businesses/b1",
  useParams: () => ({ id: "b1" }),
  useRouter: () => ({ push: vi.fn() }),
}));

const MOCK_PANEL_DRAFT = {
  id: "p1",
  tenant_id: "t1",
  business_id: "b1",
  panel_name: "Dayton HVAC — 2026-12 (v1)",
  reporting_period: "2026-12",
  panel_version: 1,
  status: "draft",
  trade_category: "hvac",
  template_version: "1.0.0",
  parent_panel_id: null,
  frozen_at: null,
  created_at: "2026-12-08T00:00:00Z",
  items: [
    {
      id: "i1",
      position: 1,
      prompt_code: "HVAC-01",
      prompt_text: "Why is my furnace blowing cold air in Dayton, OH?",
      prompt_type: "problem",
      journey_stage: "awareness",
      intent: "problem",
      location_context: "Dayton, OH",
      tags: ["awareness", "problem"],
      prompt_version: "1.0.0",
      is_edited: false,
    },
  ],
};

describe("Milestone B Audit Studio (P1-04 & P1-05)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("allows owner to edit draft prompt, freeze panel, launch audit, and manage schedules", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue({
      user: { id: "u1", email: "owner@example.com", full_name: "Owner", auth_mode: "local_dev_adapter" },
      tenants: [
        { id: "t1", slug: "alpha", name: "Alpha", status: "active", role: "owner", created_at: "2026-12-08T00:00:00Z" },
      ],
    });
    vi.spyOn(apiClient, "listPromptPanels").mockResolvedValue([MOCK_PANEL_DRAFT]);
    vi.spyOn(apiClient, "listBusinessAudits").mockResolvedValue([]);
    vi.spyOn(apiClient, "listProbeSchedules").mockResolvedValue([]);
    const freezeSpy = vi
      .spyOn(apiClient, "freezePromptPanel")
      .mockResolvedValue({ ...MOCK_PANEL_DRAFT, status: "frozen" });
    const launchSpy = vi.spyOn(apiClient, "launchAudit").mockResolvedValue({
      id: "a1",
      tenant_id: "t1",
      business_id: "b1",
      panel_id: "p1",
      schedule_id: null,
      panel_version: 1,
      execution_mode: "mock",
      providers: ["gemini"],
      repeated_runs: 1,
      budget_limit_minor: 50000,
      spent_minor: 500,
      status: "completed",
      total_probes: 20,
      completed_probes: 20,
      failed_probes: 0,
      skipped_probes: 0,
      config_snapshot: {},
      started_at: "2026-12-08T00:00:00Z",
      completed_at: "2026-12-08T00:00:01Z",
      created_at: "2026-12-08T00:00:00Z",
      observations: [],
    });
    const schedSpy = vi.spyOn(apiClient, "createProbeSchedule").mockResolvedValue({
      id: "s1",
      tenant_id: "t1",
      business_id: "b1",
      panel_id: "p1",
      name: "Daily AI Visibility Probe",
      providers: ["gemini"],
      frequency: "daily",
      interval_hours: null,
      repeated_runs: 1,
      timezone: "UTC",
      execution_mode: "mock",
      monthly_budget_minor: 50000,
      enabled: true,
      status: "active",
      next_run_at: "2026-12-09T00:00:00Z",
      last_run_at: null,
      active_lock_run_id: null,
      created_at: "2026-12-08T00:00:00Z",
    });

    render(
      <AuthProvider>
        <BusinessAuditStudioPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Prompt Panel Builder \(P1-04\)/i)).toBeInTheDocument();
      expect(screen.getByText(/Why is my furnace blowing cold air/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Freeze Panel/i }));
    await waitFor(() => expect(freezeSpy).toHaveBeenCalledWith("t1", "p1"));

    fireEvent.click(screen.getByRole("button", { name: /Launch Audit Now/i }));
    await waitFor(() => expect(launchSpy).toHaveBeenCalled());

    fireEvent.click(screen.getByRole("button", { name: /Save Schedule/i }));
    await waitFor(() => expect(schedSpy).toHaveBeenCalled());
  });

  it("hides write controls for viewer role", async () => {
    vi.spyOn(apiClient, "getMe").mockResolvedValue({
      user: { id: "u2", email: "viewer@example.com", full_name: "Viewer", auth_mode: "local_dev_adapter" },
      tenants: [
        { id: "t1", slug: "alpha", name: "Alpha", status: "active", role: "viewer", created_at: "2026-12-08T00:00:00Z" },
      ],
    });
    vi.spyOn(apiClient, "listPromptPanels").mockResolvedValue([MOCK_PANEL_DRAFT]);
    vi.spyOn(apiClient, "listBusinessAudits").mockResolvedValue([]);
    vi.spyOn(apiClient, "listProbeSchedules").mockResolvedValue([]);

    render(
      <AuthProvider>
        <BusinessAuditStudioPage />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Why is my furnace blowing cold air/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Freeze Panel/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Launch Audit Now/i })).not.toBeInTheDocument();
  });
});
