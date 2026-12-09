import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const PROXY_TARGETS: ReadonlyArray<{ name: string; port: number; envKey: string }> = [
  { name: "profile", port: 8001, envKey: "PROFILE_SERVICE_URL" },
  { name: "discovery", port: 8002, envKey: "DISCOVERY_SERVICE_URL" },
  { name: "pack", port: 8003, envKey: "PACK_SERVICE_URL" },
  { name: "tracker", port: 8004, envKey: "TRACKER_SERVICE_URL" },
  { name: "email", port: 8005, envKey: "EMAIL_SERVICE_URL" },
  { name: "notifications", port: 8006, envKey: "NOTIFICATION_SERVICE_URL" },
  { name: "outreach", port: 8007, envKey: "OUTREACH_SERVICE_URL" },
];

const nodeEnv =
  (globalThis as { process?: { env?: Record<string, string | undefined> } }).process?.env ?? {};

const API_PROXY = Object.fromEntries(
  PROXY_TARGETS.map(({ name, port, envKey }) => [
    `/api/${name}`,
    {
      target: nodeEnv[envKey] || `http://127.0.0.1:${port}`,
      changeOrigin: true,
      rewrite: (path: string) => path.replace(new RegExp(`^/api/${name}`), ""),
    },
  ]),
);

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    port: 3000,
    proxy: API_PROXY,
  },
  preview: {
    host: "127.0.0.1",
    port: 3000,
    proxy: API_PROXY,
  },
  test: { environment: "jsdom", globals: false },
});
