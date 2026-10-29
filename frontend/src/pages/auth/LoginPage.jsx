import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowUpRight } from 'lucide-react';
import * as auth from '../../api/auth';
import { ApiError } from '../../api/client';
import { useAuth } from '../../hooks/useAuth';
import useForm from '../../hooks/useForm';
import { emailErrors, homeFor } from '../../utils/validation';
import AuthCard from '../../components/layout/AuthCard';
import FormField from '../../components/common/FormField';
import Button from '../../components/common/Button';
import Notice from '../../components/common/Notice';

/**
 * Present email/password sign-in plus registration, recovery and memory-only guest entry links.
 * useForm validates input and publishes pending/safe field feedback. After login, clear the password
 * and refresh /me before choosing the role's workspace; a successful POST alone does not establish
 * client identity. Django creates the cookie session; this page does not persist credentials or infer a role.
 */
export default function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const form = useForm();
  const { refreshIdentity } = useAuth();
  const navigate = useNavigate();
  /** Submit once through useForm, then navigate only after authoritative identity verification. */
  const submit = (event) => {
    event.preventDefault();
    form.run(async () => {
      await auth.login(email.trim(), password);
      setPassword('');
      const user = await refreshIdentity();
      if (!user) throw new ApiError('Your sign-in could not be confirmed. Please try again.');
      navigate(homeFor(user), { replace: true });
    }, { ...emailErrors(email), ...(!password ? { password: 'Enter your password.' } : {}) });
  };
  return <AuthCard className="entry-card" title="Welcome back." eyebrow="GOOD TO SEE YOU AGAIN" description="Sign in and pick up where your curiosity left off.">
    <Notice error>{form.error}</Notice>
    <form onSubmit={submit} noValidate aria-busy={form.pending}>
      <FormField name="email" label="Email address" type="email" autoComplete="email" placeholder="you@example.com" required maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} error={form.fields.email} disabled={form.pending} />
      <FormField name="password" label="Password" type="password" autoComplete="current-password" placeholder="Enter your password" required value={password} onChange={(e) => setPassword(e.target.value)} error={form.fields.password} disabled={form.pending} accessory={<Link to="/forgot-password" className="small-link">Forgot password?</Link>} />
      <Button type="submit" pending={form.pending} arrow>{form.pending ? 'Signing in…' : 'Sign in'}</Button>
    </form>
    <p className="form-switch">New to CurriculumAI? <Link to="/register">Create an account</Link></p>
    <div className="divider"><span>or take a look first</span></div>
    <Link to="/chat" className="button button-secondary guest-link">Continue as guest <ArrowUpRight size={18} aria-hidden="true" /></Link>
    <p className="guest-note">No account needed. Guest chats aren’t saved.</p>
  </AuthCard>;
}
