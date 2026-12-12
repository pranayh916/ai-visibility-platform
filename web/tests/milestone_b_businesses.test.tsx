import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";
import BusinessesPage from "../app/businesses/page";

vi.mock("@/lib/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u1", email: "owner@test.com", full_name: "Owner" },
    tenants: [{ id: "t1", name: "Acme", slug: "acme", role: "owner" }],
    activeTenant: { id: "t1", name: "Acme", slug: "acme", role: "owner" },
    loading: false,
    switchTenant: vi.fn(),
    logout: vi.fn(),
  }),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/businesses",
  useRouter: () => ({ push: vi.fn() }),
}));

describe("Milestone B Dynamic Business Profile Form", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("does not default to HVAC, Dayton, or OH and supports custom industry + international locations", async () => {
    vi.spyOn(global, "fetch").mockImplementation((url, init) => {
      if (String(url).includes("/api/businesses") && (!init || !init.method || init.method === "GET")) {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            id: "b1",
            tenant_id: "t1",
            name: "Theobroma",
            trade_category: "bakery",
            primary_website_url: "https://theobroma.in",
            city: "Pune",
            state: "Maharashtra",
            country: "India",
            profile_version: 1,
            status: "active",
            created_at: "2026-12-10T10:00:00Z",
            updated_at: "2026-12-10T10:00:00Z",
          }),
          { status: 201 }
        )
      );
    });

    render(<BusinessesPage />);
    await waitFor(() => expect(screen.getByLabelText("Industry / Category")).toBeInTheDocument());

    const tradeSelect = screen.getByLabelText("Industry / Category") as HTMLSelectElement;
    const cityInput = screen.getByLabelText("City") as HTMLInputElement;
    const stateInput = screen.getByLabelText("State / Province") as HTMLInputElement;

    expect(tradeSelect.value).toBe("");
    expect(cityInput.value).toBe("");
    expect(stateInput.value).toBe("");

    fireEvent.change(tradeSelect, { target: { value: "custom" } });
    expect(screen.getByLabelText("Custom Industry")).toBeInTheDocument();
  });
});
