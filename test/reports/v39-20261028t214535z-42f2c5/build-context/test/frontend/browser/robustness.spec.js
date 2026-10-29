/** Full-system UI regressions use synthetic API responses; no live credentials or AI calls. */
import { expect, test } from '../../thesis_verification/shared/playwright.mjs';
import { AxeBuilder } from '../../thesis_verification/shared/playwright.mjs';
import { chatBackend, citation, conversation, storedMessage, student, tier1 } from '../../thesis_verification/shared/chat-fixtures.js';
import { adminBackend, source } from '../../thesis_verification/shared/admin-fixtures.js';

// #Final — Chapter 5 §5.9: registration survives a later deployment change without a deferred chat import
test('verified registration opens the dashboard even when an old deferred chat bundle is unavailable', async ({ page }) => {
  const errors = [];
  const lateChatRequests = [];
  let replacementDeployed = false;
  let documents = 0;
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('request', (request) => { if (request.isNavigationRequest() && request.frame() === page.mainFrame()) documents += 1; });
  const state = await chatBackend(page, { user: null, handler: ({ url, state }) => {
    if (url.pathname === '/api/auth/register/request-code/') return { status: 202 };
    if (url.pathname === '/api/auth/register/verify-code/') return { body: { detail: 'Email verified.' } };
    if (url.pathname === '/api/auth/register/complete/') {
      state.user = student;
      return { status: 201, body: { user: student, csrfToken: 'synthetic-rotated' } };
    }
  } });
  // The deployment changes after registration opens. Initial eager dependencies
  // must load normally; any later deferred chat import receives the stale-asset response.
  await page.route(/\/(?:src\/pages\/chat\/ChatPage\.jsx|assets\/ChatPage-[^/]+\.js)/,
    (route) => {
      if (!replacementDeployed) return route.continue();
      lateChatRequests.push(new URL(route.request().url()).pathname);
      return route.fulfill({ status: 200, contentType: 'text/html', body: '<!doctype html><html></html>' });
    });
  await page.goto('/register');
  await expect(page.getByLabel('Email address')).toBeVisible();
  replacementDeployed = true;
  await page.getByLabel('Email address').fill(student.email);
  await page.getByRole('button', { name: 'Send verification code' }).click();
  await page.getByLabel('6-digit verification code').fill('654321');
  await page.getByRole('button', { name: 'Verify email' }).click();
  await page.getByLabel('Password', { exact: true }).fill('synthetic-password-only');
  await page.getByLabel('Confirm password', { exact: true }).fill('synthetic-password-only');
  await page.getByRole('button', { name: 'Create account', exact: true }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Reload CurriculumAI' })).toHaveCount(0);
  await expect(page.getByRole('textbox', { name: 'Your programming question' })).toBeEnabled();
  expect(documents, 'Registration must not require a document reload').toBe(1);
  expect(lateChatRequests).toEqual([]);
  expect(state.calls.filter((call) => call.path === '/api/auth/register/complete/')).toHaveLength(1);
  expect(state.calls.some((call) => call.path.startsWith('/api/qa/'))).toBe(false);
  expect(errors).toEqual([]);
  await page.screenshot({ path: '.tmp/registration-fix/dashboard.png', fullPage: true });
});

test('a denied student request rechecks identity without focus and clears private history', async ({ page }) => {
  const item = conversation(1, 'Private saved conversation');
  let expired = false;
  const state = await chatBackend(page, { conversations: [item], handler: ({ url }) =>
    expired && url.pathname.startsWith('/api/chat/') ? { status: 403, body: { detail: 'private server detail' } } : null });
  await page.goto('/chat'); await expect(page.getByText(item.title, { exact: true })).toBeVisible();
  state.user = null; expired = true;
  await page.getByRole('button', { name: item.title, exact: true }).click();
  await expect(page.getByText('Guest workspace', { exact: true })).toBeVisible();
  await expect(page.getByText(item.title, { exact: true })).toHaveCount(0);
  await expect(page.locator('body')).not.toContainText('private server detail');
  expect(state.calls.filter((call) => call.path === '/api/auth/me/').length).toBeGreaterThan(1);
});

test('a denied admin request rechecks identity and removes the administrator shell', async ({ page }) => {
  let expired = false;
  const state = await adminBackend(page, { handler: ({ url }) => expired && url.pathname === '/api/knowledge/sources/' ? { status: 403, body: {} } : null });
  await page.goto('/admin/sources'); await expect(page.getByRole('heading', { name: 'Knowledge Sources', exact: true })).toBeVisible();
  state.user = null; expired = true; await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/); await expect(page.locator('.admin-shell')).toHaveCount(0);
});

test('malformed list responses stay in the normal recoverable error state', async ({ page }) => {
  const errors = []; page.on('pageerror', (error) => errors.push(error.message));
  let malformed = true;
  await adminBackend(page, { handler: ({ url }) => malformed && url.pathname === '/api/knowledge/sources/' ? { body: { unexpected: 'private database detail' } } : null });
  await page.goto('/admin/sources'); await expect(page.getByRole('alert')).toContainText('couldn’t be refreshed');
  await expect(page.getByRole('button', { name: 'Reload CurriculumAI' })).toHaveCount(0);
  await expect(page.locator('body')).not.toContainText('private database detail');
  malformed = false; await page.getByRole('button', { name: 'Try again', exact: true }).click();
  await expect(page.locator('tbody tr')).toHaveCount(5); expect(errors).toEqual([]);
});

test('a missing lazy module shows safe application recovery instead of a blank screen', async ({ page }) => {
  await adminBackend(page);
  await page.route(/\/(?:src\/components\/admin\/AdminShell\.jsx|assets\/AdminShell-[^/]+\.js)/, (route) => route.abort('failed'));
  await page.goto('/admin'); await expect(page.getByRole('button', { name: 'Reload CurriculumAI' })).toBeVisible();
  await expect(page.locator('body')).not.toContainText(/TypeError|Failed to fetch|stack|\.jsx/);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.unroute(/\/(?:src\/components\/admin\/AdminShell\.jsx|assets\/AdminShell-[^/]+\.js)/);
  await page.getByRole('button', { name: 'Reload CurriculumAI' }).click();
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
});

test('direct public routes and hard refresh retain safe route decisions', async ({ page }) => {
  await chatBackend(page, { user: null });
  for (const [path, expected] of [['/', '/login'], ['/login', '/login'], ['/register', '/register'],
    ['/verify-email', '/register'], ['/forgot-password', '/forgot-password'], ['/reset-password', '/reset-password'],
    ['/chat', '/chat'], ['/admin', '/login']]) {
    await page.goto(path); await expect(page).toHaveURL(new RegExp(`${expected}$`));
    await page.reload(); await expect(page).toHaveURL(new RegExp(`${expected}$`));
    await expect(page.locator('main')).toBeVisible();
  }
});

test('student hard refresh reopens encrypted-backend history without storing it in the browser', async ({ page }) => {
  const item = conversation(1, 'Saved Scala question');
  const state = await chatBackend(page, { conversations: [item], messages: { [item.id]: [storedMessage(1, 'Question from saved history'), storedMessage(2, tier1().answer, true)] } });
  await page.goto('/chat'); await page.getByRole('button', { name: item.title, exact: true }).click();
  await expect(page.getByText('Question from saved history', { exact: true })).toBeVisible();
  await page.reload(); await page.getByRole('button', { name: item.title, exact: true }).click();
  await expect(page.getByText('Question from saved history', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => ({ local: Object.keys(localStorage), session: Object.keys(sessionStorage) }))).toEqual({ local: [], session: ['curriculumai.startup-seen'] });
  expect(state.calls.some((call) => call.path.startsWith('/api/knowledge/'))).toBe(false);
});

test('source removal after worker cleanup replaces stale list data and detail remains safe', async ({ page }) => {
  let removed = false;
  const state = await adminBackend(page, { sources: [source(1, { status: 'PENDING_DELETION', delete_after: new Date(Date.now() - 1000).toISOString() })],
    handler: ({ url }) => removed && /\/api\/knowledge\/sources\/[^/]+\/$/.test(url.pathname) ? { status: 404, body: { detail: 'private storage path' } } : null });
  await page.goto('/admin/sources'); await page.getByRole('button', { name: 'Programming lecture 1', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible(); removed = true; state.sources = [];
  await page.getByRole('button', { name: 'Close dialog' }).click();
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'No knowledge sources yet' })).toBeVisible();
  await expect(page.getByText('Programming lecture 1', { exact: true })).toHaveCount(0);
  await expect(page.locator('body')).not.toContainText('private storage path');
});

test('multiple course citations preserve only supplied locations alongside long Markdown and quotations', async ({ page }) => {
  const references = [citation({ source_title_snapshot: 'Long course source title '.repeat(12) }),
    citation({ marker: '[S2]', position: 2, source_type_snapshot: 'PPTX', original_filename_snapshot: 'slides.pptx', page_number_snapshot: null, slide_number_snapshot: 8 }),
    citation({ marker: '[S3]', position: 3, source_type_snapshot: 'DOCX', original_filename_snapshot: 'notes.docx', page_number_snapshot: null, locator_snapshot: 'Pattern examples' })];
  await chatBackend(page, { user: null, answer: tier1({ answer: `${tier1().answer}\n\n> A supplied supporting quotation. [S2]\n\n${'A longer explanation with meaningful punctuation. '.repeat(60)} [S3]`, citations: references }) });
  await page.goto('/chat'); await page.getByRole('textbox', { name: 'Your programming question' }).fill('Explain the course examples.');
  await page.getByRole('button', { name: 'Send question' }).click();
  await expect(page.locator('.citation-card')).toHaveCount(3);
  await expect(page.locator('.citation-card').nth(0)).toContainText('Page 12');
  await expect(page.locator('.citation-card').nth(1)).toContainText('Slide 8');
  await expect(page.locator('.citation-card').nth(1)).not.toContainText('Page');
  await expect(page.locator('.citation-card').nth(2)).toContainText('Pattern examples');
  await expect(page.locator('.answer-markdown blockquote')).toContainText('supplied supporting quotation');
  await expect(page.locator('body')).not.toContainText(/similarity|vector distance|routing threshold/);
  for (const width of [320, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
});
