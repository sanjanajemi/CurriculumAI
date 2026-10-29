import { useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { Mail } from 'lucide-react';
import * as auth from '../../api/auth';
import { ApiError } from '../../api/client';
import { useRegistration } from '../../hooks/useRegistration';
import useForm from '../../hooks/useForm';
import useCountdown from '../../hooks/useCountdown';
import { RESEND_COOLDOWN_SECONDS } from '../../utils/validation';
import AuthCard from '../../components/layout/AuthCard';
import FormField from '../../components/common/FormField';
import Button from '../../components/common/Button';
import Notice from '../../components/common/Notice';
import RegistrationSteps from '../../components/common/RegistrationSteps';

/**
 * Verify the registration email from RegistrationProvider using one accessible six-digit input.
 * Missing/wrong-stage progress redirects to registration. Successful server verification advances
 * to password entry; invalid/expired codes stay here with safe feedback. Verification throttling
 * and resend cooldowns use separate display deadlines, with useForm serializing both operations.
 */
export default function VerifyEmailPage() {
  const { progress, setProgress, clear } = useRegistration();
  const [code, setCode] = useState('');
  const [success, setSuccess] = useState('');
  const [verifyRetryAt, setVerifyRetryAt] = useState(0);
  const seconds = useCountdown(progress.resendAt);
  const verifyWait = useCountdown(verifyRetryAt);
  const form = useForm();
  const navigate = useNavigate();
  if (!progress.email || progress.stage !== 'verify') return <Navigate to="/register" replace />;

  /** Exchange the code for a server-side grant before advancing UI progress; no User is created here. */
  const submit = (event) => {
    event.preventDefault();
    if (verifyWait) return;
    form.run(async () => {
      setSuccess('');
      try {
        await auth.verifyCode(progress.email, code);
        setCode('');
        setProgress({ ...progress, stage: 'password' });
        navigate('/register', { replace: true });
      } catch (error) {
        if (error.status === 429 && error.retryAfter) setVerifyRetryAt(Date.now() + error.retryAfter * 1000);
        if (error.status === 400) throw new ApiError('That code is invalid or expired. Check all six digits, or request a new code. After five incorrect attempts, a new code is required.', { status: 400 });
        throw error;
      }
    }, /^\d{6}$/.test(code) ? {} : { code: 'Enter the six digits from your email.' });
  };
  /** Request another code after cooldown; reset the input and honour server Retry-After without navigation. */
  const resend = () => {
    if (seconds) return;
    form.run(async () => {
      setSuccess('');
      try {
        await auth.requestCode(progress.email);
        setProgress({ ...progress, resendAt: Date.now() + RESEND_COOLDOWN_SECONDS * 1000 });
        setCode('');
        setSuccess('If registration is available, a new code is on its way. Check your inbox and spam folder.');
      } catch (error) {
        if (error.status === 429 && error.retryAfter) setProgress({ ...progress, resendAt: Date.now() + error.retryAfter * 1000 });
        throw error;
      }
    });
  };
  return <AuthCard title="Check your inbox." description="If registration is available, we’ve sent a verification code to your email." progress={<RegistrationSteps step={1} />}>
    <div className="email-summary"><Mail size={17} aria-hidden="true" /><span>{progress.email}</span><button className="text-button" onClick={clear} disabled={form.pending} type="button">Change</button></div>
    <Notice error>{form.error}</Notice><Notice>{success}</Notice>
    <form onSubmit={submit} noValidate aria-busy={form.pending}>
      <FormField digitSlots name="code" label="6-digit verification code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))} error={form.fields.code} hint="Your code expires after 10 minutes. Keep this browser open to finish registration." disabled={form.pending} />
      <Button type="submit" pending={form.pending} disabled={verifyWait > 0} arrow>{verifyWait ? `Try again in ${verifyWait}s` : form.pending ? 'Please wait…' : 'Verify email'}</Button>
    </form>
    <div className="resend-row"><span>Didn’t receive a code?</span><button type="button" className="text-button" onClick={resend} disabled={seconds > 0 || form.pending}>{seconds > 0 ? `Resend in ${seconds}s` : 'Resend code'}</button></div>
    <p className="form-switch">Already registered? <Link to="/login">Sign in</Link></p>
  </AuthCard>;
}
