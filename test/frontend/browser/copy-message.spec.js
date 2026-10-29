/** Clipboard and API doubles keep copy tests isolated from personal history and AI calls. */
import { test, expect } from '../../thesis_verification/shared/playwright.mjs';
import { chatBackend, conversation, storedMessage, tier1, tier2 } from '../../thesis_verification/shared/chat-fixtures.js';

const question = 'Explain Scala types.\n\nKeep punctuation: val x = "λ";';
const answer = 'A **Scala** example. [S1]\n\n- First point\n- Second point\n\n1. Declare\n2. Print\n\n```scala\nval x = 1\nprintln(x)\n```';

/** Replace only the native clipboard boundary; observe the exact string passed to writeText. */
async function setup(page, response = tier1({ answer }), failure = '') {
  await page.addInitScript((failure) => {
    window.copiedMessages = [];
    if (failure === 'missing') Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });
    else Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (text) => {
      if (failure) throw new DOMException('Synthetic denial', 'NotAllowedError');
      window.copiedMessages.push(text);
    } } });
  }, failure);
  const state = await chatBackend(page, { user: null, answer: response });
  await page.goto('/chat');
  await page.getByLabel('Your programming question').fill(question);
  await page.getByRole('button', { name: 'Send question', exact: true }).click();
  await expect(page.getByLabel('CurriculumAI answer', { exact: true })).toBeVisible();
  return state;
}

test('copy multiline question exactly, show temporary success and make no API requests', async ({ page }) => {
  const state = await setup(page);
  const count = state.calls.length;
  const message = page.getByLabel('Your question', { exact: true });
  await message.getByRole('button', { name: 'Copy question', exact: true }).click();
  expect(await page.evaluate(() => window.copiedMessages)).toEqual([question]);
  await expect(message.getByRole('status')).toHaveText('Copied!');
  await expect(message.getByRole('status')).toBeEmpty();
  expect(state.calls).toHaveLength(count);
});

for (const width of [1280, 390]) test(`copy Tier 1 Markdown and citations without UI metadata at ${width}px`, async ({ page }) => {
  await page.setViewportSize({ width, height: 844 });
  await setup(page);
  const message = page.getByLabel('CurriculumAI answer', { exact: true });
  const button = message.getByRole('button', { name: 'Copy answer', exact: true });
  const before = await button.boundingBox();
  const bounds = await message.boundingBox();
  expect(Math.abs(before.x + before.width - bounds.x - bounds.width)).toBeLessThan(2);
  await button.click();
  expect(await page.evaluate(() => window.copiedMessages)).toEqual([answer]);
  await expect(message.getByRole('status')).toHaveText('Copied!');
  const after = await button.boundingBox();
  expect(after.x).toBeCloseTo(before.x, 0);
  await expect(message.locator('.citation-card')).toHaveCount(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('Tier 2 copies answer body without tier header, fallback notice or controls', async ({ page }) => {
  const response = tier2();
  await setup(page, response);
  await page.getByRole('button', { name: 'Copy answer', exact: true }).click();
  expect(await page.evaluate(() => window.copiedMessages)).toEqual([response.answer.split('\n\n').slice(2).join('\n\n')]);
  await expect(page.locator('.fallback-notice')).toHaveText(response.notice);
});

for (const failure of ['denied', 'missing']) test(`clipboard ${failure} gives safe feedback and permits retry`, async ({ page }) => {
  const state = await setup(page, undefined, failure);
  const count = state.calls.length;
  const message = page.getByLabel('Your question', { exact: true });
  await message.getByRole('button', { name: 'Copy question', exact: true }).click();
  await expect(message.getByRole('status')).toHaveText('Couldn’t copy. Try again or select the text to copy.');
  await expect(message.getByRole('button')).toBeEnabled();
  await page.evaluate(() => Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (text) => window.copiedMessages.push(text) } }));
  await message.getByRole('button').click();
  await expect(message.getByRole('status')).toHaveText('Copied!');
  expect(await page.evaluate(() => window.copiedMessages)).toEqual([question]);
  expect(state.calls).toHaveLength(count);
});

test('copy buttons support keyboard Enter and Space without moving focus', async ({ page }) => {
  await setup(page);
  for (const [kind, key] of [['question', 'Enter'], ['answer', 'Space']]) {
    const button = page.getByRole('button', { name: `Copy ${kind}`, exact: true });
    await button.focus();
    await expect(button).toBeFocused();
    await page.keyboard.press(key);
    await expect(button.locator('..').getByRole('status')).toHaveText('Copied!');
    await expect(button).toBeFocused();
  }
  expect(await page.evaluate(() => window.copiedMessages)).toEqual([question, answer]);
});

test('stored conversation messages have copy actions without changing history', async ({ page }) => {
  const item = conversation(1, 'Saved discussion');
  const messages = [storedMessage(1, question), storedMessage(2, answer, true)];
  await page.addInitScript(() => Object.defineProperty(navigator, 'clipboard', { value: { writeText: async (text) => { window.savedCopy = text; } } }));
  const state = await chatBackend(page, { conversations: [item], messages: { [item.id]: messages } });
  await page.goto('/chat');
  await page.getByRole('button', { name: item.title, exact: true }).click();
  await page.getByRole('button', { name: 'Copy answer', exact: true }).click();
  expect(await page.evaluate(() => window.savedCopy)).toBe(answer);
  expect(state.messages[item.id]).toEqual(messages);
  expect(state.calls.filter((call) => call.method !== 'GET')).toHaveLength(0);
});
