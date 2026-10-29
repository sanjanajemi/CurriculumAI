import { useEffect, useState } from 'react';
import { Link, useNavigate, useOutletContext } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { changePassword } from '../../api/account';
import { useAuth } from '../../hooks/useAuth';
import useForm from '../../hooks/useForm';
import { passwordErrors } from '../../utils/validation';
import Button from '../../components/common/Button';
import FormField from '../../components/common/FormField';
import Notice from '../../components/common/Notice';

/**
 * Change the owner's password using current-password proof and matching new-password inputs.
 * Consume AccountLayout state, hide the form during pending deletion, and use useForm for local
 * feedback/submission locking. Apply the returned account, recheck identity and navigate on success;
 * clear password inputs after an API attempt. Django owns policy/session invalidation, with no email step.
 */
export default function StudentPasswordChangePage() {
  const { account, receive, setNotice: onNotice } = useOutletContext();
  const [current, setCurrent] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const { refreshIdentity } = useAuth();
  const navigate = useNavigate();
  const form = useForm();
  useEffect(() => { onNotice(''); document.getElementById('student-current-password')?.focus(); }, [onNotice]);
  const submit = (event) => {
    event.preventDefault();
    form.run(async () => {
      try {
        const result = await changePassword(current, password, confirmation);
        receive(result.account);
        await refreshIdentity().catch(() => {});
        onNotice('Your password has been changed.'); navigate('/account', { replace: true });
      } finally { setCurrent(''); setPassword(''); setConfirmation(''); }
    }, { ...passwordErrors(password, confirmation), ...(!current ? { current_password: 'Enter your current password.' } : {}) });
  };
  return <div className="account-security-page"><Link className="account-back" to="/account" aria-disabled={form.pending} onClick={(event) => { if (form.pending) event.preventDefault(); }}><ArrowLeft size={16} aria-hidden="true" />Back to My Account</Link>
    <div className="account-page-title"><div><p className="account-eyebrow">ACCOUNT SECURITY</p><h1>Change password</h1><p>Use your current password to choose a strong, different password.</p></div></div>
    {account.deletion_requested_at ? <Notice error>Undo pending deletion in My Account before changing your password.</Notice> : <form className="account-card account-security-form" onSubmit={submit} noValidate aria-busy={form.pending}>
      <FormField name="student-current-password" label="Current password" type="password" autoComplete="current-password" maxLength={1024} value={current} onChange={(event) => setCurrent(event.target.value)} error={form.fields.current_password} disabled={form.pending} />
      <FormField name="student-new-password" label="New password" type="password" autoComplete="new-password" maxLength={1024} value={password} onChange={(event) => setPassword(event.target.value)} error={form.fields.password} disabled={form.pending} />
      <FormField name="student-confirm-password" label="Confirm new password" type="password" autoComplete="new-password" maxLength={1024} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} error={form.fields.password_confirm} disabled={form.pending} />
      <Notice error>{form.error}</Notice><Button type="submit" pending={form.pending}>Change password</Button>
      <p className="account-security-hint">This browser stays signed in. Other sessions will need your new password. Email verification is not required here.</p>
    </form>}
  </div>;
}
