import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { requestPasswordReset } from '../../api/auth';
import useForm from '../../hooks/useForm';
import { emailErrors } from '../../utils/validation';
import AuthCard from '../../components/layout/AuthCard';
import FormField from '../../components/common/FormField';
import Button from '../../components/common/Button';
import Notice from '../../components/common/Notice';

/**
 * Validate an email and request password recovery through useForm's locked API submission.
 * An accepted request clears the email and shows the same receipt for eligible/unknown accounts;
 * request failures remain safe form feedback. Opening and validating the emailed link happens elsewhere.
 */
export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [sent, setSent] = useState(false);
  const form = useForm();
  const submit = (event) => {
    event.preventDefault();
    form.run(async () => { await requestPasswordReset(email.trim()); setEmail(''); setSent(true); }, emailErrors(email));
  };
  return <AuthCard title={sent ? 'Check your email.' : 'Let’s get you back in.'} eyebrow="A FRESH START" description={sent ? 'If an eligible account matches that address, you’ll receive a link to reset your password.' : 'Enter your email and we’ll help you reset your password.'}>
    <Notice error>{form.error}</Notice>
    {sent ? <>
      <Notice>Check your inbox and spam folder. For your privacy, this message is the same whether or not an account exists.</Notice>
      <p className="subtle-note">Open the reset link in your email to choose a new password.</p>
      <Link className="button button-primary" to="/login">Back to sign in</Link>
    </> : <form onSubmit={submit} noValidate aria-busy={form.pending}>
      <FormField name="email" label="Email address" type="email" autoComplete="email" placeholder="you@example.com" required maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} error={form.fields.email} disabled={form.pending} />
      <Button type="submit" pending={form.pending} arrow>{form.pending ? 'Sending link…' : 'Send reset link'}</Button>
    </form>}
    {!sent && <Link to="/login" className="back-link"><ArrowLeft size={16} aria-hidden="true" /> Back to sign in</Link>}
  </AuthCard>;
}
