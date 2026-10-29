import { fileURLToPath } from 'node:url';
import { defineConfig, devices } from '../thesis_verification/shared/playwright.mjs';

// npm test:e2e selects mocked suites; test:integration explicitly selects live.spec.js.
export default defineConfig({
  testDir: fileURLToPath(new URL('./browser', import.meta.url)),
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'retain-on-failure',
    ...devices['Desktop Chrome'],
    channel: process.platform === 'win32' ? 'msedge' : undefined,
  },
  webServer: {
    command: 'npm run dev',
    cwd: fileURLToPath(new URL('../../frontend', import.meta.url)),
    url: 'http://localhost:5173',
    reuseExistingServer: !process.env.CI,
  },
});
