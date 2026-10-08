/** Administrator profile/password forms reuse Django sessions and its password policy. */
import { useEffect, useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import FormField from '../../components/common/FormField';
import Button from '../../components/common/Button';
import LoadingIndicator from '../../components/common/LoadingIndicator';
import { useAuth } from '../../hooks/useAuth';
import { getProfile, updateProfile, changeAdminPassword } from '../../api/admin';
import { adminError } from '../../utils/admin';
import { emailErrors, passwordErrors } from '../../utils/validation';

function ProfileForm({ profile, onNotice }) {
  const { refreshIdentity } = useAuth();
  const [email, setEmail] = useState(profile.email); const [phone, setPhone] = useState(profile.phone_number);
  const [password, setPassword] = useState(''); const [busy, setBusy] = useState(false); const [errors, setErrors] = useState({});
  const emailChanged = email.trim() !== profile.email;
  const submit = async (event) => {
    event.preventDefault();
    const validation = { ...emailErrors(email), ...(emailChanged && !password ? { current_password: 'Enter your current password to change your email.' } : {}) };
    if (Object.keys(validation).length) { setErrors(validation); return; }
    setErrors({}); setBusy(true);
    try {
      await updateProfile({ email: email.trim(), phone_number: phone.trim(), ...(emailChanged ? { current_password: password } : {}) });
      setPassword(''); onNotice('Administrator profile updated.');
      if (emailChanged) await refreshIdentity();
    } catch (error) { setErrors({ ...error.fields, general: adminError(error, 'The profile couldn’t be updated. Check your details and try again.') }); }
    finally { setPassword(''); setBusy(false); }
  };
  return <form className="admin-account-form" onSubmit={submit} noValidate><h2>Profile details</h2><p>Your administrator contact information.</p><FormField name="admin-email" label="Email address" type="email" autoComplete="email" maxLength={254} value={email} onChange={(event) => setEmail(event.target.value)} error={errors.email} disabled={busy} /><FormField name="phone_number" label="Phone number" type="tel" autoComplete="tel" maxLength={32} value={phone} onChange={(event) => setPhone(event.target.value)} error={errors.phone_number} disabled={busy} />{emailChanged && <FormField name="profile-current-password" label="Current password to change email" type="password" autoComplete="current-password" maxLength={1024} value={password} onChange={(event) => setPassword(event.target.value)} error={errors.current_password} disabled={busy} />}{errors.general && <p className="admin-feedback error" role="alert">{errors.general}</p>}<Button pending={busy} type="submit">Save profile</Button></form>;
}
function PasswordForm({ onNotice }) {
  const [current, setCurrent] = useState(''); const [password, setPassword] = useState(''); const [confirmation, setConfirmation] = useState('');
  const [busy, setBusy] = useState(false); const [errors, setErrors] = useState({});
  const submit = async (event) => {
    event.preventDefault();
    const validation = { ...passwordErrors(password, confirmation), ...(!current ? { current_password: 'Enter your current password.' } : {}) };
    if (Object.keys(validation).length) { setErrors(validation); return; }
    setErrors({}); setBusy(true);
    try { await changeAdminPassword({ current_password: current, password, password_confirm: confirmation }); onNotice('Password changed. Your current session remains signed in.'); }
    catch (error) { setErrors({ ...error.fields, general: adminError(error, 'The password couldn’t be changed. Check your details and try again.') }); }
    finally { setCurrent(''); setPassword(''); setConfirmation(''); setBusy(false); }
  };
  return <form className="admin-account-form" onSubmit={submit} noValidate><h2>Change password</h2><p>Choose a strong password you don’t use elsewhere.</p><FormField name="admin-current-password" label="Current password" type="password" autoComplete="current-password" maxLength={1024} value={current} onChange={(event) => setCurrent(event.target.value)} error={errors.current_password} disabled={busy} /><FormField name="admin-new-password" label="New password" type="password" autoComplete="new-password" maxLength={1024} value={password} onChange={(event) => setPassword(event.target.value)} error={errors.password} disabled={busy} /><FormField name="admin-confirm-password" label="Confirm new password" type="password" autoComplete="new-password" maxLength={1024} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} error={errors.password_confirm} disabled={busy} />{errors.general && <p className="admin-feedback error" role="alert">{errors.general}</p>}<Button pending={busy} type="submit">Change password</Button></form>;
}
export default function AdminAccountPage({ onNotice }) {
  const [profile, setProfile] = useState(null); const [error, setError] = useState(''); const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    getProfile(controller.signal).then((data) => { if (!controller.signal.aborted) { setProfile(data); setError(''); } }).catch((failure) => { if (!controller.signal.aborted) setError(adminError(failure, 'Your profile couldn’t be loaded. Please try again.')); });
    return () => controller.abort();
  }, [revision]);
  return <><div className="admin-page-heading"><div><p className="admin-eyebrow">YOUR ACCOUNT</p><h1>Account</h1><p>Keep your administrator details secure and up to date.</p></div><ShieldCheck className="admin-account-shield" size={34} aria-hidden="true" /></div>{error ? <p role="alert" className="admin-feedback error">{error}<button className="admin-text-button" onClick={() => setRevision((value) => value + 1)}>Try again</button></p> : !profile ? <LoadingIndicator /> : <div className="admin-account-grid"><ProfileForm profile={profile} onNotice={onNotice} /><PasswordForm onNotice={onNotice} /></div>}</>;
}
