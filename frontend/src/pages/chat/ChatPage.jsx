/** Student/guest presentation over the existing RAG service; no retrieval or AI logic lives here. */
import { useLayoutEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Menu, PanelLeftClose, ShieldCheck } from 'lucide-react';
import { logout } from '../../api/auth';
import { useAuth } from '../../hooks/useAuth';
import useChat from '../../hooks/useChat';
import { chatError } from '../../utils/chat';
import CurriculumAIIcon from '../../components/branding/CurriculumAIIcon';
import ChatSidebar from '../../components/chat/ChatSidebar';
import MessageList from '../../components/chat/MessageList';
import ChatComposer from '../../components/chat/ChatComposer';
import ConversationDialog from '../../components/chat/ConversationDialog';
import DeleteAccountDialog from '../../components/account/DeleteAccountDialog';
import Dialog from '../../components/common/Dialog';
import LoadingIndicator from '../../components/common/LoadingIndicator';

export default function ChatPage({ user, sessionReady, sessionStatus }) {
  const { refreshIdentity } = useAuth();
  const navigate = useNavigate();
  const chat = useChat(user);
  const { thread } = chat;
  const [drawer, setDrawer] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [manage, setManage] = useState(null);
  const [accountDelete, setAccountDelete] = useState(false);
  const [accountBusy, setAccountBusy] = useState(false);
  const [accountError, setAccountError] = useState('');
  const scroll = useRef(null);
  const lastId = thread.messages.at(-1)?.id;
  useLayoutEffect(() => {
    if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [lastId, thread.pending, sessionReady]);

  const leaveAccount = async () => {
    // Unmount private workspace memory before the next public screen is rendered.
    chat.newChat();
    navigate('/login', { replace: true });
    await refreshIdentity().catch(() => {});
  };
  const signOut = async () => {
    if (accountBusy) return;
    setAccountBusy(true); setAccountError('');
    try { await logout(); await leaveAccount(); }
    catch (error) { setAccountError(chatError(error, 'We couldn’t sign you out. Please try again.')); setAccountBusy(false); }
  };
  const sidebarProps = { user, chat, onNavigate: () => setDrawer(false), onManage: (action, conversation) => { setDrawer(false); setManage({ action, conversation }); },
    onAccountDelete: () => { setDrawer(false); setAccountDelete(true); }, onLogout: signOut, accountBusy };

  // Focus revalidation hides private content but keeps this component mounted.
  // The route changes its key when identity changes, discarding the previous owner's memory.
  if (!sessionReady) return <main className="chat-session-check" id="main">{sessionStatus === 'checking'
    ? <LoadingIndicator /> : <><h1>Let’s try that again.</h1><p>Your session couldn’t be checked. Please make sure the backend is running.</p><button className="button button-primary" onClick={() => refreshIdentity().catch(() => {})}>Try again</button></>}</main>;

  return <div className={`chat-shell ${collapsed ? 'sidebar-collapsed' : ''}`}>
    <a className="skip-link" href="#main">Skip to conversation</a>
    <aside className="chat-sidebar" aria-label="Your workspace"><ChatSidebar {...sidebarProps} /></aside>
    <main className="chat-main" id="main">
      <header className="chat-header"><button className="icon-button sidebar-toggle" aria-label={collapsed ? 'Show sidebar' : 'Hide sidebar'} onClick={() => setCollapsed(!collapsed)}>{collapsed ? <Menu size={21} /> : <PanelLeftClose size={20} />}</button>
        <button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setDrawer(true)}><Menu size={22} /></button>
        <div className="chat-header-title"><p>COMPUTER PROGRAMMING / SCALA</p><h1>{thread.conversation?.title || 'Your learning space'}</h1></div>
        <div className="workspace-mode">{user ? <><ShieldCheck size={15} /> Private workspace</> : <><span className="guest-dot" /> Guest workspace</>}</div>
      </header>
      <div className="chat-scroll" ref={scroll}>
        <div className="conversation-content">
          {accountError && <p className="chat-error" role="alert">{accountError}</p>}
          {thread.earlierPage && <button className="load-earlier" disabled={thread.loading} onClick={async () => {
            const previousHeight = scroll.current?.scrollHeight ?? 0;
            const previousTop = scroll.current?.scrollTop ?? 0;
            await chat.loadEarlier();
            requestAnimationFrame(() => { if (scroll.current) scroll.current.scrollTop = previousTop + scroll.current.scrollHeight - previousHeight; });
          }}>Load earlier messages</button>}
          {thread.loading && <LoadingIndicator />}
          {!thread.messages.length && !thread.loading && !thread.error && <section className="chat-empty"><div className="empty-emblem"><CurriculumAIIcon size={68} /></div><p className="empty-eyebrow">A SPACE TO UNDERSTAND</p><h2>Ask about your<br />programming course.</h2><p>Explore concepts, work through questions,<br className="desktop-break" /> and connect the ideas in your course materials.</p><div className="empty-course"><span /> Computer Programming · Scala</div></section>}
          <MessageList messages={thread.messages} pending={thread.pending} />
          {thread.error && <div className="chat-error" role="alert"><p>{thread.error}</p>{thread.failedTurn
            ? <button className="text-button" onClick={() => chat.send(true)} disabled={thread.pending}>Try answering again</button>
            : thread.conversation && <button className="text-button" onClick={() => chat.openConversation(thread.conversation)}>Reload chat</button>}</div>}
        </div>
      </div>
      <div className="composer-dock">
        {!user && <p className="guest-chat-note">Just exploring? You’re welcome here. <Link to="/login">Sign in</Link> or <Link to="/register">create an account</Link> to save your chats.</p>}
        <ChatComposer value={thread.draft} onChange={chat.setDraft} onSend={() => chat.send()} pending={thread.pending} disabled={thread.loading || accountBusy} error={thread.validation} guest={!user} />
        <p className="chat-footnote">CurriculumAI can make mistakes. Check important details against your course materials.</p>
      </div>
      <div className="sr-only" role="status" aria-live="polite">{lastId && thread.messages.at(-1)?.role === 'assistant' ? 'CurriculumAI’s answer is ready.' : ''}</div>
    </main>
    {drawer && <Dialog title="Your workspace" className="navigation-drawer" onClose={() => setDrawer(false)}><ChatSidebar {...sidebarProps} /></Dialog>}
    {manage && <ConversationDialog {...manage} onClose={() => setManage(null)} onRename={chat.rename} onDelete={chat.remove} />}
    {accountDelete && user && <DeleteAccountDialog onClose={() => setAccountDelete(false)} onDeleted={leaveAccount} />}
  </div>;
}
