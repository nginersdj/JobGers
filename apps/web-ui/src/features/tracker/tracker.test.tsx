import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { TrackerPage } from "./index";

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

const APP_SWIGGY_DE_ID = "0193a5b0-0000-7000-8000-000000000601";
const APP_SWIGGY_AE_ID = "0193a5b0-0000-7000-8000-000000000602";
const APP_ZEPTO_BE_ID = "0193a5b0-0000-7000-8000-000000000603";
const APP_ZEPTO_PE_ID = "0193a5b0-0000-7000-8000-000000000604";
const APP_MANUAL_ID = "0193a5b0-0000-7000-8000-000000000605";

const EMAIL_CONN_ID = "0193a5b0-0000-7000-8000-000000000701";
const AMBIG_EMAIL_1_ID = "0193a5b0-0000-7000-8000-000000000801";
const AMBIG_EMAIL_2_ID = "0193a5b0-0000-7000-8000-000000000802";

interface TrackedApplicationMock {
  id: string;
  job_listing_id: string | null;
  application_pack_id: string | null;
  company: string;
  role_title: string;
  job_url: string | null;
  applied_at: string;
  status: "Applied" | "UnderReview" | "Interview" | "Offer" | "Rejected" | "Withdrawn";
  notes: string | null;
  timeline: Array<{ timestamp: string; event: string; detail: string }>;
  last_status_change_at: string;
  days_since_update: number;
}

interface AmbiguousEmailMock {
  id: string;
  provider_message_id: string;
  sender: string;
  subject: string;
  received_at: string;
  snippet: string;
  detected_status: "UnderReview" | "Interview" | "Offer" | "Rejected" | null;
  confidence_score: number;
  match_status: "Ignored" | "AutoMatched" | "NeedsReview" | "ManuallyAssigned" | "Dismissed";
  matched_application_id: string | null;
}

function makeSwiggyApplications(): TrackedApplicationMock[] {
  return [
    {
      id: APP_SWIGGY_DE_ID,
      job_listing_id: "0193a5b0-0000-7000-8000-000000000201",
      application_pack_id: "0193a5b0-0000-7000-8000-000000000301",
      company: "Swiggy",
      role_title: "Data Engineer",
      job_url: "https://careers.swiggy.com/roles/data-engineer",
      applied_at: "2026-12-01T10:00:00Z",
      status: "Applied",
      notes: "Applied via company careers page.",
      timeline: [
        {
          timestamp: "2026-12-01T10:00:00Z",
          event: "ApplicationLogged",
          detail: "Confirmed application for Swiggy - Data Engineer.",
        },
      ],
      last_status_change_at: "2026-12-01T10:00:00Z",
      days_since_update: 6,
    },
    {
      id: APP_SWIGGY_AE_ID,
      job_listing_id: "0193a5b0-0000-7000-8000-000000000202",
      application_pack_id: "0193a5b0-0000-7000-8000-000000000302",
      company: "Swiggy",
      role_title: "Analytics Engineer",
      job_url: "https://careers.swiggy.com/roles/analytics-engineer",
      applied_at: "2026-12-02T11:30:00Z",
      status: "UnderReview",
      notes: "Recruiter acknowledged receipt.",
      timeline: [
        {
          timestamp: "2026-12-02T11:30:00Z",
          event: "ApplicationLogged",
          detail: "Confirmed application for Swiggy - Analytics Engineer.",
        },
      ],
      last_status_change_at: "2026-12-03T09:00:00Z",
      days_since_update: 4,
    },
  ];
}

function makeZeptoApplications(): TrackedApplicationMock[] {
  return [
    {
      id: APP_ZEPTO_BE_ID,
      job_listing_id: "0193a5b0-0000-7000-8000-000000000203",
      application_pack_id: null,
      company: "Zepto",
      role_title: "Backend Engineer",
      job_url: "https://jobs.zepto.co.in/backend-engineer",
      applied_at: "2026-12-03T08:00:00Z",
      status: "Applied",
      notes: null,
      timeline: [
        {
          timestamp: "2026-12-03T08:00:00Z",
          event: "ApplicationLogged",
          detail: "Confirmed application for Zepto - Backend Engineer.",
        },
      ],
      last_status_change_at: "2026-12-03T08:00:00Z",
      days_since_update: 4,
    },
    {
      id: APP_ZEPTO_PE_ID,
      job_listing_id: "0193a5b0-0000-7000-8000-000000000204",
      application_pack_id: null,
      company: "Zepto",
      role_title: "Platform Engineer",
      job_url: "https://jobs.zepto.co.in/platform-engineer",
      applied_at: "2026-12-04T09:00:00Z",
      status: "Applied",
      notes: null,
      timeline: [
        {
          timestamp: "2026-12-04T09:00:00Z",
          event: "ApplicationLogged",
          detail: "Confirmed application for Zepto - Platform Engineer.",
        },
      ],
      last_status_change_at: "2026-12-04T09:00:00Z",
      days_since_update: 3,
    },
  ];
}

function makeEmailConnection(status: "Connected" | "Expired" | "Disconnected" = "Connected") {
  return {
    id: EMAIL_CONN_ID,
    adapter_type: "imap" as const,
    email_address: "aarav@example.in",
    imap_host: "imap.gmail.com",
    status,
    last_checked_at: "2026-12-07T08:00:00Z",
  };
}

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
  details: Record<string, unknown> | null = null,
): Response {
  return new Response(
    JSON.stringify({
      type: `https://jobgers.local/errors/${errorCode.toLowerCase()}`,
      title,
      status,
      detail,
      error_code: errorCode,
      correlation_id: "0193a5b0-0000-7000-8000-000000009999",
      details,
    }),
    {
      status,
      headers: { "Content-Type": "application/problem+json" },
    },
  );
}

function getRequestUrl(input: RequestInfo | URL): string {
  if (typeof input === "string") return input;
  if (input instanceof URL) return input.toString();
  return input.url;
}

function parseJsonBody(init?: RequestInit): Record<string, unknown> {
  if (typeof init?.body !== "string") return {};
  return JSON.parse(init.body) as Record<string, unknown>;
}

describe("Application Tracker & Ambiguous Email Review UI (PH-14 / FR-007, FR-008, FR-009, EC-003, NFR-002)", () => {
  let createObjectUrlMock: ReturnType<typeof vi.fn<(obj: Blob | MediaSource) => string>>;
  let revokeObjectUrlMock: ReturnType<typeof vi.fn<(url: string) => void>>;
  let anchorClickSpy: ReturnType<typeof vi.spyOn>;
  const originalOnLineDescriptor = Object.getOwnPropertyDescriptor(
    window.navigator,
    "onLine",
  );

  function setNavigatorOnLine(value: boolean) {
    Object.defineProperty(window.navigator, "onLine", {
      configurable: true,
      get: () => value,
    });
  }

  beforeEach(() => {
    vi.clearAllMocks();
    window.history.pushState({}, "", "/tracker");
    setNavigatorOnLine(true);

    createObjectUrlMock = vi
      .fn<(obj: Blob | MediaSource) => string>()
      .mockReturnValue("blob:http://127.0.0.1:3000/mock-tracker-export");
    revokeObjectUrlMock = vi.fn<(url: string) => void>();

    Object.defineProperty(globalThis.URL, "createObjectURL", {
      configurable: true,
      writable: true,
      value: createObjectUrlMock,
    });
    Object.defineProperty(globalThis.URL, "revokeObjectURL", {
      configurable: true,
      writable: true,
      value: revokeObjectUrlMock,
    });
    if (window.URL !== globalThis.URL) {
      Object.defineProperty(window.URL, "createObjectURL", {
        configurable: true,
        writable: true,
        value: createObjectUrlMock,
      });
      Object.defineProperty(window.URL, "revokeObjectURL", {
        configurable: true,
        writable: true,
        value: revokeObjectUrlMock,
      });
    }

    anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});
  });

  afterEach(() => {
    cleanup();
    if (originalOnLineDescriptor) {
      Object.defineProperty(window.navigator, "onLine", originalOnLineDescriptor);
    } else {
      setNavigatorOnLine(true);
    }
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("test_FR007_multi_role_same_company_rows_and_manual_log", async () => {
    const user = userEvent.setup();
    const applications = makeSwiggyApplications();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/applications") && method === "GET") {
        return jsonResponse({ items: applications, next_cursor: null }, 200);
      }
      if (url.includes("/api/tracker/v1/applications") && method === "POST") {
        const body = parseJsonBody(init);
        const created: TrackedApplicationMock = {
          id: APP_MANUAL_ID,
          job_listing_id: null,
          application_pack_id: null,
          company: String(body.company ?? ""),
          role_title: String(body.role_title ?? ""),
          job_url: typeof body.job_url === "string" ? body.job_url : null,
          applied_at: "2026-12-07T12:00:00Z",
          status: "Applied",
          notes: typeof body.notes === "string" ? body.notes : null,
          timeline: [
            {
              timestamp: "2026-12-07T12:00:00Z",
              event: "ApplicationLogged",
              detail: "Logged external application.",
            },
          ],
          last_status_change_at: "2026-12-07T12:00:00Z",
          days_since_update: 0,
        };
        applications.push(created);
        return jsonResponse(created, 201);
      }
      if (url.includes("/api/email/v1/email/connection") && method === "GET") {
        return jsonResponse(makeEmailConnection("Connected"), 200);
      }
      if (url.includes("/api/email/v1/email/ambiguous") && method === "GET") {
        return jsonResponse({ items: [], next_cursor: null }, 200);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<TrackerPage />);

    // Both Swiggy roles appear as two distinct rows (FR-007.AC2, BR-004)
    expect(await screen.findByText("Data Engineer")).toBeInTheDocument();
    expect(screen.getByText("Analytics Engineer")).toBeInTheDocument();
    expect(screen.getAllByText("Swiggy").length).toBeGreaterThanOrEqual(2);

    // Open "+ Log External Application" modal
    const logButton = screen.getByRole("button", {
      name: /log external application/i,
    });
    await user.click(logButton);

    const dialog = await screen.findByRole("dialog");
    const companyInput = within(dialog).getByLabelText(/company/i);
    const roleInput = within(dialog).getByLabelText(/role/i);
    await user.type(companyInput, "Cred");
    await user.type(roleInput, "Staff Backend Engineer");

    const urlInput = within(dialog).queryByLabelText(/url/i);
    if (urlInput) {
      await user.type(urlInput, "https://careers.cred.club/staff-backend");
    }
    const notesInput = within(dialog).queryByLabelText(/notes/i);
    if (notesInput) {
      await user.type(notesInput, "Referred by former colleague.");
    }

    const submitButton = within(dialog).getByRole("button", {
      name: /save|log application|submit|add/i,
    });
    await user.click(submitButton);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/tracker/v1/applications"),
        expect.objectContaining({ method: "POST" }),
      );
    });

    const postCall = fetchMock.mock.calls.find(
      ([reqInput, reqInit]) =>
        getRequestUrl(reqInput).includes("/api/tracker/v1/applications") &&
        reqInit?.method?.toUpperCase() === "POST",
    );
    expect(postCall).toBeDefined();
    expect(parseJsonBody(postCall?.[1])).toEqual(
      expect.objectContaining({
        company: "Cred",
        role_title: "Staff Backend Engineer",
      }),
    );

    expect(await screen.findByText("Staff Backend Engineer")).toBeInTheDocument();
  });

  it("test_FR007_notes_error_preserves_unsaved_text_and_manual_override", async () => {
    const user = userEvent.setup();
    const applications = makeSwiggyApplications();
    let patchCallCount = 0;

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/applications") && method === "GET") {
        return jsonResponse({ items: applications, next_cursor: null }, 200);
      }
      if (
        url.includes(`/api/tracker/v1/applications/${APP_SWIGGY_DE_ID}`) &&
        method === "PATCH"
      ) {
        patchCallCount += 1;
        const body = parseJsonBody(init);
        if (patchCallCount === 1) {
          return problemResponse(
            500,
            "TRACKER_SAVE_FAILED",
            "Save Failed",
            "Database write failed temporarily.",
          );
        }
        const target = applications[0];
        if (typeof body.notes === "string") {
          target.notes = body.notes;
        }
        if (typeof body.status === "string") {
          target.status = body.status as TrackedApplicationMock["status"];
          target.timeline.push({
            timestamp: "2026-12-07T13:00:00Z",
            event: "ManualOverride",
            detail: `Status manually overridden to ${body.status}.`,
          });
        }
        return jsonResponse(target, 200);
      }
      if (url.includes("/api/email/v1/email/connection") && method === "GET") {
        return jsonResponse(makeEmailConnection("Connected"), 200);
      }
      if (url.includes("/api/email/v1/email/ambiguous") && method === "GET") {
        return jsonResponse({ items: [], next_cursor: null }, 200);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<TrackerPage />);

    const roleCell = await screen.findByText("Data Engineer");
    await user.click(roleCell);

    const drawer = await screen.findByRole("dialog");
    const notesField = within(drawer).getByLabelText(/notes/i);
    await user.clear(notesField);
    await user.type(notesField, "Recruiter scheduled technical round on Friday.");

    const saveNotesButton = within(drawer).getByRole("button", {
      name: /^save notes$/i,
    });
    await user.click(saveNotesButton);

    // Verify failure message and unsaved text preserved
    expect(
      await within(drawer).findByText(/save failed.*retry/i),
    ).toBeInTheDocument();
    expect(notesField).toHaveValue(
      "Recruiter scheduled technical round on Friday.",
    );

    // Retry save
    const retryButton =
      within(drawer).queryByRole("button", { name: /retry/i }) ?? saveNotesButton;
    await user.click(retryButton);

    await waitFor(() => {
      expect(patchCallCount).toBeGreaterThanOrEqual(2);
    });

    // Perform manual status override
    const statusSelect = within(drawer).getByLabelText(/status/i);
    await user.selectOptions(statusSelect, "Interview");

    const overrideSaveButton = within(drawer).queryByRole("button", {
      name: /update status|apply override|save status/i,
    });
    if (overrideSaveButton) {
      await user.click(overrideSaveButton);
    }

    await waitFor(() => {
      const overrideCall = fetchMock.mock.calls.find(([reqInput, reqInit]) => {
        if (
          !getRequestUrl(reqInput).includes(
            `/api/tracker/v1/applications/${APP_SWIGGY_DE_ID}`,
          ) ||
          reqInit?.method?.toUpperCase() !== "PATCH"
        ) {
          return false;
        }
        const body = parseJsonBody(reqInit);
        return body.status === "Interview" && body.manual_override === true;
      });
      expect(overrideCall).toBeDefined();
    });
  });

  it("test_FR007_export_xlsx_and_csv_triggers_download", async () => {
    const user = userEvent.setup();
    const applications = makeSwiggyApplications();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (
        url.includes("/api/tracker/v1/applications/export") &&
        method === "GET"
      ) {
        const isCsv = url.includes("format=csv");
        return new Response(
          isCsv ? "company,role_title\nSwiggy,Data Engineer\n" : "PK\u0003\u0004mock-xlsx",
          {
            status: 200,
            headers: {
              "Content-Type": isCsv
                ? "text/csv"
                : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            },
          },
        );
      }
      if (url.includes("/api/tracker/v1/applications") && method === "GET") {
        return jsonResponse({ items: applications, next_cursor: null }, 200);
      }
      if (url.includes("/api/email/v1/email/connection") && method === "GET") {
        return jsonResponse(makeEmailConnection("Connected"), 200);
      }
      if (url.includes("/api/email/v1/email/ambiguous") && method === "GET") {
        return jsonResponse({ items: [], next_cursor: null }, 200);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<TrackerPage />);
    await screen.findByText("Data Engineer");

    const exportXlsxBtn = screen.getByRole("button", { name: /export.*\.xlsx/i });
    await user.click(exportXlsxBtn);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/tracker/v1/applications/export?format=xlsx"),
        expect.any(Object),
      );
      expect(createObjectUrlMock).toHaveBeenCalled();
      expect(anchorClickSpy).toHaveBeenCalled();
    });

    const exportCsvBtn = screen.getByRole("button", { name: /export.*\.csv/i });
    await user.click(exportCsvBtn);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/tracker/v1/applications/export?format=csv"),
        expect.any(Object),
      );
      expect(createObjectUrlMock).toHaveBeenCalledTimes(2);
      expect(anchorClickSpy).toHaveBeenCalledTimes(2);
      expect(revokeObjectUrlMock).toHaveBeenCalled();
    });
  });

  it("test_FR008_check_emails_summary_and_expired_auth_banner", async () => {
    const user = userEvent.setup();
    const applications = makeSwiggyApplications();
    let checkCallCount = 0;

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/applications") && method === "GET") {
        return jsonResponse({ items: applications, next_cursor: null }, 200);
      }
      if (url.includes("/api/email/v1/email/connection") && method === "GET") {
        return jsonResponse(
          makeEmailConnection(checkCallCount >= 2 ? "Expired" : "Connected"),
          200,
        );
      }
      if (url.includes("/api/email/v1/email/check") && method === "POST") {
        checkCallCount += 1;
        if (checkCallCount === 1) {
          return jsonResponse(
            { auto_updated: 2, ambiguous_flagged: 1, ignored: 4 },
            200,
          );
        }
        return problemResponse(
          401,
          "EMAIL_AUTH_EXPIRED",
          "Email Authentication Expired",
          "Your email credentials have expired. Reconnect to resume scanning.",
        );
      }
      if (url.includes("/api/email/v1/email/ambiguous") && method === "GET") {
        return jsonResponse({ items: [], next_cursor: null }, 200);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<TrackerPage />);
    await screen.findByText("Data Engineer");

    const checkEmailsBtn = screen.getByRole("button", { name: /check emails/i });
    await user.click(checkEmailsBtn);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/email/v1/email/check"),
        expect.objectContaining({ method: "POST" }),
      );
    });

    // Scan summary displayed
    expect(
      await screen.findByText(/2 auto-updated|auto_updated.*2|2 updated/i),
    ).toBeInTheDocument();

    // Second click returns 401 EMAIL_AUTH_EXPIRED -> renders EmailReconnectBanner
    await user.click(checkEmailsBtn);

    expect(
      await screen.findByText(/email connection expired/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /reconnect email/i }),
    ).toBeInTheDocument();

    // Tracker rows remain visible and editable (FR-008.AC3)
    expect(screen.getByText("Data Engineer")).toBeInTheDocument();
    expect(screen.getByText("Analytics Engineer")).toBeInTheDocument();
  });

  it("test_EC003_ambiguous_zepto_two_roles_assign_and_dismiss", async () => {
    const user = userEvent.setup();
    const applications = makeZeptoApplications();
    const ambiguousItems: AmbiguousEmailMock[] = [
      {
        id: AMBIG_EMAIL_1_ID,
        provider_message_id: "<msg-zepto-1@zepto.co.in>",
        sender: "talent@zepto.co.in",
        subject: "Next steps for your Zepto engineering application",
        received_at: "2026-12-07T09:30:00Z",
        snippet: "Hi Aarav, we would like to schedule an interview round.",
        detected_status: "Interview",
        confidence_score: 0.72,
        match_status: "NeedsReview",
        matched_application_id: null,
      },
      {
        id: AMBIG_EMAIL_2_ID,
        provider_message_id: "<msg-zepto-2@zepto.co.in>",
        sender: "newsletter@zepto.co.in",
        subject: "Zepto engineering blog digest",
        received_at: "2026-12-07T10:00:00Z",
        snippet: "Check out our latest infrastructure posts.",
        detected_status: null,
        confidence_score: 0.35,
        match_status: "NeedsReview",
        matched_application_id: null,
      },
    ];

    const resolvePayloads: Array<{ id: string; body: Record<string, unknown> }> = [];

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/applications") && method === "GET") {
        return jsonResponse({ items: applications, next_cursor: null }, 200);
      }
      if (url.includes("/api/email/v1/email/connection") && method === "GET") {
        return jsonResponse(makeEmailConnection("Connected"), 200);
      }
      if (url.includes("/api/email/v1/email/ambiguous") && method === "GET") {
        return jsonResponse(
          {
            items: ambiguousItems.filter((item) => item.match_status === "NeedsReview"),
            next_cursor: null,
          },
          200,
        );
      }
      if (
        url.includes("/api/email/v1/email/ambiguous/") &&
        url.includes("/resolve") &&
        method === "POST"
      ) {
        const body = parseJsonBody(init);
        const match = url.match(/\/ambiguous\/([^/]+)\/resolve/);
        const emailId = match?.[1] ?? "";
        resolvePayloads.push({ id: emailId, body });

        const idx = ambiguousItems.findIndex((item) => item.id === emailId);
        if (idx >= 0) {
          const item = ambiguousItems[idx];
          if (body.action === "assign") {
            item.match_status = "ManuallyAssigned";
            item.matched_application_id = String(body.tracked_application_id ?? "");
            const targetApp = applications.find(
              (app) => app.id === item.matched_application_id,
            );
            if (targetApp && item.detected_status) {
              targetApp.status = item.detected_status;
            }
          } else {
            item.match_status = "Dismissed";
          }
          return jsonResponse(item, 200);
        }
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<TrackerPage />);
    await screen.findByText("Backend Engineer");

    const reviewBtn = screen.getByRole("button", { name: /needs your review/i });
    await user.click(reviewBtn);

    const drawer = await screen.findByRole("dialog");
    expect(
      within(drawer).getByText("Next steps for your Zepto engineering application"),
    ).toBeInTheDocument();

    // Assign first ambiguous Zepto email to Backend Engineer
    const roleSelects = within(drawer).getAllByRole("combobox");
    await user.selectOptions(roleSelects[0], APP_ZEPTO_BE_ID);

    const assignButtons = within(drawer).getAllByRole("button", {
      name: /link to application|assign/i,
    });
    await user.click(assignButtons[0]);

    await waitFor(() => {
      expect(resolvePayloads).toContainEqual({
        id: AMBIG_EMAIL_1_ID,
        body: {
          action: "assign",
          tracked_application_id: APP_ZEPTO_BE_ID,
        },
      });
    });

    // Dismiss second ambiguous email
    const dismissButton = await within(drawer).findByRole("button", {
      name: /dismiss/i,
    });
    await user.click(dismissButton);

    await waitFor(() => {
      expect(resolvePayloads).toContainEqual({
        id: AMBIG_EMAIL_2_ID,
        body: expect.objectContaining({ action: "dismiss" }),
      });
    });

    // Other Zepto role (Platform Engineer) remains untouched ("Applied")
    expect(applications.find((a) => a.id === APP_ZEPTO_PE_ID)?.status).toBe("Applied");
  });

  it("test_FR009_delete_requires_confirmation_and_removes_row", async () => {
    const user = userEvent.setup();
    let applications = makeSwiggyApplications();
    let deleteCallCount = 0;

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/applications") && method === "GET") {
        return jsonResponse({ items: applications, next_cursor: null }, 200);
      }
      if (
        url.includes(`/api/tracker/v1/applications/${APP_SWIGGY_DE_ID}`) &&
        method === "DELETE"
      ) {
        deleteCallCount += 1;
        applications = applications.filter((app) => app.id !== APP_SWIGGY_DE_ID);
        return jsonResponse({ deleted: true }, 200);
      }
      if (url.includes("/api/email/v1/email/connection") && method === "GET") {
        return jsonResponse(makeEmailConnection("Connected"), 200);
      }
      if (url.includes("/api/email/v1/email/ambiguous") && method === "GET") {
        return jsonResponse({ items: [], next_cursor: null }, 200);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<TrackerPage />);

    const roleCell = await screen.findByText("Data Engineer");
    await user.click(roleCell);

    const drawer = await screen.findByRole("dialog");
    const deleteBtn = within(drawer).getByRole("button", {
      name: /delete application/i,
    });
    await user.click(deleteBtn);

    // Confirmation dialog must appear before DELETE is called
    expect(deleteCallCount).toBe(0);
    const confirmBtn = await screen.findByRole("button", {
      name: /confirm delete|yes, delete|delete permanently|confirm/i,
    });
    await user.click(confirmBtn);

    await waitFor(() => {
      expect(deleteCallCount).toBe(1);
    });

    await waitFor(() => {
      expect(screen.queryByText("Data Engineer")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Analytics Engineer")).toBeInTheDocument();
  });

  it("test_NFR002_offline_disables_email_check_keeps_tracker_editable", async () => {
    const user = userEvent.setup();
    const applications = makeSwiggyApplications();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/applications") && method === "GET") {
        return jsonResponse({ items: applications, next_cursor: null }, 200);
      }
      if (url.includes("/api/email/v1/email/connection") && method === "GET") {
        return jsonResponse(makeEmailConnection("Connected"), 200);
      }
      if (url.includes("/api/email/v1/email/ambiguous") && method === "GET") {
        return jsonResponse({ items: [], next_cursor: null }, 200);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    setNavigatorOnLine(false);
    renderWithQuery(<TrackerPage />);
    window.dispatchEvent(new Event("offline"));

    expect(await screen.findByText("Data Engineer")).toBeInTheDocument();

    const checkEmailsBtn = screen.getByRole("button", { name: /check emails/i });
    expect(checkEmailsBtn).toBeDisabled();

    // Tracker rows and detail editing remain accessible offline (NFR-002)
    await user.click(screen.getByText("Data Engineer"));
    const drawer = await screen.findByRole("dialog");
    const notesField = within(drawer).getByLabelText(/notes/i);
    expect(notesField).toBeEnabled();
    await user.type(notesField, " Offline draft note.");
    expect(notesField).toHaveValue(
      "Applied via company careers page. Offline draft note.",
    );
  });
});
