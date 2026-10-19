/** Route by server-verified identity; UI gates supplement Django permissions. */
import { lazy, Suspense, useState } from 'react';
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { homeFor } from '../utils/validation';
import AuthLayout from '../components/layout/AuthLayout';
import AuthCard from '../components/layout/AuthCard';
import LoadingIndicator from '../components/common/LoadingIndicator';
import Notice from '../components/common/Notice';
import Button from '../components/common/Button';
import LoginPage from '../pages/auth/LoginPage';
import RegisterPage from '../pages/auth/RegisterPage';
import VerifyEmailPage from '../pages/auth/VerifyEmailPage';
import ForgotPasswordPage from '../pages/auth/ForgotPasswordPage';
import ResetPasswordPage from '../pages/auth/ResetPasswordPage';
// Load workspace code with the application: a registration tab can outlive a
// deployment, whose new image no longer contains the old deferred chat asset.
// Account data is still fetched only after StudentEntry verifies the session.
import ChatPage from '../pages/chat/ChatPage';
import AccountPage from '../pages/account/AccountPage';
import AccountLayout from '../pages/account/AccountLayout';
import StudentEmailChangePage from '../pages/account/StudentEmailChangePage';
import StudentPasswordChangePage from '../pages/account/StudentPasswordChangePage';
import StudentWorkspace from '../components/chat/StudentWorkspace';
const AdminShell = lazy(() => import('../components/admin/AdminShell'));

function SessionGate() {
  const { status, refreshIdentity } = useAuth();
  if (status === 'checking') return <div className="auth-card"><LoadingIndicator /></div>;
  if (status === 'unavailable') return <AuthCard title="Let’s try that again." description="We need to check your session before continuing."><Notice error>Your session couldn’t be checked. Please make sure the backend is running.</Notice><Button onClick={() => refreshIdentity().catch(() => {})}>Try again</Button></AuthCard>;
  return <Outlet />;
}

function GuestOnly() {
  const { user } = useAuth();
  return user ? <Navigate to={homeFor(user)} replace /> : <Outlet />;
}

function Home() {
  const { user } = useAuth();
  return <Navigate to={user ? homeFor(user) : '/login'} replace />;
}

/** Keep a workspace during rechecks, but disable it until the same owner is verified. */
function StudentEntry() {
  const account = useLocation().pathname.startsWith('/account');
  const { status, user, refreshIdentity } = useAuth();
  const [identity, setIdentity] = useState(null);
  const key = status === 'student' ? `student-${user.id}` : status === 'guest' ? 'guest' : null;
  // Preserve in-memory guest history during routine /me checks, but create a
  // fresh workspace immediately when the verified account/role changes.
  if (key && (identity?.key !== key || identity?.user?.email !== user?.email)) setIdentity({ key, user });
  if (status === 'administrator') return <Navigate to="/admin" replace />;
  if (account && status === 'guest') return <Navigate to="/login" replace />;
  if (!identity) return <main className="chat-session-check" id="main">{status === 'checking' ? <LoadingIndicator /> : <><h1>Let’s try that again.</h1><p>Your session couldn’t be checked.</p><Button onClick={() => refreshIdentity().catch(() => {})}>Try again</Button></>}</main>;
  return <StudentWorkspace key={identity.key} user={identity.user} sessionReady={key === identity.key} sessionStatus={status} />;
}

/** Mount admin state only for the verified account; role changes replace the shell. */
function AdminEntry() {
  const { status, user, refreshIdentity } = useAuth();
  const [identity, setIdentity] = useState(null);
  const key = status === 'administrator' ? `admin-${user.id}` : null;
  if (key && (identity?.key !== key || identity?.user?.email !== user.email)) setIdentity({ key, user });
  if (status === 'student' || status === 'guest') return <Navigate to={status === 'student' ? '/chat' : '/login'} replace />;
  if (!identity) return <main className="chat-session-check">{status === 'checking' ? <LoadingIndicator /> : <><p>Your session couldn’t be checked.</p><Button onClick={() => refreshIdentity().catch(() => {})}>Try again</Button></>}</main>;
  return <Suspense fallback={<LoadingIndicator />}><AdminShell key={identity.key} user={identity.user} sessionReady={key === identity.key} /></Suspense>;
}

export default function AppRoutes() {
  return <Routes>
    <Route element={<StudentEntry />}>
    <Route path="/chat" element={<ChatPage />} />
    <Route path="/account" element={<AccountLayout />}>
      <Route index element={<AccountPage />} />
      <Route path="change-email" element={<StudentEmailChangePage />} />
      <Route path="change-email/*" element={<Navigate to="/account/change-email" replace />} />
      <Route path="change-password" element={<StudentPasswordChangePage />} />
      <Route path="*" element={<Navigate to="/account" replace />} />
    </Route>
    </Route>
    <Route path="/admin/*" element={<AdminEntry />} />
    <Route element={<AuthLayout><Outlet /></AuthLayout>}>
    {/* Recovery stays accessible even if an existing session cannot be checked. */}
    <Route path="/reset-password" element={<ResetPasswordPage />} />
    <Route element={<SessionGate />}>
      <Route path="/" element={<Home />} />
      <Route element={<GuestOnly />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/verify-email" element={<VerifyEmailPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Route>
    </Route>
  </Routes>;
}
