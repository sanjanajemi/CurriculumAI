/** Student account UI uses synthetic API/email fixtures, never live credentials or SMTP. */
import { expect, test as base } from '../../thesis_verification/shared/playwright.mjs';
import { AxeBuilder } from '../../thesis_verification/shared/playwright.mjs';
import { chatBackend, conversation, storedMessage, student } from '../../thesis_verification/shared/chat-fixtures.js';

const test = base.extend({ page: async ({ page }, use) => {
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await use(page);
  expect(errors).toEqual([]);
} });
const mutations = (state, suffix) => state.calls.filter((call) => call.method === 'POST' && call.path.endsWith(suffix));
const confirm = async (page) => {
  await page.getByLabel('Current password', { exact: true }).fill('synthetic-current-only');
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByLabel('New email address', { exact: true })).toBeFocused();
};
const send = async (page) => {
  await page.getByLabel('New email address', { exact: true }).fill(' Replacement@EXAMPLE.COM ');
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByLabel('6-digit verification code')).toBeFocused();
};

test('My Account overview is centered, read-only and separates security from danger', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  const state = await chatBackend(page);
  await page.goto('/chat');
  await expect(page.getByRole('button', { name: 'Delete my account' })).toHaveCount(0);
  await page.getByRole('link', { name: /My Account/ }).click();
  await expect(page.getByRole('heading', { name: 'My Account', exact: true })).toBeVisible();
  await expect(page.locator('.account-details')).toContainText(student.email);
  await expect(page.locator('.account-details')).toContainText('Not recorded yet');
  await expect(page.locator('main input')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Danger zone' })).toBeVisible();
  await expect(page.locator('.chat-sidebar')).toBeVisible();
  await expect(page.locator('.chat-sidebar .your-account-link')).toHaveAttribute('aria-current', 'page');
  await expect(page.locator('.chat-sidebar').getByRole('button', { name: 'Sign out', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sign out', exact: true })).toHaveCount(1);
  await expect(page.locator('.account-page-header, .account-page-footer')).toHaveCount(0);
  await expect(page.locator('.account-mobile-header')).toBeHidden();
  await expect(page.locator('.brand-wordmark')).toHaveCount(1);
  const centered = await page.locator('.account-page-content').evaluate((element) => {
    const rect = element.getBoundingClientRect();
    const workspace = element.closest('.account-workspace');
    return { offset: Math.abs(rect.x + rect.width / 2 - workspace.getBoundingClientRect().x - workspace.clientWidth / 2), width: rect.width };
  });
  expect(centered.offset).toBeLessThan(2); expect(centered.width).toBeLessThanOrEqual(860); expect(centered.width).toBeGreaterThan(740);
  await expect(page.locator('.account-settings-grid')).toHaveCount(0);
  expect(state.calls.some((call) => call.path.startsWith('/api/qa/'))).toBe(false);
  await page.screenshot({ path: '.tmp/student-account-overview.png', fullPage: true });
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test('email change requires password then new mailbox code and refreshes the same identity', async ({ page }) => {
  const state = await chatBackend(page);
  await page.goto('/account'); await page.getByRole('link', { name: /Change email address/ }).click();
  await expect(page).toHaveURL(/\/account\/change-email$/);
  await confirm(page); await send(page);
  const code = page.getByLabel('6-digit verification code');
  await code.fill('123456'); await code.press('Backspace'); await expect(code).toHaveValue('12345'); await code.press('6');
  await expect(page.locator('.digit-slot')).toHaveCount(6);
  await page.getByRole('button', { name: 'Verify and change email' }).click();
  await expect(page).toHaveURL(/\/account$/);
  // Sidebar/loading announcements may coexist with the account success notice.
  await expect(page.getByRole('status').filter({ hasText: 'Your email address has been updated.' })).toContainText('Your email address has been updated.');
  await expect(page.locator('.account-details')).toContainText('replacement@example.com');
  expect(state.user.id).toBe(student.id); expect(state.user.role).toBe('student');
  expect(mutations(state, '/confirm-password/')[0].body).toEqual({ current_password: 'synthetic-current-only' });
  expect(mutations(state, '/request-code/')[0].body).toEqual({ email: 'Replacement@EXAMPLE.COM' });
  expect(mutations(state, '/verify/')[0].body).toEqual({ code: '123456' });
  expect(state.calls.some((call) => call.method === 'PATCH')).toBe(false);
  expect(state.calls.filter((call) => call.method === 'POST').every((call) => call.headers['x-csrftoken'])).toBe(true);
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
  expect(await page.evaluate(() => Object.keys(sessionStorage))).toEqual(['curriculumai.startup-seen']);
});

test('wrong current password cannot advance and is cleared without exposing internals', async ({ page }) => {
  const state = await chatBackend(page, { handler: ({ url }) => url.pathname.endsWith('/confirm-password/') ? { status: 400, body: { current_password: ['The password you entered is incorrect.'], debug: 'private hash' } } : null });
  await page.goto('/account/change-email');
  await page.getByLabel('Current password', { exact: true }).fill('wrong');
  await page.getByRole('button', { name: 'Show password' }).click();
  await expect(page.getByLabel('Current password', { exact: true })).toHaveAttribute('type', 'text');
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByText('The password you entered is incorrect.')).toBeVisible();
  await expect(page.getByLabel('Current password', { exact: true })).toHaveValue('');
  await expect(page.getByLabel('New email address', { exact: true })).toHaveCount(0);
  expect(mutations(state, '/request-code/')).toHaveLength(0);
  await expect(page.locator('body')).not.toContainText('private hash');
});

test('malformed same and duplicate new email leave the account unchanged', async ({ page }) => {
  const state = await chatBackend(page, { handler: ({ url }) => url.pathname.endsWith('/request-code/') ? { status: 400, body: { email: ['This email address is unavailable.'] } } : null });
  await page.goto('/account/change-email'); await confirm(page);
  for (const value of ['invalid', student.email.toUpperCase()]) {
    await page.getByLabel('New email address', { exact: true }).fill(value);
    await page.getByRole('button', { name: 'Continue', exact: true }).click();
    await expect(page.getByRole('alert')).toBeVisible();
  }
  expect(mutations(state, '/request-code/')).toHaveLength(0);
  await page.getByLabel('New email address', { exact: true }).fill('used@example.com');
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByText('This email address is unavailable.')).toBeVisible();
  expect(state.user.email).toBe(student.email);
});

test('mailbox focus preserves bounded verification state and resend uses server cooldown', async ({ page }) => {
  await page.clock.install();
  const state = await chatBackend(page);
  await page.goto('/account/change-email'); await confirm(page); await send(page);
  const code = page.getByLabel('6-digit verification code'); await code.fill('123');
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(code).toBeVisible(); await expect(code).toHaveValue('123');
  await expect(page.getByRole('button', { name: /Resend in/ })).toBeDisabled();
  await page.clock.runFor(61000); await page.getByRole('button', { name: 'Resend code', exact: true }).click();
  await expect(code).toHaveValue(''); expect(mutations(state, '/request-code/')).toHaveLength(2);
});

test('invalid code remains at verification while expired proof restarts password confirmation', async ({ page }) => {
  let expired = false;
  await chatBackend(page, { handler: ({ url }) => url.pathname.endsWith('/verify/') ? expired ? { status: 409, body: { detail: 'private implementation' } } : { status: 400, body: { code: ['Code is invalid, expired or has reached the attempt limit. Request a new code.'] } } : null });
  await page.goto('/account/change-email'); await confirm(page); await send(page);
  await page.getByLabel('6-digit verification code').fill('000000');
  await page.getByRole('button', { name: 'Verify and change email' }).click();
  await expect(page.getByText(/Code is invalid, expired/)).toBeVisible();
  expired = true; await page.getByRole('button', { name: 'Verify and change email' }).click();
  await expect(page.getByLabel('Current password', { exact: true })).toBeVisible();
  await expect(page.getByRole('alert')).toContainText('Confirm your current password again.');
  await expect(page.locator('body')).not.toContainText('private implementation');
});

test('SMTP failure is safe and leaves new email uncommitted', async ({ page }) => {
  const state = await chatBackend(page, { handler: ({ url }) => url.pathname.endsWith('/request-code/') ? { status: 503, body: { detail: 'private SMTP credential' } } : null });
  await page.goto('/account/change-email'); await confirm(page);
  await page.getByLabel('New email address', { exact: true }).fill('replacement@example.com');
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByLabel('New email address', { exact: true })).toBeVisible();
  expect(state.user.email).toBe(student.email);
  await expect(page.locator('body')).not.toContainText('private SMTP');
});

test('reload and direct later-step URL require password confirmation again', async ({ page }) => {
  const state = await chatBackend(page);
  await page.goto('/account/change-email/verify');
  await expect(page).toHaveURL(/\/account\/change-email$/);
  await expect(page.getByLabel('Current password', { exact: true })).toBeVisible();
  await confirm(page); await page.reload();
  await expect(page.getByLabel('Current password', { exact: true })).toBeVisible();
  expect(mutations(state, '/request-code/')).toHaveLength(0);
});

test('normal password change uses current password without email and updates timestamp', async ({ page }) => {
  const state = await chatBackend(page);
  await page.goto('/account'); await page.getByRole('link', { name: /Change password/ }).click();
  await page.getByLabel('Current password', { exact: true }).fill('Synthetic-Current!47');
  for (const label of ['New password', 'Confirm new password']) await page.getByLabel(label, { exact: true }).fill('Synthetic-New!47');
  await page.getByRole('button', { name: 'Change password', exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByRole('status').filter({ hasText: 'Your password has been changed.' })).toContainText('Your password has been changed.');
  await expect(page.locator('.account-details time')).toHaveAttribute('datetime', '2026-10-09T18:42:00Z');
  expect(state.calls.find((call) => call.path.endsWith('/password/')).body).toEqual({ current_password: 'Synthetic-Current!47', password: 'Synthetic-New!47', password_confirm: 'Synthetic-New!47' });
  expect(state.calls.some((call) => call.path.includes('/request-code/'))).toBe(false);
  expect(state.user).toEqual(student);
});

test('password errors are safe and clear credentials including same-password rejection', async ({ page }) => {
  await chatBackend(page, { handler: ({ url }) => url.pathname.endsWith('/account/password/') ? { status: 400, body: { password: ['Your new password must be different from your current password.'], debug: 'private secret' } } : null });
  await page.goto('/account/change-password');
  for (const label of ['Current password', 'New password', 'Confirm new password']) await page.getByLabel(label, { exact: true }).fill('Synthetic-Same!47');
  await page.getByRole('button', { name: 'Change password', exact: true }).click();
  await expect(page.getByText('Your new password must be different from your current password.')).toBeVisible();
  for (const label of ['Current password', 'New password', 'Confirm new password']) await expect(page.getByLabel(label, { exact: true })).toHaveValue('');
  await expect(page.locator('body')).not.toContainText('private secret');
  await page.getByRole('link', { name: 'Back to My Account' }).click();
  await expect(page).toHaveURL(/\/account$/);
});

test('scheduled deletion stays signed in, survives reload and can be undone', async ({ page }) => {
  const state = await chatBackend(page);
  await page.goto('/account'); await page.getByRole('button', { name: 'Delete my account' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('after two minutes');
  await dialog.getByLabel('Current password').fill('synthetic-password-only');
  await dialog.getByRole('checkbox').check();
  await dialog.getByRole('button', { name: 'Delete account' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('timer')).toContainText('remaining to undo');
  await expect(page.getByRole('link', { name: /Change email address/ })).toHaveCount(0);
  const deadline = state.account.delete_after;
  await page.reload();
  await expect(page.getByRole('button', { name: 'Undo deletion — keep my account' })).toBeEnabled();
  expect(state.account.delete_after).toBe(deadline);
  expect(state.calls.filter((call) => call.method === 'DELETE')).toHaveLength(1);
  await page.getByRole('button', { name: 'Undo deletion — keep my account' }).click();
  await expect(page.getByText('Deletion cancelled. Your account and chats are safe.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Delete my account' })).toBeVisible();
  expect(state.user).toEqual(student);
});

test('server time controls undo even when the browser clock is wrong', async ({ page }) => {
  const state = await chatBackend(page);
  const server = Date.now() - 86400000;
  state.account.deletion_requested_at = new Date(server - 119000).toISOString();
  state.account.delete_after = new Date(server + 1000).toISOString();
  state.account.can_undo = true;
  const originalHandler = state;
  // The fixture server deliberately reports a clock a day behind the browser.
  await page.route('**/api/auth/account/', (route) => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ...originalHandler.account, server_time: new Date(server).toISOString() }) }));
  await page.goto('/account');
  await expect(page.getByRole('timer')).toContainText('Undo window closed', { timeout: 4000 });
  await expect(page.getByRole('button', { name: 'Undo deletion — keep my account' })).toBeDisabled();
});

test('expired deletion and session loss hide settings without a browser delete request', async ({ page }) => {
  const state = await chatBackend(page);
  state.account = { ...state.account, deletion_requested_at: new Date(Date.now() - 130000).toISOString(), delete_after: new Date(Date.now() - 10000).toISOString(), can_undo: false };
  await page.goto('/account');
  await expect(page.getByRole('timer')).toContainText('Undo window closed');
  state.user = null;
  await expect(page).toHaveURL(/\/login$/, { timeout: 10000 });
  await expect(page.getByRole('heading', { name: 'My Account', exact: true })).toHaveCount(0);
  expect(state.calls.filter((call) => call.method === 'DELETE')).toHaveLength(0);
});

test('guest and admin routes never fetch student account settings', async ({ page }) => {
  const state = await chatBackend(page, { user: null });
  for (const path of ['/account', '/account/change-email', '/account/change-password']) { await page.goto(path); await expect(page).toHaveURL(/\/login$/); }
  state.user = { id: 8, email: 'admin@example.com', role: 'admin' };
  for (const path of ['/account', '/account/change-email', '/account/change-password']) { await page.goto(path); await expect(page).toHaveURL(/\/admin$/); }
  expect(state.calls.some((call) => call.path.startsWith('/api/auth/account/'))).toBe(false);
});

test('mobile account settings fit the viewport and remain accessible', async ({ page }) => {
  await chatBackend(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/account');
  await expect(page.getByRole('heading', { name: 'My Account', exact: true })).toBeVisible();
  await expect(page.locator('.chat-shell > .chat-sidebar')).toBeHidden();
  await expect(page.locator('.account-mobile-header')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});


test('account pages stay centered and accessible at desktop tablet and mobile widths', async ({ page }) => {
  test.setTimeout(60000);
  await chatBackend(page, { account: { password_changed_at: '2026-10-09T18:42:00Z' } });
  for (const width of [1440, 768, 390]) {
    await page.setViewportSize({ width, height: 960 });
    for (const path of ['/account', '/account/change-email', '/account/change-password']) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      const offset = await page.locator('.account-page-content').evaluate((element) => {
        const rect = element.getBoundingClientRect(); const workspace = element.closest('.account-workspace');
        return Math.abs(rect.x + rect.width / 2 - workspace.getBoundingClientRect().x - workspace.clientWidth / 2);
      });
      expect(offset).toBeLessThan(2);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      await page.screenshot({ path: `.tmp/student-account-${path.split('/').at(-1)}-${width}.png`, fullPage: true });
    }
    await page.goto('/account/change-email'); await confirm(page); await send(page);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    await page.screenshot({ path: `.tmp/student-account-verify-${width}.png`, fullPage: true });
  }
});

test('sign out clears student identity and stays separate from account details', async ({ page }) => {
  const state = await chatBackend(page); await page.goto('/account');
  await expect(page.locator('.account-page-footer')).toHaveCount(0);
  await expect(page.locator('.chat-sidebar').getByRole('button', { name: 'Sign out', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/); expect(state.user).toBe(null);
  expect(mutations(state, '/logout/')).toHaveLength(1);
});

test('account navigation keeps the existing sidebar and chat draft; history and New chat still work', async ({ page }) => {
  const saved = conversation(1, 'Saved Scala conversation');
  const state = await chatBackend(page, { conversations: [saved], messages: { [saved.id]: [storedMessage(1, 'An existing Scala question.')] } });
  await page.goto('/chat');
  await page.getByRole('button', { name: saved.title, exact: true }).click();
  await expect(page.getByText('An existing Scala question.', { exact: true })).toBeVisible();
  await page.getByLabel('Your programming question').fill('A draft to keep while visiting My Account.');
  const historyReads = state.calls.filter((call) => call.path === '/api/chat/conversations/' && call.method === 'GET').length;
  await page.locator('.chat-sidebar .your-account-link').click();
  await expect(page.locator('.account-details')).toBeVisible();
  expect(state.calls.filter((call) => call.path === '/api/chat/conversations/' && call.method === 'GET')).toHaveLength(historyReads);
  await page.goBack();
  await expect(page.getByLabel('Your programming question')).toHaveValue('A draft to keep while visiting My Account.');
  await page.locator('.chat-sidebar .your-account-link').click();
  await page.getByRole('button', { name: saved.title, exact: true }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByText('An existing Scala question.', { exact: true })).toBeVisible();
  await page.locator('.chat-sidebar .your-account-link').click();
  await page.getByRole('button', { name: 'New chat', exact: true }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByLabel('Your programming question')).toHaveValue('');
  expect(state.calls.some((call) => call.path.startsWith('/api/qa/'))).toBe(false);
});

test('mobile account reuses the drawer for account, history, New chat and sign out', async ({ page }) => {
  const saved = conversation(1, 'Saved mobile discussion');
  const state = await chatBackend(page, { conversations: [saved], messages: { [saved.id]: [storedMessage(1, 'Saved mobile question.')] } });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/account');
  const trigger = page.getByRole('button', { name: 'Open navigation', exact: true });
  await trigger.click();
  let drawer = page.getByRole('dialog', { name: 'Your workspace' });
  await expect(drawer.locator('.your-account-link')).toHaveAttribute('aria-current', 'page');
  await expect(drawer.getByRole('button', { name: 'New chat', exact: true })).toBeVisible();
  await expect(drawer.getByRole('button', { name: 'Sign out', exact: true })).toBeVisible();
  await page.keyboard.press('Escape'); await expect(trigger).toBeFocused();
  await page.getByRole('link', { name: /Change email address/ }).click();
  await expect(page.getByLabel('Current password', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Back to My Account', exact: true }).click();
  await page.getByRole('link', { name: /Change password/ }).click();
  await expect(page.getByLabel('Current password', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Back to My Account', exact: true }).click();
  await trigger.click();
  await page.getByRole('dialog').getByRole('button', { name: saved.title, exact: true }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByText('Saved mobile question.', { exact: true })).toBeVisible();
  await trigger.click(); await page.getByRole('dialog').getByRole('link', { name: /My Account/ }).click();
  await expect(page).toHaveURL(/\/account$/);
  await trigger.click(); await page.getByRole('dialog').getByRole('button', { name: 'New chat', exact: true }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await trigger.click(); await page.getByRole('dialog').getByRole('link', { name: /My Account/ }).click();
  await trigger.click(); drawer = page.getByRole('dialog');
  expect((await drawer.getByRole('button', { name: 'Sign out', exact: true }).boundingBox()).height).toBeGreaterThanOrEqual(44);
  await drawer.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/); expect(state.user).toBe(null);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
