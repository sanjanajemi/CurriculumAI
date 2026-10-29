import { useLayoutEffect, useRef } from 'react';
import { Link, useOutletContext } from 'react-router-dom';
import { Menu, PanelLeftClose, ShieldCheck } from 'lucide-react';
import CurriculumAIIcon from '../../components/branding/CurriculumAIIcon';
import MessageList from '../../components/chat/MessageList';
import ChatComposer from '../../components/chat/ChatComposer';
import ChatSuggestions from '../../components/chat/ChatSuggestions';
import LoadingIndicator from '../../components/common/LoadingIndicator';

/**
 * Present the guest/student chat using StudentWorkspace's outlet state and useChat actions.
 * Render history, answer tiers/citations, pending feedback and explicit retry controls;
 * guests keep local turns while registered students reopen backend-owned conversations.
 * Follow new turns to the bottom, but preserve the reading position when older messages
 * are prepended. Session/loading flags disable input; retrieval and encryption stay in Django.
 */
export default function ChatPage() {
  const { user, sessionReady, chat, accountBusy, accountError, collapsed, toggleSidebar, openNavigation } = useOutletContext();
  const { thread } = chat;
  const scroll = useRef(null);
  const lastId = thread.messages.at(-1)?.id;
  const welcome = !thread.messages.length && !thread.loading && !thread.error;
  useLayoutEffect(() => {
    // Keep the complete welcome emblem visible; only conversations follow the latest turn.
    if (scroll.current) scroll.current.scrollTop = lastId ? scroll.current.scrollHeight : 0;
  }, [lastId, thread.pending, sessionReady]);

  const title = thread.conversation?.title || 'Your learning space';
  const workspaceLabel = user ? 'Private workspace' : 'Guest workspace';
  return <main className="chat-main" id="main">
      <header className="chat-header"><button className="icon-button sidebar-toggle" aria-label={collapsed ? 'Show sidebar' : 'Hide sidebar'} onClick={toggleSidebar}>{collapsed ? <Menu size={21} /> : <PanelLeftClose size={20} />}</button>
        <button className="icon-button mobile-menu" aria-label="Open navigation" onClick={openNavigation}><Menu size={22} /></button>
        <div className="chat-header-title"><h1 title={title}>{title}</h1><p>Computer Programming · Scala</p></div>
        <div className="workspace-mode" role="group" aria-label={workspaceLabel}>{user ? <ShieldCheck size={16} aria-hidden="true" /> : <span className="guest-dot" aria-hidden="true" />}<span className="workspace-mode-label" aria-hidden="true">{workspaceLabel}</span></div>
      </header>
      <div className={`chat-scroll ${welcome ? 'chat-scroll-empty' : ''}`} ref={scroll}>
        <div className="conversation-content">
          {accountError && <p className="chat-error" role="alert">{accountError}</p>}
          {thread.earlierPage && <button className="load-earlier" disabled={thread.loading} onClick={async () => {
            // Added history grows above the viewport; compensate by that height to keep the same text in view.
            const previousHeight = scroll.current?.scrollHeight ?? 0;
            const previousTop = scroll.current?.scrollTop ?? 0;
            await chat.loadEarlier();
            requestAnimationFrame(() => { if (scroll.current) scroll.current.scrollTop = previousTop + scroll.current.scrollHeight - previousHeight; });
          }}>Load earlier messages</button>}
          {thread.loading && <LoadingIndicator />}
          {welcome && <section className="chat-empty"><div className="empty-emblem"><CurriculumAIIcon size={68} /></div><p className="empty-eyebrow">A SPACE TO UNDERSTAND</p><h2>Ask about your<br />programming course.</h2><p>Explore concepts, work through questions,<br className="desktop-break" /> and connect the ideas in your course materials.</p><div className="empty-course"><span /> Computer Programming · Scala</div></section>}
          <MessageList messages={thread.messages} pending={thread.pending} />
          {thread.error && <div className="chat-error" role="alert"><p>{thread.error}</p>{thread.failedTurn
            ? <button className="text-button" onClick={() => chat.send(true)} disabled={thread.pending}>Try answering again</button>
            : thread.conversation && <button className="text-button" onClick={() => chat.openConversation(thread.conversation)}>Reload chat</button>}</div>}
        </div>
      </div>
      <div className="composer-dock">
        {!user && welcome && <p className="guest-chat-note">Just exploring? You’re welcome here. <Link to="/login">Sign in</Link> or <Link to="/register">create an account</Link> to save your chats.</p>}
        {welcome && !thread.pending && <ChatSuggestions onSend={(question) => chat.send(false, question)} disabled={accountBusy} />}
        <ChatComposer value={thread.draft} onChange={chat.setDraft} onSend={() => chat.send()} pending={thread.pending} disabled={thread.loading || accountBusy} error={thread.validation} guest={!user} />
        <p className="chat-footnote">CurriculumAI can make mistakes. Check important details against your course materials.</p>
      </div>
      <div className="sr-only" role="status" aria-live="polite">{lastId && thread.messages.at(-1)?.role === 'assistant' ? 'CurriculumAI’s answer is ready.' : ''}</div>
    </main>;
}
