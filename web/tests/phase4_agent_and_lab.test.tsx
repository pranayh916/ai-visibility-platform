import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import React from "react";
import AgentAccessPage from "../app/agent-access/page";
import TestLabPage from "../app/test-lab/page";

const mockUseAuth = vi.fn();

vi.mock("@/lib/AuthContext", () => ({
  useAuth: () => mockUseAuth(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/agent-access",
  useRouter: () => ({ push: vi.fn() }),
  useParams: () => ({}),
}));

describe("Phase 4 Agent Read Layer & Test Lab UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders Agent Read Layer credentials and hides create form for viewer", async () => {
    mockUseAuth.mockReturnValue({
      user: { id: "u1", email: "viewer@test.com", full_name: "Viewer" },
      tenants: [{ id: "t1", name: "Acme", slug: "acme", role: "viewer" }],
      activeTenant: { id: "t1", name: "Acme", slug: "acme", role: "viewer" },
      loading: false,
      switchTenant: vi.fn(),
      logout: vi.fn(),
    });

    vi.spyOn(global, "fetch").mockImplementation((url) => {
      const u = String(url);
      if (u.includes("/api/businesses")) {
        return Promise.resolve(new Response(JSON.stringify([{ id: "b1", name: "Acme Plumbing", trade_category: "plumbing", status: "active" }]), { status: 200 }));
      }
      if (u.includes("/v1/agent-credentials")) {
        return Promise.resolve(new Response(JSON.stringify([{ id: "c1", tenant_id: "t1", business_id: "b1", name: "Support Bot", key_prefix: "avp_ag_1234", scopes: ["agent:read"], rate_limit_per_minute: 60, status: "active", expires_at: null, revoked_at: null, last_used_at: null, created_at: "2026-12-10T10:00:00Z" }]), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    render(<AgentAccessPage />);
    await waitFor(() => expect(screen.getByText("Support Bot")).toBeInTheDocument());
    expect(screen.queryByText("Create Agent Key")).not.toBeInTheDocument();
  });

  it("renders Test Lab suites and historical runs for owner", async () => {
    mockUseAuth.mockReturnValue({
      user: { id: "u1", email: "owner@test.com", full_name: "Owner" },
      tenants: [{ id: "t1", name: "Acme", slug: "acme", role: "owner" }],
      activeTenant: { id: "t1", name: "Acme", slug: "acme", role: "owner" },
      loading: false,
      switchTenant: vi.fn(),
      logout: vi.fn(),
    });

    vi.spyOn(global, "fetch").mockImplementation((url) => {
      const u = String(url);
      if (u.includes("/api/businesses")) {
        return Promise.resolve(new Response(JSON.stringify([{ id: "b1", name: "Acme Plumbing", trade_category: "plumbing", status: "active" }]), { status: 200 }));
      }
      if (u.includes("/test-lab/configs")) {
        return Promise.resolve(new Response(JSON.stringify([{ id: "cfg1", tenant_id: "t1", business_id: "b1", name: "Phone Accuracy Suite", description: null, fact_categories: ["contact"], questions: [{ id: "q1", question_text: "Phone?", expected_fact_keys: ["primary_phone"] }], provider: "mock", model_name: null, execution_mode: "mock", max_questions: 20, created_at: "2026-12-10T10:00:00Z" }]), { status: 200 }));
      }
      if (u.includes("/test-lab/runs")) {
        return Promise.resolve(new Response(JSON.stringify([{ id: "run1", tenant_id: "t1", business_id: "b1", config_id: "cfg1", status: "completed", provider: "mock", model_name: null, execution_mode: "mock", total_questions: 1, completed_questions: 1, failed_questions: 0, overall_accuracy_score: 1.0, fact_coverage_score: 1.0, total_cost_minor: 0, cost_basis: "mock", error_summary: null, started_at: null, completed_at: null, created_at: "2026-12-10T10:00:00Z" }]), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    render(<TestLabPage />);
    await waitFor(() => expect(screen.getByText("Phone Accuracy Suite")).toBeInTheDocument());
    expect(screen.getByText("View Results")).toBeInTheDocument();
  });
});
