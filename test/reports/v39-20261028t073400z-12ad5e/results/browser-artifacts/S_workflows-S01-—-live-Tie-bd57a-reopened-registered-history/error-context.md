# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: S_workflows.spec.js >> S01 — live Tier 1 answer, expanded citations and reopened registered history
- Location: test\system_test\S_workflows.spec.js:57:1

# Error details

```
Test timeout of 180000ms exceeded.
```

```
Error: locator.fill: Test timeout of 180000ms exceeded.
Call log:
  - waiting for getByLabel('Email address')

```

# Page snapshot

```yaml
- generic [ref=f2e4]:
  - link "Skip to content" [ref=f2e5] [cursor=pointer]:
    - /url: "#admin-main"
  - complementary [ref=f2e6]:
    - link "CurriculumAI administration" [ref=f2e7] [cursor=pointer]:
      - /url: /admin
      - generic [ref=f2e8]: CurriculumAI
    - paragraph [ref=f2e17]: WORKSPACE
    - navigation "Administrator navigation" [ref=f2e18]:
      - link "Overview" [ref=f2e19] [cursor=pointer]:
        - /url: /admin
      - link "Knowledge Sources" [ref=f2e26] [cursor=pointer]:
        - /url: /admin/sources
      - link "Users" [ref=f2e31] [cursor=pointer]:
        - /url: /admin/users
      - link "AI Model Configuration" [ref=f2e38] [cursor=pointer]:
        - /url: /admin/ai-model
      - link "My Account" [ref=f2e41] [cursor=pointer]:
        - /url: /admin/account
    - generic [ref=f2e46]:
      - generic [aria-hidden] [ref=f2e47]: A
      - generic [ref=f2e48]:
        - strong [ref=f2e49]: Administrator
        - generic "admin39@example.invalid" [ref=f2e50]
      - button "Sign out" [ref=f2e51] [cursor=pointer]
  - generic [ref=f2e55]:
    - banner [ref=f2e56]:
      - generic [ref=f2e57]:
        - text: Workspace
        - strong [ref=f2e60]: Overview
      - generic [ref=f2e61]: Administrator
    - main [ref=f2e62]:
      - generic [ref=f2e64]:
        - paragraph [ref=f2e65]: ADMINISTRATION
        - heading "Overview" [level=1] [ref=f2e66]
        - paragraph [ref=f2e67]: A clear view of your course knowledge base.
      - generic [ref=f2e68]:
        - generic [ref=f2e73]:
          - heading "Knowledge sources" [level=2] [ref=f2e74]
          - strong [ref=f2e75]: "1"
          - paragraph [ref=f2e76]: All registered course materials
        - generic [ref=f2e84]:
          - heading "Registered users" [level=2] [ref=f2e85]
          - strong [ref=f2e86]: "1"
          - paragraph [ref=f2e87]: User accounts in CurriculumAI
      - generic [ref=f2e88]:
        - generic [ref=f2e89]:
          - generic [ref=f2e90]:
            - heading "Source library preview" [level=2] [ref=f2e91]
            - paragraph [ref=f2e92]: A selection of materials in your source library.
          - generic [ref=f2e93]:
            - link "View all sources" [ref=f2e94] [cursor=pointer]:
              - /url: /admin/sources
            - button [ref=f2e98] [cursor=pointer]
        - table [ref=f2e102]:
          - caption [ref=f2e103]: Knowledge sources and aggregate course usage
          - rowgroup [ref=f2e104]:
            - row [ref=f2e105]:
              - columnheader "Source" [ref=f2e106]
              - columnheader "Status" [ref=f2e107]
              - columnheader "Course usage" [ref=f2e108]
              - columnheader "Actions" [ref=f2e109]
          - rowgroup [ref=f2e110]:
            - row [ref=f2e111]:
              - cell "recursion39 PDF" [ref=f2e112]:
                - generic [ref=f2e118]:
                  - button "recursion39" [ref=f2e119] [cursor=pointer]
                  - generic [ref=f2e120]: PDF
              - cell "Indexed" [ref=f2e121]
              - cell [ref=f2e123]:
                - generic [ref=f2e124]:
                  - generic [ref=f2e125]:
                    - strong [ref=f2e126]: "0"
                    - text: users
                  - generic [ref=f2e127]:
                    - strong [ref=f2e128]: "0"
                    - text: conversations
              - cell [ref=f2e129]:
                - generic [ref=f2e130]:
                  - button "View recursion39" [ref=f2e131] [cursor=pointer]
                  - button "Delete recursion39" [ref=f2e135] [cursor=pointer]
      - generic [ref=f2e142]:
        - heading "Course material comes first." [level=2] [ref=f2e143]
        - paragraph [ref=f2e144]: Only indexed sources can ground user answers. Queued, failed and pending-deletion sources stay out of retrieval.
    - contentinfo [ref=f2e145]: CurriculumAI
```

# Test source

```ts
  1  | /** Real browser → frontend proxy → Django → PostgreSQL/worker → approved live OpenAI.
  2  |  * No API routes are intercepted. The runner provisions a disposable runtime first.
  3  |  */
  4  | import { test, expect } from '../helpers/browser.mjs';
  5  | import path from 'node:path';
  6  | 
  7  | test.beforeEach(async ({ page }) => {
  8  |   if (process.env.VERIFY39_LIVE !== 'approved' || !process.env.VERIFY39_SYSTEM_PASSWORD) {
  9  |     throw new Error('Live system execution needs explicit approval and the isolated runner.');
  10 |   }
  11 |   await page.addInitScript(() => sessionStorage.setItem('curriculumai.startup-seen', '1'));
  12 | });
  13 | 
  14 | async function login(page, email) {
  15 |   await page.goto('/login');
> 16 |   await page.getByLabel('Email address').fill(email);
     |                                          ^ Error: locator.fill: Test timeout of 180000ms exceeded.
  17 |   await page.getByLabel('Password', { exact: true }).fill(process.env.VERIFY39_SYSTEM_PASSWORD);
  18 |   await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  19 |   await expect(page).toHaveURL(email.startsWith('admin') ? /\/admin$/ : /\/chat$/);
  20 | }
  21 | 
  22 | async function upload(page, filename) {
  23 |   await login(page, 'admin39@example.invalid');
  24 |   await page.goto('/admin/sources');
  25 |   await page.getByRole('button', { name: 'Add sources', exact: true }).click();
  26 |   const dialog = page.getByRole('dialog');
  27 |   const accepted = page.waitForResponse((response) => response.url().endsWith('/api/knowledge/sources/upload/') && response.request().method() === 'POST');
  28 |   await dialog.getByLabel('Choose course files').setInputFiles(path.join(process.env.VERIFY39_SYSTEM_FIXTURES, filename));
  29 |   await dialog.getByRole('button', { name: 'Upload files', exact: true }).click();
  30 |   const response = await accepted;
  31 |   expect(response.status()).toBe(201);
  32 |   const source = await response.json();
  33 |   expect(source.status).toBe('QUEUED');
  34 |   await expect(dialog).toHaveCount(0);
  35 |   // This read uses the browser's authenticated session and the real frontend proxy.
  36 |   // It observes rather than accelerates the independent ingestion worker.
  37 |   await expect.poll(async () => page.evaluate(async (id) => {
  38 |     const result = await fetch(`/api/knowledge/sources/${id}/`, { credentials: 'include' });
  39 |     return result.ok ? (await result.json()).status : `HTTP_${result.status}`;
  40 |   }, source.id), { timeout: 120000, intervals: [250, 500, 1000, 2000] }).toBe('INDEXED');
  41 |   await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  42 |   await expect(page.getByRole('button', { name: source.title, exact: true })).toBeVisible();
  43 |   await page.screenshot({ path: path.join(process.env.VERIFY39_SCREENSHOTS, `${filename}-indexed.png`), fullPage: true });
  44 |   await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  45 |   return source;
  46 | }
  47 | 
  48 | async function ask(page, question) {
  49 |   const result = page.waitForResponse((response) => response.url().endsWith('/api/qa/answer/') && response.request().method() === 'POST', { timeout: 150000 });
  50 |   await page.getByRole('textbox', { name: 'Your programming question' }).fill(question);
  51 |   await page.getByRole('button', { name: 'Send question', exact: true }).click();
  52 |   const response = await result;
  53 |   expect(response.status()).toBe(200);
  54 |   return { ...await response.json(), conversationId: response.request().postDataJSON().conversation_id };
  55 | }
  56 | 
  57 | test('S01 — live Tier 1 answer, expanded citations and reopened registered history', async ({ page }) => {
  58 |   const source = await upload(page, 'recursion39.pdf');
  59 |   await login(page, 'student39@example.invalid');
  60 |   const result = await ask(page, 'What is recursion in Scala, and why is a base case needed?');
  61 |   expect(result.tier).toBe('TIER_1');
  62 |   expect(result.citations.some((citation) => citation.source_identifier_snapshot === source.id)).toBe(true);
  63 |   await expect(page.getByText('Course Materials · Tier 1', { exact: true })).toBeVisible();
  64 |   await page.locator('.citation-card summary').first().click();
  65 |   await expect(page.locator('.citation-details').first()).toBeVisible();
  66 |   const title = await page.locator('.chat-header-title h1').textContent();
  67 |   await page.getByRole('button', { name: 'New chat', exact: true }).click();
  68 |   await page.getByRole('button', { name: title, exact: true }).click();
  69 |   await expect(page.locator('.answer-markdown')).toBeVisible();
  70 |   const messages = await page.evaluate(async (id) => (await fetch(`/api/chat/conversations/${id}/messages/`,
  71 |     { credentials: 'include' })).json(), result.conversationId);
  72 |   expect(messages.results.some((message) => message.role === 'ASSISTANT' && message.content === result.answer)).toBe(true);
  73 |   await expect(page.getByRole('region', { name: 'Course citations' })).toBeVisible();
  74 | });
  75 | 
  76 | test('S02 — live unsupported question routes to labelled external answer', async ({ page }) => {
  77 |   // Independent guest path: no student history is required or modified.
  78 |   await page.goto('/chat');
  79 |   const result = await ask(page, 'What ingredients and steps are needed to bake a sourdough loaf?');
  80 |   expect(result.tier).toBe('TIER_2');
  81 |   expect(result.fallback_reason).toBeTruthy();
  82 |   expect(result.citations).toEqual([]);
  83 |   await expect(page.getByText('Tier 2 · General AI Answer', { exact: true })).toBeVisible();
  84 |   await expect(page.locator('.fallback-notice')).toHaveText(result.notice);
  85 |   await expect(page.getByRole('region', { name: 'Course citations' })).toHaveCount(0);
  86 | });
  87 | 
  88 | test('S03 — live administrator upload, independent worker and newly cited evidence', async ({ page }) => {
  89 |   const source = await upload(page, 'parameters39.pdf');
  90 |   await login(page, 'student39@example.invalid');
  91 |   const result = await ask(page, 'How can I define and call a Scala function with multiple parameter lists?');
  92 |   expect(result.tier).toBe('TIER_1');
  93 |   expect(result.citations.some((citation) => citation.source_identifier_snapshot === source.id)).toBe(true);
  94 |   await expect(page.locator('.answer-markdown')).toBeVisible();
  95 |   await page.locator('.citation-card summary').first().click();
  96 |   await expect(page.locator('.citation-details').first()).toBeVisible();
  97 | });
  98 | 
```