import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { formatInr, formatIstDateTime } from "./formatters";
import {
  ApiError,
  CORRELATION_HEADER,
  SESSION_HEADER,
  apiRequest,
  getSessionToken,
  setSessionToken,
} from "./apiClient";
import { useOfflineStatus } from "./useOfflineStatus";

const UUID_V4_REGEX =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

describe("shared utilities and HTTP client", () => {
  beforeEach(() => {
    setSessionToken("");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("test_NFR005_formats_inr_and_ist_dates", () => {
    expect(formatInr(2500000)).toBe("₹25,00,000");
    expect(formatInr(0)).toBe("₹0");
    expect(formatInr(125000)).toBe("₹1,25,000");

    const ist = formatIstDateTime("2026-12-07T10:30:00Z");
    expect(ist).toContain("IST");
    expect(ist).toMatch(/16:00|4:00\s*pm/i);
    expect(ist).toMatch(/0?7/);
    expect(ist).toContain("2026");
  });

  it("test_SEC001_injects_session_and_correlation_headers", async () => {
    expect(SESSION_HEADER).toBe("X-Jobgers-Session");
    expect(CORRELATION_HEADER).toBe("X-Correlation-ID");

    setSessionToken("local-session-token-123");
    expect(getSessionToken()).toBe("local-session-token-123");

    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      new Response(JSON.stringify({ status: "ok" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const response = await apiRequest<{ status: string }>("/api/profile/v1/profile");
    expect(response).toEqual({ status: "ok" });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    const firstCall = fetchMock.mock.calls[0];
    expect(firstCall).toBeDefined();
    const [requestUrl, requestInit] = firstCall!;
    expect(requestUrl).toBe("/api/profile/v1/profile");

    const headers = new Headers(requestInit?.headers);
    expect(headers.get("X-Jobgers-Session")).toBe("local-session-token-123");
    expect(headers.get("X-Correlation-ID")).toMatch(UUID_V4_REGEX);

    const problemPayload = {
      type: "https://jobgers.local/errors/INVALID_RESUME_FILE",
      title: "Invalid Resume File",
      status: 422,
      detail: "The uploaded resume file is empty or corrupted.",
      error_code: "INVALID_RESUME_FILE",
      correlation_id: "11111111-1111-4111-8111-111111111111",
    };

    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(problemPayload), {
        status: 422,
        headers: { "Content-Type": "application/problem+json" },
      }),
    );

    let caught: unknown;
    try {
      await apiRequest("/api/profile/v1/profile/resume/upload", { method: "POST" });
    } catch (error: unknown) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(ApiError);
    if (caught instanceof ApiError) {
      expect(caught.status).toBe(422);
      expect(caught.message).toContain("empty or corrupted");
    }
  });

  it("test_NFR002_offline_status_hook_tracks_browser_events", () => {
    let online = true;
    vi.spyOn(window.navigator, "onLine", "get").mockImplementation(() => online);

    const { result } = renderHook(() => useOfflineStatus());
    expect(result.current.isOffline).toBe(false);
    expect(result.current.isOnline).toBe(true);

    act(() => {
      online = false;
      window.dispatchEvent(new Event("offline"));
    });
    expect(result.current.isOffline).toBe(true);
    expect(result.current.isOnline).toBe(false);

    act(() => {
      online = true;
      window.dispatchEvent(new Event("online"));
    });
    expect(result.current.isOffline).toBe(false);
    expect(result.current.isOnline).toBe(true);
  });
});
