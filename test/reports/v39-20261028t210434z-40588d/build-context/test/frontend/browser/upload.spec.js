/** Native-picker lifecycle regressions use synthetic HTTP; live uploads are verified separately. */
import { expect, test } from '../../thesis_verification/shared/playwright.mjs';
import { adminBackend } from '../../thesis_verification/shared/admin-fixtures.js';
import { mkdir } from 'node:fs/promises';

test('returning from the Windows file chooser preserves the selected input during session recheck', async ({ page }) => {
  let holdIdentity = false;
  let releaseIdentity;
  const state = await adminBackend(page, { handler: async ({ url }) => {
    if (url.pathname === '/api/auth/me/' && holdIdentity) {
      await new Promise((resolve) => { releaseIdentity = resolve; });
    }
  } });
  await page.goto('/admin/sources');
  await page.getByRole('button', { name: 'Add sources' }).click();
  const dialog = page.getByRole('dialog', { name: 'Add knowledge sources' });
  const picker = await dialog.getByLabel('Choose course files').elementHandle();
  // Windows returns focus before delivering the file input's change event.
  holdIdentity = true;
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect.poll(() => Boolean(releaseIdentity)).toBe(true);
  await expect(dialog).not.toBeVisible();
  expect(await picker.evaluate((input) => input.isConnected)).toBe(true);
  await picker.setInputFiles({ name: 'picker-return.pdf', mimeType: 'application/pdf', buffer: Buffer.from('synthetic document') });
  holdIdentity = false;
  releaseIdentity();
  await expect(dialog.getByText('picker-return.pdf', { exact: true })).toBeVisible();
  expect(state.calls.filter((call) => call.path.endsWith('/upload/'))).toHaveLength(0);
  await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  await expect(dialog).not.toBeVisible();
  expect(state.calls.filter((call) => call.path.endsWith('/upload/'))).toHaveLength(1);
});

test('explicit submission uploads all formats, refreshes the list and resets the dialog', async ({ page }) => {
  const state = await adminBackend(page, { sources: [] });
  await page.goto('/admin/sources');
  await page.getByRole('button', { name: 'Add sources' }).click();
  const dialog = page.getByRole('dialog', { name: 'Add knowledge sources' });
  await dialog.getByLabel('Choose course files').setInputFiles(['pdf', 'pptx', 'docx'].map((extension) => ({
    name: `small.${extension}`, mimeType: 'application/octet-stream', buffer: Buffer.from(`synthetic ${extension} document`),
  })));
  await expect(dialog.getByText('Ready to upload', { exact: true })).toHaveCount(3);
  expect(state.calls.filter((call) => call.path.endsWith('/upload/'))).toHaveLength(0);
  await mkdir('.tmp/upload-regression', { recursive: true });
  await page.screenshot({ path: '.tmp/upload-regression/selected-files.png', fullPage: true });
  await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.locator('tbody tr')).toHaveCount(3);
  await expect(page.getByText('Queued', { exact: true })).toHaveCount(3);
  const uploads = state.calls.filter((call) => call.path.endsWith('/upload/'));
  expect(uploads).toHaveLength(3);
  expect(uploads.every((call) => call.headers['content-type'].startsWith('multipart/form-data; boundary=') && call.headers['x-csrftoken'])).toBe(true);
  await page.getByRole('button', { name: 'Add sources' }).click();
  await expect(dialog.getByRole('list', { name: 'File submission queue' })).toHaveCount(0);
});

test('malformed upload acceptance stays safely retryable instead of clearing the batch', async ({ page }) => {
  let malformed = true;
  const state = await adminBackend(page, { sources: [], handler: ({ url }) => malformed && url.pathname.endsWith('/upload/')
    ? { status: 201, body: { internal: 'private storage details' } } : null });
  await page.goto('/admin/sources'); await page.getByRole('button', { name: 'Add sources' }).click();
  const dialog = page.getByRole('dialog', { name: 'Add knowledge sources' });
  await dialog.getByLabel('Choose course files').setInputFiles({ name: 'retry.pdf', mimeType: 'application/pdf', buffer: Buffer.from('synthetic') });
  await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  await expect(dialog.locator('.upload-failed')).toHaveCount(1);
  await expect(dialog.getByRole('alert')).toContainText('Submission wasn’t confirmed');
  await expect(dialog).not.toContainText('private storage details');
  await mkdir('.tmp/upload-regression', { recursive: true });
  await page.screenshot({ path: '.tmp/upload-regression/failed-upload.png', fullPage: true });
  malformed = false; await dialog.getByRole('button', { name: 'Retry upload', exact: true }).click();
  await expect(dialog).not.toBeVisible();
  expect(state.calls.filter((call) => call.path.endsWith('/upload/'))).toHaveLength(2);
});

test('identical batch bytes including renamed files are blocked and removable', async ({ page }) => {
  const state = await adminBackend(page, { sources: [] });
  await page.goto('/admin/sources'); await page.getByRole('button', { name: 'Add sources' }).click();
  const dialog = page.getByRole('dialog', { name: 'Add knowledge sources' });
  const same = { name: 'same.pdf', mimeType: 'application/pdf', buffer: Buffer.from('synthetic') };
  await dialog.getByLabel('Choose course files').setInputFiles(same);
  await dialog.getByLabel('Choose course files').setInputFiles({ ...same, name: 'renamed.pdf' });
  await expect(dialog.getByRole('listitem')).toHaveCount(2);
  await expect(dialog.getByText('Duplicate selected', { exact: true })).toBeVisible();
  await expect(dialog.getByRole('alert')).toHaveText('This file is already selected in this upload batch.');
  await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  await expect(dialog.getByText('Submitted', { exact: true })).toBeVisible();
  expect(state.calls.filter((call) => call.path.endsWith('/upload/'))).toHaveLength(1);
  await dialog.getByRole('button', { name: 'Remove renamed.pdf', exact: true }).click();
  await expect(dialog).not.toBeVisible();
});

test('same filename with different bytes remains selectable and submits twice', async ({ page }) => {
  const state = await adminBackend(page, { sources: [] });
  await page.goto('/admin/sources'); await page.getByRole('button', { name: 'Add sources' }).click();
  const dialog = page.getByRole('dialog', { name: 'Add knowledge sources' });
  for (const content of ['first binary', 'different binary']) {
    await dialog.getByLabel('Choose course files').setInputFiles({ name: 'same.pdf', mimeType: 'application/pdf', buffer: Buffer.from(content) });
  }
  await expect(dialog.getByText('Ready to upload', { exact: true })).toHaveCount(2);
  await expect(dialog.getByText('Duplicate selected', { exact: true })).toHaveCount(0);
  await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  await expect(dialog).not.toBeVisible();
  expect(state.calls.filter((call) => call.path.endsWith('/upload/'))).toHaveLength(2);
});

test('backend duplicate is specific, never submitted, and does not stop other files', async ({ page }) => {
  let uploads = 0;
  const state = await adminBackend(page, { sources: [], handler: ({ url }) => {
    if (url.pathname.endsWith('/upload/') && ++uploads === 1) return {
      status: 409, body: { code: 'DUPLICATE_SOURCE', detail: 'This file has already been uploaded.', private_path: 'do not display' },
    };
  } });
  await page.goto('/admin/sources'); await page.getByRole('button', { name: 'Add sources' }).click();
  const dialog = page.getByRole('dialog', { name: 'Add knowledge sources' });
  await dialog.getByLabel('Choose course files').setInputFiles(['existing', 'new'].map((name) => ({
    name: `${name}.pdf`, mimeType: 'application/pdf', buffer: Buffer.from(name),
  })));
  await expect(dialog.getByText('Ready to upload', { exact: true })).toHaveCount(2);
  await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  await expect(dialog.getByRole('alert')).toHaveText('This file has already been uploaded.');
  await expect(dialog.getByText('Already uploaded', { exact: true })).toBeVisible();
  await expect(dialog.getByText('Submitted', { exact: true })).toHaveCount(1);
  await expect(dialog).not.toContainText('do not display');
  expect(state.sources).toHaveLength(1);
  expect(state.calls.filter((call) => call.path.endsWith('/upload/'))).toHaveLength(2);
  await dialog.getByRole('button', { name: 'Remove existing.pdf', exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.locator('tbody tr')).toHaveCount(1);
});

test('a changed administrator identity discards selected files before any upload', async ({ page }) => {
  const state = await adminBackend(page);
  await page.goto('/admin/sources'); await page.getByRole('button', { name: 'Add sources' }).click();
  await page.getByLabel('Choose course files').setInputFiles({ name: 'private.pdf', mimeType: 'application/pdf', buffer: Buffer.from('synthetic') });
  state.user = null;
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(page).toHaveURL(/\/login$/);
  expect(state.calls.filter((call) => call.path.endsWith('/upload/'))).toHaveLength(0);
  await expect(page.getByText('private.pdf', { exact: true })).toHaveCount(0);
});
