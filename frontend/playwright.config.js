import { defineConfig, devices } from '@playwright/test';

// test:e2e selects mocked API suites; test:integration opts into the live smoke tests.
export default defineConfig({
  testDir: './tests/browser',
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'retain-on-failure',
    ...devices['Desktop Chrome'],
    // Windows uses the installed Edge. Elsewhere run `npx playwright install chromium`.
    channel: process.platform === 'win32' ? 'msedge' : undefined,
  },
  webServer: { command: 'npm run dev', url: 'http://localhost:5173', reuseExistingServer: !process.env.CI },
});
