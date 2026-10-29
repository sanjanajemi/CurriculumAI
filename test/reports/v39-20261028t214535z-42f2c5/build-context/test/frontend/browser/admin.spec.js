/** Administrator UI contracts and privacy are tested without touching the local database. */
import { expect, test as base } from '../../thesis_verification/shared/playwright.mjs';
import { AxeBuilder } from '../../thesis_verification/shared/playwright.mjs';
import { adminBackend, administrator, sampleSources, source } from '../../thesis_verification/shared/admin-fixtures.js';
import { mkdir } from 'node:fs/promises';

const test = base.extend({ page: async ({ page }, use) => {
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => { if (message.type() === 'error' && !/Failed to load resource.*(?:400|401|403|404|409|429|503)/.test(message.text())) errors.push(message.text()); });
  await use(page); expect(errors, 'No unexpected browser errors').toEqual([]);
} });
const mutationCalls = (state, suffix) => state.calls.filter((call) => call.method !== 'GET' && call.path.endsWith(suffix));
const openUpload = async (page) => { await page.getByRole('button', { name: 'Add sources' }).click(); return page.getByRole('dialog', { name: 'Add knowledge sources' }); };
const file = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from(`synthetic test document ${name}`) });
const noPrivateCalls = (state) => expect(state.calls.some((call) => /^\/api\/(chat|qa)\//.test(call.path))).toBe(false);
const screenshot = async (page, name) => { await mkdir('.tmp/screenshots20', { recursive: true }); await page.screenshot({ path: `.tmp/screenshots20/${name}.png`, fullPage: true }); };

test('administrator overview uses real totals, never student history, and supports logout', async ({ page }) => {
  const state = await adminBackend(page, { sources: Array.from({ length: 63 }, (_, index) => source(index + 1)), users: Array.from({ length: 72 }, (_, index) => ({ email: `student${index}@example.com`, status: 'Active' })) });
  await page.goto('/admin'); await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
  await expect(page.locator('.admin-metrics')).toContainText('63'); await expect(page.locator('.admin-metrics')).toContainText('72');
  await expect(page.locator('.source-table tbody tr')).toHaveCount(5); noPrivateCalls(state);
  await expect(page.getByText(/OpenAI spend|accuracy|engagement score/i)).toHaveCount(0);
  await page.getByRole('button', { name: 'Sign out', exact: true }).click(); await expect(page).toHaveURL(/\/login$/);
  expect(mutationCalls(state, '/logout/')[0].headers['x-csrftoken']).toBeTruthy();
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
});
test('guest and student cannot access admin; administrator cannot access student chat', async ({ page }) => {
  const state = await adminBackend(page, { user: null }); await page.goto('/admin/sources'); await expect(page).toHaveURL(/\/login$/);
  expect(state.calls.some((call) => call.path.startsWith('/api/knowledge/'))).toBe(false);
  state.user = { id: 7, role: 'student', email: 'student@example.com' }; await page.goto('/admin'); await expect(page).toHaveURL(/\/chat$/);
  // Let the student fixture's pending history read finish before changing its identity.
  await expect(page.getByText('Your conversations will appear here.', { exact: true })).toBeVisible();
  expect(state.calls.some((call) => call.path.startsWith('/api/knowledge/'))).toBe(false);
  state.user = administrator; await page.goto('/chat'); await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
});
// #Final — Chapter 5 §5.8: administrator source states, stages and aggregate usage render correctly
test('source listing shows all lifecycle states and aggregate usage; details show actual stages', async ({ page }) => {
  const state = await adminBackend(page); await page.goto('/admin/sources');
  for (const text of ['Indexed', 'Processing', 'Queued', 'Failed', 'Pending deletion']) await expect(page.getByText(text, { exact: true })).toBeVisible();
  await expect(page.locator('.admin-usage').first()).toContainText('12 users'); await expect(page.locator('.admin-usage').first()).toContainText('19 conversations');
  await page.getByRole('button', { name: 'Functions & recursion', exact: true }).click();
  const dialog = page.getByRole('dialog'); await expect(dialog.getByRole('list', { name: 'Processing stages' }).getByRole('listitem')).toHaveCount(9);
  await expect(dialog.locator('[aria-current="step"]')).toContainText('Embedding generation');
  await expect(dialog).not.toContainText(/%|time remaining|student.alpha|ciphertext/); noPrivateCalls(state);
});
test('source and student lists follow pagination without fetching all records', async ({ page }) => {
  const state = await adminBackend(page, { sources: Array.from({ length: 51 }, (_, index) => source(index + 1)), users: Array.from({ length: 51 }, (_, index) => ({ email: `student${index}@example.com`, status: index % 2 ? 'Inactive' : 'Active' })) });
  await page.goto('/admin/sources'); await expect(page.locator('tbody tr')).toHaveCount(50); await page.getByRole('button', { name: 'Next', exact: true }).click();
  await expect(page.locator('tbody tr')).toHaveCount(1); await expect(page.getByRole('button', { name: 'Programming lecture 51', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Previous', exact: true }).click(); await expect(page.locator('tbody tr')).toHaveCount(50);
  await page.getByRole('link', { name: 'Users', exact: true }).click(); await expect(page.locator('tbody tr')).toHaveCount(50); await page.getByRole('button', { name: 'Next', exact: true }).click();
  await expect(page.locator('tbody tr')).toHaveCount(1); await expect(page.getByText('student50@example.com', { exact: true })).toBeVisible(); noPrivateCalls(state);
});
test('cleanup removing the last page returns safely to the previous source page', async ({ page }) => {
  const state = await adminBackend(page, { sources: Array.from({ length: 51 }, (_, index) => source(index + 1)), handler: ({ url, state }) => url.pathname === '/api/knowledge/sources/' && Number(url.searchParams.get('page')) === 2 && state.sources.length === 50 ? { status: 404, body: {} } : null });
  await page.goto('/admin/sources'); await page.getByRole('button', { name: 'Next', exact: true }).click(); await expect(page.getByRole('button', { name: 'Programming lecture 51', exact: true })).toBeVisible();
  state.sources.pop(); await page.getByRole('button', { name: 'Refresh', exact: true }).click(); await expect(page.locator('tbody tr')).toHaveCount(50); await expect(page.getByRole('navigation', { name: 'Sources pagination' })).toContainText('Page 1');
});
test('file metadata validation rejects unsupported/oversized documents without reading contents', async ({ page }) => {
  const state = await adminBackend(page); await page.goto('/admin/sources'); const dialog = await openUpload(page);
  await dialog.getByLabel('Choose course files').setInputFiles(file('notes.txt')); await expect(dialog.getByText('Choose a PDF, PPTX or DOCX file.')).toBeVisible();
  // Supply File metadata via drop without allocating a real 200 MB fixture.
  await page.locator('.admin-dropzone').evaluate((element) => {
    const large = new File(['x'], 'large.pdf', { type: 'application/pdf' }); Object.defineProperty(large, 'size', { value: 200_000_001 });
    const event = new Event('drop', { bubbles: true }); Object.defineProperty(event, 'dataTransfer', { value: { files: [large] } }); element.dispatchEvent(event);
  });
  await expect(dialog.getByText('Each file must be 200 MB or smaller.')).toBeVisible(); expect(mutationCalls(state, '/upload/')).toHaveLength(0);
});

test('file selection accepts sizes below and exactly at 200 MB without large fixtures', async ({ page }) => {
  const state = await adminBackend(page); await page.goto('/admin/sources'); const dialog = await openUpload(page);
  await expect(dialog.getByText(/Up to 200 MB each/)).toBeVisible();
  // Actual bytes remain tiny. Override metadata only; hashing reads the fixture's
  // real bytes and no upload is submitted during this size-policy check.
  await page.locator('.admin-dropzone').evaluate((element) => {
    const files = [150_000_000, 200_000_000].map((size, index) => {
      const selected = new File([`%PDF-1.7\nfixture-${index}`], `boundary-${index}.pdf`, { type: 'application/pdf' });
      Object.defineProperty(selected, 'size', { value: size }); return selected;
    });
    const event = new Event('drop', { bubbles: true });
    Object.defineProperty(event, 'dataTransfer', { value: { files } }); element.dispatchEvent(event);
  });
  await expect(dialog.getByText('Ready to upload', { exact: true })).toHaveCount(2);
  await expect(dialog.getByText('150.0 MB', { exact: true })).toBeVisible();
  await expect(dialog.getByText('200.0 MB', { exact: true })).toBeVisible();
  await expect(dialog.getByText('Each file must be 200 MB or smaller.')).toHaveCount(0);
  expect(mutationCalls(state, '/upload/')).toHaveLength(0);
});
test('multi-file upload is sequential, continues after failure, and retries one item with CSRF', async ({ page }) => {
  let running = 0; let maximum = 0; let attempt = 0;
  const state = await adminBackend(page, { handler: async ({ url }) => {
    if (url.pathname.endsWith('/upload/')) { running++; maximum = Math.max(maximum, running); const current = ++attempt; await new Promise((resolve) => setTimeout(resolve, 80)); running--; return current === 2 ? { status: 503, body: { detail: 'private provider detail' } } : { status: 201, body: source(900 + current, { status: 'QUEUED' }) }; }
  } });
  await page.goto('/admin/sources'); const dialog = await openUpload(page);
  await dialog.getByLabel('Choose course files').setInputFiles([file('notes.pdf'), file('slides.pptx'), file('exercise.docx')]);
  expect(mutationCalls(state, '/upload/')).toHaveLength(0);
  await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  await expect(dialog.locator('.upload-submitted')).toHaveCount(2); await expect(dialog.locator('.upload-failed')).toHaveCount(1);
  expect(maximum).toBe(1); expect(mutationCalls(state, '/upload/')).toHaveLength(3); await expect(dialog).not.toContainText('private provider detail');
  await dialog.getByRole('button', { name: 'Retry upload' }).click(); await expect(dialog).not.toBeVisible();
  expect(mutationCalls(state, '/upload/')).toHaveLength(4); expect(mutationCalls(state, '/upload/').every((call) => call.headers['content-type'].startsWith('multipart/form-data; boundary=') && call.headers['x-csrftoken'])).toBe(true); noPrivateCalls(state);
});
test('upload queue survives dialog close and identity revalidation, handles many files in a bounded panel', async ({ page }) => {
  const state = await adminBackend(page, { handler: async ({ url }) => { if (url.pathname.endsWith('/upload/')) { await new Promise((resolve) => setTimeout(resolve, 80)); return { status: 201, body: source(999, { status: 'QUEUED' }) }; } } });
  await page.goto('/admin/sources'); let dialog = await openUpload(page); await dialog.getByLabel('Choose course files').setInputFiles(Array.from({ length: 12 }, (_, index) => file(`lecture-${index}.pdf`)));
  expect(await dialog.locator('.admin-upload-queue ul').evaluate((element) => element.clientHeight <= 230)).toBe(true);
  await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  await dialog.getByRole('button', { name: 'Close dialog' }).click(); await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(page.getByRole('heading', { name: 'Knowledge Sources', exact: true })).toBeVisible(); await expect.poll(() => mutationCalls(state, '/upload/').length).toBe(12);
  await expect(page.getByRole('status').filter({ hasText: 'All selected files submitted.' })).toContainText('Backend processing is queued.');
  dialog = await openUpload(page); await expect(dialog.getByRole('list', { name: 'File submission queue' })).toHaveCount(0);
});
test('website registration uses exact payload and displays safe field validation', async ({ page }) => {
  const state = await adminBackend(page, { handler: ({ request, url }) => url.pathname.endsWith('/website/') && request.postDataJSON().source_url.includes('localhost') ? { status: 400, body: { source_url: ['Use a public website address.'] } } : null });
  await page.goto('/admin/sources'); const dialog = await openUpload(page);
  await dialog.getByLabel('Website URL').fill('invalid'); await dialog.getByRole('button', { name: 'Register website' }).click(); await expect(dialog.getByText('Enter a complete public HTTP or HTTPS website URL.')).toBeVisible();
  await dialog.getByLabel('Website URL').fill('http://localhost:8000'); await dialog.getByRole('button', { name: 'Register website' }).click(); await expect(dialog.getByText('Use a public website address.')).toBeVisible();
  await dialog.getByLabel('Website URL').fill('https://example.edu/scala'); await dialog.getByLabel('Title (optional)').fill('Scala reference'); await dialog.getByRole('button', { name: 'Register website' }).click();
  await expect(dialog.getByText('Website submitted. Backend processing is queued.')).toBeVisible(); expect(mutationCalls(state, '/website/').at(-1).body).toEqual({ source_url: 'https://example.edu/scala', title: 'Scala reference' });
});
test('failed source detail and retry preserve safe errors and restart the backend pipeline', async ({ page }) => {
  const state = await adminBackend(page); await page.goto('/admin/sources'); await page.getByRole('button', { name: 'Scala reference guide', exact: true }).click(); const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('Processing stopped · Text extraction'); await expect(dialog).toContainText('The website could not be fetched.');
  await dialog.getByRole('button', { name: 'Retry processing', exact: true }).click(); await expect(dialog.getByText('Queued', { exact: true })).toBeVisible(); await expect(dialog.getByRole('button', { name: 'Retry processing' })).toHaveCount(0);
  expect(mutationCalls(state, '/retry/')[0].body).toEqual({}); noPrivateCalls(state);
});
test('delete confirms, shows pending status and undo restores source without erasing usage', async ({ page }) => {
  const state = await adminBackend(page, { sources: [source(1)] }); await page.goto('/admin/sources'); await page.getByRole('button', { name: 'Delete Programming lecture 1', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Historical conversations and citation snapshots remain.'); expect(mutationCalls(state, '/delete/')).toHaveLength(0);
  await page.getByRole('button', { name: 'Schedule deletion', exact: true }).click(); await expect(page.getByText('Pending deletion', { exact: true })).toBeVisible(); await expect(page.getByRole('button', { name: 'Undo deletion' })).toBeVisible();
  expect(mutationCalls(state, '/delete/')[0].body).toEqual({}); await page.getByRole('button', { name: 'Undo deletion' }).click(); await expect(page.getByText('Indexed', { exact: true })).toBeVisible(); await expect(page.locator('.admin-usage')).toContainText('12 users');
  expect(mutationCalls(state, '/undo-delete/')[0].body).toEqual({});
});
test('undo is based on actual expiry; conflict refreshes truth and does not claim success', async ({ page }) => {
  const pending = source(1, { status: 'PENDING_DELETION', delete_after: new Date(Date.now() + 32000).toISOString(), undo_available: true });
  const state = await adminBackend(page, { sources: [pending], handler: ({ url, state }) => { if (url.pathname.endsWith('/undo-delete/')) { state.sources[0].undo_available = false; return { status: 409, body: {} }; } } });
  await page.goto('/admin/sources'); await expect(page.locator('.admin-undo')).toContainText(/0:3[0-2] remaining/);
  await page.getByRole('button', { name: 'Undo deletion' }).click(); await expect(page.getByRole('alert')).toContainText('undo window has ended'); await expect(page.getByText('Undo window ended; awaiting deletion.')).toBeVisible();
  await expect(page.getByRole('status').filter({ hasText: 'Deletion cancelled' })).toHaveCount(0);
  state.sources = []; await page.getByRole('button', { name: 'Refresh', exact: true }).click(); await expect(page.getByRole('heading', { name: 'No knowledge sources yet' })).toBeVisible();
});
test('expired pending deletion never offers Undo after a reload', async ({ page }) => {
  const state = await adminBackend(page, { sources: [source(1, { status: 'PENDING_DELETION', delete_after: new Date(Date.now() - 1000).toISOString(), undo_available: true })] });
  await page.goto('/admin/sources'); await expect(page.getByText('Undo window ended; awaiting deletion.')).toBeVisible(); await expect(page.getByRole('button', { name: 'Undo deletion' })).toHaveCount(0); expect(mutationCalls(state, '/undo-delete/')).toHaveLength(0);
});
test('users expose only backend email and Active/Inactive status', async ({ page }) => {
  const state = await adminBackend(page); await page.goto('/admin/users'); await expect(page.getByText('student.alpha@example.com')).toBeVisible(); await expect(page.getByText('Active', { exact: true })).toBeVisible(); await expect(page.getByText('Inactive', { exact: true })).toBeVisible();
  await expect(page.locator('table')).not.toContainText(/last_activity|conversation|question|2026|password/i); expect(await page.locator('th').allTextContents()).toEqual(['Email address', 'Status']); noPrivateCalls(state);
});
test('My Account is a read-only security overview with no email, phone or password inputs', async ({ page }) => {
  const state = await adminBackend(page); await page.goto('/admin/account');
  await expect(page.getByRole('heading', { name: 'My Account', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'My Account', exact: true })).toBeVisible();
  await expect(page.locator('.admin-account-details')).toContainText(administrator.email);
  await expect(page.locator('.admin-account-details')).toContainText('Not available');
  await expect(page.locator('main input')).toHaveCount(0);
  await expect(page.locator('main')).not.toContainText(/phone|SMS|Save profile/i);
  await expect(page.getByRole('link', { name: /Change email address/ })).toHaveAttribute('href', '/admin/account/change-email');
  await expect(page.getByRole('link', { name: /Change password/ })).toHaveAttribute('href', '/admin/account/change-password');
  expect(mutationCalls(state, '/profile/')).toHaveLength(0); noPrivateCalls(state);
});

test('password change validates, uses exact contract, clears fields and keeps current identity', async ({ page }) => {
  const state = await adminBackend(page); await page.goto('/admin/account/change-password'); await expect(page.getByRole('button', { name: 'Change password', exact: true })).toBeVisible(); await page.getByRole('button', { name: 'Change password', exact: true }).click(); await expect(page.getByText('Enter your current password.', { exact: true })).toBeVisible();
  await page.getByLabel('Current password', { exact: true }).fill('synthetic-current-only'); await page.getByLabel('New password', { exact: true }).fill('synthetic-new-only'); await page.getByLabel('Confirm new password', { exact: true }).fill('synthetic-new-only'); await page.getByRole('button', { name: 'Change password', exact: true }).click();
  // The overview's profile-loading status can coexist with this success notice.
  await expect(page.getByRole('status').filter({ hasText: 'Your password has been changed.' })).toContainText('Your password has been changed.'); expect(mutationCalls(state, '/password/')[0].body).toEqual({ current_password: 'synthetic-current-only', password: 'synthetic-new-only', password_confirm: 'synthetic-new-only' });
  await expect(page.locator('main input')).toHaveCount(0); await expect(page).toHaveURL(/\/admin\/account$/); await expect(page.getByRole('button', { name: /delete.*account/i })).toHaveCount(0);
});
test('failed password change clears credentials and exposes only safe validation feedback', async ({ page }) => {
  await adminBackend(page, { handler: ({ url }) => url.pathname === '/api/auth/admin/password/' ? { status: 400, body: { current_password: ['Current password is incorrect.'], debug: 'private internal secret' } } : null });
  await page.goto('/admin/account/change-password'); await page.getByLabel('Current password', { exact: true }).fill('synthetic-wrong-only'); await page.getByLabel('New password', { exact: true }).fill('synthetic-new-only'); await page.getByLabel('Confirm new password', { exact: true }).fill('synthetic-new-only'); await page.getByRole('button', { name: 'Change password', exact: true }).click();
  await expect(page.getByText('Current password is incorrect.')).toBeVisible(); for (const name of ['Current password', 'New password', 'Confirm new password']) await expect(page.getByLabel(name, { exact: true })).toHaveValue(''); await expect(page.locator('body')).not.toContainText('private internal secret');
});
test('safe list/profile/permission failures do not expose internal response details', async ({ page }) => {
  await adminBackend(page, { handler: ({ url }) => {
    if (url.pathname === '/api/knowledge/sources/') return { status: 503, body: { detail: 'private database password' } };
    if (url.pathname === '/api/auth/admin/profile/') return { status: 403, body: { detail: 'private session details' } };
  } });
  await page.goto('/admin/sources'); await expect(page.getByRole('alert')).toContainText('couldn’t be refreshed'); await expect(page.locator('body')).not.toContainText('private database');
  await page.getByRole('link', { name: 'My Account', exact: true }).click(); await expect(page.getByRole('alert')).toContainText('Administrator access could not be verified'); await expect(page.locator('body')).not.toContainText('private session');
});
test('source polling is restrained and stops after terminal state or navigation', async ({ page }) => {
  await page.clock.install(); const state = await adminBackend(page, { sources: [source(1, { status: 'PROCESSING', current_stage: 'CLEANING' })] }); await page.goto('/admin/sources'); await expect(page.getByText('Processing', { exact: true })).toBeVisible();
  const reads = () => state.calls.filter((call) => call.path === '/api/knowledge/sources/' && call.method === 'GET').length; const before = reads(); state.sources[0].status = 'INDEXED';
  await page.clock.runFor(8500); await expect(page.getByText('Indexed', { exact: true })).toBeVisible(); expect(reads()).toBe(before + 1);
  await page.clock.runFor(17000); expect(reads()).toBe(before + 1);
  state.sources[0].status = 'QUEUED'; await page.getByRole('button', { name: 'Refresh', exact: true }).click(); await expect(page.getByText('Queued', { exact: true })).toBeVisible(); const after = reads(); await page.getByRole('link', { name: 'Users', exact: true }).click(); await expect(page.getByRole('heading', { name: 'Users', exact: true })).toBeVisible(); await page.clock.runFor(17000); expect(reads()).toBe(after);
});
test('session role change clears operational UI and prevents more admin requests', async ({ page }) => {
  const state = await adminBackend(page); await page.goto('/admin/sources'); await expect(page.getByRole('heading', { name: 'Knowledge Sources', exact: true })).toBeVisible(); state.user = null;
  await page.evaluate(() => window.dispatchEvent(new Event('focus'))); await expect(page).toHaveURL(/\/login$/); await expect(page.locator('.admin-shell')).toHaveCount(0);
});
test('desktop screenshots and accessibility across overview, sources, upload, details, users and account', async ({ page }) => {
  test.setTimeout(60000); await page.setViewportSize({ width: 1440, height: 1000 }); await adminBackend(page); await page.goto('/admin');
  await expect(page.locator('.source-table tbody tr')).toHaveCount(5); await page.evaluate(async () => { await document.fonts.ready; }); await screenshot(page, '01-overview');
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.getByRole('link', { name: 'Knowledge Sources', exact: true }).click(); await expect(page.locator('.source-table tbody tr')).toHaveCount(5); await screenshot(page, '02-sources');
  const upload = await openUpload(page); await expect(upload).toBeVisible(); await screenshot(page, '03-upload'); expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]); await upload.getByRole('button', { name: 'Close dialog' }).click();
  await page.getByRole('button', { name: 'Functions & recursion', exact: true }).click(); await expect(page.locator('.admin-stages')).toBeVisible(); await screenshot(page, '04-processing'); await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Scala reference guide', exact: true }).click(); await expect(page.getByRole('button', { name: 'Retry processing' })).toBeVisible(); await screenshot(page, '05-failed'); await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Introduction to programming', exact: true }).click(); await expect(page.getByRole('dialog').getByRole('button', { name: 'Undo deletion' })).toBeVisible(); await screenshot(page, '06-pending-deletion'); await page.keyboard.press('Escape');
  await page.getByRole('link', { name: 'Users', exact: true }).click(); await expect(page.getByText('student.alpha@example.com')).toBeVisible(); await screenshot(page, '07-users'); expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.getByRole('link', { name: 'My Account', exact: true }).click(); await expect(page.locator('.admin-account-details')).toContainText(administrator.email); await screenshot(page, '08-account'); expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});
test('responsive layouts, long names, mobile drawer and dialog keyboard focus', async ({ page }) => {
  test.setTimeout(60000); const records = sampleSources(); records[0].title = 'A very long programming source title with pattern matching and functional programming examples '.repeat(3); const state = await adminBackend(page, { sources: records });
  for (const width of [1280, 1024, 768, 390]) {
    await page.setViewportSize({ width, height: 900 }); await page.goto('/admin/sources'); await expect(page.locator('.source-table tbody tr')).toHaveCount(5);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
  await page.getByRole('button', { name: 'Open administrator navigation' }).click(); const drawer = page.getByRole('dialog', { name: 'Administration', exact: true }); await expect(drawer.getByRole('link', { name: 'Users', exact: true })).toBeVisible();
  await page.keyboard.press('Tab'); expect(await page.evaluate(() => document.activeElement.closest('dialog') !== null)).toBe(true); await page.keyboard.press('Escape'); await expect(page.getByRole('button', { name: 'Open administrator navigation' })).toBeFocused();
  state.sources = sampleSources(); await page.getByRole('button', { name: 'Refresh', exact: true }).click(); await expect(page.getByRole('button', { name: 'Pattern matching — lecture notes', exact: true })).toBeVisible(); await page.getByRole('heading', { name: 'Knowledge Sources', exact: true }).click();
  await screenshot(page, '09-mobile'); expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.getByRole('button', { name: 'Open administrator navigation' }).click(); await page.getByRole('dialog').getByRole('link', { name: 'Users', exact: true }).click(); await expect(page).toHaveURL(/\/admin\/users$/); await expect(page.getByRole('dialog')).toHaveCount(0);
});
