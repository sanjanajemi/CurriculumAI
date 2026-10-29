/** Eight selected React scenarios. All backend responses are intercepted synthetic contracts. */
import { test, expect, chatBackend, adminBackend, student, conversation, storedMessage,
  citation, tier1, tier2, notices } from '../helpers/browser.mjs';

test.beforeEach(async ({ page }) => {
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.__verificationErrors = errors;
});
test.afterEach(async ({ page }) => { expect(page.__verificationErrors).toEqual([]); });
const input = (page) => page.getByRole('textbox', { name: 'Your programming question' });
async function send(page, text = 'What is recursion in Scala?') {
  await input(page).fill(text);
  await page.getByRole('button', { name: 'Send question', exact: true }).click();
}
async function registration(page) {
  await page.goto('/register');
  await page.getByLabel('Email address').fill(student.email);
  await page.getByRole('button', { name: 'Send verification code' }).click();
  await page.getByLabel('6-digit verification code').fill('654321');
  await page.getByRole('button', { name: 'Verify email' }).click();
  await page.getByLabel('Password', { exact: true }).fill('Synthetic-Verification-39!');
  await page.getByLabel('Confirm password', { exact: true }).fill('Synthetic-Verification-39!');
  await page.getByRole('button', { name: 'Create account', exact: true }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(input(page)).toBeEnabled();
}
function accountContracts({ url, state }) {
  if (url.pathname === '/api/auth/register/request-code/') return { status: 202 };
  if (url.pathname === '/api/auth/register/verify-code/') return { body: { detail: 'Email verified.' } };
  if (['/api/auth/register/complete/', '/api/auth/login/'].includes(url.pathname)) {
    state.user = student;
    return { status: url.pathname.includes('/complete/') ? 201 : 200,
      body: { user: student, csrfToken: 'synthetic-rotated' } };
  }
}

test('B01 — student registration, verification, logout and login interface', async ({ page }) => {
  const state = await chatBackend(page, { user: null, handler: accountContracts });
  await registration(page);
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel('Email address').fill(student.email);
  await page.getByLabel('Password', { exact: true }).fill('Synthetic-Verification-39!');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page).toHaveURL(/\/chat$/);
  expect(state.calls.filter((call) => call.path === '/api/auth/register/complete/')).toHaveLength(1);
  expect(state.calls.filter((call) => call.path === '/api/auth/login/')).toHaveLength(1);
  expect(state.calls.filter((call) => call.method === 'POST').every((call) => call.headers['x-csrftoken'])).toBe(true);
});

test('B02 — guest submission, pending state, answer and tier identification', async ({ page }) => {
  let release;
  const responseReady = new Promise((resolve) => { release = resolve; });
  const state = await chatBackend(page, { user: null, handler: async ({ url }) => {
    if (url.pathname === '/api/qa/answer/') { await responseReady; return { body: tier1() }; }
  } });
  await page.goto('/chat');
  await send(page);
  try {
    await expect(page.getByText('CurriculumAI is preparing an answer.', { exact: true })).toHaveCount(1);
    await expect(page.getByRole('button', { name: 'Send question' })).toBeDisabled();
    await expect(page.getByRole('group', { name: 'Suggested Scala questions' })).toHaveCount(0);
  } finally { release(); }
  await expect(page.getByText('Course Materials · Tier 1')).toBeVisible();
  await expect(page.locator('.answer-markdown')).toContainText('Pattern matching');
  expect(state.calls.filter((call) => call.path === '/api/qa/answer/')).toHaveLength(1);
  expect(state.calls.some((call) => call.path.startsWith('/api/chat/'))).toBe(false);
});

test('B03 — conversation navigation, reopen, rename and confirmed deletion', async ({ page }) => {
  const first = conversation(1, 'Recursion discussion');
  const second = conversation(2, 'Functions discussion');
  const state = await chatBackend(page, { conversations: [first, second], messages: {
    [first.id]: [storedMessage(1, 'Explain recursion.'), storedMessage(2, tier1().answer, true)],
    [second.id]: [storedMessage(1, 'Explain Scala functions.')],
  } });
  await page.goto('/chat');
  await page.getByRole('button', { name: first.title, exact: true }).click();
  await expect(page.getByLabel('Your question', { exact: true })).toContainText('Explain recursion.');
  await page.getByRole('button', { name: second.title, exact: true }).click();
  await expect(page.getByLabel('Your question', { exact: true })).toContainText('Explain Scala functions.');
  await page.getByRole('button', { name: first.title, exact: true }).click();
  await expect(page.locator('.answer-markdown')).toBeVisible();
  await page.getByLabel(`Actions for ${first.title}`).click();
  await page.getByRole('button', { name: 'Rename', exact: true }).click();
  await page.getByLabel('Chat title').fill('Renamed recursion');
  await page.getByRole('button', { name: 'Save title' }).click();
  await expect(page.getByRole('heading', { name: 'Renamed recursion', exact: true })).toBeVisible();
  await page.getByLabel('Actions for Renamed recursion').click();
  await page.getByRole('button', { name: 'Delete', exact: true }).click();
  await page.getByRole('button', { name: 'Delete chat', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Renamed recursion', exact: true })).toHaveCount(0);
  expect(state.conversations.map((row) => row.id)).toEqual([second.id]);
  expect(state.calls.find((call) => call.method === 'PATCH').body).toEqual({ title: 'Renamed recursion' });
  expect(state.calls.find((call) => call.method === 'DELETE').body).toEqual({ confirm: true });
});

test('B04 — expanded citations retain historical metadata after source deletion', async ({ page }) => {
  const item = conversation(1);
  await chatBackend(page, { conversations: [item], messages: { [item.id]: [
    storedMessage(1, 'Explain pattern matching.'), storedMessage(2, tier1().answer, true, {
      citations: [citation({ marker: undefined, source: null, chunk: null, source_available: false })],
    }),
  ] } });
  await page.goto('/chat');
  await page.getByRole('button', { name: item.title, exact: true }).click();
  const references = page.getByRole('region', { name: 'Course citations' });
  await references.locator('summary').click();
  await expect(references).toContainText('Pattern matching — lecture notes');
  await expect(references).toContainText('Page 12');
  await expect(references.getByText('Source no longer available')).toBeVisible();
  await expect(references).toContainText('pattern-matching.pdf');
});

test('B05 — all six external fallback explanations appear without course citations', async ({ page }) => {
  let reason = 'INSUFFICIENT_EVIDENCE';
  await chatBackend(page, { user: null, handler: ({ url }) =>
    url.pathname === '/api/qa/answer/' ? { body: tier2(reason) } : null });
  await page.goto('/chat');
  for (const [code, notice] of Object.entries(notices)) {
    reason = code;
    await send(page);
    await expect(page.getByText('Tier 2 · General AI Answer', { exact: true })).toBeVisible();
    await expect(page.locator('.fallback-notice')).toHaveText(notice);
    await expect(page.getByRole('region', { name: 'Course citations' })).toHaveCount(0);
    await page.getByRole('button', { name: 'New chat', exact: true }).click();
  }
});

test('B06 — source lifecycle, ingestion stages and aggregate usage displays', async ({ page }) => {
  const state = await adminBackend(page);
  await page.goto('/admin/sources');
  for (const status of ['Indexed', 'Processing', 'Queued', 'Failed', 'Pending deletion']) {
    await expect(page.getByText(status, { exact: true })).toBeVisible();
  }
  await expect(page.locator('.admin-usage').first()).toContainText('12 users');
  await expect(page.locator('.admin-usage').first()).toContainText('19 conversations');
  await page.getByRole('button', { name: 'Functions & recursion', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('list', { name: 'Processing stages' }).getByRole('listitem')).toHaveCount(9);
  await expect(dialog.locator('[aria-current="step"]')).toContainText('Embedding generation');
  expect(state.calls.some((call) => call.path.startsWith('/api/chat/'))).toBe(false);
});

test('B07 — independent tier model controls, confirmation and saved API contract', async ({ page }) => {
  const state = await adminBackend(page);
  await page.goto('/admin/ai-model');
  const first = page.getByLabel('Tier 1 model', { exact: true });
  const second = page.getByLabel('Tier 2 model', { exact: true });
  await first.selectOption('gpt-6-sol');
  await second.selectOption('gpt-5.4-mini');
  await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Confirm change', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.reload();
  await expect(first).toHaveValue('gpt-6-sol');
  await expect(second).toHaveValue('gpt-5.4-mini');
  await second.selectOption('gpt-5.4-nano');
  await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Confirm change', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(state.calls.filter((call) => call.method === 'PATCH').at(-1).body).toEqual({
    tier_1_model_id: 'gpt-6-sol', tier_2_model_id: 'gpt-5.4-nano', confirm: true,
  });
});

test('B08 — registration opens chat without requesting an unavailable old deferred bundle', async ({ page }) => {
  const state = await chatBackend(page, { user: null, handler: accountContracts });
  let replacement = false;
  const late = [];
  let documents = 0;
  page.on('request', (request) => { if (request.isNavigationRequest() && request.frame() === page.mainFrame()) documents += 1; });
  await page.route(/\/(?:src\/pages\/chat\/ChatPage\.jsx|assets\/ChatPage-[^/]+\.js)/, (route) => {
    if (!replacement) return route.continue();
    late.push(route.request().url());
    return route.fulfill({ status: 200, contentType: 'text/html', body: '<!doctype html><html></html>' });
  });
  await page.goto('/register');
  await expect(page.getByLabel('Email address')).toBeVisible();
  replacement = true;
  // Stay on the mounted registration page; a second navigation would reload current assets.
  await page.getByLabel('Email address').fill(student.email);
  await page.getByRole('button', { name: 'Send verification code' }).click();
  await page.getByLabel('6-digit verification code').fill('654321');
  await page.getByRole('button', { name: 'Verify email' }).click();
  await page.getByLabel('Password', { exact: true }).fill('Synthetic-Verification-39!');
  await page.getByLabel('Confirm password', { exact: true }).fill('Synthetic-Verification-39!');
  await page.getByRole('button', { name: 'Create account', exact: true }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(input(page)).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Reload CurriculumAI' })).toHaveCount(0);
  expect(late).toEqual([]);
  expect(documents).toBe(1);
  expect(state.calls.filter((call) => call.path === '/api/auth/register/complete/')).toHaveLength(1);
});
