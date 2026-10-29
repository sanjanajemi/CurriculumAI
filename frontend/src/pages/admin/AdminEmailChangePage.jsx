import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import * as adminApi from '../../api/admin';
import { ApiError } from '../../api/client';
import { useAuth } from '../../hooks/useAuth';
import useAdminProfile from '../../hooks/useAdminProfile';
import useCountdown from '../../hooks/useCountdown';
import useForm from '../../hooks/useForm';
import { emailErrors } from '../../utils/validation';
import Button from '../../components/common/Button';
import FormField from '../../components/common/FormField';
import LoadingIndicator from '../../components/common/LoadingIndicator';
import Notice from '../../components/common/Notice';

/**
 * Load the admin's own profile and guide password confirmation, new-email request and code verification.
 * Local inputs/step state use useForm for validation/locking and useCountdown for resend feedback;
 * Django owns the password grant, mailbox proof and expiry. A 409 restarts password confirmation.
 * Success refreshes identity, publishes onNotice to AdminShell and returns to the account overview.
 * Secrets remain in component memory; clear the password after proof attempts and the code on success.
 */
export default function AdminEmailChangePage({ onNotice }) {
  const { profile, error, reload } = useAdminProfile();
  const { refreshIdentity } = useAuth();
  const navigate = useNavigate();
  const [step, setStep] = useState('password');
  const [password, setPassword] = useState('');
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState('');
  const seconds = useCountdown(deadline);
  const form = useForm();
  useEffect(() => { onNotice(''); }, [onNotice]);
  useEffect(() => {
    if (profile) document.getElementById(`admin-email-${step}`)?.focus();
  }, [step, profile]);

  /** Request/resend proof, translate server cooldown and advance only after acceptance; rethrow to useForm. */
  const sendCode = async () => {
    try {
      const receipt = await adminApi.requestAdminEmailCode(email.trim());
      // Translate server timing rather than trusting the browser's wall clock.
      const interval = Date.parse(receipt.resend_after) - Date.parse(receipt.server_time);
      setDeadline(Date.now() + Math.max(0, Number.isFinite(interval) ? interval : 60000));
      setEmail(email.trim().toLowerCase()); setCode(''); setStep('verify');
      setNotice('A verification code has been sent to your new email. Check your inbox and spam folder.');
    } catch (failure) {
      if (failure.retryAfter) setDeadline(Date.now() + failure.retryAfter * 1000);
      throw failure;
    }
  };
  /** Reset expired password proof on conflict before surfacing a safe error through the form runner. */
  const guarded = async (operation) => {
    try { await operation(); }
    catch (failure) {
      if (failure.status === 409) {
        setStep('password'); setCode(''); setNotice('');
        throw new ApiError('Password confirmation has expired or changed. Confirm your current password again.');
      }
      throw failure;
    }
  };
  /** Validate only the current step and perform its mutation under useForm's immediate submission lock. */
  const submit = (event) => {
    event.preventDefault();
    const validation = step === 'password' ? (!password ? { current_password: 'Enter your current password.' } : {})
      : step === 'email' ? { ...emailErrors(email), ...(email.trim().toLowerCase() === profile.email.toLowerCase() ? { email: 'Choose a different email address.' } : {}) }
      : /^\d{6}$/.test(code) ? {} : { code: 'Enter all six digits from your new-email verification message.' };
    form.run(() => guarded(async () => {
      setNotice('');
      if (step === 'password') {
        try { await adminApi.confirmAdminEmailPassword(password); setStep('email'); }
        finally { setPassword(''); }
      } else if (step === 'email') await sendCode();
      else {
        await adminApi.verifyAdminEmail(code); setCode('');
        // A failed identity refresh hides private UI; do not replay an already committed change.
        await refreshIdentity().catch(() => {});
        onNotice('Your email address has been updated.'); navigate('/admin/account', { replace: true });
      }
    }), validation);
  };
  const resend = () => {
    if (seconds || form.pending) return;
    form.run(() => guarded(sendCode));
  };
  return <div className="admin-security-page"><Link className="admin-account-back" to="/admin/account" aria-disabled={form.pending} onClick={(event) => { if (form.pending) event.preventDefault(); }}><ArrowLeft size={16} aria-hidden="true" />Back to My Account</Link>
    <div className="admin-page-heading"><div><p className="admin-eyebrow">ACCOUNT SECURITY</p><h1>Change email address</h1><p>Confirm your identity, then verify your replacement email.</p></div></div>
    {error ? <Notice error>{error}<button className="admin-text-button" onClick={reload}>Try again</button></Notice> : !profile ? <LoadingIndicator /> : <>
      <ol className="admin-security-steps" aria-label="Email change progress">{[['password', 'Confirm password'], ['email', 'New email'], ['verify', 'Verify email']].map(([key, label]) => <li key={key} aria-current={step === key ? 'step' : undefined}>{label}</li>)}</ol>
      <form className="admin-account-form" onSubmit={submit} noValidate aria-busy={form.pending}>
        <h2>{step === 'password' ? 'Confirm your current password' : step === 'email' ? 'Enter your new email address' : 'Verify your new email'}</h2>
        {step === 'password' ? <><p className="admin-current-email">Current email<strong>{profile.email}</strong></p><p>For your security, confirm your current password to continue.</p><FormField name="admin-email-password" label="Current password" type="password" autoComplete="current-password" maxLength={1024} value={password} onChange={(event) => setPassword(event.target.value)} error={form.fields.current_password} disabled={form.pending} /></>
          : step === 'email' ? <><p>We’ll send a verification code to this new address. Access to your old email is not required.</p><FormField name="admin-email-email" label="New email address" type="email" autoComplete="email" maxLength={254} value={email} onChange={(event) => setEmail(event.target.value)} error={form.fields.email} disabled={form.pending} /></>
          : <><p className="admin-current-email">We sent a verification code to:<strong>{email}</strong></p><FormField digitSlots name="admin-email-verify" label="6-digit verification code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))} error={form.fields.code} hint="Your code expires in 10 minutes. After five incorrect attempts, request a new code." disabled={form.pending} /></>}
        <Notice error>{form.error}</Notice><Notice>{notice}</Notice>
        <Button type="submit" pending={form.pending} disabled={step === 'email' && seconds > 0}>{step === 'verify' ? 'Verify and change email' : step === 'email' && seconds ? `Continue in ${seconds}s` : 'Continue'}</Button>
        {step === 'verify' && <div className="resend-row"><span>Didn’t receive a code?</span><button type="button" className="text-button" onClick={resend} disabled={form.pending || seconds > 0}>{seconds ? `Resend in ${seconds}s` : 'Resend code'}</button></div>}
      </form>
    </>}
  </div>;
}
