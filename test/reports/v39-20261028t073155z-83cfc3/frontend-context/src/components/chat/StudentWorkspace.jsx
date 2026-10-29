import { useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { logout } from '../../api/auth';
import { useAuth } from '../../hooks/useAuth';
import useChat from '../../hooks/useChat';
import { chatError } from '../../utils/chat';
import { accountError } from '../../utils/account';
import ChatSidebar from './ChatSidebar';
import ConversationDialog from './ConversationDialog';
import Dialog from '../common/Dialog';
import LoadingIndicator from '../common/LoadingIndicator';

/**
 * Own one useChat instance, sidebar/dialog state and logout feedback across chat/account routes.
 * StudentEntry supplies the verified user (null for guests) and keys this frame by owner.
 * Session rechecks hide/inert its contents without discarding drafts or verification inputs;
 * outlet context shares the chat actions and navigation controls with child screens.
 */
export default function StudentWorkspace({ user, sessionReady, sessionStatus }) {
  const { refreshIdentity } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const accountView = pathname.startsWith('/account');
  const chat = useChat(user);
  const [drawer, setDrawer] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [manage, setManage] = useState(null);
  const [accountBusy, setAccountBusy] = useState(false);
  const [accountErrorMessage, setAccountErrorMessage] = useState('');
  // Account settings always retain desktop navigation; chat keeps its collapse preference.
  const sidebarCollapsed = collapsed && !accountView;

  /** Clear the visible thread before leaving chat; refresh identity without replaying logout. */
  const leaveAccount = async () => {
    // Discard private workspace memory before rendering the public login screen.
    chat.newChat();
    navigate('/login', { replace: true });
    await refreshIdentity().catch(() => {});
  };
  /** Submit logout once, preserving each workspace's refresh sequence and safe failure feedback. */
  const signOut = async () => {
    if (accountBusy) return;
    setAccountBusy(true); setAccountErrorMessage('');
    try {
      await logout();
      if (accountView) {
        // Preserve the account screen's existing identity-refresh/logout sequence.
        await refreshIdentity();
        navigate('/login', { replace: true });
      } else await leaveAccount();
    } catch (error) {
      setAccountErrorMessage(accountView ? accountError(error) : chatError(error, 'We couldn’t sign you out. Please try again.'));
      setAccountBusy(false);
    }
  };
  const sidebarProps = { user, chat, accountView,
    onNavigate: (path) => { setDrawer(false); if (path) navigate(path); },
    onManage: (action, conversation) => { setDrawer(false); setManage({ action, conversation }); },
    onLogout: signOut, accountBusy };

  return <>
    {!sessionReady && <main className="chat-session-check" id="workspace-session-check">{sessionStatus === 'checking'
      ? <LoadingIndicator /> : <><h1>Let’s try that again.</h1><p>Your session couldn’t be checked. Please make sure the backend is running.</p><button className="button button-primary" onClick={() => refreshIdentity().catch(() => {})}>Try again</button></>}</main>}
    {/* Hide and inert private screens during revalidation without losing verification input.
        StudentEntry replaces this keyed frame whenever the verified owner/role changes. */}
    <div className={`chat-shell ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`} style={!sessionReady ? { display: 'none' } : undefined} inert={!sessionReady}>
      <a className="skip-link" href="#main">{accountView ? 'Skip to account settings' : 'Skip to conversation'}</a>
      <aside className="chat-sidebar" aria-label="Your workspace"><ChatSidebar {...sidebarProps} /></aside>
      <Outlet context={{ user, chat, sessionReady, accountBusy, accountError: accountErrorMessage,
        collapsed: sidebarCollapsed, toggleSidebar: () => setCollapsed(!collapsed), openNavigation: () => setDrawer(true) }} />
      {drawer && <Dialog title="Your workspace" className="navigation-drawer" onClose={() => setDrawer(false)} suspended={!sessionReady}><ChatSidebar {...sidebarProps} /></Dialog>}
      {manage && sessionReady && <ConversationDialog {...manage} onClose={() => setManage(null)} onRename={chat.rename} onDelete={chat.remove} />}
    </div>
  </>;
}
