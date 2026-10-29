import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
const require = createRequire(new URL('../frontend/package.json', import.meta.url));
const { defineConfig } = require('@playwright/test');
const root = fileURLToPath(new URL('..', import.meta.url));
const vite = fileURLToPath(new URL('../frontend/node_modules/vite/bin/vite.js', import.meta.url));
const port = process.env.VERIFY39_PORT || '18639';
const live = process.env.VERIFY39_LIVE === 'approved';
const regression = process.env.VERIFY39_REGRESSION_BROWSER === '1';
const reportName = live ? 'system' : regression ? 'regression-browser' : 'browser';
if (!process.env.VERIFY39_RESULTS) throw new Error('Run through test/run_all.ps1 or test/run_all.sh.');
export default defineConfig({
  testDir: fileURLToPath(new URL(live ? './thesis_verification/system_test' : regression ? './frontend/browser' : './thesis_verification/browser_test', import.meta.url)),
  testIgnore: ['**/live.spec.js'],
  workers: 1, retries: 0, fullyParallel: false, timeout: live ? 180000 : 45000,
  maxFailures: live ? 1 : 0,
  outputDir: `${process.env.VERIFY39_RESULTS}/browser-artifacts`,
  reporter: [['list'], ['json', { outputFile: `${process.env.VERIFY39_RESULTS}/${reportName}.json` }],
    ['junit', { outputFile: `${process.env.VERIFY39_RESULTS}/${reportName}.xml` }],
    ['html', { outputFolder: `${process.env.VERIFY39_RESULTS}/${reportName}-html`, open: 'never' }]],
  use: {
    baseURL: live ? process.env.VERIFY39_SYSTEM_URL : `http://127.0.0.1:${port}`,
    channel: process.platform === 'win32' ? 'msedge' : undefined,
    serviceWorkers: 'block', trace: 'off',
    // Prevent external requests in synthetic browser tests, including accidental redirects.
    launchOptions: live ? {} : { args: ['--proxy-server=http://127.0.0.1:9', '--proxy-bypass-list=127.0.0.1'] },
  },
  webServer: live ? undefined : {
    command: `node "${vite}" --config "${fileURLToPath(new URL('./helpers/vite.config.mjs', import.meta.url))}" --configLoader runner`,
    cwd: `${root}/frontend`, url: `http://127.0.0.1:${port}`, reuseExistingServer: false, timeout: 60000,
  },
});
