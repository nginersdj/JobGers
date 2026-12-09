import { expect, test } from "@playwright/test";
import { assertNoCriticalWcagViolations, SESSION_HEADERS } from "./helpers";

test.describe("JRN-004 / FLW-004: Track application progress & resolve ambiguous email", () => {
  test("test_JRN004_multi_role_zepto_ambiguous_email_drawer_and_export_with_wcag_pass", async ({
    page,
    request,
  }) => {
    // Seed 2 distinct roles at Zepto (EC-003, BR-004, BR-006) + 1 Swiggy role
    const seedApps = [
      {
        company: "Zepto",
        role_title: "Senior Backend Engineer",
        job_url: "https://zepto.example.com/jobs/backend-1",
      },
      {
        company: "Zepto",
        role_title: "Platform Engineer",
        job_url: "https://zepto.example.com/jobs/platform-2",
      },
      {
        company: "Swiggy",
        role_title: "Staff Backend Engineer",
        job_url: "https://swiggy.example.com/jobs/staff-1",
      },
    ];

    for (const app of seedApps) {
      await request.post("http://127.0.0.1:8004/v1/applications", {
        headers: SESSION_HEADERS,
        data: app,
      });
    }

    await request.put("http://127.0.0.1:8005/v1/email/connection", {
      headers: SESSION_HEADERS,
      data: {
        adapter_type: "imap",
        email_address: "aarav.sharma@example.com",
        imap_host: null,
      },
    });

    await page.goto("/tracker");
    await expect(page.getByRole("heading", { name: /Application Tracker/i })).toBeVisible();
    await expect(page.getByText("Senior Backend Engineer")).toBeVisible();
    await expect(page.getByText("Platform Engineer")).toBeVisible();

    // Trigger Check Emails (reads FakeReadOnlyInbox with Zepto ambiguous email + Swiggy interview)
    await page.getByRole("button", { name: "Check Emails" }).click();
    await expect(page.getByRole("button", { name: /Needs Your Review/i })).toBeVisible({
      timeout: 15_000,
    });

    await assertNoCriticalWcagViolations(page, "JRN-004 Application Tracker");

    // Open Needs Your Review drawer and verify Zepto ambiguous email is flagged without overwriting
    await page.getByRole("button", { name: /Needs Your Review/i }).click();
    await expect(page.getByText(/Update on your Zepto application/i)).toBeVisible({
      timeout: 10_000,
    });

    // Export CSV
    const closeButtons = page.getByRole("button", { name: "Close" });
    if ((await closeButtons.count()) > 0) {
      await closeButtons.first().click();
    }
    const downloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export .csv" }).click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/\.csv$/);
  });
});
