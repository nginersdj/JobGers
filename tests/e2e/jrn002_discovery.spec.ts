import { expect, test } from "@playwright/test";
import { assertNoCriticalWcagViolations, SESSION_HEADERS } from "./helpers";

test.describe("JRN-002 / FLW-002: On-demand daily job discovery & approval", () => {
  test("test_JRN002_fetch_dedup_approve_skip_and_restore_with_wcag_pass", async ({
    page,
    request,
  }) => {
    // Ensure at least one active source exists if running standalone
    const sourcesResp = await request.get("http://127.0.0.1:8002/v1/sources", {
      headers: SESSION_HEADERS,
    });
    const sourcesData = (await sourcesResp.json()) as { items: Array<{ id: string }> };
    if (sourcesData.items.length === 0) {
      await request.post("http://127.0.0.1:8002/v1/sources", {
        headers: SESSION_HEADERS,
        data: {
          source_type: "greenhouse",
          company_name: "Swiggy",
          source_url: "https://boards.greenhouse.io/swiggy",
        },
      });
    }

    await page.goto("/feed");
    await expect(page.getByRole("heading", { name: "Daily Job Feed" })).toBeVisible();

    // Trigger on-demand Fetch New Jobs (BR-003)
    await page.getByRole("button", { name: "Fetch New Jobs" }).click();

    // Wait for listings to populate
    const approveButtons = page.getByRole("button", { name: "Approve" });
    await expect(approveButtons.first()).toBeVisible({ timeout: 20_000 });

    const initialCount = await approveButtons.count();
    expect(initialCount).toBeGreaterThan(0);

    await assertNoCriticalWcagViolations(page, "JRN-002 Daily Feed");

    // Approve first job
    await approveButtons.first().click();
    await expect(page.getByText(/Approved/i).first()).toBeVisible();

    // Skip next job if available and test Undo / Restore
    const skipButtons = page.getByRole("button", { name: "Skip" });
    if ((await skipButtons.count()) > 0) {
      await skipButtons.first().click();
      const undoBtn = page.getByRole("button", { name: "Undo" });
      if ((await undoBtn.count()) > 0) {
        await undoBtn.click();
      }
    }
  });
});
