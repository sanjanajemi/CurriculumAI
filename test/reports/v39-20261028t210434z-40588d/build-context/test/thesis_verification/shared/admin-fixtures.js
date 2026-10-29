/** Synthetic operational data. All /api calls are intercepted, including uploads. */
export const administrator = { id: 8, email: 'administrator@example.com', role: 'admin' };
export const source = (number, extra = {}) => ({
  id: `10000000-0000-4000-8000-${String(number).padStart(12, '0')}`,
  title: `Programming lecture ${number}`, source_type: 'PDF', original_filename: `lecture-${number}.pdf`, source_url: '',
  status: 'INDEXED', current_stage: 'FINAL_VERIFICATION', failed_stage: '', error_message: '',
  uploaded_at: '2026-10-08T10:00:00Z', processing_started_at: null, processing_completed_at: null,
  deletion_requested_at: null, delete_after: null, undo_available: false,
  distinct_user_count: 12, conversation_count: 19, ...extra,
});
export const sampleSources = () => [
  source(1, { title: 'Pattern matching — lecture notes' }),
  source(2, { title: 'Functions & recursion', source_type: 'PPTX', original_filename: 'functions.pptx', status: 'PROCESSING', current_stage: 'EMBEDDING_GENERATION', distinct_user_count: 0, conversation_count: 0 }),
  source(3, { title: 'Collections: practice exercises', source_type: 'DOCX', original_filename: 'collections.docx', status: 'QUEUED', current_stage: '', distinct_user_count: 0, conversation_count: 0 }),
  source(4, { title: 'Scala reference guide', source_type: 'WEBSITE', original_filename: '', source_url: 'https://example.edu/scala', status: 'FAILED', failed_stage: 'TEXT_EXTRACTION', error_message: 'The website could not be fetched. Please check the URL and retry.', distinct_user_count: 0, conversation_count: 0 }),
  source(5, { title: 'Introduction to programming', status: 'PENDING_DELETION', deletion_requested_at: new Date().toISOString(), delete_after: new Date(Date.now() + 95000).toISOString(), undo_available: true, distinct_user_count: 8, conversation_count: 14 }),
];
const pageOf = (items, page, path) => ({ count: items.length, next: page * 50 < items.length ? `http://localhost:8000${path}?page=${page + 1}` : null, previous: page > 1 ? `http://localhost:8000${path}?page=${page - 1}` : null, results: items.slice((page - 1) * 50, page * 50) });
/** Intercept API calls and return mutable fixture state plus captured requests.
 * options.handler overrides individual responses; these mocks do not prove backend permissions.
 */
export async function adminBackend(page, options = {}) {
  const state = { user: options.user === undefined ? administrator : options.user, sources: options.sources ?? sampleSources(), users: options.users ?? [{ email: 'student.alpha@example.com', status: 'Active' }, { email: 'student.beta@example.com', status: 'Inactive' }], profile: { email: administrator.email, phone_number: '+45 1234 5678', password_changed_at: null, ...options.profile }, calls: [], csrf: 0 };
  await page.addInitScript(() => sessionStorage.setItem('curriculumai.startup-seen', '1'));
  await page.route((url) => url.pathname.startsWith('/api/'), async (route) => {
    const request = route.request(); const url = new URL(request.url()); const path = url.pathname; const method = request.method();
    const multipart = request.headers()['content-type']?.startsWith('multipart/form-data');
    state.calls.push({ path, method, body: multipart ? null : request.postDataJSON(), headers: request.headers() });
    const custom = await options.handler?.({ request, state, url });
    if (custom) return route.fulfill({ status: custom.status ?? 200, contentType: 'application/json', headers: custom.headers, ...(custom.status === 204 ? {} : { body: JSON.stringify(custom.body ?? {}) }) });
    let body; let status = 200;
    if (path === '/api/auth/me/') { status = state.user ? 200 : 403; body = state.user ?? {}; }
    else if (path === '/api/qa/admin/model-configuration/') {
      state.modelConfiguration ??= { tier_1_model_id: 'gpt-6-luna', tier_2_model_id: 'gpt-6-luna', configured: true, source: 'environment', tier_2_source: 'environment', updated_at: null,
        options: [
          ['gpt-5.4-nano', 'GPT-5.4 nano — Economy'],
          ['gpt-5.4-mini', 'GPT-5.4 mini — Cost-conscious'],
          ['gpt-6-luna', 'GPT-6 Luna'], ['gpt-6-sol', 'GPT-6 Sol'], ['gpt-6-astra', 'GPT-6 Astra'],
          ['gpt-6.1-sol', 'GPT-6.1 Sol — Higher-capability'],
        ].map(([id, display_name]) => ({ id, display_name, tier_1: true, tier_2: true })) };
      if (state.user?.role !== 'admin') { status = 403; body = {}; }
      else {
        if (method === 'PATCH') { const { tier_1_model_id, tier_2_model_id } = request.postDataJSON(); state.modelConfiguration = { ...state.modelConfiguration, tier_1_model_id, tier_2_model_id, source: 'database', tier_2_source: 'database' }; }
        body = state.modelConfiguration;
      }
    }
    else if (path === '/api/auth/csrf/') body = { csrfToken: `synthetic-admin-${++state.csrf}` };
    else if (path === '/api/auth/logout/') { state.user = null; status = 204; }
    else if (path === '/api/auth/admin/profile/') {
      if (method === 'PATCH') { const { email, phone_number } = request.postDataJSON(); state.profile = { email, phone_number }; state.user = { ...state.user, email }; }
      body = state.profile;
    } else if (path === '/api/auth/admin/password/') { state.profile.password_changed_at = '2026-10-09T14:32:00Z'; body = { detail: 'Password changed.' }; }
    else if (path === '/api/auth/admin/email/confirm-password/') { state.emailConfirmed = true; body = { detail: 'Password confirmed.' }; }
    else if (path === '/api/auth/admin/email/request-code/') {
      if (!state.emailConfirmed) { status = 409; body = {}; }
      else { state.newEmail = request.postDataJSON().email.trim().toLowerCase(); status = 202; body = { detail: 'Code sent.', server_time: new Date().toISOString(), resend_after: new Date(Date.now() + 60000).toISOString(), expires_at: new Date(Date.now() + 600000).toISOString() }; }
    }
    else if (path === '/api/auth/admin/email/verify/') {
      if (!state.emailConfirmed || !state.newEmail) { status = 409; body = {}; }
      else { state.profile.email = state.newEmail; state.user = { ...state.user, email: state.newEmail }; state.emailConfirmed = false; state.newEmail = null; body = state.profile; }
    }
    else if (path === '/api/auth/admin/users/') body = pageOf(state.users, Number(url.searchParams.get('page') || 1), path);
    else if (path === '/api/knowledge/sources/') body = pageOf(state.sources, Number(url.searchParams.get('page') || 1), path);
    else if (path === '/api/chat/conversations/' && state.user?.role === 'student') body = { count: 0, next: null, previous: null, results: [] };
    else if (path === '/api/knowledge/sources/website/' || path === '/api/knowledge/sources/upload/') {
      const values = multipart ? { title: 'Submitted document' } : request.postDataJSON();
      body = source(500 + state.sources.length, { title: values.title || values.source_url, source_url: values.source_url || '', source_type: multipart ? 'PDF' : 'WEBSITE', status: 'QUEUED', distinct_user_count: 0, conversation_count: 0 });
      state.sources.unshift(body); status = 201;
    } else {
      const match = path.match(/^\/api\/knowledge\/sources\/([^/]+)\/(?:(retry|delete|undo-delete)\/)?$/);
      const item = match && state.sources.find((entry) => entry.id === match[1]);
      if (!item) throw new Error(`Unexpected API request: ${method} ${path}`);
      if (match[2] === 'retry') { item.status = 'QUEUED'; item.current_stage = ''; item.failed_stage = ''; item.error_message = ''; status = 202; }
      if (match[2] === 'delete') { item.previous_status = item.status; item.status = 'PENDING_DELETION'; item.deletion_requested_at = new Date().toISOString(); item.delete_after = new Date(Date.now() + 120000).toISOString(); item.undo_available = true; status = 202; }
      if (match[2] === 'undo-delete') {
        if (!item.undo_available || Date.parse(item.delete_after) <= Date.now()) { status = 409; body = {}; }
        else { item.status = item.previous_status || 'INDEXED'; item.deletion_requested_at = null; item.delete_after = null; item.undo_available = false; }
      }
      body ??= item;
    }
    await route.fulfill({ status, contentType: 'application/json', ...(status === 204 ? {} : { body: JSON.stringify(body) }) });
  });
  return state;
}
