import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { changeAdminPassword } from '../../api/admin';
import { useAuth } from '../../hooks/useAuth';
import useForm from '../../hooks/useForm';
import { passwordErrors } from '../../utils/validation';
import Button from '../../components/common/Button';
import FormField from '../../components/common/FormField';
import Notice from '../../components/common/Notice';

/**
 * Submit current/new/confirmation passwords to the administrator password endpoint.
 * useForm handles local policy/mismatch feedback and duplicate submission; Django enforces the
 * full policy and session rules. Clear all passwords after an attempt. On success refresh identity,
 * publish the shell notice and return to the overview; no email-code flow is used here.
 */
export default function AdminPasswordChangePage({ onNotice }) {
  const [current, setCurrent] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const { refreshIdentity } = useAuth();
  const navigate = useNavigate();
  const form = useForm();
  useEffect(() => { onNotice(''); document.getElementById('admin-current-password')?.focus(); }, [onNotice]);
  const submit = (event) => {
    event.preventDefault();
    form.run(async () => {
      try {
        await changeAdminPassword({ current_password: current, password, password_confirm: confirmation });
        await refreshIdentity().catch(() => {});
        onNotice('Your password has been changed.'); navigate('/admin/account', { replace: true });
      } finally { setCurrent(''); setPassword(''); setConfirmation(''); }
    }, { ...passwordErrors(password, confirmation), ...(!current ? { current_password: 'Enter your current password.' } : {}) });
  };
  return <div className="admin-security-page"><Link className="admin-account-back" to="/admin/account" aria-disabled={form.pending} onClick={(event) => { if (form.pending) event.preventDefault(); }}><ArrowLeft size={16} aria-hidden="true" />Back to My Account</Link>
    <div className="admin-page-heading"><div><p className="admin-eyebrow">ACCOUNT SECURITY</p><h1>Change password</h1><p>Use your current password to choose a strong, different password.</p></div></div>
    <form className="admin-account-form" onSubmit={submit} noValidate aria-busy={form.pending}>
      <FormField name="admin-current-password" label="Current password" type="password" autoComplete="current-password" maxLength={1024} value={current} onChange={(event) => setCurrent(event.target.value)} error={form.fields.current_password} disabled={form.pending} />
      <FormField name="admin-new-password" label="New password" type="password" autoComplete="new-password" maxLength={1024} value={password} onChange={(event) => setPassword(event.target.value)} error={form.fields.password} disabled={form.pending} />
      <FormField name="admin-confirm-password" label="Confirm new password" type="password" autoComplete="new-password" maxLength={1024} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} error={form.fields.password_confirm} disabled={form.pending} />
      <Notice error>{form.error}</Notice><Button type="submit" pending={form.pending}>Change password</Button>
      <p className="admin-security-hint">This browser stays signed in. Other sessions will need your new password. Email verification is not required here.</p>
    </form>
  </div>;
}
