import { defineConfig } from "@playwright/test";

/**
 * E2E del flujo completo (Fase 5).
 *
 * Requiere el backend en http://localhost:8000 y, opcionalmente, el frontend ya
 * levantado. Si no esta corriendo, Playwright inicia `npm run dev`.
 * Instala el navegador con `npx playwright install chromium` o usa
 * `PW_CHANNEL=msedge` para reutilizar Microsoft Edge.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 240_000,
  expect: { timeout: 20_000 },
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:5173",
    channel: process.env.PW_CHANNEL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort",
    url: "http://localhost:5173",
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
