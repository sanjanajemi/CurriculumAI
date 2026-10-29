/** Live connectivity smoke selected by test:integration (also included by an unfiltered Playwright run).
 * Only anonymous reads and an empty rejected login body; no QA, account or email mutation.
 */
import { expect, test } from '../../thesis_verification/shared/playwright.mjs';

test('real Django identity, CSRF cookie and CSRF-protected validation through the frontend proxy', async ({ page, context }) => {
  const errors = [];
  const requests = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('request', (request) => { if (new URL(request.url()).pathname === '/api/auth/login/') requests.push(request); });
  await page.addInitScript(() => sessionStorage.setItem('curriculumai.startup-seen', '1'));
  await page.goto('/login');
  await expect(page.getByRole('heading', { name: 'Welcome back.' })).toBeVisible();
  const result = await page.evaluate(async () => {
    // Public HTTP works against both Vite development and the Docker-built app;
    // tests must not depend on /src modules existing in a production build.
    const csrf = await fetch('/api/auth/csrf/', { credentials: 'include', cache: 'no-store' }).then((response) => response.json());
    const rejected = await fetch('/api/auth/login/', { method: 'POST', credentials: 'include',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf.csrfToken }, body: '{}' });
    return { csrfReceived: typeof csrf.csrfToken === 'string' && csrf.csrfToken.length > 0, rejectedStatus: rejected.status };
  });
  expect(result).toEqual({ csrfReceived: true, rejectedStatus: 400 });
  expect((await context.cookies()).some((cookie) => cookie.name === 'csrftoken')).toBe(true);
  expect(requests.length).toBe(1);
  const headers = await requests[0].allHeaders();
  expect(Boolean(headers['x-csrftoken'])).toBe(true);
  expect(headers.cookie?.includes('csrftoken=')).toBe(true);
  expect(errors).toEqual([]);
});

test('real guest workspace and conversation-list permission boundary make no QA request', async ({ page }) => {
  const qa = [];
  page.on('request', (request) => { if (new URL(request.url()).pathname === '/api/qa/answer/') qa.push(request.url()); });
  await page.addInitScript(() => sessionStorage.setItem('curriculumai.startup-seen', '1'));
  await page.goto('/chat');
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
  const status = await page.evaluate(async () => {
    return (await fetch('/api/chat/conversations/', { credentials: 'include', cache: 'no-store' })).status;
  });
  expect(status).toBe(403);
  await page.goto('/admin');
  await expect(page).toHaveURL(/\/login$/);
  expect(qa).toEqual([]);
});
