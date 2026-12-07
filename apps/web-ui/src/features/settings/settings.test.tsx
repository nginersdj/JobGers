import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { SettingsPage } from "./SettingsPage";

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

describe("SettingsPage (FR-009.AC2 / API-003)", () => {
  const originalCreateObjectURL = URL.createObjectURL;
  const originalRevokeObjectURL = URL.revokeObjectURL;

  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
    Object.defineProperty(URL, "createObjectURL", {
      value: originalCreateObjectURL,
      configurable: true,
      writable: true,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      value: originalRevokeObjectURL,
      configurable: true,
      writable: true,
    });
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("test_FR009_AC2_clear_all_personal_data_requires_confirmation_and_calls_api003", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/v1/data/clear-all") && method === "POST") {
        return new Response(
          JSON.stringify({
            cleared_services: [
              "SVC-001",
              "SVC-002",
              "SVC-003",
              "SVC-004",
              "SVC-005",
              "SVC-006",
              "SVC-007",
            ],
            elapsed_ms: 350,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<SettingsPage />);

    const triggerButton = screen.getByRole("button", {
      name: /clear all personal data/i,
    });
    await user.click(triggerButton);

    const clearCallsBeforeConfirm = fetchMock.mock.calls.filter(([input]) =>
      (typeof input === "string" ? input : input.toString()).includes(
        "/v1/data/clear-all",
      ),
    );
    expect(clearCallsBeforeConfirm).toHaveLength(0);

    const dialog = await screen.findByRole("dialog");
    const confirmButton = within(dialog).getByRole("button", {
      name: /confirm|yes|permanently/i,
    });
    await user.click(confirmButton);

    await waitFor(() => {
      const clearCalls = fetchMock.mock.calls.filter(([input]) =>
        (typeof input === "string" ? input : input.toString()).includes(
          "/api/profile/v1/data/clear-all",
        ),
      );
      expect(clearCalls).toHaveLength(1);
      const [, init] = clearCalls[0]!;
      expect(init?.method?.toUpperCase()).toBe("POST");
      expect(JSON.parse(String(init?.body ?? "{}"))).toEqual({ confirm: true });
    });

    await waitFor(() => {
      expect(
        screen.getByText(/cleared|permanently removed|deleted/i),
      ).toBeInTheDocument();
    });
  });

  it("test_FR009_AC2_clear_all_error_allows_retry_and_debug_bundle_downloads", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (url.includes("/v1/data/clear-all") && method === "POST") {
        return new Response(
          JSON.stringify({
            type: "https://jobgers.local/errors/PARTIAL_CLEAR_ERROR",
            title: "Partial Clear Error",
            status: 500,
            detail:
              "Could not clear data in unreachable service: SVC-004 (tracker-service).",
            error_code: "PARTIAL_CLEAR_ERROR",
            correlation_id: "33333333-3333-4333-8333-333333333333",
            details: { failed_services: ["SVC-004"] },
          }),
          {
            status: 500,
            headers: { "Content-Type": "application/problem+json" },
          },
        );
      }

      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const createObjectUrlMock = vi.fn(() => "blob:http://127.0.0.1/bundle");
    const revokeObjectUrlMock = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      value: createObjectUrlMock,
      configurable: true,
      writable: true,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      value: revokeObjectUrlMock,
      configurable: true,
      writable: true,
    });
    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});

    renderWithQuery(<SettingsPage />);

    const triggerButton = screen.getByRole("button", {
      name: /clear all personal data/i,
    });
    await user.click(triggerButton);

    const dialog = await screen.findByRole("dialog");
    const confirmButton = within(dialog).getByRole("button", {
      name: /confirm|yes|permanently/i,
    });
    await user.click(confirmButton);

    await waitFor(() => {
      expect(
        within(dialog).getByText(/SVC-004|unreachable service/i),
      ).toBeInTheDocument();
    });

    const retryButton = within(dialog).getByRole("button", {
      name: /retry clear all data/i,
    });
    expect(retryButton).toBeInTheDocument();
    await user.click(retryButton);

    await waitFor(() => {
      const clearCalls = fetchMock.mock.calls.filter(([input]) =>
        (typeof input === "string" ? input : input.toString()).includes(
          "/api/profile/v1/data/clear-all",
        ),
      );
      expect(clearCalls).toHaveLength(2);
    });

    const cancelButton = within(dialog).getByRole("button", {
      name: /cancel/i,
    });
    await user.click(cancelButton);

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });

    const exportButton = screen.getByRole("button", {
      name: /export debug bundle/i,
    });
    await user.click(exportButton);

    await waitFor(() => {
      expect(createObjectUrlMock).toHaveBeenCalledTimes(1);
      expect(anchorClickSpy).toHaveBeenCalledTimes(1);
    });
  });
});
