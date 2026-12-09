import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { InsightsPage } from "./index";

function renderWithQuery(ui: ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>,
  );
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function getRequestUrl(input: RequestInfo | URL): string {
  if (typeof input === "string") return input;
  if (input instanceof URL) return input.toString();
  return input.url;
}

describe("Insights & 14-Day Silent Follow-Ups Page (PH-17 / FR-011)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.history.pushState({}, "", "/insights");
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("test_FR011_AC1_shows_status_counts_and_rates_when_five_or_more_apps", async () => {
    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/insights") && method === "GET") {
        return jsonResponse(
          {
            total_applications: 6,
            min_threshold_met: true,
            by_status: {
              Applied: 2,
              UnderReview: 1,
              Interview: 2,
              Rejected: 1,
            },
            response_rate_pct: 66.67,
            silent_applications: [
              {
                id: "0193a5b0-0000-7000-8000-000000000601",
                company: "PhonePe",
                role_title: "Senior Backend Engineer",
                applied_at: "2026-11-18T10:00:00Z",
                last_status_change_at: "2026-11-18T10:00:00Z",
                days_since_update: 21,
              },
            ],
          },
          200,
        );
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<InsightsPage />);

    // Overall response rate (66.67% or 66.7%)
    expect(await screen.findByText(/66\.67%|66\.7%/)).toBeInTheDocument();

    // Threshold met -> empty state notice must not appear
    expect(
      screen.queryByText(
        /Track at least 5 applications to see response trends here\./i,
      ),
    ).toBeNull();

    // Status breakdown labels and counts
    expect(screen.getAllByText(/Applied/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/^Applied$/)).toBeInTheDocument();
    expect(screen.getByText(/^UnderReview$/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Interview/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/Rejected/i).length).toBeGreaterThanOrEqual(1);

    // Interview (2/6 = 33.33% / 33.3%) and rejection (1/6 = 16.67% / 16.7%) percentages
    expect(screen.getByText(/33\.33%|33\.3%|33%/)).toBeInTheDocument();
    expect(screen.getByText(/16\.67%|16\.7%|17%/)).toBeInTheDocument();

    // 14-day silent follow-up entry
    expect(screen.getByText(/PhonePe/)).toBeInTheDocument();
    expect(screen.getByText(/Senior Backend Engineer/)).toBeInTheDocument();
    expect(screen.getByText(/21 days silent/i)).toBeInTheDocument();
  });

  it("test_FR011_AC2_under_five_apps_shows_empty_state_but_lists_silent_apps", async () => {
    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/insights") && method === "GET") {
        return jsonResponse(
          {
            total_applications: 2,
            min_threshold_met: false,
            by_status: { Applied: 2 },
            response_rate_pct: 0,
            silent_applications: [
              {
                id: "0193a5b0-0000-7000-8000-000000000603",
                company: "Zepto",
                role_title: "Backend Engineer",
                applied_at: "2026-11-23T08:00:00Z",
                last_status_change_at: "2026-11-23T08:00:00Z",
                days_since_update: 16,
              },
            ],
          },
          200,
        );
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<InsightsPage />);

    expect(
      await screen.findByText(
        /Track at least 5 applications to see response trends here\./i,
      ),
    ).toBeInTheDocument();

    // 14-day silent list must still render even when < 5 tracked applications (FR-011.AC2)
    expect(screen.getByText(/Zepto/)).toBeInTheDocument();
    expect(screen.getByText(/Backend Engineer/)).toBeInTheDocument();
    expect(screen.getByText(/16 days silent/i)).toBeInTheDocument();
  });
});
