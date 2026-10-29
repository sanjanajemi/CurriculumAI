# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: S_workflows.spec.js >> S03 — live administrator upload, independent worker and newly cited evidence
- Location: test\system_test\S_workflows.spec.js:60:1

# Error details

```
Error: expect(received).toBe(expected) // Object.is equality

Expected: 200
Received: 503
```

# Page snapshot

```yaml
- generic [ref=f2e4]:
  - link "Skip to conversation" [ref=f2e5] [cursor=pointer]:
    - /url: "#main"
  - complementary "Your workspace" [ref=f2e6]:
    - generic [ref=f2e7]:
      - generic [ref=f2e8]:
        - generic [ref=f2e9]: CurriculumAI
        - generic [ref=f2e18]: Computer Programming · Scala
      - button "New chat" [ref=f2e19] [cursor=pointer]
      - generic [ref=f2e21]:
        - generic [ref=f2e22]: YOUR CHATS
        - button "Archived" [ref=f2e23] [cursor=pointer]
      - navigation "Conversation history" [ref=f2e27]:
        - list [ref=f2e28]:
          - listitem [ref=f2e29]:
            - button "New chat" [ref=f2e30] [cursor=pointer]
            - group [ref=f2e34]:
              - generic "Actions for New chat" [ref=f2e35] [cursor=pointer]
      - generic [ref=f2e40]:
        - link "My Account student39@example.invalid" [ref=f2e41] [cursor=pointer]:
          - /url: /account
          - generic [ref=f2e46]:
            - strong [ref=f2e47]: My Account
            - generic [ref=f2e48]: student39@example.invalid
        - button "Sign out" [ref=f2e49] [cursor=pointer]
  - main [ref=f2e53]:
    - generic [ref=f2e54]:
      - button "Hide sidebar" [ref=f2e55] [cursor=pointer]
      - generic [ref=f2e59]:
        - heading "New chat" [level=1] [ref=f2e60]
        - paragraph [ref=f2e61]: Computer Programming · Scala
      - group "Private workspace" [ref=f2e62]:
        - generic [aria-hidden] [ref=f2e66]: Private workspace
    - generic [ref=f2e68]:
      - region "Conversation messages" [ref=f2e69]:
        - article "Your question" [ref=f2e70]:
          - generic [ref=f2e71]: YOU
          - generic [ref=f2e72]: How can I define and call a Scala function with multiple parameter lists?
          - generic [ref=f2e73]:
            - button "Copy question" [ref=f2e74] [cursor=pointer]
            - status
      - alert [ref=f2e78]:
        - paragraph [ref=f2e79]: CurriculumAI couldn’t provide an answer right now. Your question is still here; you can try again.
        - button "Try answering again" [ref=f2e80] [cursor=pointer]
    - generic [ref=f2e81]:
      - generic [ref=f2e82]:
        - generic [ref=f2e83]:
          - generic [ref=f2e84]: Your programming question
          - textbox "Your programming question" [ref=f2e85]:
            - /placeholder: Ask a question…
          - button "Send question" [disabled] [ref=f2e86]
        - generic [ref=f2e89]:
          - generic [ref=f2e90]: Saved privately to your account.
          - generic [ref=f2e91]: Shift + Enter for a new line
      - paragraph [ref=f2e92]: CurriculumAI can make mistakes. Check important details against your course materials.
    - status [ref=f2e93]
```

# Test source

```ts
  1   | /** Real browser → frontend proxy → Django → PostgreSQL/worker → approved live OpenAI.
  2   |  * No API routes are intercepted. The runner provisions a disposable runtime first.
  3   |  */
  4   | import { test, expect } from '../helpers/browser.mjs';
  5   | import path from 'node:path';
  6   | let sharedSource;
  7   | 
  8   | test.beforeEach(async ({ page }) => {
  9   |   if (process.env.VERIFY39_LIVE !== 'approved' || !process.env.VERIFY39_SYSTEM_PASSWORD) {
  10  |     throw new Error('Live system execution needs explicit approval and the isolated runner.');
  11  |   }
  12  |   await page.addInitScript(() => sessionStorage.setItem('curriculumai.startup-seen', '1'));
  13  | });
  14  | 
  15  | async function login(page, email) {
  16  |   await page.goto('/login');
  17  |   await page.getByLabel('Email address').fill(email);
  18  |   await page.getByLabel('Password', { exact: true }).fill(process.env.VERIFY39_SYSTEM_PASSWORD);
  19  |   await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  20  |   await expect(page).toHaveURL(email.startsWith('admin') ? /\/admin$/ : /\/chat$/);
  21  | }
  22  | 
  23  | async function upload(page, filename) {
  24  |   await login(page, 'admin39@example.invalid');
  25  |   await page.goto('/admin/sources');
  26  |   await page.getByRole('button', { name: 'Add sources', exact: true }).click();
  27  |   const dialog = page.getByRole('dialog');
  28  |   const accepted = page.waitForResponse((response) => response.url().endsWith('/api/knowledge/sources/upload/') && response.request().method() === 'POST');
  29  |   await dialog.getByLabel('Choose course files').setInputFiles(path.join(process.env.VERIFY39_SYSTEM_FIXTURES, filename));
  30  |   await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  31  |   const response = await accepted;
  32  |   expect(response.status()).toBe(201);
  33  |   const source = await response.json();
  34  |   expect(source.status).toBe('QUEUED');
  35  |   await expect(dialog).toHaveCount(0);
  36  |   // This read uses the browser's authenticated session and the real frontend proxy.
  37  |   // It observes rather than accelerates the independent ingestion worker.
  38  |   await expect.poll(async () => page.evaluate(async (id) => {
  39  |     const result = await fetch(`/api/knowledge/sources/${id}/`, { credentials: 'include' });
  40  |     return result.ok ? (await result.json()).status : `HTTP_${result.status}`;
  41  |   }, source.id), { timeout: 120000, intervals: [250, 500, 1000, 2000] }).toBe('INDEXED');
  42  |   await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  43  |   await expect(page.getByRole('button', { name: source.title, exact: true })).toBeVisible();
  44  |   await page.screenshot({ path: path.join(process.env.VERIFY39_SCREENSHOTS, `${filename}-indexed.png`), fullPage: true });
  45  |   await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  46  |   await expect(page).toHaveURL(/\/login$/);
  47  |   return source;
  48  | }
  49  | 
  50  | async function ask(page, question) {
  51  |   const result = page.waitForResponse((response) => response.url().endsWith('/api/qa/answer/') && response.request().method() === 'POST', { timeout: 150000 });
  52  |   await page.getByRole('textbox', { name: 'Your programming question' }).fill(question);
  53  |   await page.getByRole('button', { name: 'Send question', exact: true }).click();
  54  |   const response = await result;
> 55  |   expect(response.status()).toBe(200);
      |                             ^ Error: expect(received).toBe(expected) // Object.is equality
  56  |   return { ...await response.json(), conversationId: response.request().postDataJSON().conversation_id };
  57  | }
  58  | 
  59  | // Prepare the shared real course corpus through the administrator workflow first.
  60  | test('S03 — live administrator upload, independent worker and newly cited evidence', async ({ page }) => {
  61  |   sharedSource = await upload(page, 'parameters39.pdf');
  62  |   await login(page, 'student39@example.invalid');
  63  |   const result = await ask(page, 'How can I define and call a Scala function with multiple parameter lists?');
  64  |   expect(result.tier).toBe('TIER_1');
  65  |   expect(result.citations.some((citation) => citation.source_identifier_snapshot === sharedSource.id)).toBe(true);
  66  |   await expect(page.locator('.answer-markdown')).toBeVisible();
  67  |   await page.locator('.citation-card summary').first().click();
  68  |   await expect(page.locator('.citation-details').first()).toBeVisible();
  69  | });
  70  | 
  71  | test('S01 — live Tier 1 answer, expanded citations and reopened registered history', async ({ page }) => {
  72  |   const source = sharedSource ?? await upload(page, 'recursion39.pdf');
  73  |   await login(page, 'student39@example.invalid');
  74  |   const result = await ask(page, 'What is recursion in Scala, and why is a base case needed?');
  75  |   expect(result.tier).toBe('TIER_1');
  76  |   expect(result.citations.some((citation) => citation.source_identifier_snapshot === source.id)).toBe(true);
  77  |   await expect(page.getByText('Course Materials · Tier 1', { exact: true })).toBeVisible();
  78  |   await page.locator('.citation-card summary').first().click();
  79  |   await expect(page.locator('.citation-details').first()).toBeVisible();
  80  |   const title = await page.locator('.chat-header-title h1').textContent();
  81  |   await page.getByRole('button', { name: 'New chat', exact: true }).click();
  82  |   await page.getByRole('button', { name: title, exact: true }).click();
  83  |   await expect(page.locator('.answer-markdown')).toBeVisible();
  84  |   const messages = await page.evaluate(async (id) => (await fetch(`/api/chat/conversations/${id}/messages/`,
  85  |     { credentials: 'include' })).json(), result.conversationId);
  86  |   expect(messages.results.some((message) => message.role === 'ASSISTANT' && message.content === result.answer)).toBe(true);
  87  |   await expect(page.getByRole('region', { name: 'Course citations' })).toBeVisible();
  88  |   await page.locator('.citation-card summary').first().click();
  89  |   await expect(page.locator('.citation-details').first()).toBeVisible();
  90  | });
  91  | 
  92  | test('S02 — live unsupported question routes to labelled external answer', async ({ page }) => {
  93  |   // Independent guest path: no student history is required or modified.
  94  |   await page.goto('/chat');
  95  |   const result = await ask(page, 'What ingredients and steps are needed to bake a sourdough loaf?');
  96  |   expect(result.tier).toBe('TIER_2');
  97  |   expect(result.fallback_reason).toBeTruthy();
  98  |   expect(result.citations).toEqual([]);
  99  |   await expect(page.getByText('Tier 2 · General AI Answer', { exact: true })).toBeVisible();
  100 |   await expect(page.locator('.fallback-notice')).toHaveText(result.notice);
  101 |   await expect(page.getByRole('region', { name: 'Course citations' })).toHaveCount(0);
  102 | });
  103 | 
  104 | 
```