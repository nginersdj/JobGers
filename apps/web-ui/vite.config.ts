import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const PROXY_PORTS: Record<string, number> = {
  profile: 8001,
  discovery: 8002,
  pack: 8003,
  tracker: 8004,
  email: 8005,
  notifications: 8006,
  outreach: 8007,
};

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    port: 3000,
    proxy: Object.fromEntries(
      Object.entries(PROXY_PORTS).map(([name, port]) => [
        `/api/${name}`,
        {
          target: `http://127.0.0.1:${port}`,
          changeOrigin: true,
          rewrite: (path: string) => path.replace(new RegExp(`^/api/${name}`), ""),
        },
      ]),
    ),
  },
  test: { environment: "jsdom", globals: false },
});
