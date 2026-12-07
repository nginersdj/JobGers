import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { PackWorkspacePage } from "./index";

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

const JOB_ID = "0193a5b0-0000-7000-8000-000000000201";
const PACK_ID = "0193a5b0-0000-7000-8000-000000000301";
const BULLET_ID_1 = "0193a5b0-0000-7000-8000-000000000401";
const BULLET_ID_2 = "0193a5b0-0000-7000-8000-000000000402";
const TRACKER_APP_ID = "0193a5b0-0000-7000-8000-000000000501";

const MOCK_PROFILE_RESPONSE = {
  profile: {
    id: "0193a5b0-0000-7000-8000-000000000001",
    full_name: "Aarav Sharma",
    email: "aarav@example.in",
    phone: "+91-9876543210",
    target_titles: ["Senior Backend Engineer"],
    preferred_locations: { cities: ["Bengaluru"], remote_india: true },
    experience_level: "Senior",
    min_salary_inr: 3200000,
    exclusions: [],
    source_blob_path: null,
    updated_at: "2026-12-07T09:00:00Z",
  },
  bullets: [
    {
      id: BULLET_ID_1,
      profile_id: "0193a5b0-0000-7000-8000-000000000001",
      section_type: "experience",
      org_or_title: "Flipkart - Senior Software Engineer",
      date_range: "2022-2026",
      content_text:
        "Architected high-throughput payment settlement pipeline handling 12k RPS.",
      skills_tags: ["Python", "Kafka", "PostgreSQL"],
      sort_order: 0,
    },
    {
      id: BULLET_ID_2,
      profile_id: "0193a5b0-0000-7000-8000-000000000001",
      section_type: "experience",
      org_or_title: "Razorpay - Software Engineer",
      date_range: "2020-2022",
      content_text:
        "Reduced p99 checkout API latency by 38% using Redis read-through caching.",
      skills_tags: ["Go", "Redis", "Distributed Systems"],
      sort_order: 1,
    },
  ],
  bullet_count: 2,
};

const MOCK_JOB_LISTING = {
  id: JOB_ID,
  source_id: "0193a5b0-0000-7000-8000-000000000101",
  title: "Senior Backend Engineer",
  company: "Razorpay",
  location_india: "Bengaluru, India",
  salary_inr_min: 3500000,
  salary_inr_max: 4800000,
  job_url: "https://jobs.razorpay.com/roles/senior-backend",
  description_text: "Build high-throughput payment pipelines.",
  status: "Approved",
  first_seen_at: "2026-12-07T07:00:00Z",
  archived_at: null,
  age_days: 0,
};

const PACK_V1 = {
  id: PACK_ID,
  job_listing_id: JOB_ID,
  version_num: 1,
  status: "Ready",
  selected_bullet_ids: [BULLET_ID_1, BULLET_ID_2],
  resume_tex_source:
    "\\section{Experience}\n\\item Architected high-throughput payment settlement pipeline handling 12k RPS.",
  cover_letter_text:
    "Dear Razorpay Hiring Team, I am excited to apply for Senior Backend Engineer.",
  recommended_skills: ["Python", "Kafka", "Distributed Systems"],
  guidance_prompt: null,
  pdf_blob_path: null,
  llm_provider_used: "anthropic",
  token_cost_usd: 0.02,
  created_at: "2026-12-07T11:00:00Z",
};

const PACK_V2 = {
  ...PACK_V1,
  version_num: 2,
  status: "Ready",
  resume_tex_source:
    "\\section{Experience}\n\\item Distributed Systems: Architected 12k RPS payment pipeline and cut p99 latency by 38%.",
  cover_letter_text:
    "Dear Razorpay Hiring Team, my distributed systems background aligns with your Senior Backend Engineer role.",
  guidance_prompt: "Emphasize distributed systems points",
  created_at: "2026-12-07T11:05:00Z",
};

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

function setupUserWithClipboard() {
  const user = userEvent.setup();
  const writeTextMock = vi
    .spyOn(navigator.clipboard, "writeText")
    .mockResolvedValue(undefined);
  return { user, writeTextMock };
}

describe("Application Pack Workspace (PH-13 / FR-005, FR-006, BR-001, BR-004)", () => {
  let createObjectUrlMock: ReturnType<typeof vi.fn<(obj: Blob | MediaSource) => string>>;
  let revokeObjectUrlMock: ReturnType<typeof vi.fn<(url: string) => void>>;

  beforeEach(() => {
    vi.clearAllMocks();
    window.history.pushState(
      {},
      "",
      `/pack?jobId=${JOB_ID}&job_listing_id=${JOB_ID}`,
    );

    createObjectUrlMock = vi
      .fn<(obj: Blob | MediaSource) => string>()
      .mockReturnValue("blob:http://127.0.0.1:3000/mock-pack-blob");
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
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("test_FR005_AC1_generates_pack_and_displays_master_bullet_truthfulness_mapping", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/profile/v1/profile") && method === "GET") {
        return jsonResponse(MOCK_PROFILE_RESPONSE, 200);
      }
      if (url.includes("/api/discovery/v1/jobs") && method === "GET") {
        return jsonResponse({ items: [MOCK_JOB_LISTING], next_cursor: null }, 200);
      }
      if (url.includes("/api/pack/v1/packs/generate") && method === "POST") {
        return jsonResponse(PACK_V1, 201);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<PackWorkspacePage />);

    const generateButton = await screen.findByRole("button", {
      name: /generate application pack/i,
    });
    await user.click(generateButton);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/pack/v1/packs/generate"),
        expect.objectContaining({ method: "POST" }),
      );
    });

    await waitFor(() => {
      expect(
        screen.getByDisplayValue(/Architected high-throughput payment settlement pipeline/i),
      ).toBeInTheDocument();
    });

    // Cover letter may be visible side-by-side or inside a tab
    const coverLetterTab = screen.queryByRole("tab", { name: /cover letter/i });
    if (coverLetterTab && !screen.queryByDisplayValue(/Dear Razorpay Hiring Team/i)) {
      await user.click(coverLetterTab);
    }
    expect(
      await screen.findByDisplayValue(/Dear Razorpay Hiring Team/i),
    ).toBeInTheDocument();

    // Recommended skills
    const skillsTab = screen.queryByRole("tab", { name: /skills/i });
    if (skillsTab && !screen.queryByText("Distributed Systems")) {
      await user.click(skillsTab);
    }
    expect(await screen.findByText("Python")).toBeInTheDocument();
    expect(screen.getByText("Kafka")).toBeInTheDocument();
    expect(screen.getByText("Distributed Systems")).toBeInTheDocument();

    // BR-001 selected master-bullet truthfulness mapping panel
    const hasBulletMapping =
      screen.queryByText(new RegExp(BULLET_ID_1)) !== null ||
      screen.queryByText(/Flipkart - Senior Software Engineer/i) !== null ||
      screen.queryByText(/2 master bullets|2 bullets selected|BR-001/i) !== null;
    expect(hasBulletMapping).toBe(true);
  });

  it("test_FR005_AC2_EC005_opens_manual_jd_modal_on_422_jd_unreadable", async () => {
    const user = userEvent.setup();
    let generateCallCount = 0;

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/profile/v1/profile") && method === "GET") {
        return jsonResponse(MOCK_PROFILE_RESPONSE, 200);
      }
      if (url.includes("/api/discovery/v1/jobs") && method === "GET") {
        return jsonResponse({ items: [MOCK_JOB_LISTING], next_cursor: null }, 200);
      }
      if (url.includes("/api/pack/v1/packs/generate") && method === "POST") {
        generateCallCount += 1;
        const body = parseJsonBody(init);
        if (generateCallCount === 1 && !body.manual_jd_text) {
          return problemResponse(
            422,
            "JD_UNREADABLE",
            "Job Description Unreadable",
            "Could not extract readable job description from external URL.",
          );
        }
        return jsonResponse(PACK_V1, 201);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<PackWorkspacePage />);

    const generateButton = await screen.findByRole("button", {
      name: /generate application pack/i,
    });
    await user.click(generateButton);

    const modal = await screen.findByRole("dialog");
    const jdInput = within(modal).getByRole("textbox");
    await user.type(
      jdInput,
      "Looking for a Senior Backend Engineer with Python, Kafka, and distributed systems experience.",
    );

    const submitManualButton = within(modal).getByRole("button", {
      name: /generate|submit/i,
    });
    await user.click(submitManualButton);

    await waitFor(() => {
      const generateCalls = fetchMock.mock.calls.filter(([req]) =>
        getRequestUrl(req).includes("/api/pack/v1/packs/generate"),
      );
      expect(generateCalls.length).toBe(2);
      const secondBody = parseJsonBody(generateCalls[1]?.[1]);
      expect(secondBody.manual_jd_text).toContain("Senior Backend Engineer");
    });

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(
      await screen.findByDisplayValue(/Architected high-throughput payment settlement pipeline/i),
    ).toBeInTheDocument();
  });

  it("test_FR006_AC1_regenerate_with_300_char_cap_and_revert_version", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/profile/v1/profile") && method === "GET") {
        return jsonResponse(MOCK_PROFILE_RESPONSE, 200);
      }
      if (url.includes("/api/discovery/v1/jobs") && method === "GET") {
        return jsonResponse({ items: [MOCK_JOB_LISTING], next_cursor: null }, 200);
      }
      if (url.includes("/api/pack/v1/packs/generate") && method === "POST") {
        return jsonResponse(PACK_V1, 201);
      }
      if (url.includes(`/api/pack/v1/packs/${PACK_ID}/regenerate`) && method === "POST") {
        return jsonResponse(PACK_V2, 201);
      }
      if (url.includes(`/api/pack/v1/packs/${PACK_ID}/revert`) && method === "POST") {
        return jsonResponse(PACK_V1, 200);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<PackWorkspacePage />);

    await user.click(
      await screen.findByRole("button", { name: /generate application pack/i }),
    );
    await screen.findByDisplayValue(/Architected high-throughput payment settlement pipeline/i);

    const guidanceInput = screen.getByLabelText(/guidance|regeneration/i) as HTMLInputElement | HTMLTextAreaElement;
    const overLimitGuidance = "A".repeat(315);
    await user.clear(guidanceInput);
    await user.type(guidanceInput, overLimitGuidance);

    // Enforces <= 300 chars either via maxLength truncation or validation error blocking submit
    if (guidanceInput.value.length <= 300) {
      expect(guidanceInput.value.length).toBeLessThanOrEqual(300);
    } else {
      const regenBtnBlocked = screen.getByRole("button", { name: /^regenerate$/i });
      expect(
        regenBtnBlocked.hasAttribute("disabled") ||
          screen.queryByText(/300/i) !== null,
      ).toBe(true);
    }

    await user.clear(guidanceInput);
    await user.type(guidanceInput, "Emphasize distributed systems points");

    const regenButton = screen.getByRole("button", { name: /^regenerate$/i });
    await user.click(regenButton);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/api/pack/v1/packs/${PACK_ID}/regenerate`),
        expect.objectContaining({
          method: "POST",
          body: expect.stringContaining("Emphasize distributed systems points"),
        }),
      );
    });

    expect(
      await screen.findByDisplayValue(/Distributed Systems: Architected 12k RPS/i),
    ).toBeInTheDocument();

    const revertButton = screen.getByRole("button", { name: /revert/i });
    await user.click(revertButton);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/api/pack/v1/packs/${PACK_ID}/revert`),
        expect.objectContaining({ method: "POST" }),
      );
    });

    expect(
      await screen.findByDisplayValue(/Architected high-throughput payment settlement pipeline/i),
    ).toBeInTheDocument();
  });

  it("test_FR006_AC2_preserves_unsaved_edits_on_error_and_copies_with_confirmation", async () => {
    const { user, writeTextMock } = setupUserWithClipboard();
    let failNextPatch = false;

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/profile/v1/profile") && method === "GET") {
        return jsonResponse(MOCK_PROFILE_RESPONSE, 200);
      }
      if (url.includes("/api/discovery/v1/jobs") && method === "GET") {
        return jsonResponse({ items: [MOCK_JOB_LISTING], next_cursor: null }, 200);
      }
      if (url.includes("/api/pack/v1/packs/generate") && method === "POST") {
        return jsonResponse(PACK_V1, 201);
      }
      if (url.includes(`/api/pack/v1/packs/${PACK_ID}`) && method === "PATCH") {
        if (failNextPatch) {
          return problemResponse(
            503,
            "SERVICE_UNAVAILABLE",
            "Service Unavailable",
            "Failed to save pack edits.",
          );
        }
        const body = parseJsonBody(init);
        return jsonResponse(
          {
            ...PACK_V1,
            status: "Edited",
            resume_tex_source: body.resume_tex_source ?? PACK_V1.resume_tex_source,
            cover_letter_text: body.cover_letter_text ?? PACK_V1.cover_letter_text,
            recommended_skills: body.recommended_skills ?? PACK_V1.recommended_skills,
          },
          200,
        );
      }
      if (url.includes(`/api/pack/v1/packs/${PACK_ID}/regenerate`) && method === "POST") {
        return problemResponse(
          503,
          "LLM_UNAVAILABLE",
          "LLM Unavailable",
          "Upstream LLM timed out.",
        );
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<PackWorkspacePage />);

    await user.click(
      await screen.findByRole("button", { name: /generate application pack/i }),
    );
    const resumeEditor = (await screen.findByDisplayValue(
      /Architected high-throughput payment settlement pipeline/i,
    )) as HTMLTextAreaElement;

    // 1. Edit & save successfully via PATCH
    await user.clear(resumeEditor);
    await user.type(resumeEditor, "SAVED_RESUME_EDIT_LINE");
    const saveButton = screen.getByRole("button", { name: /save/i });
    await user.click(saveButton);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/api/pack/v1/packs/${PACK_ID}`),
        expect.objectContaining({
          method: "PATCH",
          body: expect.stringContaining("SAVED_RESUME_EDIT_LINE"),
        }),
      );
    });

    // 2. Make another edit, fail PATCH, verify unsaved edits are preserved
    failNextPatch = true;
    await user.type(resumeEditor, " UNSAVED_CUSTOM_EDIT_KEEP_ME");
    await user.click(saveButton);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
    expect(resumeEditor.value).toContain("UNSAVED_CUSTOM_EDIT_KEEP_ME");

    // 3. Fail regenerate, verify unsaved edits are still preserved
    const guidanceInput = screen.getByLabelText(/guidance|regeneration/i);
    await user.type(guidanceInput, "Shorten summary");
    await user.click(screen.getByRole("button", { name: /^regenerate$/i }));

    await waitFor(() => {
      expect(resumeEditor.value).toContain("UNSAVED_CUSTOM_EDIT_KEEP_ME");
    });

    // 4. Copy Cover Letter and Copy Skills show "Copied!" confirmation
    const copyCoverLetterBtn = screen.getByRole("button", {
      name: /copy cover letter/i,
    });
    await user.click(copyCoverLetterBtn);
    await waitFor(() => {
      expect(writeTextMock).toHaveBeenCalledWith(
        expect.stringContaining("Dear Razorpay Hiring Team"),
      );
    });
    expect(await screen.findByText(/copied!/i)).toBeInTheDocument();

    const copySkillsBtn = screen.getByRole("button", {
      name: /copy skills/i,
    });
    await user.click(copySkillsBtn);
    await waitFor(() => {
      expect(writeTextMock).toHaveBeenCalledWith(
        expect.stringContaining("Python"),
      );
    });
    expect(screen.getAllByText(/copied!/i).length).toBeGreaterThanOrEqual(1);
  });

  it("test_FR006_AC3_pdf_export_and_tex_plain_text_fallback_on_500", async () => {
    const { user, writeTextMock } = setupUserWithClipboard();
    let exportAttempts = 0;

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/profile/v1/profile") && method === "GET") {
        return jsonResponse(MOCK_PROFILE_RESPONSE, 200);
      }
      if (url.includes("/api/discovery/v1/jobs") && method === "GET") {
        return jsonResponse({ items: [MOCK_JOB_LISTING], next_cursor: null }, 200);
      }
      if (url.includes("/api/pack/v1/packs/generate") && method === "POST") {
        return jsonResponse(PACK_V1, 201);
      }
      if (url.includes(`/api/pack/v1/packs/${PACK_ID}/export/pdf`) && method === "POST") {
        exportAttempts += 1;
        if (exportAttempts === 1) {
          return new Response("%PDF-1.4 mock", {
            status: 200,
            headers: { "Content-Type": "application/pdf" },
          });
        }
        return problemResponse(
          500,
          "PDF_RENDER_FAILED",
          "PDF Render Failed",
          "Tectonic failed to compile LaTeX document.",
        );
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<PackWorkspacePage />);

    // Export buttons disabled before a pack exists
    const downloadResumePdfBefore = await screen.findByRole("button", {
      name: /download resume pdf/i,
    });
    expect(downloadResumePdfBefore).toBeDisabled();

    // Generate pack
    await user.click(
      screen.getByRole("button", { name: /generate application pack/i }),
    );
    const resumeEditor = (await screen.findByDisplayValue(
      /Architected high-throughput payment settlement pipeline/i,
    )) as HTMLTextAreaElement;

    // Successful PDF export
    const downloadResumePdfBtn = screen.getByRole("button", {
      name: /download resume pdf/i,
    });
    expect(downloadResumePdfBtn).toBeEnabled();
    await user.click(downloadResumePdfBtn);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/api/pack/v1/packs/${PACK_ID}/export/pdf`),
        expect.objectContaining({ method: "POST" }),
      );
      expect(createObjectUrlMock).toHaveBeenCalled();
    });

    // Make an unsaved edit, then trigger 500 PDF_RENDER_FAILED
    await user.type(resumeEditor, " KEEP_UNSAVED_DURING_PDF_ERROR");
    await user.click(downloadResumePdfBtn);

    const downloadTexBtn = await screen.findByRole("button", {
      name: /download \.tex source/i,
    });
    const copyPlainTextBtn = await screen.findByRole("button", {
      name: /copy plain text/i,
    });

    expect(resumeEditor.value).toContain("KEEP_UNSAVED_DURING_PDF_ERROR");

    await user.click(downloadTexBtn);
    expect(createObjectUrlMock).toHaveBeenCalledTimes(2);

    await user.click(copyPlainTextBtn);
    await waitFor(() => {
      expect(writeTextMock).toHaveBeenCalledWith(
        expect.stringContaining("KEEP_UNSAVED_DURING_PDF_ERROR"),
      );
    });
  });

  it("test_BR004_mark_applied_creates_tracker_entry_and_withdraw_skip_never_posts", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = getRequestUrl(input);
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/api/profile/v1/profile") && method === "GET") {
        return jsonResponse(MOCK_PROFILE_RESPONSE, 200);
      }
      if (url.includes("/api/discovery/v1/jobs") && method === "GET") {
        return jsonResponse({ items: [MOCK_JOB_LISTING], next_cursor: null }, 200);
      }
      if (url.includes("/api/pack/v1/packs/generate") && method === "POST") {
        return jsonResponse(PACK_V1, 201);
      }
      if (url.includes("/api/tracker/v1/applications") && method === "POST") {
        const body = parseJsonBody(init);
        return jsonResponse(
          {
            id: TRACKER_APP_ID,
            job_listing_id: body.job_listing_id ?? JOB_ID,
            application_pack_id: body.application_pack_id ?? PACK_ID,
            company: body.company ?? "Razorpay",
            role_title: body.role_title ?? "Senior Backend Engineer",
            job_url: body.job_url ?? MOCK_JOB_LISTING.job_url,
            applied_at: body.applied_at ?? "2026-12-07T12:00:00Z",
            status: "Applied",
            notes: body.notes ?? null,
            timeline: [
              {
                timestamp: "2026-12-07T12:00:00Z",
                event: "Applied",
                detail: "Marked as Applied from Pack Workspace",
              },
            ],
            last_status_change_at: "2026-12-07T12:00:00Z",
            days_since_update: 0,
          },
          201,
        );
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<PackWorkspacePage />);

    await user.click(
      await screen.findByRole("button", { name: /generate application pack/i }),
    );
    await screen.findByDisplayValue(/Architected high-throughput payment settlement pipeline/i);

    // 1. Open ApplyConfirmModal and click "Withdraw / Skip" -> must NOT post to /v1/applications
    const openApplyBtn = screen.getByRole("button", {
      name: /apply|mark as applied/i,
    });
    await user.click(openApplyBtn);

    const modal = await screen.findByRole("dialog");
    const withdrawBtn = within(modal).getByRole("button", {
      name: /withdraw \/ skip/i,
    });
    await user.click(withdrawBtn);

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    const trackerPostsAfterSkip = fetchMock.mock.calls.filter(
      ([req, init]) =>
        getRequestUrl(req).includes("/api/tracker/v1/applications") &&
        (init?.method?.toUpperCase() ?? "GET") === "POST",
    );
    expect(trackerPostsAfterSkip.length).toBe(0);

    // 2. Re-open ApplyConfirmModal, set optional date if present, and click "Mark as Applied"
    await user.click(
      screen.getByRole("button", { name: /apply|mark as applied/i }),
    );
    const reopenedModal = await screen.findByRole("dialog");

    const dateInput = within(reopenedModal).queryByLabelText(/date|applied/i);
    if (dateInput) {
      await user.clear(dateInput);
      await user.type(dateInput, "2026-12-07");
    }

    const confirmApplyBtn = within(reopenedModal).getByRole("button", {
      name: /mark as applied/i,
    });
    await user.click(confirmApplyBtn);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/tracker/v1/applications"),
        expect.objectContaining({
          method: "POST",
          body: expect.stringContaining("Razorpay"),
        }),
      );
    });
  });
});
