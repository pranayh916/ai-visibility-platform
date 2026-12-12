import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import React from "react";
import ShareOfAnswersPage from "../app/share-of-answers/page";
import IntegrationsPage from "../app/integrations/page";

const AUTH_CONTEXT = {
  user: { id: "u1", email: "owner@test.com", full_name: "Owner" },
  tenants: [{ id: "t1", name: "Acme", slug: "acme", role: "owner" }],
  activeTenant: { id: "t1", name: "Acme", slug: "acme", role: "owner" },
  loading: false,
  switchTenant: vi.fn(),
  logout: vi.fn(),
};

vi.mock("@/lib/AuthContext", () => ({
  useAuth: () => AUTH_CONTEXT,
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/share-of-answers",
  useRouter: () => ({ push: vi.fn() }),
}));

describe("Milestone C Dynamic Share-of-Answers & Integrations UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("shows honest empty state when no live AI observations exist", async () => {
    vi.spyOn(global, "fetch").mockImplementation((url) => {
      const u = String(url);
      if (u.includes("/api/businesses")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([{ id: "b1", name: "Theobroma", trade_category: "bakery", status: "active" }]),
            { status: 200 }
          )
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    render(<ShareOfAnswersPage />);
    await waitFor(() =>
      expect(
        screen.getByText(
          "No live AI observations are available for this business and reporting period. Run a live audit to generate this report."
        )
      ).toBeInTheDocument()
    );
  });

  it("does not pre-fill HVAC queries or sample CSV in Integrations UI", async () => {
    vi.spyOn(global, "fetch").mockImplementation((url) => {
      const u = String(url);
      if (u.includes("/api/businesses")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([{ id: "b1", name: "Theobroma", trade_category: "bakery", status: "active" }]),
            { status: 200 }
          )
        );
      }
      if (u.includes("/api/integrations/status")) {
        return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    render(<IntegrationsPage />);
    await waitFor(() => expect(screen.getByText("Insert CSV Format Example")).toBeInTheDocument());
    expect(screen.queryByDisplayValue(/furnace/i)).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue(/hvac_questions/i)).not.toBeInTheDocument();
  });

  it("labels mock GSC rows and shows the selected business", async () => {
    vi.spyOn(global, "fetch").mockImplementation((url) => {
      const u = String(url);
      if (u.includes("/api/businesses")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([{ id: "b1", name: "Theobroma", trade_category: "bakery", status: "active" }]),
            { status: 200 }
          )
        );
      }
      if (u.includes("/api/integrations/status")) {
        return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }));
      }
      if (u.includes("/gsc/connections")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              {
                id: "g1",
                tenant_id: "t1",
                business_id: "b1",
                kind: "gsc",
                status: "mock_connected",
                auth_mode: "mock",
                scopes: [],
                selected_property_uri: "https://theobroma.example/",
                available_properties: [
                  { siteUrl: "https://theobroma.example/", permissionLevel: "synthetic_mock" },
                ],
                last_synced_at: "2026-12-11T00:00:00Z",
                sync_cursor: {},
                data_completeness: "complete",
                last_error: null,
              },
            ]),
            { status: 200 }
          )
        );
      }
      if (u.includes("/gsc/g1/metrics")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              connection_id: "g1",
              property_uri: "https://theobroma.example/",
              auth_mode: "mock",
              source_label: "MOCK DATA",
              data_completeness: "complete",
              total_clicks: 10,
              total_impressions: 100,
              row_count: 1,
              rows: [
                {
                  id: "m1",
                  metric_date: "2026-12-11",
                  query: "brownies in Pune",
                  landing_page: "https://theobroma.example/",
                  clicks: 10,
                  impressions: 100,
                  ctr: 0.1,
                  position: 2,
                  data_completeness: "complete",
                },
              ],
            }),
            { status: 200 }
          )
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    render(<IntegrationsPage />);

    await waitFor(() => expect(screen.getByText("MOCK DATA")).toBeInTheDocument());
    expect(screen.getByText("Theobroma")).toBeInTheDocument();
    expect(screen.getByText(/displayed rows are synthetic/i)).toBeInTheDocument();
    expect(screen.getByText("brownies in Pune")).toBeInTheDocument();
  });
});
