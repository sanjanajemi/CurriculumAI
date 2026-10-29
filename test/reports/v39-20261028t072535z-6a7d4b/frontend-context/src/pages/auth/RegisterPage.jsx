import { useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import * as auth from '../../api/auth';
import { ApiError } from '../../api/client';
import { useAuth } from '../../hooks/useAuth';
import { useRegistration } from '../../hooks/useRegistration';
import useForm from '../../hooks/useForm';
import useCountdown from '../../hooks/useCountdown';
import { emailErrors, passwordErrors, homeFor, RESEND_COOLDOWN_SECONDS } from '../../utils/validation';
import AuthCard from '../../components/layout/AuthCard';
import FormField from '../../components/common/FormField';
import Button from '../../components/common/Button';
import Notice from '../../components/common/Notice';
import RegistrationSteps from '../../components/common/RegistrationSteps';

/**
 * Handle registration's email-request and final password steps using shared transient progress.
 * The verification step lives on VerifyEmailPage; progress selects UI only, while Django's
 * browser-bound grant authorizes creation. useForm handles validation/errors, cooldowns honour
 * Retry-After, and successful creation clears inputs/progress before /me confirms automatic login.
 */
export default function RegisterPage() {
  const { progress, setProgress, clear } = useRegistration();
  const [email, setEmail] = useState(progress.email);
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [retryAt, setRetryAt] = useState(0);
  const wait = useCountdown(retryAt);
  const form = useForm();
  const { refreshIdentity } = useAuth();
  const navigate = useNavigate();
  const finalStep = progress.stage === 'password';
  if (progress.stage === 'verify') return <Navigate to="/verify-email" replace />;

  /** Request a code or create the verified account; retain safe cooldown/expired-proof feedback on failure. */
  const submit = (event) => {
    event.preventDefault();
    if (wait) return;
    form.run(async () => {
      try {
        if (finalStep) {
          await auth.completeRegistration(progress.email, password, confirm);
          setPassword(''); setConfirm(''); clear();
          const user = await refreshIdentity();
          if (!user) throw new ApiError('Your account was created. Please sign in to continue.');
          navigate(homeFor(user), { replace: true });
        } else {
          await auth.requestCode(email.trim());
          setProgress({ email: email.trim(), stage: 'verify', resendAt: Date.now() + RESEND_COOLDOWN_SECONDS * 1000 });
          navigate('/verify-email');
        }
      } catch (error) {
        if (error.status === 429 && error.retryAfter) setRetryAt(Date.now() + error.retryAfter * 1000);
        if (finalStep && error.status === 400 && !Object.keys(error.fields ?? {}).length) {
          throw new ApiError('Verification may have expired. Start again or sign in if you already have an account.', { status: 400 });
        }
        throw error;
      }
    }, finalStep ? passwordErrors(password, confirm) : emailErrors(email));
  };
  return <AuthCard title={finalStep ? 'Make it yours.' : 'Start with curiosity.'} eyebrow="YOUR LEARNING STARTS HERE" description={finalStep ? 'Email verified. Choose a password to finish creating your account.' : 'Create your account, starting with your email address.'} progress={<RegistrationSteps step={finalStep ? 2 : 0} />}>
    <Notice error>{form.error}</Notice>
    {finalStep && <p className="email-summary">{progress.email}</p>}
    <form onSubmit={submit} noValidate aria-busy={form.pending}>
      {finalStep ? <>
        <FormField name="password" label="Password" type="password" autoComplete="new-password" required maxLength={1024} value={password} onChange={(e) => setPassword(e.target.value)} error={form.fields.password} hint="At least 8 characters. Avoid common passwords and your email address." disabled={form.pending} />
        <FormField name="password_confirm" label="Confirm password" type="password" autoComplete="new-password" required maxLength={1024} value={confirm} onChange={(e) => setConfirm(e.target.value)} error={form.fields.password_confirm} disabled={form.pending} />
      </> : <FormField name="email" label="Email address" type="email" autoComplete="email" placeholder="you@example.com" required maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} error={form.fields.email} hint="We’ll email you a one-time verification code." disabled={form.pending} />}
      <Button type="submit" pending={form.pending} disabled={wait > 0} arrow>{wait ? `Try again in ${wait}s` : form.pending ? (finalStep ? 'Creating account…' : 'Sending code…') : finalStep ? 'Create account' : 'Send verification code'}</Button>
    </form>
    {finalStep && <button className="text-button start-over" type="button" disabled={form.pending} onClick={clear}>Start again with email verification</button>}
    <p className="form-switch">Already have an account? <Link to="/login">Sign in</Link></p>
    {!finalStep && <p className="subtle-note">Just your email and a password. No extra details.</p>}
  </AuthCard>;
}
