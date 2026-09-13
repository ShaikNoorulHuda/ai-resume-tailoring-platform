import { defineConfig, devices } from "@playwright/test";

// E2E always runs against a throwaway sqlite file + fake providers, never
// the real career_intel.db or real Adzuna/Anthropic APIs -- see
// backend/app/core/fake_providers.py and docs/superpowers/specs/
// 2026-09-13-phase6-logging-e2e-design.md's "how E2E talks to external
// providers" for why this exists.
const BACKEND_PORT = 8123;
const FRONTEND_PORT = 3123;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: `http://localhost:${FRONTEND_PORT}`,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], storageState: "e2e/.auth/user.json" },
      dependencies: ["setup"],
    },
  ],
  webServer: [
    {
      // Deletes any e2e.db left from a previous run first (a Node
      // one-liner, not `rm`, since Playwright's webServer command runs
      // through the OS's default shell -- cmd.exe on Windows) so every
      // run starts from a clean, freshly-migrated database instead of
      // accumulating users/jobs/job-descriptions across runs.
      command:
        'node -e "require(\'fs\').rmSync(\'e2e.db\',{force:true})" && ' +
        "python -m alembic upgrade head && python -m uvicorn app.main:app --port " +
        BACKEND_PORT,
      cwd: "../backend",
      port: BACKEND_PORT,
      timeout: 60_000,
      reuseExistingServer: false,
      env: {
        DATABASE_URL: "sqlite:///./e2e.db",
        JWT_SECRET: "e2e-test-only-secret-key-at-least-32-characters",
        ENV: "development",
        E2E_FAKE_PROVIDERS: "true",
        FRONTEND_ORIGIN: `http://localhost:${FRONTEND_PORT}`,
      },
    },
    {
      command: `npm run build && npm run start -- --port ${FRONTEND_PORT}`,
      port: FRONTEND_PORT,
      timeout: 180_000,
      reuseExistingServer: false,
      env: {
        BACKEND_URL: `http://localhost:${BACKEND_PORT}`,
      },
    },
  ],
});
