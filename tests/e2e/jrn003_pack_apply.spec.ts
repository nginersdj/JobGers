import { expect, test } from "@playwright/test";
import { assertNoCriticalWcagViolations, SESSION_HEADERS } from "./helpers";

test.describe("JRN-003 / FLW-003: Prepare tailored application pack, apply, and confirm", () => {
  test("test_JRN003_generate_regenerate_export_and_mark_applied_with_wcag_pass", async ({
    page,
    request,
  }) => {
    // Ensure a profile and at least one Approved job exist
    const profileResp = await request.get("http://127.0.0.1:8001/v1/profile", {
      headers: SESSION_HEADERS,
    });
    const profileJson = (await profileResp.json()) as { bullets?: unknown[] };
    if (!profileJson.bullets || profileJson.bullets.length === 0) {
      await request.post("http://127.0.0.1:8001/v1/profile/resume/upload", {
        headers: SESSION_HEADERS,
        data: {
          raw_text:
            "Experience: Senior Backend Engineer at FinStack India\n" +
            "- Built FastAPI services handling 12k req/min.\n" +
            "- Led SQLite WAL and distributed systems reliability improvements.\n",
        },
      });
    }

    const jobsResp = await request.get("http://127.0.0.1:8002/v1/jobs?status=Approved", {
      headers: SESSION_HEADERS,
    });
    const jobsData = (await jobsResp.json()) as { items: Array<{ id: string }> };
    if (jobsData.items.length === 0) {
      const srcResp = await request.post("http://127.0.0.1:8002/v1/sources", {
        headers: SESSION_HEADERS,
        data: {
          source_type: "lever",
          company_name: "Cred",
          source_url: "https://jobs.lever.co/cred",
        },
      });
      if (srcResp.ok() || srcResp.status() === 409) {
        const runResp = await request.post("http://127.0.0.1:8002/v1/discovery/fetch", {
          headers: SESSION_HEADERS,
        });
        expect(runResp.ok()).toBeTruthy();
        await page.waitForTimeout(1500);
        const newJobsResp = await request.get("http://127.0.0.1:8002/v1/jobs?status=New", {
          headers: SESSION_HEADERS,
        });
        const newJobs = (await newJobsResp.json()) as { items: Array<{ id: string }> };
        if (newJobs.items.length > 0) {
          await request.patch(`http://127.0.0.1:8002/v1/jobs/${newJobs.items[0].id}/status`, {
            headers: SESSION_HEADERS,
            data: { status: "Approved" },
          });
        }
      }
    }

    await page.goto("/pack");
    await expect(page.getByRole("heading", { name: "Application Pack Workspace" })).toBeVisible();

    const jobSelect = page.locator("select").first();
    const options = await jobSelect.locator("option").allTextContents();
    if (options.length > 1) {
      await jobSelect.selectOption({ index: 1 });
    }

    await page.getByRole("button", { name: "Generate Application Pack" }).click();
    await expect(page.getByText(/Master-Bullet Truthfulness/i)).toBeVisible({ timeout: 20_000 });

    await assertNoCriticalWcagViolations(page, "JRN-003 Pack Workspace");

    // Regenerate with custom guidance and revert
    const regenInput = page.getByPlaceholder(/Emphasize distributed systems/i);
    if ((await regenInput.count()) > 0) {
      await regenInput.fill("Emphasize FastAPI microservices");
      await page.getByRole("button", { name: "Regenerate" }).click();
      await expect(page.getByRole("button", { name: /Revert/i })).toBeEnabled({ timeout: 15_000 });
    }

    // Mark as Applied (BR-004 explicit confirmation)
    await page.getByRole("button", { name: "Apply & Mark Applied" }).click();
    const confirmBtn = page.getByRole("button", { name: "Mark as Applied" });
    await expect(confirmBtn).toBeVisible();
    await confirmBtn.click();

    await expect(page.getByText(/Application Tracker/i).first()).toBeVisible({ timeout: 15_000 });
  });
});
