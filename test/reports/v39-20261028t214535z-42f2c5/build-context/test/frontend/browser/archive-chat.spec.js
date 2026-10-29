/** Non-destructive archive navigation with synthetic sessions/history; no live QA calls. */
import { test, expect } from '../../thesis_verification/shared/playwright.mjs';
import { chatBackend, conversation, storedMessage } from '../../thesis_verification/shared/chat-fixtures.js';

async function sidebar(page, width) {
  if (width < 900 && !await page.getByRole('dialog', { name: 'Your workspace' }).isVisible()) await page.getByRole('button', { name: 'Open navigation' }).click();
  return width < 900 ? page.getByRole('dialog', { name: 'Your workspace' }) : page.getByRole('complementary', { name: 'Your workspace' });
}

async function action(panel, title, name) {
  await panel.getByLabel(`Actions for ${title}`, { exact: true }).click();
  await panel.locator('.conversation-actions[open]').getByRole('button', { name, exact: true }).click();
}

for (const width of [1280, 390]) test(`archive, reload, restore and reopen preserve history at ${width}px`, async ({ page }) => {
  const item = conversation(1, 'Scala revision');
  const messages = [storedMessage(1, 'Synthetic question'), storedMessage(2, 'Synthetic course answer [S1]', true)];
  const original = structuredClone(messages);
  const state = await chatBackend(page, { conversations: [item], messages: { [item.id]: messages } });
  await page.setViewportSize({ width, height: 900 });
  await page.goto('/chat');
  let panel = await sidebar(page, width);
  const heading = await panel.getByText('YOUR CHATS', { exact: true }).boundingBox();
  const toggle = await panel.getByRole('button', { name: 'Archived', exact: true }).boundingBox();
  expect(toggle.x).toBeGreaterThan(heading.x);
  expect(Math.abs(heading.y + heading.height / 2 - toggle.y - toggle.height / 2)).toBeLessThan(2);
  await panel.getByRole('button', { name: item.title, exact: true }).click();
  await expect(page.getByText('Synthetic course answer [S1]', { exact: true })).toBeVisible();
  panel = await sidebar(page, width);
  await action(panel, item.title, 'Archive');
  await expect(panel.getByRole('button', { name: item.title, exact: true })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
  expect(state.messages[item.id]).toEqual(original);
  await page.reload();
  panel = await sidebar(page, width);
  await expect(panel.getByRole('button', { name: item.title, exact: true })).toHaveCount(0);
  await panel.getByRole('button', { name: 'Archived', exact: true }).click();
  await expect(panel.getByText(item.title, { exact: false })).toBeVisible();
  await action(panel, item.title, 'Restore');
  await expect(panel.getByText('No archived chats yet.')).toBeVisible();
  await panel.getByRole('button', { name: 'Your chats', exact: true }).click();
  await panel.getByRole('button', { name: item.title, exact: true }).click();
  await expect(page.getByText('Synthetic course answer [S1]', { exact: true })).toBeVisible();
  await expect(page.locator('.citation-card')).toHaveCount(1);
  expect(state.messages[item.id]).toEqual(original);
  expect(state.calls.filter((call) => call.method === 'POST' && /\/(archive|restore)\/$/.test(call.path)).map((call) => ({ body: call.body, csrf: Boolean(call.headers['x-csrftoken']) }))).toEqual([{ body: {}, csrf: true }, { body: {}, csrf: true }]);
  expect(state.calls.some((call) => call.path === '/api/qa/answer/')).toBe(false);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('archived deletion requires existing confirmation and removes only selected history', async ({ page }) => {
  const item = { ...conversation(1, 'Archived revision'), archived_at: '2026-10-21T10:00:00Z' };
  const state = await chatBackend(page, { conversations: [item], messages: { [item.id]: [storedMessage(1, 'Synthetic')] } });
  await page.goto('/chat');
  const panel = await sidebar(page, 1280);
  await panel.getByRole('button', { name: 'Archived', exact: true }).click();
  await action(panel, item.title, 'Delete');
  await page.getByRole('dialog', { name: 'Delete this chat?', exact: true }).getByRole('button', { name: 'Cancel', exact: true }).click();
  expect(state.conversations).toHaveLength(1);
  await action(panel, item.title, 'Delete');
  await page.getByRole('dialog', { name: 'Delete this chat?', exact: true }).getByRole('button', { name: 'Delete chat', exact: true }).click();
  await expect(panel.getByText('No archived chats yet.')).toBeVisible();
  expect(state.conversations).toHaveLength(0);
  expect(state.calls.find((call) => call.method === 'DELETE').body).toEqual({ confirm: true });
});

test('archive failures retain active history and show safe retryable feedback', async ({ page }) => {
  const item = conversation(1, 'Keep this chat');
  await chatBackend(page, { conversations: [item], handler: async ({ url }) => url.pathname.endsWith('/archive/') ? { status: 503, body: { detail: 'private detail' } } : null });
  await page.goto('/chat');
  const panel = await sidebar(page, 1280);
  await action(panel, item.title, 'Archive');
  await expect(panel.getByRole('alert')).toHaveText('We couldn’t move this chat. Please try again.');
  await expect(panel.getByRole('button', { name: item.title, exact: true })).toBeVisible();
  await action(panel, item.title, 'Archive');
  await expect(panel.getByRole('alert')).not.toContainText('private detail');
});

test('archive pagination remains separate from active chats and guests have no control', async ({ page }) => {
  const items = Array.from({ length: 51 }, (_, index) => ({ ...conversation(index + 1), archived_at: '2026-10-21T10:00:00Z' }));
  await chatBackend(page, { conversations: items });
  await page.goto('/chat');
  const panel = await sidebar(page, 1280);
  await panel.getByRole('button', { name: 'Archived', exact: true }).click();
  await expect(panel.locator('.conversation-row')).toHaveCount(50);
  await panel.getByRole('button', { name: 'Load more chats', exact: true }).click();
  await expect(panel.locator('.conversation-row')).toHaveCount(51);
  await panel.getByRole('button', { name: 'Your chats', exact: true }).click();
  await expect(panel.locator('.conversation-row')).toHaveCount(0);
  await page.unrouteAll();
  await chatBackend(page, { user: null });
  await page.reload();
  await expect(page.getByRole('button', { name: 'Archived', exact: true })).toHaveCount(0);
});

test('late active-list response cannot resurrect a just-archived conversation', async ({ page }) => {
  const item = conversation(1, 'Late list');
  let release;
  let delayRead = false;
  let delayedStarted = false;
  const delayed = new Promise((resolve) => { release = resolve; });
  await chatBackend(page, { conversations: [item], handler: async ({ url }) => {
    if (url.pathname === '/api/chat/conversations/' && !url.searchParams.has('archived') && delayRead) {
      delayRead = false;
      delayedStarted = true;
      const snapshot = structuredClone(item);
      await delayed;
      return { body: { count: 1, next: null, previous: null, results: [snapshot] } };
    }
  } });
  await page.goto('/chat');
  const panel = await sidebar(page, 1280);
  await expect(panel.getByRole('button', { name: item.title, exact: true })).toBeVisible();
  await panel.getByRole('button', { name: 'Archived', exact: true }).click();
  delayRead = true;
  await panel.getByRole('button', { name: 'Your chats', exact: true }).click();
  await expect.poll(() => delayedStarted).toBe(true);
  await action(panel, item.title, 'Archive');
  release();
  await expect(panel.getByRole('button', { name: item.title, exact: true })).toHaveCount(0);
  await panel.getByRole('button', { name: 'Archived', exact: true }).click();
  await expect(panel.getByText(item.title, { exact: false })).toBeVisible();
});
