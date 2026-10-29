import { useCallback, useEffect, useState } from 'react';
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { LayoutDashboard, LibraryBig, Users, Settings2, SlidersHorizontal, LogOut, Menu, ChevronRight } from 'lucide-react';
import CurriculumAILogo from '../branding/CurriculumAILogo';
import Dialog from '../common/Dialog';
import LoadingIndicator from '../common/LoadingIndicator';
import Button from '../common/Button';
import UploadPanel from './UploadPanel';
import SourceDetails from './SourceDetails';
import AdminOverviewPage from '../../pages/admin/AdminOverviewPage';
import KnowledgeSourcesPage from '../../pages/admin/KnowledgeSourcesPage';
import AdminUsersPage from '../../pages/admin/AdminUsersPage';
import AdminAccountPage from '../../pages/admin/AdminAccountPage';
import AdminEmailChangePage from '../../pages/admin/AdminEmailChangePage';
import AdminPasswordChangePage from '../../pages/admin/AdminPasswordChangePage';
import AdminModelConfigurationPage from '../../pages/admin/AdminModelConfigurationPage';
import useAdminPage from '../../hooks/useAdminPage';
import useUploadQueue from '../../hooks/useUploadQueue';
import { useAuth } from '../../hooks/useAuth';
import { logout } from '../../api/auth';
import { listSources, sourceAction } from '../../api/knowledge';
import { listUsers } from '../../api/admin';
import { adminError, needsSourceRefresh, sourceName } from '../../utils/admin';

const navigation = [['/admin', 'Overview', LayoutDashboard], ['/admin/sources', 'Knowledge Sources', LibraryBig], ['/admin/users', 'Users', Users], ['/admin/ai-model', 'AI Model Configuration', SlidersHorizontal], ['/admin/account', 'My Account', Settings2]];
/** Share the same active-route links between desktop navigation and the dismissible mobile drawer. */
function AdminNavigation({ onNavigate }) {
  return <nav aria-label="Administrator navigation">{navigation.map(([path, label, Icon]) => <NavLink key={path} to={path} end={path === '/admin'} onClick={onNavigate}><Icon size={19} aria-hidden="true" /><span>{label}</span></NavLink>)}</nav>;
}

/**
 * Own operational state for one verified administrator: paginated source/user resources,
 * sequential upload selection, source details/deletion dialogs and mutation feedback.
 * Route/session flags enable reads; successful submissions invalidate lists/details. The upload
 * hook stays above the dialog so closing it retains pending files. Session rechecks hide/inert
 * the shell, while the owner's route key clears state on identity replacement. No chat is loaded.
 */
export default function AdminShell({ user, sessionReady }) {
  const { refreshIdentity } = useAuth(); const location = useLocation(); const navigate = useNavigate();
  const overview = location.pathname === '/admin'; const sourceRoute = location.pathname === '/admin/sources';
  const [drawer, setDrawer] = useState(false); const [upload, setUpload] = useState(false); const [detail, setDetail] = useState(null); const [deleting, setDeleting] = useState(null);
  const [notice, setNotice] = useState(''); const [error, setError] = useState(''); const [busyId, setBusyId] = useState(null); const [signingOut, setSigningOut] = useState(false); const [revision, setRevision] = useState(0);
  const sources = useAdminPage(listSources, sessionReady && (overview || sourceRoute), needsSourceRefresh);
  const users = useAdminPage(listUsers, sessionReady && (overview || location.pathname === '/admin/users'));
  const { refresh: refreshSources, setPage: setSourcePage } = sources;
  const submitted = useCallback(() => { refreshSources(); setRevision((value) => value + 1); }, [refreshSources]);
  const uploadsComplete = useCallback(() => {
    submitted(); setUpload(false); setNotice('All selected files submitted. Backend processing is queued.');
  }, [submitted]);
  const queue = useUploadQueue(sessionReady && !signingOut, submitted, uploadsComplete);
  useEffect(() => { if (overview) setSourcePage(1); }, [overview, setSourcePage]);
  /** Submit retry/delete/undo to Django, serialize UI actions and refresh lists/details even on rejection. */
  const act = async (source, action) => {
    if (busyId || !sessionReady) return;
    setBusyId(source.id); setNotice(''); setError('');
    try {
      await sourceAction(source.id, action);
      setNotice(action === 'delete' ? 'Source scheduled for deletion. Undo is available during the server’s two-minute grace period.' : action === 'undo-delete' ? 'Deletion cancelled. The source’s previous state has been restored.' : 'Retry accepted. The full processing pipeline is queued.');
      setDeleting(null);
    } catch (failure) { setError(adminError(failure)); }
    finally { setBusyId(null); sources.refresh(); setRevision((value) => value + 1); }
  };
  /** Confirm backend logout and identity refresh before navigation; keep a safe error if unconfirmed. */
  const signOut = async () => {
    setSigningOut(true); setError('');
    try { await logout(); await refreshIdentity(); navigate('/login', { replace: true }); }
    catch (failure) { setError(adminError(failure, 'Sign out wasn’t confirmed. Please try again.')); }
    finally { setSigningOut(false); }
  };
  const actions = { onDetails: setDetail, onDelete: (source) => { setDetail(null); setDeleting(source); }, onRetry: (source) => act(source, 'retry'), onUndo: (source) => act(source, 'undo-delete'), busyId };
  // Keep verification steps and in-memory files while /me revalidates; hide/inert private UI.
  // The route keys this shell by verified account, so a role change clears it.
  return <>{!sessionReady && <main className="chat-session-check"><LoadingIndicator /><p>Checking your administrator session.</p><Button onClick={() => refreshIdentity().catch(() => {})}>Check session</Button></main>}<div className="admin-shell" style={!sessionReady ? { display: 'none' } : undefined} inert={!sessionReady}><a className="skip-link" href="#admin-main">Skip to content</a><aside className="admin-sidebar"><NavLink to="/admin" aria-label="CurriculumAI administration" className="admin-brand"><CurriculumAILogo dark size={40} /></NavLink><p className="admin-sidebar-label">WORKSPACE</p><AdminNavigation /><div className="admin-sidebar-bottom"><span className="admin-avatar" aria-hidden="true">{user.email[0].toUpperCase()}</span><div><strong>Administrator</strong><span title={user.email}>{user.email}</span></div><button className="icon-button" aria-label="Sign out" onClick={signOut} disabled={signingOut}><LogOut size={19} /></button></div></aside>
    <div className="admin-workspace"><header className="admin-topbar"><button className="icon-button admin-menu" aria-label="Open administrator navigation" onClick={() => setDrawer(true)}><Menu size={23} /></button><span>Workspace<ChevronRight size={14} aria-hidden="true" /><strong>{navigation.find(([path]) => path === location.pathname || (path === '/admin/account' && location.pathname.startsWith(path + '/')))?.[1] ?? 'Administration'}</strong></span><span className="admin-topbar-role">Administrator</span></header>
      <main id="admin-main" tabIndex={-1} className="admin-main">{notice && <div className="admin-feedback" role="status">{notice}<button className="admin-text-button" aria-label="Dismiss notification" onClick={() => setNotice('')}>Dismiss</button></div>}{error && <div className="admin-feedback error" role="alert">{error}<button className="admin-text-button" onClick={() => refreshIdentity().catch(() => {})}>Check session</button></div>}
        {queue.pending > 0 && !upload && <button className="admin-queue-banner" onClick={() => setUpload(true)}>{queue.pending} file{queue.pending === 1 ? '' : 's'} selected, waiting or uploading · View submission queue</button>}
        <Routes><Route index element={<AdminOverviewPage sources={sources} users={users} actions={actions} onUpload={() => setUpload(true)} />} /><Route path="sources" element={<KnowledgeSourcesPage sources={sources} actions={actions} onUpload={() => setUpload(true)} />} /><Route path="users" element={<AdminUsersPage users={users} />} /><Route path="ai-model" element={<AdminModelConfigurationPage />} /><Route path="account" element={<AdminAccountPage />} /><Route path="account/change-email" element={<AdminEmailChangePage onNotice={setNotice} />} /><Route path="account/change-email/*" element={<Navigate to="/admin/account/change-email" replace />} /><Route path="account/change-password" element={<AdminPasswordChangePage onNotice={setNotice} />} /><Route path="*" element={<Navigate to="/admin" replace />} /></Routes>
      </main><footer className="admin-footer">CurriculumAI</footer></div>
    {drawer && <Dialog title="Administration" className="admin-navigation-dialog" onClose={() => setDrawer(false)}><AdminNavigation onNavigate={() => setDrawer(false)} /><div className="admin-drawer-account"><p>{user.email}</p><button className="admin-button" onClick={signOut} disabled={signingOut}><LogOut size={17} aria-hidden="true" />Sign out</button></div></Dialog>}
    {detail && <SourceDetails initial={detail} onClose={() => setDetail(null)} revision={revision} {...actions} />}
    {deleting && <Dialog title="Schedule source deletion?" onClose={() => setDeleting(null)} busy={busyId === deleting.id}><p className="admin-delete-title">{sourceName(deleting)}</p><p>The source will immediately stop contributing to new answers. You have two minutes to undo before permanent deletion.</p><p>Historical conversations and citation snapshots remain.</p>{error && <p className="admin-feedback error" role="alert">{error}</p>}<div className="admin-dialog-actions"><button className="admin-button quiet" disabled={!!busyId} onClick={() => setDeleting(null)}>Keep source</button><button className="admin-button danger" disabled={!!busyId} onClick={() => act(deleting, 'delete')}>{busyId ? 'Scheduling…' : 'Schedule deletion'}</button></div></Dialog>}
  </div>
    {/* Keep the picker attached while focus-triggered /me checks hide private UI.
        A changed account still unmounts this keyed shell and discards its files. */}
    {upload && <UploadPanel queue={queue} onClose={() => setUpload(false)} onSubmitted={submitted} suspended={!sessionReady} />}
  </>;
}
