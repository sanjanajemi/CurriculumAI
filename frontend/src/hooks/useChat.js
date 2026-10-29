import { useCallback, useEffect, useRef, useState } from 'react';
import * as api from '../api/chat';
import { answerNotice, chatError, guestHistory, historyMessage, HISTORY_PAGE_SIZE, mergeById, nextPage, questionError } from '../utils/chat';

const emptyThread = () => ({ conversation: null, messages: [], earlierPage: null, loading: false, pending: false, error: '', failedTurn: null, draft: '', validation: '' });
const ordered = (messages) => [...messages].sort((a, b) => a.sequence - b.sequence);

/**
 * Read the newest page of an oldest-first message API, keeping older pages lazy.
 * @param {string} id Owned conversation UUID; Django performs the ownership check.
 * @param {AbortSignal} signal Cancels reads when the workspace changes.
 * @returns {Promise<object>} {messages, earlierPage}; earlierPage is null when no older page exists.
 */
async function recentMessages(id, signal) {
  // The API orders oldest first. Start at the final page and prepend earlier pages on demand.
  const first = await api.getMessages(id, 1, signal);
  const lastPage = Math.max(1, Math.ceil(first.count / HISTORY_PAGE_SIZE));
  const page = lastPage === 1 ? first : await api.getMessages(id, lastPage, signal);
  return { messages: page.results.map(historyMessage), earlierPage: lastPage > 1 ? lastPage - 1 : null };
}

/**
 * Coordinate a workspace's local draft/turns with Django's saved conversation APIs.
 * @param {object|null} user Verified student identity, or null for memory-only guest chat.
 * @returns {object} thread contains conversation/messages, draft, paging, pending/loading,
 * errors and a failed-turn retry anchor; history/archivedHistory hold separate paginated
 * lists. archivedView selects the sidebar scope; management holds archive/restore feedback.
 * Actions create/open/reset a thread, load older turns or more chats, send/retry, rename,
 * delete, archive/restore and edit the draft. Navigation/unmount cancels thread requests
 * and ignores stale results. Archiving the open chat resets its visible thread only.
 * Django owns persistence/encryption; student retries reconcile saved turns before another QA call.
 */
export default function useChat(user) {
  const [thread, setThread] = useState(emptyThread);
  const [history, setHistory] = useState({ items: [], next: null, loading: Boolean(user), error: '' });
  const [archivedHistory, setArchivedHistory] = useState({ items: [], next: null, loading: false, error: '' });
  const [archivedView, setArchivedView] = useState(false);
  const [management, setManagement] = useState({ busyId: null, error: '' });
  const view = useRef(0);
  const currentId = useRef(null);
  const busy = useRef(false);
  const controllers = useRef(new Set());
  const historyVersion = useRef(0);
  const archiveVersion = useRef(0);
  const mutationBusy = useRef(false);

  const controller = useCallback(() => {
    const request = new AbortController();
    controllers.current.add(request);
    return request;
  }, []);
  const cancelView = useCallback(() => {
    // Aborting the browser wait cannot undo a question already accepted by Django.
    // The view version discards late results; manual retry reconciles saved history.
    view.current += 1;
    busy.current = false;
    controllers.current.forEach((request) => request.abort());
    controllers.current.clear();
  }, []);

  /** Merge a saved-chat page without replacing newer local records; failures stay in history.error. */
  const loadConversations = useCallback(async (page = 1, archived = false) => {
    if (!user) return;
    const versionRef = archived ? archiveVersion : historyVersion;
    const update = archived ? setArchivedHistory : setHistory;
    const version = ++versionRef.current;
    update((old) => ({ ...old, loading: true, error: '' }));
    try {
      const result = await api.listConversations(page, undefined, archived);
      if (version !== versionRef.current) return;
      update((old) => {
        // A list read may finish after local creation/rename. Preserve newer
        // server-confirmed records and already loaded pages instead of reverting them.
        const incoming = result.results.filter((row) => Boolean(row.archived_at) === archived).map((row) => {
          const known = old.items.find((item) => item.id === row.id);
          return known && known.updated_at >= row.updated_at ? known : row;
        });
        return { items: mergeById(old.items, incoming).sort((a, b) => b.updated_at.localeCompare(a.updated_at)), next: nextPage(result.next), loading: false, error: '' };
      });
    } catch (error) {
      if (version === versionRef.current) update((old) => ({ ...old, loading: false, error: chatError(error, 'Your chats couldn’t be loaded. Please try again.') }));
    }
  }, [user]);

  useEffect(() => {
    loadConversations();
    return () => { cancelView(); historyVersion.current += 1; archiveVersion.current += 1; };
  }, [loadConversations, cancelView]);

  const rememberConversation = useCallback((conversation) => {
    for (const [update, archived] of [[setHistory, false], [setArchivedHistory, true]]) {
      update((old) => ({ ...old, items: (Boolean(conversation.archived_at) === archived
        ? mergeById(old.items, [conversation]) : old.items.filter((item) => item.id !== conversation.id))
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at)) }));
    }
  }, []);

  /** Reset the active view/draft without deleting a saved conversation or its sidebar entry. */
  const newChat = useCallback(() => {
    cancelView();
    currentId.current = null;
    setThread(emptyThread());
  }, [cancelView]);

  /** Fetch a selected chat and its newest turns; a view token rejects replies after navigation. */
  const openConversation = useCallback(async (conversation) => {
    cancelView();
    currentId.current = conversation.id;
    const version = view.current;
    const request = controller();
    setThread({ ...emptyThread(), conversation, loading: true });
    try {
      const [details, messages] = await Promise.all([api.getConversation(conversation.id, request.signal), recentMessages(conversation.id, request.signal)]);
      if (version !== view.current || request.signal.aborted) return;
      setThread({ ...emptyThread(), conversation: details, ...messages });
      rememberConversation(details);
    } catch (error) {
      if (version === view.current && !request.signal.aborted) setThread((old) => ({ ...old, loading: false, error: chatError(error) }));
    } finally { controllers.current.delete(request); }
  }, [cancelView, controller, rememberConversation]);

  /** Prepend the previous history page in sequence order; ChatPage restores the scroll offset. */
  const loadEarlier = async () => {
    if (!thread.earlierPage || thread.loading) return;
    const version = view.current;
    const request = controller();
    setThread((old) => ({ ...old, loading: true }));
    try {
      const result = await api.getMessages(currentId.current, thread.earlierPage, request.signal);
      const messages = result.results.map(historyMessage);
      if (version === view.current && !request.signal.aborted) setThread((old) => ({ ...old, messages: ordered(mergeById(messages, old.messages)), earlierPage: thread.earlierPage > 1 ? thread.earlierPage - 1 : null, loading: false, error: '' }));
    } catch (error) {
      if (version === view.current && !request.signal.aborted) setThread((old) => ({ ...old, loading: false, error: chatError(error) }));
    } finally { controllers.current.delete(request); }
  };

  /**
   * Optimistically show a user turn and request a complete answer, creating a saved chat if needed.
   * @param {boolean} retry Retry the failed turn; registered flows first reconcile saved history.
   * @param {string} [suggestedQuestion] Shortcut text; otherwise use the current draft.
   * @returns {Promise<void>} Feedback/answer is published to thread; request failures retain a retry anchor.
   * Guests submit bounded local context, while students submit conversation/turn IDs. A cancelled
   * browser wait cannot roll back a server-accepted request, so stale replies are ignored.
   */
  const send = async (retry = false, suggestedQuestion) => {
    if (busy.current || thread.loading) return;
    // Pass a shortcut directly: setting React draft state then sending in the
    // same click would read the previous draft instead of the selected prompt.
    const question = retry ? thread.failedTurn?.question : suggestedQuestion ?? thread.draft;
    if (typeof question !== 'string') return;
    const validation = questionError(question);
    if (validation) { setThread((old) => ({ ...old, validation })); return; }
    busy.current = true;
    const version = view.current;
    const request = controller();
    const valid = () => version === view.current && !request.signal.aborted;
    const last = thread.messages.at(-1);
    const reuseUnanswered = !retry && last?.role === 'user' && last.content === question;
    const localId = retry ? thread.failedTurn.localId : reuseUnanswered ? last.id : `local-${crypto.randomUUID()}`;
    const baselineSequence = retry ? thread.failedTurn.baselineSequence : reuseUnanswered ? last.sequence - 1 : Math.max(0, ...thread.messages.map((message) => message.sequence));
    let studentMessageId = retry ? thread.failedTurn.studentMessageId : reuseUnanswered && Number.isSafeInteger(last.id) ? last.id : null;
    let conversation = thread.conversation;
    setThread((old) => ({ ...old, pending: true, error: '', validation: '', draft: '', failedTurn: null,
      messages: retry || reuseUnanswered ? old.messages : [...old.messages, { id: localId, sequence: baselineSequence + 1, role: 'user', content: question }],
    }));
    try {
      if (user && !conversation) {
        conversation = await api.createConversation(request.signal);
        if (!valid()) return;
        currentId.current = conversation.id;
        setThread((old) => ({ ...old, conversation }));
        rememberConversation(conversation);
      }
      if (user && retry) {
        // A network timeout does not prove generation failed. Reconcile saved history
        // before a manual retry to avoid paying for, or persisting, an answer twice.
        const latest = await recentMessages(conversation.id, request.signal);
        if (!valid()) return;
        const lastUser = latest.messages.findLast((message) => message.role === 'user');
        if (lastUser?.content === question && lastUser.sequence > baselineSequence) {
          const answered = latest.messages.some((message) => message.role === 'assistant' && message.sequence > lastUser.sequence);
          if (answered) {
            setThread((old) => ({ ...old, ...latest, pending: false, failedTurn: null, error: '' }));
            return;
          }
          studentMessageId = lastUser.id;
        } else if (latest.messages.some((message) => message.sequence > baselineSequence)) {
          throw { status: 409 };
        }
      }
      const body = user
        ? { question, conversation_id: conversation.id, ...(studentMessageId ? { student_message_id: studentMessageId } : {}) }
        : { question, guest_history: guestHistory(thread.messages.filter((message) => message.id !== localId)) };
      const result = await api.answerQuestion(body, request.signal);
      if (!valid()) return;
      if (typeof result.answer !== 'string' || !result.answer.trim() || !['TIER_1', 'TIER_2'].includes(result.tier)
          || (result.tier === 'TIER_1' && (!Array.isArray(result.citations) || !result.citations.length))
          || (result.tier === 'TIER_2' && !answerNotice(result))) throw new Error('Invalid answer contract');
      setThread((old) => ({ ...old, pending: false, failedTurn: null, messages: [
        ...old.messages.map((message) => message.id === localId ? { ...message, id: result.student_message_id ?? localId } : message),
        { id: result.assistant_message_id ?? `local-${crypto.randomUUID()}`, sequence: baselineSequence + 2, role: 'assistant', content: result.answer, tier: result.tier, fallback_reason: result.fallback_reason, notice: result.notice, citations: result.tier === 'TIER_1' ? result.citations : [] },
      ] }));
      if (user) {
        // The backend creates the deterministic title; no additional model request is made.
        try {
          const details = await api.getConversation(conversation.id, request.signal);
          if (valid()) { rememberConversation(details); setThread((old) => ({ ...old, conversation: details })); }
        } catch { /* A title refresh must not discard an already received answer. */ }
      }
    } catch (error) {
      if (valid()) setThread((old) => ({ ...old, pending: false,
        error: chatError(error, 'CurriculumAI couldn’t provide an answer right now. Your question is still here; you can try again.'),
        failedTurn: { question, localId, baselineSequence, studentMessageId: error.studentMessageId ?? studentMessageId },
      }));
    } finally {
      if (version === view.current) busy.current = false;
      controllers.current.delete(request);
    }
  };

  /** Rename server-side, then update sidebar/active details; rejection is handled by the dialog. */
  const rename = async (conversation, title) => {
    const result = await api.renameConversation(conversation.id, title);
    rememberConversation(result);
    if (currentId.current === result.id) setThread((old) => ({ ...old, conversation: result }));
  };
  /** Delete server-side before removing the sidebar row; reset the active thread only if selected. */
  const remove = async (conversation) => {
    await api.deleteConversation(conversation.id);
    // Prevent an older list response from resurrecting a deleted/archived row.
    historyVersion.current += 1;
    archiveVersion.current += 1;
    if (currentId.current === conversation.id) newChat();
    for (const update of [setHistory, setArchivedHistory]) update((old) => ({ ...old, loading: false, items: old.items.filter((item) => item.id !== conversation.id) }));
    loadConversations(1, archivedView);
  };

  /** Commit a non-destructive move before updating both lists; ignore stale in-flight reads. */
  const moveConversation = async (conversation, archived) => {
    if (mutationBusy.current) return;
    mutationBusy.current = true;
    setManagement({ busyId: conversation.id, error: '' });
    try {
      const result = await (archived ? api.archiveConversation : api.restoreConversation)(conversation.id);
      historyVersion.current += 1;
      archiveVersion.current += 1;
      for (const update of [setHistory, setArchivedHistory]) update((old) => ({ ...old, loading: false }));
      rememberConversation(result);
      if (archived && currentId.current === conversation.id) newChat();
      setManagement({ busyId: null, error: '' });
    } catch (error) {
      setManagement({ busyId: null, error: chatError(error, 'We couldn’t move this chat. Please try again.') });
    } finally { mutationBusy.current = false; }
  };

  /** Share archive navigation between desktop and mobile sidebars; load its own paginated scope. */
  const showArchived = (value) => {
    setArchivedView(value);
    setManagement((old) => ({ ...old, error: '' }));
    loadConversations(1, value);
  };

  return { thread, history, archivedHistory, archivedView, management, showArchived,
    archive: (conversation) => moveConversation(conversation, true), restore: (conversation) => moveConversation(conversation, false),
    newChat, openConversation, loadEarlier, send, rename, remove,
    loadConversations, setDraft: (draft) => setThread((old) => ({ ...old, draft, validation: '' })) };
}
