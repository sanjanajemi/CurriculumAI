import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import * as auth from '../../api/auth';
import { ApiError } from '../../api/client';
import { useAuth } from '../../hooks/useAuth';
import useForm from '../../hooks/useForm';
import { passwordErrors } from '../../utils/validation';
import AuthCard from '../../components/layout/AuthCard';
import FormField from '../../components/common/FormField';
import Button from '../../components/common/Button';
import Notice from '../../components/common/Notice';
import LoadingIndicator from '../../components/common/LoadingIndicator';

/**
 * Read emailed reset proof into component memory, scrub the URL and validate it via a POST body.
 * Distinguish checking/valid/invalid/unavailable/complete states; abort stale validation when the
 * proof or retry attempt changes. Reopened links are checked again rather than trusting prior UI state.
 * useForm submits matching passwords; success clears them and refreshes identity without replaying
 * the reset if that refresh fails. A reload of the scrubbed URL cannot recover the in-memory proof.
 */
export default function ResetPasswordPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const [credentials, setCredentials] = useState(() => {
    // New email links use fragments, which are never sent to the frontend server.
    // Previously issued query links still work, but their proof is scrubbed immediately.
    const query = new URLSearchParams(location.hash.slice(1) || location.search);
    return { uid: query.get('uid') ?? '', token: query.get('token') ?? '' };
  });
  const [linkState, setLinkState] = useState('checking');
  const [linkError, setLinkError] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [attempt, setAttempt] = useState(0);
  const { refreshIdentity } = useAuth();
  const form = useForm();

  useEffect(() => {
    if (!location.search && !location.hash) return;
    const incoming = new URLSearchParams(location.hash.slice(1) || location.search);
    const proof = { uid: incoming.get('uid') ?? '', token: incoming.get('token') ?? '' };
    setCredentials((current) => current.uid === proof.uid && current.token === proof.token ? current : proof);
    // Fragment navigation can reuse this component. Recheck even an identical
    // reopened link so a consumed token cannot retain a stale success screen.
    if (linkState !== 'checking') setAttempt((value) => value + 1);
    setLinkState('checking'); setLinkError(''); setPassword(''); setConfirm('');
    navigate('/reset-password', { replace: true });
  }, [location.search, location.hash, linkState, navigate]);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    if (!credentials.uid || !credentials.token) {
      setLinkState('invalid');
      return () => {};
    }
    setLinkState('checking');
    auth.validateResetLink(credentials, controller.signal).then(() => {
      if (active) setLinkState('valid');
    }).catch((error) => {
      if (!active) return;
      setLinkState(error.status === 400 ? 'invalid' : 'unavailable');
      setLinkError(error.message);
    });
    return () => { active = false; controller.abort(); };
  }, [credentials, attempt]);

  /** Consume valid reset proof once; separate policy field errors from an expired/consumed link. */
  const submit = (event) => {
    event.preventDefault();
    form.run(async () => {
      try {
        await auth.resetPassword(credentials, password, confirm);
        setPassword(''); setConfirm(''); setLinkState('complete');
        // Reset invalidates the browser session. A failed identity refresh must
        // not hide the successful password change or repeat the mutation.
        await refreshIdentity().catch(() => {});
      } catch (error) {
        if (error.status === 400 && !Object.keys(error.fields ?? {}).length) {
          setLinkState('invalid');
          throw new ApiError('This reset link is invalid or has expired. Request a new one.');
        }
        throw error;
      }
    }, passwordErrors(password, confirm));
  };
  return <AuthCard title={linkState === 'complete' ? 'A fresh start.' : 'Choose a new password.'} eyebrow="PASSWORD RECOVERY" description={linkState === 'complete' ? 'Your password has been reset. You can sign in with your new password.' : 'A strong password keeps your learning space yours.'}>
    {linkState === 'checking' && <LoadingIndicator>Checking your reset link…</LoadingIndicator>}
    {linkState === 'invalid' && <><Notice error>This reset link is invalid or has expired. Request a new link to continue.</Notice><Link className="button button-primary" to="/forgot-password">Request a new link</Link></>}
    {linkState === 'unavailable' && <><Notice error>{linkError}</Notice><Button type="button" onClick={() => setAttempt((value) => value + 1)}>Try checking again</Button></>}
    {linkState === 'valid' && <>
      <Notice error>{form.error}</Notice>
      <form onSubmit={submit} noValidate aria-busy={form.pending}>
        <FormField name="password" label="New password" type="password" autoComplete="new-password" required maxLength={1024} value={password} onChange={(e) => setPassword(e.target.value)} error={form.fields.password} hint="At least 8 characters. Avoid common passwords and your email address." disabled={form.pending} />
        <FormField name="password_confirm" label="Confirm new password" type="password" autoComplete="new-password" required maxLength={1024} value={confirm} onChange={(e) => setConfirm(e.target.value)} error={form.fields.password_confirm} disabled={form.pending} />
        <Button type="submit" pending={form.pending} arrow>{form.pending ? 'Resetting password…' : 'Reset password'}</Button>
      </form>
    </>}
    {linkState === 'complete' && <><Notice>Password updated successfully.</Notice><Link className="button button-primary" to="/login">Back to sign in</Link></>}
    {linkState !== 'complete' && <p className="form-switch"><Link to="/login">Back to sign in</Link></p>}
  </AuthCard>;
}
