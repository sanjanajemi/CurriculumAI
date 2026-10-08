import { Link, useNavigate } from 'react-router-dom';
import { LogOut } from 'lucide-react';
import * as auth from '../api/auth';
import { useAuth } from '../hooks/useAuth';
import { useRegistration } from '../hooks/useRegistration';
import useForm from '../hooks/useForm';
import AuthCard from '../components/layout/AuthCard';
import Button from '../components/common/Button';
import Notice from '../components/common/Notice';

/** Deliberately neutral phase boundary; no student chat or administrator functionality is built here. */
export default function PlaceholderPage({ administrator = false }) {
  const { status, user, refreshIdentity } = useAuth();
  const { clear } = useRegistration();
  const form = useForm();
  const navigate = useNavigate();
  const logout = () => form.run(async () => {
    await auth.logout();
    clear();
    await refreshIdentity();
    navigate('/login', { replace: true });
  });
  return <AuthCard title={administrator ? 'Administrator access.' : status === 'student' ? 'You’re signed in.' : 'You’re exploring as a guest.'} description={administrator ? 'The administrator interface will be available in a later phase.' : 'The student chat interface will be available in the next phase.'}>
    <Notice error>{form.error}</Notice>
    {user ? <><p className="email-summary">{user.email}</p><Button type="button" variant="secondary" pending={form.pending} onClick={logout}>Sign out <LogOut size={16} aria-hidden="true" /></Button></> : <Link className="button button-primary" to="/login">Back to sign in</Link>}
  </AuthCard>;
}
