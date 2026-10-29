/** Real browser → frontend proxy → Django → PostgreSQL/worker → approved live OpenAI.
 * No API routes are intercepted. The runner provisions a disposable runtime first.
 */
import { test, expect } from '../helpers/browser.mjs';
import path from 'node:path';
let sharedSource;

test.beforeEach(async ({ page }) => {
  if (process.env.VERIFY39_LIVE !== 'approved' || !process.env.VERIFY39_SYSTEM_PASSWORD) {
    throw new Error('Live system execution needs explicit approval and the isolated runner.');
  }
  await page.addInitScript(() => sessionStorage.setItem('curriculumai.startup-seen', '1'));
});

async function login(page, email) {
  await page.goto('/login');
  await page.getByLabel('Email address').fill(email);
  await page.getByLabel('Password', { exact: true }).fill(process.env.VERIFY39_SYSTEM_PASSWORD);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page).toHaveURL(email.startsWith('admin') ? /\/admin$/ : /\/chat$/);
}

async function upload(page, filename) {
  await login(page, 'admin39@example.invalid');
  await page.goto('/admin/sources');
  await page.getByRole('button', { name: 'Add sources', exact: true }).click();
  const dialog = page.getByRole('dialog');
  const accepted = page.waitForResponse((response) => response.url().endsWith('/api/knowledge/sources/upload/') && response.request().method() === 'POST');
  await dialog.getByLabel('Choose course files').setInputFiles(path.join(process.env.VERIFY39_SYSTEM_FIXTURES, filename));
  await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  const response = await accepted;
  expect(response.status()).toBe(201);
  const source = await response.json();
  expect(source.status).toBe('QUEUED');
  await expect(dialog).toHaveCount(0);
  // This read uses the browser's authenticated session and the real frontend proxy.
  // It observes rather than accelerates the independent ingestion worker.
  await expect.poll(async () => page.evaluate(async (id) => {
    const result = await fetch(`/api/knowledge/sources/${id}/`, { credentials: 'include' });
    return result.ok ? (await result.json()).status : `HTTP_${result.status}`;
  }, source.id), { timeout: 120000, intervals: [250, 500, 1000, 2000] }).toBe('INDEXED');
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await expect(page.getByRole('button', { name: source.title, exact: true })).toBeVisible();
  await page.screenshot({ path: path.join(process.env.VERIFY39_SCREENSHOTS, `${filename}-indexed.png`), fullPage: true });
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  return source;
}

async function ask(page, question) {
  const result = page.waitForResponse((response) => response.url().endsWith('/api/qa/answer/') && response.request().method() === 'POST', { timeout: 150000 });
  await page.getByRole('textbox', { name: 'Your programming question' }).fill(question);
  await page.getByRole('button', { name: 'Send question', exact: true }).click();
  const response = await result;
  expect(response.status()).toBe(200);
  return { ...await response.json(), conversationId: response.request().postDataJSON().conversation_id };
}

// Prepare the shared real course corpus through the administrator workflow first.
test('S03 — live administrator upload, independent worker and newly cited evidence', async ({ page }) => {
  sharedSource = await upload(page, 'parameters39.pdf');
  await login(page, 'student39@example.invalid');
  const result = await ask(page, 'How can I define and call a Scala function with multiple parameter lists?');
  expect(result.tier).toBe('TIER_1');
  expect(result.citations.some((citation) => citation.source_identifier_snapshot === sharedSource.id)).toBe(true);
  await expect(page.locator('.answer-markdown')).toBeVisible();
  await page.locator('.citation-card summary').first().click();
  await expect(page.locator('.citation-details').first()).toBeVisible();
});

test('S01 — live Tier 1 answer, expanded citations and reopened registered history', async ({ page }) => {
  const source = sharedSource ?? await upload(page, 'recursion39.pdf');
  await login(page, 'student39@example.invalid');
  const result = await ask(page, 'What is recursion in Scala, and why is a base case needed?');
  expect(result.tier).toBe('TIER_1');
  expect(result.citations.some((citation) => citation.source_identifier_snapshot === source.id)).toBe(true);
  await expect(page.getByText('Course Materials · Tier 1', { exact: true })).toBeVisible();
  await page.locator('.citation-card summary').first().click();
  await expect(page.locator('.citation-details').first()).toBeVisible();
  const title = await page.locator('.chat-header-title h1').textContent();
  await page.getByRole('button', { name: 'New chat', exact: true }).click();
  await page.getByRole('button', { name: title, exact: true }).click();
  await expect(page.locator('.answer-markdown')).toBeVisible();
  const messages = await page.evaluate(async (id) => (await fetch(`/api/chat/conversations/${id}/messages/`,
    { credentials: 'include' })).json(), result.conversationId);
  expect(messages.results.some((message) => message.role === 'ASSISTANT' && message.content === result.answer)).toBe(true);
  await expect(page.getByRole('region', { name: 'Course citations' })).toBeVisible();
  await page.locator('.citation-card summary').first().click();
  await expect(page.locator('.citation-details').first()).toBeVisible();
});

test('S02 — live unsupported question routes to labelled external answer', async ({ page }) => {
  // Independent guest path: no student history is required or modified.
  await page.goto('/chat');
  const result = await ask(page, 'What ingredients and steps are needed to bake a sourdough loaf?');
  expect(result.tier).toBe('TIER_2');
  expect(result.fallback_reason).toBeTruthy();
  expect(result.citations).toEqual([]);
  await expect(page.getByText('Tier 2 · General AI Answer', { exact: true })).toBeVisible();
  await expect(page.locator('.fallback-notice')).toHaveText(result.notice);
  await expect(page.getByRole('region', { name: 'Course citations' })).toHaveCount(0);
});

