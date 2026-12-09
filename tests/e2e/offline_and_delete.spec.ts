import { expect, test } from "@playwright/test";

test.describe("NFR-002 Offline Mode & NFR-003 <5s Full Data Delete", () => {
  test("test_NFR002_offline_mode_keeps_feed_and_tracker_readable_with_banner", async ({
    page,
    context,
  }) => {
    await page.goto("/feed");
    await expect(page.getByRole("button", { name: "Fetch New Jobs" })).toBeVisible();

    await page.getByRole("button", { name: "Tracker" }).click();
    await expect(page.getByRole("heading", { name: /Application Tracker/i })).toBeVisible();

    // Simulate browser offline state
    await context.setOffline(true);
    await expect(page.getByText(/Offline/i).first()).toBeVisible({ timeout: 10_000 });
    await expect(page.getByRole("button", { name: "Check Emails" })).toBeDisabled();

    // Navigate to Daily Feed offline; cached/local view remains readable and Fetch is disabled
    await page.getByRole("button", { name: "Daily Feed" }).click();
    await expect(page.getByRole("button", { name: "Fetch New Jobs" })).toBeDisabled();

    await context.setOffline(false);
  });

  test("test_NFR003_FR009_AC2_clear_all_personal_data_completes_under_5s", async ({ page }) => {
    await page.goto("/settings");
    await expect(page.getByRole("heading", { name: "Workspace Settings" })).toBeVisible();

    await page.getByRole("button", { name: "Clear All Personal Data" }).click();
    const confirmBtn = page.getByRole("button", { name: "Confirm Clear All Data" });
    await expect(confirmBtn).toBeVisible();

    const startedMs = Date.now();
    await confirmBtn.click();
    await expect(page.getByText(/cleared|deleted|0 records/i).first()).toBeVisible({
      timeout: 5_000,
    });
    const elapsedMs = Date.now() - startedMs;
    expect(elapsedMs).toBeLessThan(5_000);
  });
});
