import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { OutreachPanel } from "./index";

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

const APP_PHONEPE_ID = "0193a5b0-0000-7000-8000-000000000601";
const APP_SWIGGY_ID = "0193a5b0-0000-7000-8000-000000000602";
const DRAFT_ID_1 = "0193a5b0-0000-7000-8000-000000000901";
const DRAFT_ID_2 = "0193a5b0-0000-7000-8000-000000000902";

const APP_PHONEPE = {
  id: APP_PHONEPE_ID,
  job_listing_id: null,
  application_pack_id: null,
  company: "PhonePe",
  role_title: "Senior Backend Engineer",
  job_url: "https://careers.phonepe.com/roles/senior-backend",
  applied_at: "2026-11-18T10:00:00Z",
  status: "Applied",
  notes: null,
  timeline: [
    {
      timestamp: "2026-11-18T10:00:00Z",
      event: "Applied",
      detail: "Applied to PhonePe - Senior Backend Engineer.",
    },
  ],
  last_status_change_at: "2026-11-18T10:00:00Z",
  days_since_update: 21,
};

const APP_SWIGGY = {
  id: APP_SWIGGY_ID,
  job_listing_id: null,
  application_pack_id: null,
  company: "Swiggy",
  role_title: "Data Engineer",
  job_url: "https://careers.swiggy.com/roles/data-engineer",
  applied_at: "2026-12-09T09:00:00Z",
  status: "Applied",
  notes: null,
  timeline: [
    {
      timestamp: "2026-12-09T09:00:00Z",
      event: "Applied",
      detail: "Applied to Swiggy - Data Engineer.",
    },
  ],
  last_status_change_at: "2026-12-09T09:00:00Z",
  days_since_update: 0,
};

const FIVE_CONTACTS = [
  {
    name: "Rohan Kulkarni",
    title: "Engineering Manager, Payments Platform",
    profile_url: "https://www.linkedin.com/in/rohan-kulkarni-phonepe-example",
  },
  {
    name: "Ananya Deshmukh",
    title: "Senior Engineering Manager, Core Systems",
    profile_url: "https://www.linkedin.com/in/ananya-deshmukh-phonepe-example",
  },
  {
    name: "Vikram Menon",
    title: "Director of Engineering, Ledger",
    profile_url: "https://www.linkedin.com/in/vikram-menon-phonepe-example",
  },
  {
    name: "Meera Krishnan",
    title: "Staff Engineering Manager, UPI",
    profile_url: "https://www.linkedin.com/in/meera-krishnan-phonepe-example",
  },
  {
    name: "Siddharth Rao",
    title: "Technical Recruiter, Engineering",
    profile_url: "https://www.linkedin.com/in/siddharth-rao-phonepe-example",
  },
];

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

function parseJsonBody(init?: RequestInit): Record<string, unknown> {
  if (typeof init?.body !== "string") return {};
  return JSON.parse(init.body) as Record<string, unknown>;
}

describe("Cold Outreach Panel UI (PH-17 / FR-010, BR-007)", () => {
  let writeTextMock: ReturnType<typeof vi.fn<(text: string) => Promise<void>>>;
  const originalClipboardDescriptor = Object.getOwnPropertyDescriptor(
    navigator,
    "clipboard",
  );

  function setupUserWithClipboard() {
    const user = userEvent.setup();
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: writeTextMock },
      configurable: true,
      writable: true,
    });
    return user;
  }

  beforeEach(() => {
    vi.clearAllMocks();
    window.history.pushState({}, "", "/outreach");
    writeTextMock = vi
      .fn<(text: string) => Promise<void>>()
      .mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: writeTextMock },
      configurable: true,
      writable: true,
    });
  });

  afterEach(() => {
    cleanup();
    if (originalClipboardDescriptor) {
      Object.defineProperty(
        navigator,
        "clipboard",
        originalClipboardDescriptor,
      );
    }
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("test_FR010_AC1_discovers_up_to_5_contacts_and_drafts_message", async () => {
    const user = setupUserWithClipboard();
    const initialDraft =
      "Hi Rohan, I recently applied for Senior Backend Engineer at PhonePe and built 12k RPS FastAPI settlement pipelines.";

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/applications") && method === "GET") {
        return jsonResponse({ items: [APP_PHONEPE], next_cursor: null }, 200);
      }
      if (
        url.includes("/api/outreach/v1/outreach/discover") &&
        method === "POST"
      ) {
        return jsonResponse(
          {
            id: DRAFT_ID_1,
            tracked_application_id: APP_PHONEPE_ID,
            contacts: FIVE_CONTACTS,
            draft_message: initialDraft,
            sent_manually_at: null,
            created_at: "2026-12-09T10:00:00Z",
          },
          201,
        );
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<OutreachPanel />);

    const appSelect = await screen.findByLabelText(
      /select tracked application/i,
    );
    await waitFor(() => {
      expect(
        screen.getByRole("option", { name: /PhonePe/i }),
      ).toBeInTheDocument();
    });
    if ((appSelect as HTMLSelectElement).value !== APP_PHONEPE_ID) {
      await user.selectOptions(appSelect, APP_PHONEPE_ID);
    }

    const discoverBtn = screen.getByRole("button", {
      name: /find hiring manager & draft message/i,
    });
    await user.click(discoverBtn);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/outreach/v1/outreach/discover"),
        expect.objectContaining({
          method: "POST",
          body: expect.stringContaining(APP_PHONEPE_ID),
        }),
      );
    });

    const links = await screen.findAllByRole("link");
    expect(links.length).toBeGreaterThan(0);
    expect(links.length).toBeLessThanOrEqual(5);
    for (const contact of FIVE_CONTACTS) {
      expect(screen.getByText(contact.name)).toBeInTheDocument();
    }
    for (const link of links) {
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    }

    const draftTextarea = screen.getByLabelText("Outreach Draft Message");
    expect(draftTextarea).toHaveValue(initialDraft);
  });

  it("test_FR010_AC2_no_contact_found_shows_clear_notice_and_editable_template", async () => {
    const user = setupUserWithClipboard();
    const fallbackTemplate =
      "Hi Hiring Team at PhonePe, I recently applied for Senior Backend Engineer and would value connecting regarding my distributed systems background.";

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/applications") && method === "GET") {
        return jsonResponse({ items: [APP_PHONEPE], next_cursor: null }, 200);
      }
      if (
        url.includes("/api/outreach/v1/outreach/discover") &&
        method === "POST"
      ) {
        return jsonResponse(
          {
            id: DRAFT_ID_1,
            tracked_application_id: APP_PHONEPE_ID,
            contacts: [],
            draft_message: fallbackTemplate,
            sent_manually_at: null,
            created_at: "2026-12-09T10:05:00Z",
          },
          201,
        );
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<OutreachPanel />);

    const appSelect = await screen.findByLabelText(
      /select tracked application/i,
    );
    await waitFor(() => {
      expect(
        screen.getByRole("option", { name: /PhonePe/i }),
      ).toBeInTheDocument();
    });
    if ((appSelect as HTMLSelectElement).value !== APP_PHONEPE_ID) {
      await user.selectOptions(appSelect, APP_PHONEPE_ID);
    }

    await user.click(
      screen.getByRole("button", {
        name: /find hiring manager & draft message/i,
      }),
    );

    expect(
      await screen.findByText(/no hiring manager contact was confirmed/i),
    ).toBeInTheDocument();

    const draftTextarea = screen.getByLabelText(
      "Outreach Draft Message",
    ) as HTMLTextAreaElement;
    expect(draftTextarea).toHaveValue(fallbackTemplate);

    await user.type(draftTextarea, " Happy to share architecture notes.");
    expect(draftTextarea.value).toContain("Happy to share architecture notes.");
  });

  it("test_BR007_manual_send_only_copy_edit_mark_sent_and_discard", async () => {
    const user = setupUserWithClipboard();
    const drafts = new Map<
      string,
      {
        id: string;
        tracked_application_id: string;
        contacts: typeof FIVE_CONTACTS;
        draft_message: string;
        sent_manually_at: string | null;
        created_at: string;
      }
    >();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/tracker/v1/applications") && method === "GET") {
        return jsonResponse(
          { items: [APP_PHONEPE, APP_SWIGGY], next_cursor: null },
          200,
        );
      }
      if (
        url.includes("/api/outreach/v1/outreach/discover") &&
        method === "POST"
      ) {
        const body = parseJsonBody(init);
        const appId = String(body.tracked_application_id ?? APP_PHONEPE_ID);
        const isSwiggy = appId === APP_SWIGGY_ID;
        const draftId = isSwiggy ? DRAFT_ID_2 : DRAFT_ID_1;
        const created = {
          id: draftId,
          tracked_application_id: appId,
          contacts: FIVE_CONTACTS.slice(0, 2),
          draft_message: isSwiggy
            ? "Hi Priya, reaching out regarding the Data Engineer role at Swiggy."
            : "Hi Rohan, reaching out regarding Senior Backend Engineer at PhonePe.",
          sent_manually_at: null,
          created_at: "2026-12-09T10:10:00Z",
        };
        drafts.set(draftId, created);
        return jsonResponse(created, 201);
      }
      if (url.includes("/api/outreach/v1/outreach/") && method === "PATCH") {
        const id = url.split("/").pop() ?? "";
        const existing = drafts.get(id);
        const body = parseJsonBody(init);
        if (existing) {
          const updated = {
            ...existing,
            draft_message:
              typeof body.draft_message === "string"
                ? body.draft_message
                : existing.draft_message,
            sent_manually_at:
              body.mark_sent_manually === true
                ? "2026-12-09T14:00:00Z"
                : existing.sent_manually_at,
          };
          drafts.set(id, updated);
          return jsonResponse(updated, 200);
        }
      }
      if (url.includes("/api/outreach/v1/outreach/") && method === "DELETE") {
        const id = url.split("/").pop() ?? "";
        drafts.delete(id);
        return jsonResponse({ deleted: true }, 200);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<OutreachPanel />);

    const appSelect = await screen.findByLabelText(
      /select tracked application/i,
    );
    await waitFor(() => {
      expect(
        screen.getByRole("option", { name: /PhonePe/i }),
      ).toBeInTheDocument();
    });
    await user.selectOptions(appSelect, APP_PHONEPE_ID);

    await user.click(
      screen.getByRole("button", {
        name: /find hiring manager & draft message/i,
      }),
    );

    const draftTextarea = (await screen.findByLabelText(
      "Outreach Draft Message",
    )) as HTMLTextAreaElement;

    // BR-007: zero auto-send buttons
    expect(
      screen.queryByRole("button", { name: /send message|send email/i }),
    ).toBeNull();

    // Edit draft & Save Edit
    const editedText =
      "Hi Rohan, following up on my Senior Backend Engineer application at PhonePe with 12k RPS FastAPI experience.";
    await user.clear(draftTextarea);
    await user.type(draftTextarea, editedText);

    await user.click(screen.getByRole("button", { name: /save edit/i }));
    await waitFor(() => {
      const savePatch = fetchMock.mock.calls.find(([reqInput, reqInit]) => {
        if (
          !getRequestUrl(reqInput).includes(
            `/api/outreach/v1/outreach/${DRAFT_ID_1}`,
          ) ||
          reqInit?.method?.toUpperCase() !== "PATCH"
        ) {
          return false;
        }
        return parseJsonBody(reqInit).draft_message === editedText;
      });
      expect(savePatch).toBeDefined();
    });

    // Copy Message -> writeText + "Copied!"
    await user.click(screen.getByRole("button", { name: /copy message/i }));
    await waitFor(() => {
      expect(writeTextMock).toHaveBeenCalledWith(editedText);
    });
    expect(
      (await screen.findAllByText(/copied!/i)).length,
    ).toBeGreaterThanOrEqual(1);

    // Mark Outreach Sent -> PATCH with mark_sent_manually: true and timestamp displayed
    await user.click(
      screen.getByRole("button", { name: /mark outreach sent/i }),
    );
    await waitFor(() => {
      const sentPatch = fetchMock.mock.calls.find(([reqInput, reqInit]) => {
        if (
          !getRequestUrl(reqInput).includes(
            `/api/outreach/v1/outreach/${DRAFT_ID_1}`,
          ) ||
          reqInit?.method?.toUpperCase() !== "PATCH"
        ) {
          return false;
        }
        return parseJsonBody(reqInit).mark_sent_manually === true;
      });
      expect(sentPatch).toBeDefined();
    });
    expect(await screen.findByText(/2026/)).toBeInTheDocument();

    // Discard on a draft (Swiggy) -> DELETE called, draft cleared, tracked applications untouched
    await user.selectOptions(appSelect, APP_SWIGGY_ID);
    await user.click(
      screen.getByRole("button", {
        name: /find hiring manager & draft message/i,
      }),
    );
    await waitFor(() => {
      expect(screen.getByLabelText("Outreach Draft Message")).toHaveValue(
        "Hi Priya, reaching out regarding the Data Engineer role at Swiggy.",
      );
    });

    await user.click(screen.getByRole("button", { name: /discard/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/api/outreach/v1/outreach/${DRAFT_ID_2}`),
        expect.objectContaining({ method: "DELETE" }),
      );
    });
    await waitFor(() => {
      expect(screen.queryByLabelText("Outreach Draft Message")).toBeNull();
    });

    // Zero mutations against tracked applications directly from the UI
    const trackerMutations = fetchMock.mock.calls.filter(
      ([reqInput, reqInit]) => {
        const url = getRequestUrl(reqInput);
        const method = reqInit?.method?.toUpperCase() ?? "GET";
        return url.includes("/api/tracker/v1/applications") && method !== "GET";
      },
    );
    expect(trackerMutations).toHaveLength(0);
  });
});
