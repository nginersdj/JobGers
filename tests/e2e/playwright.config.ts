import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

const repoRoot = path.resolve(__dirname, "../..");
const webUiDir = path.resolve(repoRoot, "apps/web-ui");

export default defineConfig({
  testDir: __dirname,
  outputDir: path.join(__dirname, "test-results"),
  testMatch: /.*\.spec\.ts/,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  expect: {
    timeout: 15_000,
  },
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:3000",
    viewport: { width: 1280, height: 720 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chromium-desktop",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1280, height: 720 },
      },
    },
  ],
  webServer: [
    {
      command: `uv run python "${path.join(__dirname, "e2e_harness.py")}"`,
      cwd: repoRoot,
      url: "http://127.0.0.1:8007/readyz",
      reuseExistingServer: false,
      timeout: 45_000,
      env: {
        ...process.env,
        JOBGERS_SESSION_SECRET: "jobgers-local-session",
      },
    },
    {
      command: "pnpm dev --host 127.0.0.1 --port 3000",
      cwd: webUiDir,
      url: "http://127.0.0.1:3000/",
      reuseExistingServer: false,
      timeout: 30_000,
      env: {
        ...process.env,
        VITE_JOBGERS_SESSION_TOKEN: "jobgers-local-session",
        VITE_FEATURE_OUTREACH_ENABLED: "true",
        VITE_FEATURE_INSIGHTS_ENABLED: "true",
      },
    },
  ],
});
