import { defineConfig, devices } from "@playwright/test";

/** The deterministic suite runs the real API over the fixture world with a mocked LLM (backend/tests/e2e_server.py).
 * Both servers start fresh each run, so scenarios that change the company profile start from the demo profile. */
const API_PORT = 8001;
const WEB_PORT = 5174;

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 10_000 },
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${WEB_PORT}`, trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: [
    {
      command: `cd ../backend && DO_NOT_TRACK=1 PYDANTIC_AI_NO_BANNER=1 uv run python -m tests.e2e_server --port ${API_PORT}`,
      url: `http://127.0.0.1:${API_PORT}/api/v1/ready`,
      timeout: 120_000,
      reuseExistingServer: false,
    },
    {
      command: `pnpm exec vite build && API_URL=http://127.0.0.1:${API_PORT} pnpm exec vite preview --port ${WEB_PORT} --strictPort`,
      url: `http://127.0.0.1:${WEB_PORT}`,
      timeout: 60_000,
      reuseExistingServer: false,
    },
  ],
});
