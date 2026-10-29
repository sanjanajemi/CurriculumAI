import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import { mkdir } from 'node:fs/promises';

const require = createRequire(new URL('../../frontend/package.json', import.meta.url));
export const { test, expect } = await import(pathToFileURL(require.resolve('@playwright/test')).href);
export { chatBackend, student, conversation, storedMessage, citation, tier1, tier2, notices } from '../../frontend/tests/browser/chat-fixtures.js';
export { adminBackend } from '../../frontend/tests/browser/admin-fixtures.js';

test.afterEach(async ({ page }, info) => {
  if (!process.env.VERIFY39_SCREENSHOTS) return;
  await mkdir(process.env.VERIFY39_SCREENSHOTS, { recursive: true });
  const id = info.title.match(/^[BS]\d{2}/)?.[0];
  if (!id) throw new Error('Selected browser cases must begin with their unique ID.');
  const screenshot = path.join(process.env.VERIFY39_SCREENSHOTS, `${id}.png`);
  await page.screenshot({ path: screenshot, fullPage: true });
  await info.attach('Actual browser screenshot', { path: screenshot, contentType: 'image/png' });
});
