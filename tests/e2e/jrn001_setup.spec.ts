import { expect, test } from "@playwright/test";
import { assertNoCriticalWcagViolations } from "./helpers";

test.describe("JRN-001 / FLW-001: First-time personal workspace setup", () => {
  test("test_JRN001_setup_wizard_saves_resume_sources_and_email_with_wcag_pass", async ({
    page,
  }) => {
    await page.goto("/setup");
    await expect(page.getByRole("heading", { name: "Workspace Setup Wizard" })).toBeVisible();

    // 1A: Paste extended master resume
    await page.getByRole("button", { name: "Paste Text" }).click();
    await page
      .locator("#master-resume-text")
      .fill(
        [
          "Aarav Sharma | Bengaluru, India | aarav.sharma@example.com",
          "Experience: Senior Backend Engineer at FinStack India (2022-2025)",
          "- Built high-throughput FastAPI microservices handling 12,000 req/min on AWS.",
          "- Designed PostgreSQL and SQLite WAL outbox pipelines with 99.95% delivery reliability.",
          "Skills: Python, FastAPI, SQLite, Distributed Systems, Docker",
        ].join("\n"),
      );
    await page.getByRole("button", { name: "Save Pasted Resume" }).click();
    await expect(page.getByText(/Parsed Resume Points/i)).toBeVisible();

    // 1B: Save India job search preferences
    await page.locator("#pref-full-name").fill("Aarav Sharma");
    await page.locator("#pref-email").fill("aarav.sharma@example.com");
    await page.locator("#pref-target-titles").fill("Senior Backend Engineer, Staff Engineer");
    await page.locator("#pref-cities").fill("Bengaluru, Hyderabad");
    await page.locator("#pref-min-salary").fill("2800000");
    await page.locator("#pref-exclusions").fill("PHP, Intern");
    await page.getByRole("button", { name: "Save Profile & Preferences" }).click();
    await expect(page.getByText(/Profile Ready/i)).toBeVisible();

    await assertNoCriticalWcagViolations(page, "JRN-001 Step 1 (Profile & Resume)");

    // Step 2: Add watched job source
    await page.getByRole("button", { name: "Continue to Job Sources" }).click();
    await expect(page.getByRole("heading", { name: /Initial Watched Job Sources/i })).toBeVisible();

    // EC-004: invalid empty submission shows inline alert without losing state
    await page.getByRole("button", { name: "Add Job Source" }).click();
    await expect(page.getByRole("alert")).toContainText(/NeedsAttention/i);

    await page.locator("#source-type").selectOption("greenhouse");
    await page.locator("#source-company").fill("Razorpay");
    await page.locator("#source-url").fill("https://boards.greenhouse.io/razorpay");
    await page.getByRole("button", { name: "Add Job Source" }).click();
    await expect(page.getByText("Razorpay", { exact: true })).toBeVisible();

    // Step 3: Connect read-only email (fake adapter)
    await page.getByRole("button", { name: "Continue to Email Tracking" }).click();
    await expect(
      page.getByRole("heading", { name: /Optional Read-Only Email Connection/i }),
    ).toBeVisible();
    await page.locator("#email-address").fill("aarav.sharma@example.com");
    await page.getByRole("button", { name: "Connect Read-Only Email" }).click();
    await expect(page.getByText(/Email Tracking Connected/i)).toBeVisible();

    await assertNoCriticalWcagViolations(page, "JRN-001 Step 3 (Email Connection)");

    await page.getByRole("button", { name: /Finish & Go to Daily Feed/i }).click();
    await expect(page).toHaveURL(/\/feed/);
  });
});
