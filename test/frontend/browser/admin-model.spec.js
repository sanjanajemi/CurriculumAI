/** Approved model configuration UX with intercepted APIs; never invoke a real model. */
import { test, expect } from '../../thesis_verification/shared/playwright.mjs';
import { AxeBuilder } from '../../thesis_verification/shared/playwright.mjs';
import { adminBackend } from '../../thesis_verification/shared/admin-fixtures.js';

const endpoint = '/api/qa/admin/model-configuration/';
const saves = (state) => state.calls.filter((call) => call.path === endpoint && call.method === 'PATCH');

// #Final — Chapter 5 §5.8: independent generation-model selections use the intended API contract
test('independent tier selections persist together and allow changing Tier 2 alone', async ({ page }) => {
  const state = await adminBackend(page);
  await page.goto('/admin/ai-model');
  const tier1 = page.getByLabel('Tier 1 model', { exact: true });
  const tier2 = page.getByLabel('Tier 2 model', { exact: true });
  await tier1.selectOption('gpt-6-sol');
  await tier2.selectOption('gpt-5.4-nano');
  await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('gpt-6-sol');
  await expect(dialog).toContainText('gpt-5.4-nano');
  await dialog.getByRole('button', { name: 'Confirm change', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  expect(saves(state).at(-1).body).toEqual({ tier_1_model_id: 'gpt-6-sol', tier_2_model_id: 'gpt-5.4-nano', confirm: true });
  await page.reload();
  await expect(tier1).toHaveValue('gpt-6-sol');
  await expect(tier2).toHaveValue('gpt-5.4-nano');
  await tier2.selectOption('gpt-5.4-mini');
  await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
  await dialog.getByRole('button', { name: 'Confirm change', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  expect(saves(state).at(-1).body).toEqual({ tier_1_model_id: 'gpt-6-sol', tier_2_model_id: 'gpt-5.4-mini', confirm: true });
});

test('economy and higher-capability options require confirmation before saving', async ({ page }) => {
  const state = await adminBackend(page);
  await page.goto('/admin/ai-model');
  const select = page.getByLabel('Tier 1 model', { exact: true });
  await expect(select.locator('option:not([disabled])')).toHaveCount(6);
  await expect(page.getByText(/Choose a model to balance running cost, response speed and answer quality/)).toBeVisible();
  await expect(page.getByText('Changes apply to future answers for all users. Existing chats remain unchanged.')).toBeVisible();
  for (const model of ['gpt-5.4-nano', 'gpt-5.4-mini', 'gpt-6.1-sol']) {
    const count = saves(state).length;
    await select.selectOption(model);
    expect(saves(state)).toHaveLength(count);
    await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Change generation model?', exact: true });
    await expect(dialog).toContainText(model);
    await dialog.getByRole('button', { name: 'Confirm change', exact: true }).click();
    await expect(dialog).toHaveCount(0);
    expect(saves(state).at(-1).body).toEqual({ tier_1_model_id: model, tier_2_model_id: 'gpt-6-luna', confirm: true });
  }
  await page.reload();
  await expect(select).toHaveValue('gpt-6.1-sol');
});

for (const width of [1280, 390]) test(`shared model confirmation, persistence and accessible layout at ${width}px`, async ({ page }) => {
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const state = await adminBackend(page);
  await page.setViewportSize({ width, height: 844 });
  await page.goto('/admin/ai-model');
  await expect(page.getByRole('heading', { name: 'AI Model Configuration', exact: true })).toBeVisible();
  const select = page.getByLabel('Tier 1 model', { exact: true });
  await expect(select).toHaveValue('gpt-6-luna');
  await expect(page.getByText('Environment default', { exact: false }).first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save Changes', exact: true })).toBeDisabled();
  await select.selectOption('gpt-6-sol');
  await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Change generation model?', exact: true });
  await expect(dialog).toContainText('GPT-6 Sol');
  expect(saves(state)).toHaveLength(0);
  await dialog.getByRole('button', { name: 'Cancel', exact: true }).click();
  expect(saves(state)).toHaveLength(0);
  await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
  await dialog.getByRole('button', { name: 'Confirm change', exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Model configuration saved' })).toBeVisible();
  expect(saves(state)[0].body).toEqual({ tier_1_model_id: 'gpt-6-sol', tier_2_model_id: 'gpt-6-luna', confirm: true });
  expect(saves(state)[0].headers['x-csrftoken']).toBeTruthy();
  await page.reload();
  await expect(select).toHaveValue('gpt-6-sol');
  await expect(page.getByText('Administrator selection', { exact: false }).first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const accessibility = await new AxeBuilder({ page }).analyze();
  expect(accessibility.violations).toEqual([]);
  expect(errors).toEqual([]);
  expect(state.calls.some((call) => call.path.startsWith('/api/chat/') || call.path === '/api/qa/answer/')).toBe(false);
  await page.screenshot({ path: `.tmp/admin-model-${width}.png`, fullPage: true });
});

test('model configuration load failure has safe feedback and retry', async ({ page }) => {
  let fail = true;
  await adminBackend(page, { handler: async ({ url }) => url.pathname === endpoint && fail ? { status: 503, body: { detail: 'private-internal-error' } } : null });
  await page.goto('/admin/ai-model');
  await expect(page.getByRole('alert')).toContainText('AI model configuration couldn’t be loaded.');
  await expect(page.getByRole('alert')).not.toContainText('private-internal-error');
  fail = false;
  await page.getByRole('button', { name: 'Try again', exact: true }).click();
  await expect(page.getByLabel('Tier 1 model', { exact: true })).toHaveValue('gpt-6-luna');
});

test('save failure keeps confirmation and selected choice for a deliberate retry', async ({ page }) => {
  let fail = true;
  const state = await adminBackend(page, { handler: async ({ url, request }) => url.pathname === endpoint && request.method() === 'PATCH' && fail ? { status: 503, body: { detail: 'private-provider-secret' } } : null });
  await page.goto('/admin/ai-model');
  await page.getByLabel('Tier 1 model', { exact: true }).selectOption('gpt-6-astra');
  await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Change generation model?', exact: true });
  await dialog.getByRole('button', { name: 'Confirm change', exact: true }).click();
  await expect(dialog.getByRole('alert')).toHaveText('The model change couldn’t be saved. Please try again.');
  expect(saves(state)).toHaveLength(1);
  fail = false;
  await dialog.getByRole('button', { name: 'Confirm change', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole('status').filter({ hasText: 'Model configuration saved' })).toBeVisible();
  expect(saves(state)).toHaveLength(2);
});

test('model dropdown and confirmation support keyboard operation', async ({ page }) => {
  await adminBackend(page);
  await page.goto('/admin/ai-model');
  const select = page.getByLabel('Tier 1 model', { exact: true });
  await select.focus();
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(select).toHaveValue('gpt-6-sol');
  await page.getByRole('button', { name: 'Save Changes', exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog', { name: 'Change generation model?', exact: true })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog', { name: 'Change generation model?', exact: true })).toHaveCount(0);
});

for (const user of [null, { id: 7, email: 'student@example.com', role: 'student' }]) test(`${user ? 'student' : 'guest'} cannot enter model settings`, async ({ page }) => {
  const state = await adminBackend(page, { user });
  await page.goto('/admin/ai-model');
  await expect(page).toHaveURL(user ? /\/chat$/ : /\/login$/);
  expect(state.calls.some((call) => call.path === endpoint)).toBe(false);
});
