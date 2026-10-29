import { useEffect, useState } from 'react';
import { Link, useNavigate, useOutletContext } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import * as accountApi from '../../api/account';
import { ApiError } from '../../api/client';
import { useAuth } from '../../hooks/useAuth';
import useCountdown from '../../hooks/useCountdown';
import useForm from '../../hooks/useForm';
import { emailErrors } from '../../utils/validation';
import Button from '../../components/common/Button';
import FormField from '../../components/common/FormField';
import Notice from '../../components/common/Notice';

/**
 * Guide the account owner's password proof, new mailbox request and six-digit verification.
 * AccountLayout provides profile/receive/notice actions; useForm locks submissions and useCountdown
 * displays server-derived resend timing. Pending deletion hides the form; a 409 restarts proof.
 * On success apply the updated account, refresh identity and return to the overview. Password/code
 * inputs stay in component memory; Django, not the UI step, authorizes the email change.
 */
export default function StudentEmailChangePage() {
  const { account: profile, receive, setNotice: onNotice } = useOutletContext();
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
    if (profile) document.getElementById(`student-email-${step}`)?.focus();
  }, [step, profile]);

  /** Request/resend proof, update the translated cooldown and advance only after server acceptance. */
  const sendCode = async () => {
    try {
      const receipt = await accountApi.requestEmailCode(email.trim());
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
  /** Convert an expired/conflicting password grant into a restart of the first step and safe form error. */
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
  /** Validate the active step and publish its accepted result; never retry a committed identity change. */
  const submit = (event) => {
    event.preventDefault();
    const validation = step === 'password' ? (!password ? { current_password: 'Enter your current password.' } : {})
      : step === 'email' ? { ...emailErrors(email), ...(email.trim().toLowerCase() === profile.email.toLowerCase() ? { email: 'Choose a different email address.' } : {}) }
      : /^\d{6}$/.test(code) ? {} : { code: 'Enter all six digits from your new-email verification message.' };
    form.run(() => guarded(async () => {
      setNotice('');
      if (step === 'password') {
        try { await accountApi.confirmEmailPassword(password); setStep('email'); }
        finally { setPassword(''); }
      } else if (step === 'email') await sendCode();
      else {
        receive(await accountApi.verifyEmail(code)); setCode('');
        // A failed identity refresh hides private UI; do not replay an already committed change.
        await refreshIdentity().catch(() => {});
        onNotice('Your email address has been updated.'); navigate('/account', { replace: true });
      }
    }), validation);
  };
  const resend = () => {
    if (seconds || form.pending) return;
    form.run(() => guarded(sendCode));
  };
  return <div className="account-security-page"><Link className="account-back" to="/account" aria-disabled={form.pending} onClick={(event) => { if (form.pending) event.preventDefault(); }}><ArrowLeft size={16} aria-hidden="true" />Back to My Account</Link>
    <div className="account-page-title"><div><p className="account-eyebrow">ACCOUNT SECURITY</p><h1>Change email address</h1><p>Confirm your identity, then verify your replacement email.</p></div></div>
    {profile.deletion_requested_at ? <Notice error>Undo pending deletion in My Account before changing your email.</Notice> : <>
      <ol className="account-security-steps" aria-label="Email change progress">{[['password', 'Confirm password'], ['email', 'New email'], ['verify', 'Verify email']].map(([key, label]) => <li key={key} aria-current={step === key ? 'step' : undefined}>{label}</li>)}</ol>
      <form className="account-card account-security-form" onSubmit={submit} noValidate aria-busy={form.pending}>
        <h2>{step === 'password' ? 'Confirm your current password' : step === 'email' ? 'Enter your new email address' : 'Verify your new email'}</h2>
        {step === 'password' ? <><p className="account-current-email">Current email<strong>{profile.email}</strong></p><p>For your security, confirm your current password to continue.</p><FormField name="student-email-password" label="Current password" type="password" autoComplete="current-password" maxLength={1024} value={password} onChange={(event) => setPassword(event.target.value)} error={form.fields.current_password} disabled={form.pending} /></>
          : step === 'email' ? <><p>We’ll send a verification code to this new address. Access to your old email is not required.</p><FormField name="student-email-email" label="New email address" type="email" autoComplete="email" maxLength={254} value={email} onChange={(event) => setEmail(event.target.value)} error={form.fields.email} disabled={form.pending} /></>
          : <><p className="account-current-email">We sent a verification code to:<strong>{email}</strong></p><FormField digitSlots name="student-email-verify" label="6-digit verification code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))} error={form.fields.code} hint="Your code expires in 10 minutes. After five incorrect attempts, request a new code." disabled={form.pending} /></>}
        <Notice error>{form.error}</Notice><Notice>{notice}</Notice>
        <Button type="submit" pending={form.pending} disabled={step === 'email' && seconds > 0}>{step === 'verify' ? 'Verify and change email' : step === 'email' && seconds ? `Continue in ${seconds}s` : 'Continue'}</Button>
        {step === 'verify' && <div className="resend-row"><span>Didn’t receive a code?</span><button type="button" className="text-button" onClick={resend} disabled={form.pending || seconds > 0}>{seconds ? `Resend in ${seconds}s` : 'Resend code'}</button></div>}
      </form>
    </>}
  </div>;
}
