import { useEffect, useRef, useState } from 'react';
import { Link, NavLink } from 'react-router-dom';
import { Archive, ArchiveRestore, ArrowLeft, LogOut, MessageSquare, MoreHorizontal, Pencil, Plus, Trash2, UserRound } from 'lucide-react';
import CurriculumAILogo from '../branding/CurriculumAILogo';

/**
 * Render useChat's paginated saved-chat list and management callbacks for a registered user.
 * Active and archived lists share navigation; archived rows offer restore/confirmed deletion.
 * Guests receive sign-in links instead of saved history. Opening an active row starts the shared
 * chat read before navigating; rename/delete dialogs and logout are owned by the workspace.
 * Titles come from Django, and the account route does not mark a chat row as selected.
 */
export default function ChatSidebar({ user, chat, onNavigate, onManage, onLogout, accountBusy, accountView = false }) {
  const { thread, archivedView, management } = chat;
  const history = archivedView ? chat.archivedHistory : chat.history;
  const [openActions, setOpenActions] = useState(null);
  const actionsRef = useRef(null);
  useEffect(() => {
    if (openActions === null) return;
    // Keep action clicks inside the disclosure intact; only outside pointers dismiss it.
    const dismissOutside = (event) => {
      if (!actionsRef.current?.contains(event.target)) setOpenActions(null);
    };
    const dismissEscape = (event) => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      event.stopPropagation();
      actionsRef.current?.querySelector('summary')?.focus();
      setOpenActions(null);
    };
    document.addEventListener('pointerdown', dismissOutside, true);
    document.addEventListener('keydown', dismissEscape, true);
    return () => {
      document.removeEventListener('pointerdown', dismissOutside, true);
      document.removeEventListener('keydown', dismissEscape, true);
    };
  }, [openActions]);
  const choose = (conversation) => { chat.openConversation(conversation); onNavigate('/chat'); };
  return <div className="chat-sidebar-content">
    <div className="sidebar-brand"><CurriculumAILogo dark size={39} /><span className="sidebar-caption">Computer Programming · Scala</span></div>
    <button className="new-chat" onClick={() => { chat.newChat(); if (archivedView) chat.showArchived(false); onNavigate('/chat'); }}><Plus size={18} /> New chat</button>
    <div className="history-heading"><span>{user ? archivedView ? 'ARCHIVED CHATS' : 'YOUR CHATS' : 'YOUR WORKSPACE'}</span>{user && <button className="archive-history-toggle" aria-pressed={archivedView} onClick={() => { setOpenActions(null); chat.showArchived(!archivedView); }}>
      {archivedView ? <ArrowLeft size={13} aria-hidden="true" /> : <Archive size={13} aria-hidden="true" />}{archivedView ? 'Your chats' : 'Archived'}
    </button>}</div>
    <nav className="chat-history" aria-label={archivedView ? 'Archived conversations' : 'Conversation history'}>
      {user ? <>
        {management.error && <p className="sidebar-error" role="alert">{management.error}</p>}
        {!history.items.length && !history.loading && !history.error && <p className="sidebar-empty">{archivedView ? 'No archived chats yet.' : 'Your conversations will appear here.'}</p>}
        <ul>{history.items.map((conversation) => <li key={conversation.id} className={`conversation-row ${!accountView && thread.conversation?.id === conversation.id ? 'selected' : ''}`}>
          {archivedView ? <div className="conversation-select archived-conversation-title" title={conversation.title}><Archive size={16} aria-hidden="true" /><span>{conversation.title}<small>Archived {new Date(conversation.archived_at).toLocaleDateString()}</small></span></div> : <button className="conversation-select" onClick={() => choose(conversation)} aria-current={!accountView && thread.conversation?.id === conversation.id ? 'page' : undefined} title={conversation.title}>
            <MessageSquare size={16} /><span>{conversation.title}</span>
          </button>}
          <details className="conversation-actions" open={openActions === conversation.id} ref={openActions === conversation.id ? actionsRef : null}><summary aria-label={`Actions for ${conversation.title}`} onClick={(event) => {
            event.preventDefault();
            setOpenActions((current) => current === conversation.id ? null : conversation.id);
          }}><MoreHorizontal size={18} /></summary>
            <div className="conversation-popover">{(archivedView ? ['restore', 'delete'] : ['rename', 'archive', 'delete']).map((action) => <button key={action} disabled={management.busyId !== null} onClick={(event) => {
              const disclosure = event.currentTarget.closest('details');
              setOpenActions(null);
              disclosure.querySelector('summary').focus();
              if (action === 'archive') chat.archive(conversation);
              else if (action === 'restore') chat.restore(conversation);
              else onManage(action, conversation);
            }}>{action === 'rename' ? <Pencil size={15} /> : action === 'archive' ? <Archive size={15} /> : action === 'restore' ? <ArchiveRestore size={15} /> : <Trash2 size={15} />}{action[0].toUpperCase() + action.slice(1)}</button>)}</div>
          </details>
        </li>)}</ul>
        {management.busyId && <p className="sidebar-status" role="status">Moving chat…</p>}
        {history.error && <div className="sidebar-error" role="alert"><p>{history.error}</p><button onClick={() => chat.loadConversations(1, archivedView)}>Try again</button></div>}
        {history.loading && <p className="sidebar-status" role="status">Loading chats…</p>}
        {history.next && !history.loading && <button className="sidebar-load" onClick={() => chat.loadConversations(history.next, archivedView)}>Load more chats</button>}
      </> : <div className="guest-sidebar-note"><MessageSquare size={22} /><p>A space for your<br />programming questions.</p><span>Guest chats are not saved.</span></div>}
    </nav>
    <div className="sidebar-account">{user ? <>
      <NavLink className="your-account-link" to="/account" onClick={() => onNavigate()}><span className="account-avatar"><UserRound size={19} /></span><span className="account-label"><strong>My Account</strong><small>{user.email}</small></span></NavLink>
      <button className="sign-out" onClick={onLogout} disabled={accountBusy}><LogOut size={16} /> {accountBusy ? 'Please wait…' : 'Sign out'}</button>
    </> : <><p>Keep your conversations.</p><Link className="sidebar-sign-in" to="/login">Sign in</Link><span className="sidebar-register">New here? <Link to="/register">Create an account</Link></span></>}</div>
  </div>;
}
