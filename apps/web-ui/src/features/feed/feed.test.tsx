import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { formatInr, formatIstDateTime } from "../../shared/formatters";
import type { JobListing, JobSource } from "./api";
import { DailyFeedPage } from "./DailyFeedPage";
import { FeedWorkspace } from "./index";
import { JobSourcesPage } from "./JobSourcesPage";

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

const RUN_ID = "0193a5b0-0000-7000-8000-000000000900";
const SOURCE_ID_1 = "0193a5b0-0000-7000-8000-000000000101";
const SOURCE_ID_2 = "0193a5b0-0000-7000-8000-000000000102";
const JOB_ID_1 = "0193a5b0-0000-7000-8000-000000000201";
const JOB_ID_2 = "0193a5b0-0000-7000-8000-000000000202";
const JOB_ID_SKIPPED = "0193a5b0-0000-7000-8000-000000000203";
const JOB_ID_ARCHIVED = "0193a5b0-0000-7000-8000-000000000204";

const SAMPLE_JOBS: JobListing[] = [
  {
    id: JOB_ID_1,
    source_id: SOURCE_ID_1,
    title: "Senior Backend Engineer",
    company: "Razorpay",
    location_india: "Bengaluru",
    salary_inr_min: 2500000,
    salary_inr_max: 4000000,
    job_url: "https://boards.greenhouse.io/razorpay/jobs/12345",
    description_text: "Build high-throughput payment APIs in Python and Go.",
    status: "New" as const,
    first_seen_at: "2026-12-07T10:30:00Z",
    archived_at: null,
    age_days: 0,
  },
  {
    id: JOB_ID_2,
    source_id: SOURCE_ID_2,
    title: "Staff Platform Engineer",
    company: "Zerodha",
    location_india: "Remote (India)",
    salary_inr_min: 3500000,
    salary_inr_max: 5000000,
    job_url: "https://zerodha.com/careers/staff-platform",
    description_text: "Scale brokerage infrastructure.",
    status: "New" as const,
    first_seen_at: "2026-12-07T09:15:00Z",
    archived_at: null,
    age_days: 1,
  },
];

const SAMPLE_SKIPPED_JOB: JobListing = {
  id: JOB_ID_SKIPPED,
  source_id: SOURCE_ID_1,
  title: "Principal SRE",
  company: "Swiggy",
  location_india: "Bengaluru",
  salary_inr_min: 4200000,
  salary_inr_max: null,
  job_url: "https://careers.swiggy.com/sre",
  description_text: "Reliability engineering.",
  status: "Skipped" as const,
  first_seen_at: "2026-12-05T08:00:00Z",
  archived_at: null,
  age_days: 2,
};

const SAMPLE_ARCHIVED_JOB: JobListing = {
  id: JOB_ID_ARCHIVED,
  source_id: SOURCE_ID_2,
  title: "Lead Infrastructure Engineer",
  company: "CRED",
  location_india: "Bengaluru",
  salary_inr_min: null,
  salary_inr_max: null,
  job_url: "https://careers.cred.club/lead-infra",
  description_text: "Cloud infra leadership.",
  status: "Archived" as const,
  first_seen_at: "2026-11-20T08:00:00Z",
  archived_at: "2026-12-04T08:00:00Z",
  age_days: 17,
};

const SAMPLE_SOURCES: JobSource[] = [
  {
    id: SOURCE_ID_1,
    source_type: "greenhouse" as const,
    company_name: "Razorpay",
    source_url: "https://boards.greenhouse.io/razorpay",
    status: "Active" as const,
    consecutive_failures: 0,
    last_error: null,
    last_checked_at: "2026-12-07T10:30:00Z",
  },
  {
    id: SOURCE_ID_2,
    source_type: "career_page" as const,
    company_name: "BrokenCorp",
    source_url: "https://brokencorp.example.in/careers",
    status: "NeedsAttention" as const,
    consecutive_failures: 2,
    last_error: "HTTP 404 Not Found when fetching career page",
    last_checked_at: "2026-12-07T10:00:00Z",
  },
];

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function problemResponse(
  status: number,
  errorCode: string,
  title: string,
  detail: string,
): Response {
  return new Response(
    JSON.stringify({
      type: `https://jobgers.local/errors/${errorCode}`,
      title,
      status,
      detail,
      error_code: errorCode,
      correlation_id: "11111111-1111-4111-8111-111111111111",
    }),
    {
      status,
      headers: { "Content-Type": "application/problem+json" },
    },
  );
}

describe("Daily Job Feed & Job Sources UI (PH-12 / JRN-002)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.history.pushState({}, "", "/feed");
    if (typeof Element.prototype.hasPointerCapture !== "function") {
      Element.prototype.hasPointerCapture = () => false;
    }
    if (typeof Element.prototype.setPointerCapture !== "function") {
      Element.prototype.setPointerCapture = () => {};
    }
    if (typeof Element.prototype.releasePointerCapture !== "function") {
      Element.prototype.releasePointerCapture = () => {};
    }
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("test_FR003_AC1_manual_fetch_polls_progress_and_displays_deduped_listings", async () => {
    const user = userEvent.setup();
    let runPollCount = 0;
    let fetchTriggered = false;

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/v1/discovery/fetch") && method === "POST") {
        fetchTriggered = true;
        return jsonResponse({ run_id: RUN_ID }, 202);
      }

      if (url.includes(`/v1/discovery/runs/${RUN_ID}`) && method === "GET") {
        runPollCount += 1;
        if (runPollCount === 1) {
          return jsonResponse({
            run_id: RUN_ID,
            status: "running",
            new_unique_count: 1,
            sources: [
              {
                source_id: SOURCE_ID_1,
                company_name: "Razorpay",
                state: "running",
                found_count: 1,
                error: null,
              },
              {
                source_id: SOURCE_ID_2,
                company_name: "Zerodha",
                state: "pending",
                found_count: 0,
                error: null,
              },
            ],
            partial_errors: [],
          });
        }
        return jsonResponse({
          run_id: RUN_ID,
          status: "completed",
          new_unique_count: 2,
          sources: [
            {
              source_id: SOURCE_ID_1,
              company_name: "Razorpay",
              state: "completed",
              found_count: 1,
              error: null,
            },
            {
              source_id: SOURCE_ID_2,
              company_name: "Zerodha",
              state: "completed",
              found_count: 1,
              error: null,
            },
          ],
          partial_errors: [],
        });
      }

      if (url.includes("/v1/jobs") && method === "GET") {
        if (!fetchTriggered) {
          return jsonResponse({ items: [], next_cursor: null });
        }
        return jsonResponse({ items: SAMPLE_JOBS, next_cursor: null });
      }

      return jsonResponse({ items: [], next_cursor: null });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<DailyFeedPage />);

    const fetchButton = await screen.findByRole("button", {
      name: /fetch new jobs/i,
    });
    await user.click(fetchButton);

    await waitFor(
      () => {
        expect(screen.getByText("Senior Backend Engineer")).toBeInTheDocument();
      },
      { timeout: 6000 },
    );

    expect(
      fetchMock.mock.calls.some(([req]) =>
        String(req).includes("/v1/discovery/fetch"),
      ),
    ).toBe(true);
    expect(runPollCount).toBeGreaterThanOrEqual(2);

    expect(screen.getAllByText("Razorpay").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Bengaluru").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Remote (India)").length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText(new RegExp(formatInr(2500000).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        new RegExp(
          formatIstDateTime(SAMPLE_JOBS[0].first_seen_at).replace(
            /[.*+?^${}()|[\]\\]/g,
            "\\$&",
          ),
        ),
      ),
    ).toBeInTheDocument();

    const externalLink = screen.getByRole("link", {
      name: /view senior backend engineer posting/i,
    });
    expect(externalLink).toHaveAttribute("target", "_blank");
    expect(externalLink).toHaveAttribute(
      "rel",
      expect.stringContaining("noopener"),
    );
    expect(externalLink).toHaveAttribute(
      "rel",
      expect.stringContaining("noreferrer"),
    );
  });

  it("test_FR003_AC2_under_20_matches_shows_broaden_preferences_notice", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/v1/discovery/fetch") && method === "POST") {
        return jsonResponse({ run_id: RUN_ID }, 202);
      }
      if (url.includes(`/v1/discovery/runs/${RUN_ID}`) && method === "GET") {
        return jsonResponse({
          run_id: RUN_ID,
          status: "completed",
          new_unique_count: 2,
          sources: [
            {
              source_id: SOURCE_ID_1,
              company_name: "Razorpay",
              state: "completed",
              found_count: 2,
              error: null,
            },
          ],
          partial_errors: [],
        });
      }
      if (url.includes("/v1/jobs") && method === "GET") {
        return jsonResponse({ items: SAMPLE_JOBS, next_cursor: null });
      }
      return jsonResponse({ items: [], next_cursor: null });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<DailyFeedPage />);

    const fetchButton = await screen.findByRole("button", {
      name: /fetch new jobs/i,
    });
    await user.click(fetchButton);

    await waitFor(() => {
      expect(screen.getByText("Senior Backend Engineer")).toBeInTheDocument();
    });

    expect(
      screen.getByText(/broaden.*target.*titles|add more sources/i),
    ).toBeInTheDocument();
  });

  it("test_FR003_AC3_mid_fetch_failure_preserves_listings_and_shows_retry_banner", async () => {
    const user = userEvent.setup();
    let fetchCount = 0;

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/v1/discovery/fetch") && method === "POST") {
        fetchCount += 1;
        return jsonResponse({ run_id: RUN_ID }, 202);
      }
      if (url.includes(`/v1/discovery/runs/${RUN_ID}`) && method === "GET") {
        if (fetchCount === 1) {
          return jsonResponse({
            run_id: RUN_ID,
            status: "failed",
            new_unique_count: 1,
            sources: [
              {
                source_id: SOURCE_ID_1,
                company_name: "Razorpay",
                state: "completed",
                found_count: 1,
                error: null,
              },
              {
                source_id: SOURCE_ID_2,
                company_name: "BrokenCorp",
                state: "failed",
                found_count: 0,
                error: "Connection dropped mid-fetch",
              },
            ],
            partial_errors: ["BrokenCorp: Connection dropped mid-fetch"],
          });
        }
        return jsonResponse({
          run_id: RUN_ID,
          status: "completed",
          new_unique_count: 2,
          sources: [
            {
              source_id: SOURCE_ID_1,
              company_name: "Razorpay",
              state: "completed",
              found_count: 2,
              error: null,
            },
          ],
          partial_errors: [],
        });
      }
      if (url.includes("/v1/jobs") && method === "GET") {
        return jsonResponse({ items: [SAMPLE_JOBS[0]], next_cursor: null });
      }
      return jsonResponse({ items: [], next_cursor: null });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<DailyFeedPage />);

    const fetchButton = await screen.findByRole("button", {
      name: /fetch new jobs/i,
    });
    await user.click(fetchButton);

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /retry fetch/i }),
      ).toBeInTheDocument();
    });

    expect(screen.getByText("Senior Backend Engineer")).toBeInTheDocument();
    expect(screen.getByText(/connection dropped mid-fetch/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /retry fetch/i }));
    await waitFor(() => {
      expect(fetchCount).toBe(2);
    });
  });

  it("test_FR004_AC1_approve_moves_job_to_approved_list_with_pack_link", async () => {
    const user = userEvent.setup();
    let jobsState: JobListing[] = [...SAMPLE_JOBS];

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes(`/v1/jobs/${JOB_ID_1}/status`) && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          status: string;
        };
        if (body.status === "Approved") {
          jobsState = jobsState.map((job) =>
            job.id === JOB_ID_1 ? { ...job, status: "Approved" as const } : job,
          );
          return jsonResponse({ ...SAMPLE_JOBS[0], status: "Approved" });
        }
      }

      if (url.includes("/v1/jobs") && method === "GET") {
        const parsedUrl = new URL(url, "http://127.0.0.1:3000");
        const statusParam = parsedUrl.searchParams.get("status");
        const filtered = statusParam
          ? jobsState.filter((j) => j.status === statusParam)
          : jobsState;
        return jsonResponse({ items: filtered, next_cursor: null });
      }

      return jsonResponse({ items: [], next_cursor: null });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<FeedWorkspace />);

    await screen.findByText("Senior Backend Engineer");

    const approveButtons = screen.getAllByRole("button", { name: /^approve$/i });
    await user.click(approveButtons[0]);

    await waitFor(() => {
      expect(
        screen.queryByText("Senior Backend Engineer"),
      ).not.toBeInTheDocument();
    });

    const approvedTab = screen.getByRole("tab", {
      name: /approved/i,
    });
    await user.click(approvedTab);

    await waitFor(() => {
      expect(screen.getByText("Senior Backend Engineer")).toBeInTheDocument();
    });

    const packLink = screen.getByRole("link", {
      name: /prepare.*pack|generate.*pack|open.*pack/i,
    });
    expect(packLink).toHaveAttribute("href", `/pack/${JOB_ID_1}`);
  });

  it("test_FR004_AC3_skip_shows_undo_toast_and_restore_from_archive", async () => {
    const user = userEvent.setup();
    let jobsState: JobListing[] = [
      ...SAMPLE_JOBS,
      SAMPLE_SKIPPED_JOB,
      SAMPLE_ARCHIVED_JOB,
    ];

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/status") && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          status: "New" | "Approved" | "Skipped" | "Archived";
        };
        const idMatch = url.match(/\/v1\/jobs\/([^/]+)\/status/);
        const targetId = idMatch?.[1];
        const existing = jobsState.find((j) => j.id === targetId);
        if (existing) {
          const updated = { ...existing, status: body.status };
          jobsState = jobsState.map((j) => (j.id === targetId ? updated : j));
          return jsonResponse(updated);
        }
      }

      if (url.includes("/v1/jobs") && method === "GET") {
        const parsedUrl = new URL(url, "http://127.0.0.1:3000");
        const statusParam = parsedUrl.searchParams.get("status");
        const qParam = parsedUrl.searchParams.get("q")?.toLowerCase() ?? "";
        let filtered = statusParam
          ? jobsState.filter((j) => j.status === statusParam)
          : jobsState;
        if (qParam) {
          filtered = filtered.filter(
            (j) =>
              j.title.toLowerCase().includes(qParam) ||
              j.company.toLowerCase().includes(qParam),
          );
        }
        return jsonResponse({ items: filtered, next_cursor: null });
      }

      return jsonResponse({ items: [], next_cursor: null });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<FeedWorkspace />);

    await screen.findByText("Senior Backend Engineer");
    const skipButtons = screen.getAllByRole("button", { name: /^skip$/i });
    await user.click(skipButtons[0]);

    await waitFor(() => {
      expect(
        screen.queryByText("Senior Backend Engineer"),
      ).not.toBeInTheDocument();
    });

    const undoButton = await screen.findByRole("button", { name: /undo/i });
    await user.click(undoButton);

    await waitFor(() => {
      expect(screen.getByText("Senior Backend Engineer")).toBeInTheDocument();
    });

    const archiveTab = screen.getByRole("tab", {
      name: /archived.*skipped|archive/i,
    });
    await user.click(archiveTab);

    await waitFor(() => {
      expect(
        screen.getByText("Lead Infrastructure Engineer"),
      ).toBeInTheDocument();
    });

    const searchInput = screen.getByRole("searchbox", {
      name: /search/i,
    });
    await user.type(searchInput, "CRED");

    await waitFor(() => {
      expect(
        screen.getByText("Lead Infrastructure Engineer"),
      ).toBeInTheDocument();
      expect(screen.queryByText("Principal SRE")).not.toBeInTheDocument();
    });

    const restoreButton = screen.getByRole("button", { name: /restore/i });
    await user.click(restoreButton);

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([req, init]) =>
            String(req).includes(`/v1/jobs/${JOB_ID_ARCHIVED}/status`) &&
            init?.method?.toUpperCase() === "PATCH" &&
            String(init.body).includes('"New"'),
        ),
      ).toBe(true);
    });
  });

  it("test_FR004_save_failure_reverts_card_and_shows_error", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes(`/v1/jobs/${JOB_ID_1}/status`) && method === "PATCH") {
        return problemResponse(
          500,
          "INTERNAL_ERROR",
          "Database Error",
          "Database write failed",
        );
      }
      if (url.includes("/v1/jobs") && method === "GET") {
        return jsonResponse({ items: [SAMPLE_JOBS[0]], next_cursor: null });
      }
      return jsonResponse({ items: [], next_cursor: null });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<DailyFeedPage />);

    await screen.findByText("Senior Backend Engineer");

    const skipButton = screen.getByRole("button", { name: /^skip$/i });
    await user.click(skipButton);

    await waitFor(() => {
      expect(
        screen.getByText("Could not save your choice—please try again."),
      ).toBeInTheDocument();
    });
    expect(screen.getByText("Senior Backend Engineer")).toBeInTheDocument();
  });

  it("test_FR002_AC1_AC2_job_sources_add_pause_and_needs_attention", async () => {
    const user = userEvent.setup();
    let sourcesState: JobSource[] = [...SAMPLE_SOURCES];

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.endsWith("/v1/sources") && method === "GET") {
        return jsonResponse({ items: sourcesState, next_cursor: null });
      }

      if (url.endsWith("/v1/sources") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          source_type: "greenhouse" | "lever" | "ashby" | "career_page";
          company_name: string;
          source_url: string;
        };
        if (body.source_url.includes("invalid-unreachable")) {
          return problemResponse(
            422,
            "UNREACHABLE_SOURCE_URL",
            "Unreachable Source URL",
            "The career page URL could not be reached.",
          );
        }
        const created: JobSource = {
          id: "0193a5b0-0000-7000-8000-000000000103",
          source_type: body.source_type,
          company_name: body.company_name,
          source_url: body.source_url,
          status: "Active",
          consecutive_failures: 0,
          last_error: null,
          last_checked_at: null,
        };
        sourcesState = [...sourcesState, created];
        return jsonResponse(created, 201);
      }

      if (url.includes("/v1/sources/") && method === "PATCH") {
        const idMatch = url.match(/\/v1\/sources\/([^/]+)$/);
        const targetId = idMatch?.[1];
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          status?: "Active" | "Paused" | "NeedsAttention";
        };
        const existing = sourcesState.find((s) => s.id === targetId);
        if (existing) {
          const updated = {
            ...existing,
            status: body.status ?? existing.status,
          };
          sourcesState = sourcesState.map((s) =>
            s.id === targetId ? updated : s,
          );
          return jsonResponse(updated);
        }
      }

      if (url.includes("/v1/sources/") && method === "DELETE") {
        const idMatch = url.match(/\/v1\/sources\/([^/]+)$/);
        const targetId = idMatch?.[1];
        sourcesState = sourcesState.filter((s) => s.id !== targetId);
        return jsonResponse({ deleted: true });
      }

      return jsonResponse({ items: [], next_cursor: null });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<JobSourcesPage />);

    await screen.findByText("Razorpay");
    expect(screen.getByText("BrokenCorp")).toBeInTheDocument();
    expect(screen.getAllByText(/needs attention/i).length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText("HTTP 404 Not Found when fetching career page"),
    ).toBeInTheDocument();

    const addSourceBtn = screen.getByRole("button", { name: /add source/i });
    await user.click(addSourceBtn);

    const dialog = await screen.findByRole("dialog");
    await user.type(
      within(dialog).getByLabelText(/company/i),
      "UnreachableCo",
    );
    await user.type(
      within(dialog).getByLabelText(/url/i),
      "https://invalid-unreachable.example.in/jobs",
    );
    await user.click(
      within(dialog).getByRole("button", { name: /save/i }),
    );

    await waitFor(() => {
      expect(
        within(dialog).getByText(/could not be reached/i),
      ).toBeInTheDocument();
    });

    await user.clear(within(dialog).getByLabelText(/company/i));
    await user.type(within(dialog).getByLabelText(/company/i), "Postman");
    await user.clear(within(dialog).getByLabelText(/url/i));
    await user.type(
      within(dialog).getByLabelText(/url/i),
      "https://boards.greenhouse.io/postman",
    );
    await user.click(within(dialog).getByRole("button", { name: /save/i }));

    await waitFor(() => {
      expect(screen.getByText("Postman")).toBeInTheDocument();
    });

    const pauseButton = screen.getByRole("button", { name: /pause razorpay/i });
    await user.click(pauseButton);

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([req, init]) =>
            String(req).includes(`/v1/sources/${SOURCE_ID_1}`) &&
            init?.method?.toUpperCase() === "PATCH" &&
            String(init.body).includes('"Paused"'),
        ),
      ).toBe(true);
    });

    const deleteButton = screen.getByRole("button", { name: /delete razorpay/i });
    await user.click(deleteButton);

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([req, init]) =>
            String(req).includes(`/v1/sources/${SOURCE_ID_1}`) &&
            init?.method?.toUpperCase() === "DELETE",
        ),
      ).toBe(true);
    });
  });

  it("test_NFR002_offline_mode_keeps_feed_readable_and_disables_fetch", async () => {
    vi.spyOn(window.navigator, "onLine", "get").mockReturnValue(false);

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";
      if (url.includes("/v1/jobs") && method === "GET") {
        return jsonResponse({ items: SAMPLE_JOBS, next_cursor: null });
      }
      return jsonResponse({ items: [], next_cursor: null });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<DailyFeedPage />);

    await screen.findByText("Senior Backend Engineer");

    const fetchButton = screen.getByRole("button", {
      name: /fetch new jobs/i,
    });
    expect(fetchButton).toBeDisabled();
  });

  it("test_NFR004_wcag_aria_labels_and_keyboard_accessibility", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";
      if (url.includes("/v1/jobs") && method === "GET") {
        return jsonResponse({ items: [SAMPLE_JOBS[0]], next_cursor: null });
      }
      return jsonResponse({ items: [], next_cursor: null });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<FeedWorkspace />);

    await screen.findByText("Senior Backend Engineer");

    const tablist = screen.getByRole("tablist");
    expect(tablist).toBeInTheDocument();

    const tabs = within(tablist).getAllByRole("tab");
    expect(tabs.length).toBeGreaterThanOrEqual(3);

    const approveBtn = screen.getByRole("button", { name: /^approve$/i });
    const skipBtn = screen.getByRole("button", { name: /^skip$/i });
    expect(approveBtn).toBeEnabled();
    expect(skipBtn).toBeEnabled();

    approveBtn.focus();
    expect(approveBtn).toHaveFocus();
    await user.tab();
    expect(document.activeElement).not.toBe(approveBtn);
  });
});
