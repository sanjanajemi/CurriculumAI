/** Entire account flows are intercepted at the network boundary: no real account/email/AI mutations. */
import { expect, test as base } from '../../thesis_verification/shared/playwright.mjs';
import { AxeBuilder } from '../../thesis_verification/shared/playwright.mjs';

const student = { id: 7, email: 'student@example.com', role: 'student' };
const administrator = { id: 8, email: 'administrator@example.com', role: 'admin' };
const apiRoute = (url) => url.pathname.startsWith('/api/');
const test = base.extend({
  page: async ({ page }, use) => {
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error' && !/Failed to load resource.*(?:400|401|403|429|503)/.test(message.text())) errors.push(message.text());
    });
    await use(page);
    expect(errors, 'No unexpected browser runtime errors').toEqual([]);
  },
});

async function backend(page, { user = null, startup = false, handlers = {} } = {}) {
  const state = { user, calls: [], csrf: 0 };
  if (!startup) await page.addInitScript(() => sessionStorage.setItem('curriculumai.startup-seen', '1'));
  await page.route(apiRoute, async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const headers = { 'access-control-allow-origin': 'http://localhost:5173', 'access-control-allow-credentials': 'true', 'access-control-allow-headers': 'content-type,x-csrftoken', 'access-control-allow-methods': 'GET,POST,PATCH,DELETE,OPTIONS' };
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
    state.calls.push({ path, url: request.url(), method: request.method(), body: request.postDataJSON(), headers: request.headers() });
    let status = 200;
    let body;
    let extra = {};
    if (handlers[path]) ({ status = 200, body = {}, headers: extra = {} } = await handlers[path](request, state));
    else if (path === '/api/auth/me/') { status = state.user ? 200 : 403; body = state.user ?? { detail: 'Authentication required.' }; }
    else if (path === '/api/auth/csrf/') body = { csrfToken: `synthetic-csrf-${++state.csrf}` };
    else if (path === '/api/auth/login/') { state.user = student; body = { user: student, csrfToken: 'rotated-synthetic' }; }
    else if (path === '/api/auth/logout/') { state.user = null; status = 204; body = null; }
    else if (path === '/api/auth/register/request-code/') { status = 202; body = { detail: 'If registration is available, check your email for the next step.' }; }
    else if (path === '/api/auth/register/verify-code/') body = { detail: 'Email verified.' };
    else if (path === '/api/auth/register/complete/') { state.user = student; status = 201; body = { user: student, csrfToken: 'rotated-synthetic' }; }
    else if (path === '/api/auth/password-reset/request/') { status = 202; body = { detail: 'If the account is eligible, a password reset link will be emailed.' }; }
    else if (path === '/api/auth/password-reset/validate/') body = { detail: 'valid' };
    else if (path === '/api/auth/password-reset/confirm/') { if (request.method() === 'POST') state.user = null; body = { detail: 'ok' }; }
    else if (path === '/api/chat/conversations/') body = { count: 0, next: null, previous: null, results: [] };
    else if (path === '/api/knowledge/sources/' || path === '/api/auth/admin/users/') body = { count: 0, next: null, previous: null, results: [] };
    else throw new Error(`Unexpected API call: ${path}`);
    await route.fulfill({ status, headers: { ...headers, ...extra }, contentType: 'application/json', ...(status === 204 ? {} : { body: JSON.stringify(body) }) });
  });
  return state;
}

async function login(page) {
  await page.goto('/login');
  await page.getByLabel('Email address').fill('student@example.com');
  await page.getByLabel('Password', { exact: true }).fill('synthetic-password-only');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
}

async function startRegistration(page) {
  await page.goto('/register');
  await page.getByLabel('Email address').fill('student@example.com');
  await page.getByRole('button', { name: 'Send verification code' }).click();
  await expect(page).toHaveURL(/\/verify-email$/);
}

async function checkAccessibility(page) {
  // Audit the finished screen, not text blended with its background mid-fade.
  await expect(page.locator('.auth-card')).toHaveCSS('opacity', '1');
  await page.evaluate(async () => { await document.fonts.ready; });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
}

test('opening keeps only the sharp, stationary logo and does not replay on navigation', async ({ page }) => {
  await backend(page, { startup: true });
  // Sample actual animation frames, including those before page.goto finishes loading.
  await page.addInitScript(() => {
    window.entryLogoFrames = [];
    const sample = () => {
      const emblem = document.querySelector('.startup-emblem');
      if (emblem && Number(getComputedStyle(emblem).opacity) > 0.05) {
        const svg = emblem.querySelector('svg');
        const box = svg.getBoundingClientRect();
        window.entryLogoFrames.push({ x: box.x, y: box.y, width: box.width, height: box.height,
          filter: getComputedStyle(emblem).filter, transform: getComputedStyle(emblem).transform,
          shadow: getComputedStyle(emblem).boxShadow,
          svgCount: document.querySelectorAll('.startup svg').length });
      }
      requestAnimationFrame(sample);
    };
    requestAnimationFrame(sample);
  });
  await page.goto('/login');
  await expect(page.getByTestId('startup')).toHaveCount(0);
  const frames = await page.evaluate(() => window.entryLogoFrames);
  expect(frames.length).toBeGreaterThan(2);
  for (const frame of frames) {
    expect(frame.filter).toBe('none');
    expect(frame.transform).toBe('none');
    expect(frame.shadow).toBe('none');
    expect(frame.svgCount).toBe(1);
    for (const dimension of ['x', 'y', 'width', 'height']) expect(Math.abs(frame[dimension] - frames[0][dimension])).toBeLessThan(0.5);
  }
  await page.getByRole('link', { name: 'Create an account', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Start with curiosity.' })).toBeVisible();
  await expect(page.getByTestId('startup')).toHaveCount(0);
});

test('login establishes identity via /me; logout obtains a new CSRF token and refreshes identity', async ({ page }) => {
  const state = await backend(page);
  await login(page);
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/login$/);
  const mutations = state.calls.filter((call) => call.method === 'POST');
  expect(mutations.map((call) => call.headers['x-csrftoken'])).toEqual(['synthetic-csrf-1', 'synthetic-csrf-2']);
  expect(state.calls.filter((call) => call.path.endsWith('/me/')).length).toBeGreaterThanOrEqual(3);
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
  expect(await page.evaluate(() => Object.keys(sessionStorage))).toEqual(['curriculumai.startup-seen']);
});

test('registration requests email, verifies six digits, creates account and redirects without manual login', async ({ page }) => {
  const state = await backend(page);
  await startRegistration(page);
  await expect(page.getByRole('button', { name: /Resend in \d+s/ })).toBeDisabled();
  await page.getByLabel('6-digit verification code').fill('654321');
  await page.getByRole('button', { name: 'Verify email' }).click();
  await page.getByLabel('Password', { exact: true }).fill('synthetic-password-only');
  await page.getByLabel('Confirm password', { exact: true }).fill('synthetic-password-only');
  await page.getByRole('button', { name: 'Create account', exact: true }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Reload CurriculumAI' })).toHaveCount(0);
  const posts = state.calls.filter((call) => call.method === 'POST');
  expect(posts.map((call) => call.path)).toEqual(['/api/auth/register/request-code/', '/api/auth/register/verify-code/', '/api/auth/register/complete/']);
  expect(posts[1].body).toEqual({ email: 'student@example.com', code: '654321' });
  expect(posts.every((call) => call.headers['x-csrftoken'])).toBe(true);
});

test('invalid/expired/attempt-limited verification is safe and resend respects server Retry-After', async ({ page }) => {
  await page.clock.install();
  let requests = 0;
  await backend(page, { handlers: {
    '/api/auth/register/request-code/': () => ++requests === 1 ? { status: 202 } : { status: 429, headers: { 'Retry-After': '90' } },
    '/api/auth/register/verify-code/': () => ({ status: 400, body: { detail: 'Invalid or expired verification code.' } }),
  } });
  await startRegistration(page);
  await page.getByLabel('6-digit verification code').fill('111111');
  await page.getByRole('button', { name: 'Verify email' }).click();
  await expect(page.getByRole('alert')).toContainText('five incorrect attempts');
  await page.clock.fastForward(61000);
  await page.getByRole('button', { name: 'Resend code', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('90 seconds');
  await expect(page.getByRole('button', { name: /Resend in 9\ds/ })).toBeDisabled();
});

test('email verification supports keyboard entry and replacing the code with pasted text', async ({ page }) => {
  await backend(page);
  await startRegistration(page);
  const input = page.getByLabel('6-digit verification code');
  await input.focus();
  await page.keyboard.insertText('012345');
  await expect(input).toHaveValue('012345');
  await input.press('ControlOrMeta+A');
  await page.keyboard.insertText('654321');
  await expect(input).toHaveValue('654321');
  await input.press('Enter');
  await expect(page.getByRole('heading', { name: 'Make it yours.' })).toBeVisible();
});

test('verification reload safely restarts local registration progress', async ({ page }) => {
  await backend(page);
  await startRegistration(page);
  await page.reload();
  await expect(page).toHaveURL(/\/register$/);
  await expect(page.getByLabel('Email address')).toHaveValue('');
});

test('forgot password preserves the generic privacy-safe acknowledgement', async ({ page }) => {
  const state = await backend(page);
  await page.goto('/forgot-password');
  await page.getByLabel('Email address').fill('unknown@example.com');
  await page.getByRole('button', { name: 'Send reset link' }).click();
  await expect(page.getByRole('heading', { name: 'Check your email.' })).toBeVisible();
  await expect(page.getByRole('status')).toContainText('whether or not an account exists');
  expect(state.calls.some((call) => call.path === '/api/auth/password-reset/request/')).toBe(true);
});

test('reset validates Django link, strips URL credentials, handles mismatch/policy, then succeeds', async ({ page }) => {
  let saves = 0;
  const state = await backend(page, { handlers: {
    '/api/auth/password-reset/validate/': () => saves >= 2
      ? { status: 400, body: { detail: 'Invalid or expired password reset link.' } }
      : { body: { detail: 'valid' } },
    '/api/auth/password-reset/confirm/': () => ++saves === 1 ? { status: 400, body: { password: ['This password is too common.'] } } : { body: { detail: 'ok' } },
  } });
  const requestUrls = [];
  page.on('request', (request) => requestUrls.push(request.url()));
  await page.goto('/reset-password#uid=synthetic-uid&token=synthetic-token');
  await expect(page).toHaveURL(/\/reset-password$/);
  await page.getByLabel('New password', { exact: true }).fill('synthetic-password-only');
  await page.getByLabel('Confirm new password').fill('different-password');
  await page.getByRole('button', { name: 'Reset password', exact: true }).click();
  await expect(page.getByText('The passwords must match.')).toBeVisible();
  expect(saves).toBe(0);
  await page.getByLabel('Confirm new password').fill('synthetic-password-only');
  await page.getByRole('button', { name: 'Reset password', exact: true }).click();
  await expect(page.getByText('This password is too common.')).toBeVisible();
  await page.getByRole('button', { name: 'Reset password', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'A fresh start.' })).toBeVisible();
  // Reopening the same fragment is same-document navigation: force a new proof
  // check rather than retaining the successful reset page's previous state.
  await page.goto('/reset-password#uid=synthetic-uid&token=synthetic-token');
  await expect(page.getByRole('alert')).toContainText('invalid or has expired');
  const reset = state.calls.find((call) => call.path.endsWith('/confirm/') && call.method === 'POST');
  expect(reset.body.uid).toBe('synthetic-uid');
  expect(reset.body.token).toBe('synthetic-token');
  const validation = state.calls.find((call) => call.path.endsWith('/validate/'));
  expect(validation.method).toBe('POST');
  expect(validation.body).toEqual({ uid: 'synthetic-uid', token: 'synthetic-token' });
  expect(validation.headers['x-csrftoken']).toBeTruthy();
  expect(requestUrls.every((url) => !url.includes('synthetic-token') && !url.includes('token='))).toBe(true);
  expect(await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }))).not.toContain('synthetic-token');
});

test('invalid reset links offer recovery without a password form', async ({ page }) => {
  await backend(page, { handlers: { '/api/auth/password-reset/validate/': () => ({ status: 400, body: { detail: 'Invalid or expired password reset link.' } }) } });
  await page.goto('/reset-password#uid=invalid&token=invalid');
  await expect(page.getByRole('alert')).toContainText('invalid or has expired');
  await expect(page.getByLabel('New password', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Request a new link' })).toBeVisible();
});

test('previously emailed query links are scrubbed and validated only through a POST body', async ({ page }) => {
  const state = await backend(page);
  await page.goto('/reset-password?uid=legacy-synthetic-uid&token=legacy-synthetic-proof');
  await expect(page).toHaveURL(/\/reset-password$/);
  await expect(page.getByLabel('New password', { exact: true })).toBeVisible();
  const validation = state.calls.find((call) => call.path.endsWith('/validate/'));
  expect(validation.method).toBe('POST');
  expect(validation.body).toEqual({ uid: 'legacy-synthetic-uid', token: 'legacy-synthetic-proof' });
  expect(state.calls.every((call) => !call.url.includes('token='))).toBe(true);
});

test('admin cannot enter student area and student cannot enter administrator area', async ({ page }) => {
  await backend(page, { user: administrator });
  await page.goto('/chat');
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
  await page.unroute(apiRoute);
  await backend(page, { user: student });
  await page.goto('/admin');
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
});

test('guest entry opens the learning workspace without making an unsolicited QA request', async ({ page }) => {
  const state = await backend(page);
  await page.goto('/');
  await page.getByRole('link', { name: 'Continue as guest' }).click();
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
  expect(state.calls.every((call) => call.path.startsWith('/api/auth/'))).toBe(true);
});

test('validation, safe login failures, password visibility and duplicate prevention', async ({ page }) => {
  const state = await backend(page, { handlers: { '/api/auth/login/': async () => { await new Promise((resolve) => setTimeout(resolve, 250)); return { status: 503, body: { detail: 'private traceback, API error and secret' } }; } } });
  await page.goto('/login');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByText('Enter a valid email address.')).toBeVisible();
  await page.getByLabel('Email address').fill('student@example.com');
  await page.getByLabel('Password', { exact: true }).fill('synthetic-password-only');
  await page.getByRole('button', { name: 'Show password', exact: true }).click();
  await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute('type', 'text');
  await page.getByRole('button', { name: 'Hide password', exact: true }).click();
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Signing in…' })).toBeDisabled();
  await expect(page.getByRole('alert')).toContainText('couldn’t connect');
  await expect(page.getByRole('alert')).not.toContainText('private');
  await expect(page.getByRole('alert')).toBeFocused();
  expect(state.calls.filter((call) => call.path.endsWith('/login/')).length).toBe(1);
});

test('unknown identity never becomes a guessed guest/student session', async ({ page }) => {
  await backend(page, { handlers: { '/api/auth/me/': () => ({ status: 503 }) } });
  await page.goto('/chat');
  await expect(page.getByRole('heading', { name: 'Let’s try that again.' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Continue as guest' })).toHaveCount(0);
});

test('login credentials stay generic and server throttling is explained safely', async ({ page }) => {
  let attempts = 0;
  await backend(page, { handlers: { '/api/auth/login/': () => ++attempts === 1
    ? { status: 401, body: { detail: 'Invalid email or password.' } }
    : { status: 429, headers: { 'Retry-After': '45' } } } });
  await login(page);
  await expect(page.getByRole('alert')).toContainText('The email or password is incorrect.');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('45 seconds');
});

test('registration and recovery forms retain accessible feedback on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await backend(page);
  await page.goto('/register');
  await expect(page.getByLabel('Email address')).toBeVisible();
  await checkAccessibility(page);
  await page.getByLabel('Email address').fill('student@example.com');
  await page.getByRole('button', { name: 'Send verification code' }).click();
  await expect(page.getByLabel('6-digit verification code')).toBeVisible();
  await checkAccessibility(page);
  await page.getByLabel('6-digit verification code').fill('654321');
  await page.getByRole('button', { name: 'Verify email' }).click();
  await expect(page.getByLabel('Confirm password')).toBeVisible();
  await checkAccessibility(page);
  await page.screenshot({ path: '.tmp/register-password-mobile.png', fullPage: true });
  await page.goto('/forgot-password');
  await expect(page.getByLabel('Email address')).toBeVisible();
  await checkAccessibility(page);
  await page.goto('/reset-password#uid=synthetic&token=synthetic');
  await expect(page.getByLabel('New password', { exact: true })).toBeVisible();
  await checkAccessibility(page);
});

test('startup preserves its duration once per browser session without navigation replay', async ({ page }) => {
  await backend(page, { startup: true });
  const started = Date.now();
  await page.goto('/login');
  await expect(page.getByTestId('startup')).toBeVisible();
  await expect(page.getByTestId('startup')).toBeHidden({ timeout: 3800 });
  expect(Date.now() - started).toBeGreaterThanOrEqual(3000);
  expect(Date.now() - started).toBeLessThan(4500);
  await page.getByRole('link', { name: 'Create an account' }).click();
  await expect(page.getByTestId('startup')).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId('startup')).toHaveCount(0);
});

test('reduced-motion startup is static and closes promptly', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await backend(page, { startup: true });
  await page.goto('/login');
  await expect(page.getByTestId('startup')).toHaveCount(0, { timeout: 700 });
  await expect(page.getByRole('heading', { name: 'Welcome back.' })).toBeVisible();
});

for (const width of [320, 390, 768, 1440]) {
  test(`authentication is responsive and accessible at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await backend(page);
    await page.goto('/login');
    await expect(page.getByLabel('Email address')).toBeVisible();
    await checkAccessibility(page);
    await page.screenshot({ path: `.tmp/login-${width}.png`, fullPage: true });
  });
}
