import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { SetupWizard } from "./SetupWizard";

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

const SAMPLE_BULLETS = [
  {
    id: "0193a5b0-0000-7000-8000-000000000010",
    profile_id: "0193a5b0-0000-7000-8000-000000000001",
    section_type: "experience",
    org_or_title: "Acme India — Senior Software Engineer",
    date_range: "2022–2026",
    content_text: "Led microservices migration reducing p99 API latency by 42%.",
    skills_tags: ["Python", "FastAPI", "SQLite"],
    sort_order: 0,
  },
];

const SAMPLE_PROFILE_RESPONSE = {
  profile: {
    id: "0193a5b0-0000-7000-8000-000000000001",
    full_name: "Aarav Sharma",
    email: "aarav@example.in",
    phone: null,
    target_titles: ["Senior Backend Engineer"],
    preferred_locations: {
      cities: ["Bengaluru"],
      remote_india: true,
    },
    experience_level: "Senior",
    min_salary_inr: 2500000,
    exclusions: [],
    source_blob_path: null,
    updated_at: "2026-12-07T10:30:00Z",
  },
  bullets: SAMPLE_BULLETS,
  bullet_count: 1,
};

function createEmptyProfileResponse() {
  return new Response(
    JSON.stringify({
      profile: {
        id: "0193a5b0-0000-7000-8000-000000000001",
        full_name: "",
        email: "",
        phone: null,
        target_titles: [],
        preferred_locations: { cities: [], remote_india: false },
        experience_level: "Mid",
        min_salary_inr: null,
        exclusions: [],
        source_blob_path: null,
        updated_at: "2026-12-07T10:00:00Z",
      },
      bullets: [],
      bullet_count: 0,
    }),
    { status: 200, headers: { "Content-Type": "application/json" } },
  );
}

describe("SetupWizard (JRN-001 / FR-001)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("test_FR001_AC1_valid_resume_upload_shows_profile_ready_and_bullets", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/v1/profile/resume/upload") && method === "POST") {
        return new Response(
          JSON.stringify({ bullets: SAMPLE_BULLETS, bullet_count: 1 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/v1/profile") && method === "PUT") {
        return new Response(JSON.stringify(SAMPLE_PROFILE_RESPONSE), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return createEmptyProfileResponse();
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<SetupWizard />);

    const nameInput = await screen.findByLabelText(/full name/i);
    await user.clear(nameInput);
    await user.type(nameInput, "Aarav Sharma");

    const emailInput = screen.getByLabelText(/email/i);
    await user.clear(emailInput);
    await user.type(emailInput, "aarav@example.in");

    const titlesInput = screen.getByLabelText(/target.*title/i);
    await user.clear(titlesInput);
    await user.type(titlesInput, "Senior Backend Engineer");

    const locationsInput = screen.getByLabelText(/cit|location/i);
    await user.clear(locationsInput);
    await user.type(locationsInput, "Bengaluru");

    const savePrefsBtn = screen.getByRole("button", {
      name: /save.*profile|save.*preferences/i,
    });
    await user.click(savePrefsBtn);

    const fileInput = screen.getByLabelText(/resume.*file|upload.*resume/i);
    const validFile = new File(
      ["Led microservices migration reducing p99 API latency by 42%."],
      "master-resume.txt",
      { type: "text/plain" },
    );
    await user.upload(fileInput, validFile);

    const uploadBtn = screen.queryByRole("button", { name: /upload.*resume/i });
    if (uploadBtn) {
      await user.click(uploadBtn);
    }

    await waitFor(() => {
      expect(screen.getByText(/Profile Ready/i)).toBeInTheDocument();
    });
    expect(
      screen.getByText(
        /Led microservices migration reducing p99 API latency by 42%/i,
      ),
    ).toBeInTheDocument();
  });

  it("test_FR001_AC2_invalid_resume_upload_preserves_preferences", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/v1/profile/resume/upload") && method === "POST") {
        return new Response(
          JSON.stringify({
            type: "https://jobgers.local/errors/INVALID_RESUME_FILE",
            title: "Invalid Resume File",
            status: 422,
            detail:
              "The uploaded resume file is empty or unreadable. Please try another file.",
            error_code: "INVALID_RESUME_FILE",
            correlation_id: "22222222-2222-4222-8222-222222222222",
          }),
          {
            status: 422,
            headers: { "Content-Type": "application/problem+json" },
          },
        );
      }
      return createEmptyProfileResponse();
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<SetupWizard />);

    const titlesInput = await screen.findByLabelText(/target.*title/i);
    await user.clear(titlesInput);
    await user.type(titlesInput, "Staff Platform Engineer");

    const locationsInput = screen.getByLabelText(/cit|location/i);
    await user.clear(locationsInput);
    await user.type(locationsInput, "Pune, Bengaluru");

    const fileInput = screen.getByLabelText(/resume.*file|upload.*resume/i);
    const corruptFile = new File(["corrupt-binary"], "broken.pdf", {
      type: "application/pdf",
    });
    await user.upload(fileInput, corruptFile);

    const uploadBtn = screen.queryByRole("button", { name: /upload.*resume/i });
    if (uploadBtn) {
      await user.click(uploadBtn);
    }

    await waitFor(() => {
      expect(screen.getByText(/empty or unreadable/i)).toBeInTheDocument();
    });

    expect(titlesInput).toHaveValue("Staff Platform Engineer");
    expect(locationsInput).toHaveValue("Pune, Bengaluru");
  });

  it("test_EC004_oversized_resume_file_blocked_client_side", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async () => {
      return createEmptyProfileResponse();
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<SetupWizard />);

    const titlesInput = await screen.findByLabelText(/target.*title/i);
    await user.clear(titlesInput);
    await user.type(titlesInput, "Principal Engineer");

    const locationsInput = screen.getByLabelText(/cit|location/i);
    await user.clear(locationsInput);
    await user.type(locationsInput, "Hyderabad");

    const fileInput = screen.getByLabelText(/resume.*file|upload.*resume/i);
    const oversizedFile = new File(["x"], "oversized-resume.pdf", {
      type: "application/pdf",
    });
    Object.defineProperty(oversizedFile, "size", {
      value: 10 * 1024 * 1024 + 1024,
    });

    const initialCallCount = fetchMock.mock.calls.length;
    await user.upload(fileInput, oversizedFile);

    const uploadBtn = screen.queryByRole("button", { name: /upload.*resume/i });
    if (uploadBtn && !uploadBtn.hasAttribute("disabled")) {
      await user.click(uploadBtn);
    }

    await waitFor(() => {
      expect(screen.getByText(/10\s*MB/i)).toBeInTheDocument();
    });

    const uploadCalls = fetchMock.mock.calls
      .slice(initialCallCount)
      .filter(([input]) =>
        (typeof input === "string" ? input : input.toString()).includes(
          "/resume/upload",
        ),
      );
    expect(uploadCalls).toHaveLength(0);
    expect(titlesInput).toHaveValue("Principal Engineer");
    expect(locationsInput).toHaveValue("Hyderabad");
  });
});
