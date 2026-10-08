/** AI and account operations are intercepted with synthetic data. No provider credit or real history is used. */
import { expect, test as base } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { chatBackend, citation, conversation, notices, storedMessage, student, tier1, tier2 } from './chat-fixtures';

const test = base.extend({ page: async ({ page }, use) => {
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => { if (message.type() === 'error' && !/Failed to load resource.*(?:400|401|403|404|409|429|503)/.test(message.text())) errors.push(message.text()); });
  await use(page);
  expect(errors, 'No unexpected browser errors').toEqual([]);
} });
const input = (page) => page.getByLabel('Your programming question');
const send = async (page, question = 'What is pattern matching?') => { await input(page).fill(question); await page.getByRole('button', { name: 'Send question' }).click(); };
const qaCalls = (state) => state.calls.filter((call) => call.path === '/api/qa/answer/');
const open = async (page, title) => { await page.getByRole('button', { name: title, exact: true }).click(); };

test('student empty workspace, new chat, deterministic title and encrypted-backend persistence contract', async ({ page }) => {
  const state = await chatBackend(page);
  await page.goto('/chat');
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
  await send(page);
  await expect(page.getByRole('heading', { name: 'Pattern matching basics' })).toBeVisible();
  await expect(page.getByText('Course Materials · Tier 1')).toBeVisible();
  expect(qaCalls(state)[0].body).toEqual({ question: 'What is pattern matching?', conversation_id: state.conversations[0].id });
  expect(state.calls.filter((call) => call.path.endsWith('/messages/') && call.method === 'POST')).toHaveLength(0);
  expect(qaCalls(state)[0].headers['x-csrftoken']).toBeTruthy();
  await page.getByRole('button', { name: 'New chat', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
  await open(page, 'Pattern matching basics');
  await expect(page.getByLabel('Your question', { exact: true })).toContainText('What is pattern matching?');
  expect(state.messages[state.conversations[0].id]).toHaveLength(2);
});

test('guest multi-turn history stays only in memory, including during session revalidation', async ({ page }) => {
  const state = await chatBackend(page, { user: null });
  await page.goto('/chat');
  await send(page);
  await expect(page.getByText('Course Materials · Tier 1')).toBeVisible();
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(page.getByText('Course Materials · Tier 1')).toBeVisible();
  await send(page, 'Explain that more simply.');
  await expect(page.getByLabel('CurriculumAI answer')).toHaveCount(2);
  expect(qaCalls(state)[1].body.guest_history.map((turn) => turn.role)).toEqual(['user', 'assistant']);
  expect(qaCalls(state)[1].body).not.toHaveProperty('conversation_id');
  expect(state.calls.some((call) => call.path.startsWith('/api/chat/'))).toBe(false);
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
  expect(await page.evaluate(() => Object.keys(sessionStorage))).toEqual(['curriculumai.startup-seen']);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
});

test('Tier 1 citation snapshots expand and deleted source remains understandable', async ({ page }) => {
  const item = conversation(1, 'Saved course discussion');
  await chatBackend(page, { conversations: [item], messages: { [item.id]: [storedMessage(1, 'Explain matching.'), storedMessage(2, 'Use the first matching branch. [S1]', true, { citations: [citation({ marker: undefined, source_available: false, source_availability_message: 'Source no longer available' })] })] } });
  await page.goto('/chat'); await open(page, item.title);
  const reference = page.locator('.citation-card summary');
  await expect(reference).toContainText('[S1]');
  await expect(reference).toContainText('Page 12');
  await reference.click();
  await expect(page.getByText('Source no longer available', { exact: true })).toBeVisible();
  await expect(page.locator('.citation-details')).toContainText('pattern-matching.pdf');
  await expect(page.locator('.citation-card a')).toHaveCount(0);
});

for (const reason of Object.keys(notices)) test(`Tier 2 preserves ${reason} and never displays course citations`, async ({ page }) => {
  await chatBackend(page, { user: null, answer: { ...tier2(reason), citations: [citation()] } });
  await page.goto('/chat'); await send(page, 'What is an immutable value?');
  await expect(page.getByText('External AI · Tier 2')).toBeVisible();
  await expect(page.locator('.fallback-notice')).toHaveText(notices[reason]);
  await expect(page.locator('.answer-markdown')).not.toContainText(notices[reason]);
  await expect(page.locator('.citation-card')).toHaveCount(0);
  await expect(page.locator('main')).not.toContainText(reason);
});

test('failed guest answer retains question, hides raw details and can be retried', async ({ page }) => {
  let attempts = 0;
  const state = await chatBackend(page, { user: null, handler: ({ url }) => url.pathname === '/api/qa/answer/' && ++attempts === 1 ? { status: 503, body: { detail: 'secret provider traceback', code: 'configuration_error' } } : undefined });
  await page.goto('/chat'); await send(page);
  await expect(page.getByRole('alert')).toContainText('Your question is still here');
  await expect(page.getByRole('alert')).not.toContainText('secret');
  await expect(page.getByLabel('Your question', { exact: true })).toHaveCount(1);
  await page.getByRole('button', { name: 'Try answering again' }).click();
  await expect(page.getByText('Course Materials · Tier 1')).toBeVisible();
  expect(qaCalls(state)[1].body.guest_history).toEqual([]);
  await expect(page.getByLabel('Your question', { exact: true })).toHaveCount(1);
});

test('student retry reconciles a saved unanswered turn and sends its exact id once', async ({ page }) => {
  let attempts = 0;
  const state = await chatBackend(page, { handler: ({ url, state, request }) => {
    if (url.pathname !== '/api/qa/answer/' || ++attempts !== 1) return;
    const body = request.postDataJSON();
    state.messages[body.conversation_id].push(storedMessage(1, body.question));
    return { status: 503, body: { student_message_id: 1, detail: 'private details' } };
  } });
  await page.goto('/chat'); await send(page);
  await page.getByRole('button', { name: 'Try answering again' }).click();
  await expect(page.getByText('Course Materials · Tier 1')).toBeVisible();
  expect(qaCalls(state)[1].body.student_message_id).toBe(1);
  expect(state.messages[state.conversations[0].id].filter((message) => message.role === 'STUDENT')).toHaveLength(1);
});

test('network uncertainty reconciles an answer already saved without generating again', async ({ page }) => {
  const item = conversation(1, 'Uncertain delivery');
  const state = await chatBackend(page, { conversations: [item], messages: { [item.id]: [] }, handler: ({ url, state, request }) => {
    if (url.pathname !== '/api/qa/answer/') return;
    const payload = request.postDataJSON();
    state.messages[item.id] = [storedMessage(1, payload.question), storedMessage(2, 'Already saved answer. [S1]', true)];
    return { status: 503, body: {} };
  } });
  await page.goto('/chat'); await open(page, item.title); await send(page);
  await page.getByRole('button', { name: 'Try answering again' }).click();
  await expect(page.getByText('Already saved answer. [S1]', { exact: true })).toBeVisible();
  expect(qaCalls(state)).toHaveLength(1);
});

test('duplicate submits are blocked while loading and Shift+Enter preserves multiline input', async ({ page }) => {
  const state = await chatBackend(page, { user: null, handler: async ({ url }) => {
    if (url.pathname === '/api/qa/answer/') { await new Promise((resolve) => setTimeout(resolve, 350)); return { body: tier1() }; }
  } });
  await page.goto('/chat');
  await input(page).fill('Explain this:'); await input(page).press('Shift+Enter'); await input(page).press('a');
  await expect(input(page)).toHaveValue('Explain this:\na');
  await input(page).press('Enter');
  await expect(page.getByRole('button', { name: 'Send question' })).toBeDisabled();
  await expect(page.getByRole('status').filter({ hasText: 'preparing an answer' })).toBeVisible();
  await expect(page.getByText('Course Materials · Tier 1')).toBeVisible();
  expect(qaCalls(state)).toHaveLength(1);
});

test('repeating an unanswered saved question reuses its turn without duplicating the visible question', async ({ page }) => {
  const item = conversation(1, 'Unanswered question');
  const state = await chatBackend(page, { conversations: [item], messages: { [item.id]: [storedMessage(1, 'What is pattern matching?')] } });
  await page.goto('/chat'); await open(page, item.title); await send(page);
  await expect(page.getByText('Course Materials · Tier 1')).toBeVisible();
  await expect(page.getByLabel('Your question', { exact: true })).toHaveCount(1);
  expect(qaCalls(state)[0].body.student_message_id).toBe(1);
});

test('a new identical question is not mistaken for a previously completed turn after failure', async ({ page }) => {
  const item = conversation(1, 'Repeated question');
  let attempts = 0;
  const state = await chatBackend(page, { conversations: [item], messages: { [item.id]: [storedMessage(1, 'What is pattern matching?'), storedMessage(2, 'Previous answer. [S1]', true)] },
    handler: ({ url }) => url.pathname === '/api/qa/answer/' && ++attempts === 1 ? { status: 503, body: {} } : undefined });
  await page.goto('/chat'); await open(page, item.title); await send(page);
  await page.getByRole('button', { name: 'Try answering again' }).click();
  await expect(page.getByLabel('CurriculumAI answer')).toHaveCount(2);
  expect(qaCalls(state)).toHaveLength(2);
  expect(qaCalls(state)[1].body).not.toHaveProperty('student_message_id');
});

test('a newer turn in another tab blocks a stale retry before any second generation request', async ({ page }) => {
  const item = conversation(1, 'Changed conversation');
  const state = await chatBackend(page, { conversations: [item], messages: { [item.id]: [] }, handler: ({ url, state }) => {
    if (url.pathname !== '/api/qa/answer/') return;
    state.messages[item.id] = [storedMessage(1, 'A different question from another tab.')];
    return { status: 503, body: {} };
  } });
  await page.goto('/chat'); await open(page, item.title); await send(page);
  await page.getByRole('button', { name: 'Try answering again' }).click();
  await expect(page.getByRole('alert')).toContainText('This chat changed');
  expect(qaCalls(state)).toHaveLength(1);
});

test('late history from conversation A cannot overwrite conversation B', async ({ page }) => {
  const a = conversation(1, 'First chat'); const b = conversation(2, 'Second chat');
  await chatBackend(page, { conversations: [a, b], messages: { [b.id]: [storedMessage(1, 'Only conversation B.')] }, handler: async ({ url }) => {
    if (url.pathname === `/api/chat/conversations/${a.id}/messages/`) { await new Promise((resolve) => setTimeout(resolve, 400)); return { body: { count: 1, next: null, previous: null, results: [storedMessage(1, 'Late private conversation A.')] } }; }
  } });
  await page.goto('/chat'); await open(page, a.title); await open(page, b.title);
  await expect(page.getByText('Only conversation B.', { exact: true })).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.getByText('Late private conversation A.', { exact: true })).toHaveCount(0);
});

test('a delayed initial conversation list cannot erase a newly created chat', async ({ page }) => {
  await chatBackend(page, { handler: async ({ url, request }) => {
    if (url.pathname === '/api/chat/conversations/' && request.method() === 'GET') {
      await new Promise((resolve) => setTimeout(resolve, 500));
      return { body: { count: 0, next: null, previous: null, results: [] } };
    }
  } });
  await page.goto('/chat'); await send(page);
  await expect(page.getByRole('heading', { name: 'Pattern matching basics' })).toBeVisible();
  await page.waitForTimeout(600);
  await expect(page.getByRole('button', { name: 'Pattern matching basics', exact: true })).toBeVisible();
});

test('switching conversation while QA is pending cannot insert its late answer into the new chat', async ({ page }) => {
  const a = conversation(1, 'First chat'); const b = conversation(2, 'Second chat');
  await chatBackend(page, { conversations: [a, b], messages: { [a.id]: [], [b.id]: [storedMessage(1, 'Second chat content.')] }, handler: async ({ url }) => {
    if (url.pathname === '/api/qa/answer/') { await new Promise((resolve) => setTimeout(resolve, 450)); return { body: tier1({ answer: 'Late answer from A. [S1]' }) }; }
  } });
  await page.goto('/chat'); await open(page, a.title); await send(page); await open(page, b.title);
  await expect(page.getByText('Second chat content.', { exact: true })).toBeVisible();
  await page.waitForTimeout(550);
  await expect(page.getByText('Late answer from A. [S1]', { exact: true })).toHaveCount(0);
});

test('rename and confirmed delete use exact backend payloads; cancelling does not mutate', async ({ page }) => {
  const item = conversation(1, 'Original title');
  const state = await chatBackend(page, { conversations: [item], messages: { [item.id]: [] } });
  await page.goto('/chat'); await open(page, item.title);
  await page.getByLabel('Actions for Original title').click();
  await page.getByRole('button', { name: 'Rename', exact: true }).click();
  await page.getByLabel('Chat title').fill('Renamed course discussion');
  await page.getByRole('button', { name: 'Save title' }).click();
  await expect(page.getByRole('heading', { name: 'Renamed course discussion' })).toBeVisible();
  await page.getByLabel('Actions for Renamed course discussion').click();
  await page.getByRole('button', { name: 'Delete', exact: true }).click();
  await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  expect(state.calls.filter((call) => call.method === 'DELETE')).toHaveLength(0);
  await page.getByLabel('Actions for Renamed course discussion').click();
  await page.getByRole('button', { name: 'Delete', exact: true }).click();
  await page.getByRole('button', { name: 'Delete chat', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Renamed course discussion', exact: true })).toHaveCount(0);
  expect(state.calls.find((call) => call.method === 'PATCH').body).toEqual({ title: 'Renamed course discussion' });
  expect(state.calls.find((call) => call.method === 'DELETE').body).toEqual({ confirm: true });
});

test('conversation pagination and oldest-first message pages load incrementally without duplicates', async ({ page }) => {
  const items = Array.from({ length: 52 }, (_, index) => conversation(index + 1));
  const messages = Array.from({ length: 55 }, (_, index) => storedMessage(index + 1, `History message ${index + 1}.`));
  await chatBackend(page, { conversations: items, messages: { [items[0].id]: messages } });
  await page.goto('/chat');
  await page.getByRole('button', { name: 'Load more chats' }).click();
  await expect(page.getByRole('button', { name: 'Programming chat 52', exact: true })).toBeVisible();
  await expect(page.locator('.conversation-select')).toHaveCount(52);
  await open(page, items[0].title);
  await expect(page.getByText('History message 55.', { exact: true })).toBeVisible();
  await expect(page.getByText('History message 1.', { exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'Load earlier messages' }).click();
  await expect(page.locator('.user-message')).toHaveCount(55);
  const text = await page.locator('.user-message-text').allTextContents();
  expect(text[0]).toBe('History message 1.'); expect(text.at(-1)).toBe('History message 55.');
});

test('ownership denial and throttling remain controlled and reveal no backend details', async ({ page }) => {
  const item = conversation(1, 'Unavailable conversation');
  await chatBackend(page, { conversations: [item], handler: ({ url }) => url.pathname === `/api/chat/conversations/${item.id}/` ? { status: 404, body: { detail: 'private owner information' } } : undefined });
  await page.goto('/chat'); await open(page, item.title);
  await expect(page.getByRole('alert')).toContainText('This conversation is unavailable');
  await expect(page.getByRole('alert')).not.toContainText('private');
});

test('QA throttling and question byte limit prevent unsafe or oversized submission', async ({ page }) => {
  const state = await chatBackend(page, { user: null, handler: ({ url }) => url.pathname === '/api/qa/answer/' ? { status: 429, headers: { 'Retry-After': '45' }, body: {} } : undefined });
  await page.goto('/chat'); await input(page).fill('λ'.repeat(4096));
  await expect(page.getByRole('button', { name: 'Send question' })).toBeDisabled();
  await expect(page.getByRole('alert')).toContainText('too long');
  expect(qaCalls(state)).toHaveLength(0);
  await send(page); await expect(page.getByRole('alert')).toContainText('45 seconds');
});

test('logout clears private workspace and account deletion requires password plus confirmation', async ({ page }) => {
  const state = await chatBackend(page);
  await page.goto('/chat');
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect(state.user).toBeNull();
  state.user = student;
  await page.goto('/chat');
  await page.getByText('Student account', { exact: true }).click();
  await page.getByRole('button', { name: 'Delete my account', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('button', { name: 'Delete my account', exact: true })).toBeDisabled();
  await dialog.getByLabel('Current password', { exact: true }).fill('synthetic-password-only');
  await dialog.getByRole('checkbox').check();
  await dialog.getByRole('button', { name: 'Delete my account', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect(state.calls.find((call) => call.path === '/api/auth/account/').body).toEqual({ confirm: true, current_password: 'synthetic-password-only' });
  await expect(page.locator('.chat-shell')).toHaveCount(0);
});

test('wrong account password is useful, while unexpected failures stay safe', async ({ page }) => {
  await chatBackend(page, { handler: ({ url }) => url.pathname === '/api/auth/account/' ? { status: 400, body: { current_password: ['Current password is incorrect.'], debug: 'secret' } } : undefined });
  await page.goto('/chat'); await page.getByText('Student account', { exact: true }).click(); await page.getByRole('button', { name: 'Delete my account', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Current password', { exact: true }).fill('synthetic-wrong-password'); await dialog.getByRole('checkbox').check();
  await dialog.getByRole('button', { name: 'Delete my account', exact: true }).click();
  await expect(dialog.getByRole('alert')).toHaveText('Current password is incorrect.');
  await expect(dialog.getByLabel('Current password', { exact: true })).toHaveValue('');
  await expect(dialog).not.toContainText('secret');
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test('administrator never mounts student chat or calls student history/QA APIs', async ({ page }) => {
  const state = await chatBackend(page, { user: { id: 8, email: 'admin@example.com', role: 'admin' } });
  await page.goto('/chat'); await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
  expect(state.calls.some((call) => /^\/api\/(chat|qa)\//.test(call.path))).toBe(false);
});

test('session identity change discards the previous student’s private messages', async ({ page }) => {
  const item = conversation(1, 'Private discussion');
  const state = await chatBackend(page, { conversations: [item], messages: { [item.id]: [storedMessage(1, 'Private student question.')] } });
  await page.goto('/chat'); await open(page, item.title);
  await expect(page.getByText('Private student question.', { exact: true })).toBeVisible();
  state.user = null;
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(page.getByRole('heading', { name: 'Ask about your programming course.' })).toBeVisible();
  await expect(page.getByText('Private student question.', { exact: true })).toHaveCount(0);
});

test('mobile drawer is keyboard accessible, traps focus and restores the navigation trigger', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await chatBackend(page, { conversations: [conversation(1, 'Mobile history')] });
  await page.goto('/chat');
  const trigger = page.getByRole('button', { name: 'Open navigation' });
  await trigger.click();
  await expect(page.getByRole('dialog')).toBeVisible();
  for (let index = 0; index < 10; index++) {
    await page.keyboard.press('Tab');
    expect(await page.evaluate(() => Boolean(document.activeElement.closest('dialog')))).toBe(true);
  }
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(trigger).toBeFocused();
});

test('safe Markdown blocks raw HTML/tracking images and long code never overflows the page', async ({ page }) => {
  const dangerous = tier1({ answer: '## A course explanation\n\n**Readable text** and `val`. [S1]\n\n<script>window.compromised = true</script>\n\n[Unsafe](javascript:alert(1)) ![Tracking image](https://tracker.invalid/image.png)\n\n```scala\n' + 'val extremelyLongName = '.repeat(65) + '\n```' });
  const external = [];
  page.on('request', (request) => { if (request.url().includes('tracker.invalid')) external.push(request.url()); });
  await chatBackend(page, { user: null, answer: dangerous });
  await page.goto('/chat'); await send(page);
  await expect(page.locator('.answer-markdown pre')).toBeVisible();
  expect(await page.evaluate(() => Boolean(window.compromised))).toBe(false);
  expect(external).toEqual([]);
  await expect(page.locator('.answer-markdown img, .answer-markdown script, .answer-markdown a[href^="javascript:"]')).toHaveCount(0);
  for (const width of [1440, 820, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
});

test('finished desktop/mobile workspaces pass accessibility checks and produce requested synthetic screenshots', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const items = [conversation(1, 'Understanding pattern matching'), conversation(2, 'Working with immutable values'), conversation(3, 'Functions and return types'), conversation(4, 'Collections and transformations')];
  await chatBackend(page, { conversations: items, messages: { [items[0].id]: [storedMessage(1, 'What is pattern matching, and how does it work in Scala?'), storedMessage(2, tier1().answer, true)], [items[1].id]: [storedMessage(1, 'What is an immutable value?'), storedMessage(2, tier2('RETRIEVAL_FAILURE').answer, true, { tier: 'TIER_2', fallback_reason: 'RETRIEVAL_FAILURE', citations: [] })] } });
  await page.goto('/chat');
  await expect(input(page)).toBeVisible(); await page.evaluate(async () => { await document.fonts.ready; });
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: '.tmp/screenshots19b/01-empty-student.png' });
  await open(page, items[0].title); await page.locator('.citation-card summary').click();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: '.tmp/screenshots19b/02-tier1-citations.png' });
  await page.getByLabel(`Actions for ${items[0].title}`).click();
  await page.screenshot({ path: '.tmp/screenshots19b/04-conversation-history.png' });
  await page.getByLabel(`Actions for ${items[0].title}`).click();
  await open(page, items[1].title);
  await expect(page.getByText('External AI · Tier 2')).toBeVisible();
  await page.screenshot({ path: '.tmp/screenshots19b/03-tier2.png' });
  await page.setViewportSize({ width: 820, height: 1180 });
  await expect(page.getByRole('button', { name: 'Open navigation' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: '.tmp/screenshots19b/tablet-chat.png' });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: '.tmp/screenshots19b/06-mobile-chat.png' });
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.getByRole('button', { name: 'Open navigation' }).click();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: '.tmp/screenshots19b/mobile-navigation.png' });
  await page.keyboard.press('Escape');
  await page.unroute((url) => url.pathname.startsWith('/api/'));
  await chatBackend(page, { user: null });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/chat'); await send(page, 'Help me understand pattern matching.');
  await expect(page.getByText('Course Materials · Tier 1')).toBeVisible();
  await page.screenshot({ path: '.tmp/screenshots19b/05-guest-chat.png' });
});
