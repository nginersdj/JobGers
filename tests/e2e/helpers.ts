import path from "node:path";
import { expect, type Page } from "@playwright/test";

// Resolve @axe-core/playwright from apps/web-ui/node_modules since tests/ has no local node_modules.
const axeModule = require(
  require.resolve("@axe-core/playwright", {
    paths: [path.resolve(__dirname, "../../apps/web-ui/node_modules")],
  }),
) as { default: typeof import("@axe-core/playwright").default };
const AxeBuilder = axeModule.default;

export const SESSION_TOKEN = "jobgers-local-session";

export const SESSION_HEADERS = {
  "X-Jobgers-Session": SESSION_TOKEN,
};

/**
 * Run WCAG 2.1 Level AA audit via @axe-core/playwright and assert zero critical violations (NFR-004).
 */
export async function assertNoCriticalWcagViolations(page: Page, contextLabel: string): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();

  const critical = results.violations.filter((v) => v.impact === "critical");
  expect(
    critical,
    `Critical WCAG 2.1 AA violations on ${contextLabel}: ${JSON.stringify(critical, null, 2)}`,
  ).toEqual([]);
}
