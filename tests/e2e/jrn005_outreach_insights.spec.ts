import { expect, test } from "@playwright/test";
import { assertNoCriticalWcagViolations, SESSION_HEADERS } from "./helpers";

test.describe("JRN-005 / FLW-005: Cold Outreach & Insights End-to-End", () => {
  test("test_JRN005_FLW005_outreach_and_insights_end_to_end_with_wcag_pass", async ({
    page,
    context,
    request,
  }) => {
    // 1. Grant clipboard permissions for Copy Message verification
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);

    // Reset any pre-existing tracked applications from earlier specs so <5 vs >=5 thresholds are deterministic
    const existingAppsResp = await request.get(
      "http://127.0.0.1:8004/v1/applications?limit=100",
      { headers: SESSION_HEADERS },
    );
    expect(existingAppsResp.ok()).toBeTruthy();
    const existingAppsData = (await existingAppsResp.json()) as {
      items: Array<{ id: string }>;
    };
    for (const app of existingAppsData.items) {
      const delResp = await request.delete(
        `http://127.0.0.1:8004/v1/applications/${app.id}`,
        { headers: SESSION_HEADERS },
      );
      expect(delResp.ok()).toBeTruthy();
    }

    // 2. Seed master profile + resume and 2 tracked applications (PhonePe 20 days silent, Swiggy today)
    const profilePutResp = await request.put(
      "http://127.0.0.1:8001/v1/profile",
      {
        headers: SESSION_HEADERS,
        data: {
          full_name: "Aarav Sharma",
          email: "aarav.sharma@example.com",
          phone: "+91-9876543210",
          target_titles: ["Senior Backend Engineer", "Staff Engineer"],
          preferred_locations: { cities: ["Bengaluru"], remote_india: true },
          experience_level: "Senior",
          min_salary_inr: 2800000,
          exclusions: [],
        },
      },
    );
    expect(profilePutResp.ok()).toBeTruthy();

    const resumeResp = await request.post(
      "http://127.0.0.1:8001/v1/profile/resume/upload",
      {
        headers: SESSION_HEADERS,
        data: {
          raw_text:
            "Aarav Sharma | Bengaluru, India | aarav.sharma@example.com\n" +
            "Experience: Senior Backend Engineer at FinStack India (2022-2025)\n" +
            "- Built high-throughput FastAPI microservices handling 12,000 req/min on AWS.\n" +
            "- Designed PostgreSQL and SQLite WAL outbox pipelines with 99.95% delivery reliability.\n" +
            "Skills: Python, FastAPI, SQLite, Distributed Systems, Docker",
        },
      },
    );
    expect(resumeResp.ok()).toBeTruthy();

    const twentyDaysAgoIso = new Date(
      Date.now() - 20 * 24 * 60 * 60 * 1000,
    ).toISOString();
    const todayIso = new Date().toISOString();

    const phonepeResp = await request.post(
      "http://127.0.0.1:8004/v1/applications",
      {
        headers: SESSION_HEADERS,
        data: {
          company: "PhonePe",
          role_title: "Senior Backend Engineer",
          job_url: "https://careers.phonepe.com/roles/senior-backend",
          applied_at: twentyDaysAgoIso,
        },
      },
    );
    expect(phonepeResp.status()).toBe(201);
    const phonepeApp = (await phonepeResp.json()) as { id: string };

    const swiggyResp = await request.post(
      "http://127.0.0.1:8004/v1/applications",
      {
        headers: SESSION_HEADERS,
        data: {
          company: "Swiggy",
          role_title: "Data Engineer",
          job_url: "https://careers.swiggy.com/roles/data-engineer",
          applied_at: todayIso,
        },
      },
    );
    expect(swiggyResp.status()).toBe(201);
    const swiggyApp = (await swiggyResp.json()) as { id: string };

    // 3. Navigate to /outreach, select PhonePe, discover contacts & draft, check BR-007 & WCAG
    await page.goto("/outreach");
    await expect(
      page.getByRole("heading", { name: "Cold Outreach" }),
    ).toBeVisible();

    const appSelect = page.getByLabel("Select tracked application");
    await expect(appSelect).toBeVisible();
    await appSelect.selectOption(phonepeApp.id);

    await page
      .getByRole("button", { name: "Find Hiring Manager & Draft Message" })
      .click();

    await expect(page.getByText("Rohan Kulkarni", { exact: true })).toBeVisible(
      {
        timeout: 15_000,
      },
    );
    await expect(
      page.getByText("Ananya Deshmukh", { exact: true }),
    ).toBeVisible();

    const draftBox = page.getByLabel("Outreach Draft Message");
    await expect(draftBox).toBeVisible();

    // BR-007: manual-send only — never render Send Message or Send Email
    await expect(
      page.getByRole("button", { name: /send message|send email/i }),
    ).toHaveCount(0);

    await assertNoCriticalWcagViolations(page, "JRN-005 Cold Outreach");

    // 4. Edit draft text, Copy Message ("Copied!"), Mark Outreach Sent
    const editedDraft =
      "Hi Rohan, following up on my Senior Backend Engineer application at PhonePe with FastAPI and distributed systems experience.";
    await draftBox.fill(editedDraft);

    await page.getByRole("button", { name: "Copy Message" }).click();
    await expect(page.getByText(/Copied!/i).first()).toBeVisible();

    await page.getByRole("button", { name: "Mark Outreach Sent" }).click();
    await expect(
      page
        .getByText(/Sent manually|Outreach sent|Sent on|Marked sent/i)
        .first(),
    ).toBeVisible({
      timeout: 15_000,
    });

    // 5. Select Swiggy, discover draft, Discard, verify Swiggy remains in /tracker
    await appSelect.selectOption(swiggyApp.id);
    await page
      .getByRole("button", { name: "Find Hiring Manager & Draft Message" })
      .click();
    await expect(page.getByLabel("Outreach Draft Message")).toBeVisible({
      timeout: 15_000,
    });

    await page.getByRole("button", { name: "Discard" }).click();
    await expect(page.getByLabel("Outreach Draft Message")).toHaveCount(0);

    await page.goto("/tracker");
    await expect(
      page.getByRole("heading", { name: /Application Tracker/i }),
    ).toBeVisible();
    await expect(page.getByText("Swiggy").first()).toBeVisible();
    await expect(page.getByText("Data Engineer").first()).toBeVisible();

    // 6. Navigate to /insights (total = 2 < 5): empty-state notice + PhonePe 14-day silent entry
    await page.goto("/insights");
    await expect(
      page.getByText(
        /Track at least 5 applications to see response trends here\./i,
      ),
    ).toBeVisible();
    await expect(page.getByText(/PhonePe/).first()).toBeVisible();
    await expect(
      page.getByText(/Senior Backend Engineer/).first(),
    ).toBeVisible();
    await expect(page.getByText(/20 days silent/i)).toBeVisible();

    await assertNoCriticalWcagViolations(page, "JRN-005 Insights <5");

    // 7. Seed 3 more applications (one updated to Interview) so total = 5 (>= 5), reload /insights
    const extraApps = [
      {
        company: "Razorpay",
        role_title: "Backend Engineer",
        applied_at: todayIso,
      },
      {
        company: "Cred",
        role_title: "Platform Engineer",
        applied_at: todayIso,
      },
      {
        company: "Zerodha",
        role_title: "Systems Engineer",
        applied_at: todayIso,
      },
    ];
    let firstExtraId = "";
    for (const app of extraApps) {
      const resp = await request.post("http://127.0.0.1:8004/v1/applications", {
        headers: SESSION_HEADERS,
        data: app,
      });
      expect(resp.status()).toBe(201);
      if (!firstExtraId) {
        const created = (await resp.json()) as { id: string };
        firstExtraId = created.id;
      }
    }

    const patchResp = await request.patch(
      `http://127.0.0.1:8004/v1/applications/${firstExtraId}`,
      {
        headers: SESSION_HEADERS,
        data: { status: "Interview", manual_override: true },
      },
    );
    expect(patchResp.ok()).toBeTruthy();

    await page.reload();
    await expect(
      page.getByText(
        /Track at least 5 applications to see response trends here\./i,
      ),
    ).toHaveCount(0);
    await expect(page.getByText("Overall Response Rate")).toBeVisible();
    await expect(page.getByText(/20(\.0+)?%/).first()).toBeVisible();
    await expect(page.getByText(/Interview/i).first()).toBeVisible();
    await expect(page.getByText(/Applied/i).first()).toBeVisible();

    await assertNoCriticalWcagViolations(page, "JRN-005 Insights >=5");
  });
});
