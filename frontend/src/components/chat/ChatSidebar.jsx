import { Link } from 'react-router-dom';
import { ChevronDown, LogOut, MessageSquare, MoreHorizontal, Pencil, Plus, Trash2, UserRound } from 'lucide-react';
import CurriculumAILogo from '../branding/CurriculumAILogo';

/** A private conversation list: titles are supplied by Django, never generated in the browser. */
export default function ChatSidebar({ user, chat, onNavigate, onManage, onAccountDelete, onLogout, accountBusy }) {
  const { history, thread } = chat;
  const choose = (conversation) => { chat.openConversation(conversation); onNavigate(); };
  return <div className="chat-sidebar-content">
    <div className="sidebar-brand"><CurriculumAILogo dark size={39} /><span className="sidebar-caption">Computer Programming · Scala</span></div>
    <button className="new-chat" onClick={() => { chat.newChat(); onNavigate(); }}><Plus size={18} /> New chat</button>
    <div className="history-heading">{user ? 'YOUR CHATS' : 'YOUR WORKSPACE'}</div>
    <nav className="chat-history" aria-label="Conversation history">
      {user ? <>
        {!history.items.length && !history.loading && !history.error && <p className="sidebar-empty">Your conversations will appear here.</p>}
        <ul>{history.items.map((conversation) => <li key={conversation.id} className={`conversation-row ${thread.conversation?.id === conversation.id ? 'selected' : ''}`}>
          <button className="conversation-select" onClick={() => choose(conversation)} aria-current={thread.conversation?.id === conversation.id ? 'page' : undefined} title={conversation.title}>
            <MessageSquare size={16} /><span>{conversation.title}</span>
          </button>
          <details className="conversation-actions"><summary aria-label={`Actions for ${conversation.title}`}><MoreHorizontal size={18} /></summary>
            <div className="conversation-popover">{['rename', 'delete'].map((action) => <button key={action} onClick={(event) => {
              const disclosure = event.currentTarget.closest('details');
              disclosure.open = false;
              disclosure.querySelector('summary').focus();
              onManage(action, conversation);
            }}>{action === 'rename' ? <Pencil size={15} /> : <Trash2 size={15} />}{action === 'rename' ? 'Rename' : 'Delete'}</button>)}</div>
          </details>
        </li>)}</ul>
        {history.error && <div className="sidebar-error" role="alert"><p>{history.error}</p><button onClick={() => chat.loadConversations()}>Try again</button></div>}
        {history.loading && <p className="sidebar-status" role="status">Loading chats…</p>}
        {history.next && !history.loading && <button className="sidebar-load" onClick={() => chat.loadConversations(history.next)}>Load more chats</button>}
      </> : <div className="guest-sidebar-note"><MessageSquare size={22} /><p>A space for your<br />programming questions.</p><span>Guest chats are not saved.</span></div>}
    </nav>
    <div className="sidebar-account">{user ? <>
      <details className="account-disclosure"><summary><span className="account-avatar"><UserRound size={19} /></span><span className="account-label"><strong>Student account</strong><small>{user.email}</small></span><ChevronDown size={16} /></summary>
        <div className="account-options"><p>History is saved to your account.</p><button onClick={onAccountDelete} disabled={accountBusy}><Trash2 size={16} /> Delete my account</button></div>
      </details>
      <button className="sign-out" onClick={onLogout} disabled={accountBusy}><LogOut size={16} /> {accountBusy ? 'Please wait…' : 'Sign out'}</button>
    </> : <><p>Keep your conversations.</p><Link className="sidebar-sign-in" to="/login">Sign in</Link><span className="sidebar-register">New here? <Link to="/register">Create an account</Link></span></>}</div>
  </div>;
}
