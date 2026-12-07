import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactElement } from "react";
import { NotificationBell, NotificationDrawer } from "./NotificationDrawer";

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

function NotificationCenterHarness() {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <NotificationBell onClick={() => setOpen(true)} />
      <NotificationDrawer open={open} onOpenChange={setOpen} />
    </div>
  );
}

const NOTIFICATION_ITEM_1 = {
  id: "0193a5b0-0000-7000-8000-000000000101",
  source_event_id: "evt-001-1",
  com_type: "COM-001",
  title: "Daily Fetch Complete: 24 New Openings",
  body: "Found 24 unique India engineering roles across LinkedIn and Greenhouse.",
  target_route: "/feed",
  is_read: false,
  is_dismissed: false,
  created_at: "2026-12-07T10:30:00Z",
};

const NOTIFICATION_ITEM_2 = {
  id: "0193a5b0-0000-7000-8000-000000000102",
  source_event_id: "evt-004-1",
  com_type: "COM-003",
  title: "Needs Your Review: Zepto Reply",
  body: "Ambiguous email from Zepto could match 2 tracked applications.",
  target_route: "/tracker",
  is_read: false,
  is_dismissed: false,
  created_at: "2026-12-07T09:15:00Z",
};

describe("Notification Center (FR-009.AC1 / API-013)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.history.pushState({}, "", "/");
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("test_FR009_AC1_renders_unread_badge_deep_links_dismiss_and_read_all", async () => {
    const user = userEvent.setup();
    let notifications = [NOTIFICATION_ITEM_1, NOTIFICATION_ITEM_2];
    let unreadCount = 2;

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method?.toUpperCase() ?? "GET";

      if (
        url.includes(`/v1/notifications/${NOTIFICATION_ITEM_1.id}/dismiss`) &&
        method === "PATCH"
      ) {
        notifications = notifications.filter(
          (item) => item.id !== NOTIFICATION_ITEM_1.id,
        );
        unreadCount = Math.max(0, unreadCount - 1);
        return new Response(
          JSON.stringify({
            ...NOTIFICATION_ITEM_1,
            is_dismissed: true,
            is_read: true,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      if (url.includes("/v1/notifications/read-all") && method === "POST") {
        notifications = notifications.map((item) => ({
          ...item,
          is_read: true,
        }));
        const markedRead = unreadCount;
        unreadCount = 0;
        return new Response(JSON.stringify({ marked_read: markedRead }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      return new Response(
        JSON.stringify({
          unread_count: unreadCount,
          items: notifications,
          next_cursor: null,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<NotificationCenterHarness />);

    const bellButton = await screen.findByRole("button", {
      name: /notifications/i,
    });
    await waitFor(() => {
      expect(within(bellButton).getByText("2")).toBeInTheDocument();
    });

    await user.click(bellButton);

    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText("Daily Fetch Complete: 24 New Openings"),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText("Needs Your Review: Zepto Reply"),
    ).toBeInTheDocument();

    const istTimestamps = within(dialog).getAllByText(/IST/);
    expect(istTimestamps.length).toBeGreaterThanOrEqual(2);

    const deepLinkButtons = within(dialog).getAllByRole("button", {
      name: /open|view|go to/i,
    });
    await user.click(deepLinkButtons[0]!);
    expect(window.location.pathname).toBe("/feed");

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });

    await user.click(bellButton);
    const reopenedDialog = await screen.findByRole("dialog");

    const dismissButtons = within(reopenedDialog).getAllByRole("button", {
      name: /dismiss/i,
    });
    await user.click(dismissButtons[0]!);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(
          `/api/notifications/v1/notifications/${NOTIFICATION_ITEM_1.id}/dismiss`,
        ),
        expect.objectContaining({ method: "PATCH" }),
      );
    });

    const markAllReadButton = within(reopenedDialog).getByRole("button", {
      name: /mark all read/i,
    });
    await user.click(markAllReadButton);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/notifications/v1/notifications/read-all"),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("test_FR009_AC1_empty_notification_state", async () => {
    const user = userEvent.setup();

    const fetchMock = vi.fn<typeof fetch>(async () => {
      return new Response(
        JSON.stringify({
          unread_count: 0,
          items: [],
          next_cursor: null,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<NotificationCenterHarness />);

    const bellButton = await screen.findByRole("button", {
      name: /notifications/i,
    });
    await user.click(bellButton);

    const dialog = await screen.findByRole("dialog");
    await waitFor(() => {
      expect(
        within(dialog).getByText("No new notifications."),
      ).toBeInTheDocument();
    });
  });
});
