/** Administrator account UI uses synthetic API/email fixtures; no real credentials or SMTP. */
import { expect, test as base } from '../../thesis_verification/shared/playwright.mjs';
import { AxeBuilder } from '../../thesis_verification/shared/playwright.mjs';
import { adminBackend, administrator } from '../../thesis_verification/shared/admin-fixtures.js';

const test = base.extend({ page: async ({ page }, use) => {
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => { if (message.type() === 'error' && !/Failed to load resource.*(?:400|401|403|409|429|503)/.test(message.text())) errors.push(message.text()); });
  await use(page);
  expect(errors, 'No unexpected browser errors').toEqual([]);
} });
const mutations = (state, suffix) => state.calls.filter((call) => call.method === 'POST' && call.path.endsWith(suffix));
const confirmPassword = async (page) => {
  await page.getByLabel('Current password', { exact: true }).fill('synthetic-current-only');
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByLabel('New email address', { exact: true })).toBeFocused();
};
const enterEmail = async (page, email = 'replacement-admin@example.com') => {
  await page.getByLabel('New email address', { exact: true }).fill(email);
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByLabel('6-digit verification code')).toBeFocused();
};

test('read-only overview displays real timestamp and both dedicated security pages', async ({ page }) => {
  await adminBackend(page, { profile: { password_changed_at: '2026-10-09T14:32:00Z' } });
  await page.goto('/admin/account');
  await expect(page.locator('.admin-account-details time')).toHaveAttribute('datetime', '2026-10-09T14:32:00Z');
  await expect(page.locator('.admin-account-details time')).toContainText('9 October 2026');
  await expect(page.locator('main input')).toHaveCount(0);
  await page.getByRole('link', { name: /Change email address/ }).click();
  await expect(page).toHaveURL(/\/admin\/account\/change-email$/);
  await expect(page.getByLabel('Current password', { exact: true })).toBeFocused();
  await page.getByRole('link', { name: 'Back to My Account' }).click();
  await page.getByRole('link', { name: /Change password/ }).click();
  await expect(page).toHaveURL(/\/admin\/account\/change-password$/);
  await expect(page.getByLabel('Current password', { exact: true })).toBeFocused();
});

test('email change confirms password, verifies new mailbox and refreshes the same identity', async ({ page }) => {
  const state = await adminBackend(page);
  await page.goto('/admin/account/change-email');
  await expect(page.locator('main')).toContainText(administrator.email);
  await expect(page.getByLabel('New email address', { exact: true })).toHaveCount(0);
  await confirmPassword(page);
  await enterEmail(page, ' Replacement-Admin@EXAMPLE.COM ');
  await expect(page.locator('.admin-current-email')).toContainText('replacement-admin@example.com');
  const code = page.getByLabel('6-digit verification code');
  await code.fill('123456'); await code.press('Backspace'); await expect(code).toHaveValue('12345'); await code.press('6');
  await expect(page.locator('.digit-slot')).toHaveCount(6);
  await page.getByRole('button', { name: 'Verify and change email' }).click();
  await expect(page).toHaveURL(/\/admin\/account$/);
  // The overview's profile-loading status can coexist with this success notice.
  await expect(page.getByRole('status').filter({ hasText: 'Your email address has been updated.' })).toContainText('Your email address has been updated.');
  await expect(page.locator('.admin-account-details')).toContainText('replacement-admin@example.com');
  await expect(page.locator('.admin-sidebar-bottom')).toContainText('replacement-admin@example.com');
  expect(state.user.id).toBe(administrator.id); expect(state.user.role).toBe('admin');
  expect(mutations(state, '/confirm-password/')[0].body).toEqual({ current_password: 'synthetic-current-only' });
  expect(mutations(state, '/request-code/')[0].body).toEqual({ email: 'Replacement-Admin@EXAMPLE.COM' });
  expect(mutations(state, '/verify/')[0].body).toEqual({ code: '123456' });
  expect(state.calls.some((call) => call.method === 'PATCH')).toBe(false);
  expect(state.calls.filter((call) => call.method === 'POST').every((call) => call.headers['x-csrftoken'])).toBe(true);
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
  expect(await page.evaluate(() => Object.keys(sessionStorage))).toEqual(['curriculumai.startup-seen']);
});

test('incorrect password remains on first step and never exposes internal errors', async ({ page }) => {
  const state = await adminBackend(page, { handler: ({ url }) => url.pathname.endsWith('/confirm-password/') ? { status: 400, body: { current_password: ['The password you entered is incorrect.'], internal: 'private hash' } } : null });
  await page.goto('/admin/account/change-email');
  await page.getByLabel('Current password', { exact: true }).fill('wrong-synthetic');
  await page.getByRole('button', { name: 'Show password' }).click();
  await expect(page.getByLabel('Current password', { exact: true })).toHaveAttribute('type', 'text');
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByText('The password you entered is incorrect.')).toBeVisible();
  await expect(page.getByLabel('Current password', { exact: true })).toHaveValue('');
  await expect(page.getByLabel('New email address', { exact: true })).toHaveCount(0);
  await expect(page.locator('body')).not.toContainText('private hash');
  expect(mutations(state, '/request-code/')).toHaveLength(0);
});

test('malformed, same and duplicate new emails cannot advance or change account', async ({ page }) => {
  const state = await adminBackend(page, { handler: ({ url }) => url.pathname.endsWith('/request-code/') ? { status: 400, body: { email: ['This email address is unavailable.'] } } : null });
  await page.goto('/admin/account/change-email'); await confirmPassword(page);
  for (const value of ['invalid', administrator.email.toUpperCase()]) {
    await page.getByLabel('New email address', { exact: true }).fill(value);
    await page.getByRole('button', { name: 'Continue', exact: true }).click();
    await expect(page.getByRole('alert')).toBeVisible();
  }
  expect(mutations(state, '/request-code/')).toHaveLength(0);
  await page.getByLabel('New email address', { exact: true }).fill('already-used@example.com');
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByText('This email address is unavailable.')).toBeVisible();
  await expect(page.getByLabel('6-digit verification code')).toHaveCount(0);
  expect(state.user.email).toBe(administrator.email);
});

test('verification survives mailbox focus/session refresh; resend uses server cooldown', async ({ page }) => {
  await page.clock.install();
  let slowIdentity = false;
  const state = await adminBackend(page, { handler: async ({ url }) => {
    if (slowIdentity && url.pathname === '/api/auth/me/') { await new Promise((resolve) => setTimeout(resolve, 300)); return { body: state.user }; }
  } });
  await page.goto('/admin/account/change-email'); await confirmPassword(page); await enterEmail(page);
  const code = page.getByLabel('6-digit verification code');
  await code.fill('123'); slowIdentity = true;
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(page.getByText('Checking your administrator session.')).toBeVisible();
  await expect(code).toBeHidden();
  await expect(code).toBeVisible(); await expect(code).toHaveValue('123');
  await expect(page.getByRole('button', { name: /Resend in/ })).toBeDisabled();
  await page.clock.runFor(61000);
  await page.getByRole('button', { name: 'Resend code', exact: true }).click();
  await expect(code).toHaveValue('');
  expect(mutations(state, '/request-code/')).toHaveLength(2);
  expect(mutations(state, '/request-code/').every((call) => call.body.email === 'replacement-admin@example.com')).toBe(true);
});

test('invalid code stays on verification; expired password proof returns to password confirmation', async ({ page }) => {
  let expired = false;
  await adminBackend(page, { handler: ({ url }) => url.pathname.endsWith('/verify/') ? expired ? { status: 409, body: { detail: 'private implementation' } } : { status: 400, body: { code: ['Code is invalid, expired or has reached the attempt limit. Request a new code.'] } } : null });
  await page.goto('/admin/account/change-email'); await confirmPassword(page); await enterEmail(page);
  await page.getByLabel('6-digit verification code').fill('000000');
  await page.getByRole('button', { name: 'Verify and change email' }).click();
  await expect(page.getByText(/Code is invalid, expired/)).toBeVisible();
  expired = true;
  await page.getByRole('button', { name: 'Verify and change email' }).click();
  await expect(page.getByLabel('Current password', { exact: true })).toBeVisible();
  await expect(page.getByRole('alert')).toContainText('Confirm your current password again.');
  await expect(page.locator('body')).not.toContainText('private implementation');
});

test('SMTP failure leaves email unchanged and displays a safe retryable error', async ({ page }) => {
  const state = await adminBackend(page, { handler: ({ url }) => url.pathname.endsWith('/request-code/') ? { status: 503, body: { detail: 'private SMTP credentials' } } : null });
  await page.goto('/admin/account/change-email'); await confirmPassword(page);
  await page.getByLabel('New email address', { exact: true }).fill('replacement@example.com');
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByLabel('New email address', { exact: true })).toHaveValue('replacement@example.com');
  expect(state.user.email).toBe(administrator.email);
  await expect(page.locator('body')).not.toContainText('private SMTP');
});

test('reload and direct later URLs start at password proof without unrequested email', async ({ page }) => {
  const state = await adminBackend(page);
  await page.goto('/admin/account/change-email/verify');
  await expect(page).toHaveURL(/\/admin\/account\/change-email$/);
  await expect(page.getByLabel('Current password', { exact: true })).toBeVisible();
  await confirmPassword(page); await page.reload();
  await expect(page.getByLabel('Current password', { exact: true })).toBeVisible();
  expect(mutations(state, '/request-code/')).toHaveLength(0);
});

test('same-password validation is safe and the subsequent different password updates timestamp without email', async ({ page }) => {
  let same = true;
  const state = await adminBackend(page, { handler: ({ url }) => same && url.pathname === '/api/auth/admin/password/' ? { status: 400, body: { password: ['Your new password must be different from your current password.'] } } : null });
  await page.goto('/admin/account/change-password');
  for (const label of ['Current password', 'New password', 'Confirm new password']) await page.getByLabel(label, { exact: true }).fill('Synthetic-Same!123');
  await page.getByRole('button', { name: 'Change password', exact: true }).click();
  await expect(page.getByText('Your new password must be different from your current password.')).toBeVisible();
  same = false;
  await page.getByLabel('Current password', { exact: true }).fill('Synthetic-Same!123');
  for (const label of ['New password', 'Confirm new password']) await page.getByLabel(label, { exact: true }).fill('Synthetic-Different!123');
  await page.getByRole('button', { name: 'Change password', exact: true }).click();
  await expect(page).toHaveURL(/\/admin\/account$/);
  // The overview's profile-loading status can coexist with this success notice.
  await expect(page.getByRole('status').filter({ hasText: 'Your password has been changed.' })).toContainText('Your password has been changed.');
  await expect(page.locator('.admin-account-details time')).toBeVisible();
  expect(state.user.role).toBe('admin');
  expect(state.calls.some((call) => call.path.includes('/request-code/'))).toBe(false);
});

for (const user of [null, { id: 7, email: 'student@example.com', role: 'student' }]) test(`${user ? 'student' : 'guest'} cannot access administrator account routes`, async ({ page }) => {
  const state = await adminBackend(page, { user });
  for (const path of ['/admin/account', '/admin/account/change-email', '/admin/account/change-password']) {
    await page.goto(path);
    await expect(page).toHaveURL(user ? /\/chat$/ : /\/login$/);
  }
  expect(state.calls.some((call) => call.path.startsWith('/api/auth/admin/'))).toBe(false);
});

test('account overview is centred within the workspace with responsive cards', async ({ page }) => {
  await adminBackend(page, { profile: { password_changed_at: '2026-10-09T14:32:00Z' } });
  for (const width of [1920, 1440, 1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/admin/account');
    await expect(page.locator('.admin-account-details time')).toBeVisible();
    const workspace = await page.locator('.admin-workspace').boundingBox();
    const overview = await page.locator('.admin-account-overview').boundingBox();
    expect(Math.abs(overview.x + overview.width / 2 - workspace.x - workspace.width / 2)).toBeLessThan(1);
    expect(overview.width).toBeLessThanOrEqual(1100);
    if (width === 1920) expect(overview.width).toBeGreaterThanOrEqual(1000);
    for (const card of ['.admin-account-details', '.admin-account-security']) {
      const bounds = await page.locator(card).boundingBox();
      expect(Math.abs(bounds.x - overview.x)).toBeLessThan(1);
      expect(Math.abs(bounds.width - overview.width)).toBeLessThan(1);
      if (width >= 1024) expect(bounds.y + bounds.height).toBeLessThan(900);
    }
    const email = await page.locator('.admin-account-details dl > div').nth(0).boundingBox();
    const password = await page.locator('.admin-account-details dl > div').nth(1).boundingBox();
    if (width >= 1024) {
      expect(Math.abs(email.y - password.y)).toBeLessThan(1);
      expect(password.x).toBeGreaterThan(email.x + email.width);
    } else {
      expect(password.y).toBeGreaterThan(email.y + email.height);
      expect(Math.abs(email.x - password.x)).toBeLessThan(1);
    }
    for (const action of await page.locator('.admin-account-security a').all()) {
      const row = await action.boundingBox();
      const chevron = await action.locator('svg').last().boundingBox();
      expect(Math.abs(row.x + row.width - chevron.x - chevron.width)).toBeLessThan(1);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    if (width === 1920 || width === 768) await page.screenshot({ path: `.tmp/admin-account-overview-${width}.png`, fullPage: true });
  }
});

test('compact account pages and verification are accessible on desktop and mobile', async ({ page }) => {
  test.setTimeout(60000);
  await adminBackend(page);
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const [path, name] of [['/admin/account', 'overview'], ['/admin/account/change-password', 'password'], ['/admin/account/change-email', 'email']]) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      if (name === 'overview') await expect(page.locator('.admin-account-details')).toBeVisible();
      else await expect(page.getByLabel('Current password', { exact: true })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      await page.screenshot({ path: `.tmp/admin-account-${name}-${width}.png`, fullPage: true });
    }
    await confirmPassword(page); await enterEmail(page);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    await page.screenshot({ path: `.tmp/admin-account-verify-${width}.png`, fullPage: true });
  }
});
