import { Link } from 'react-router-dom';
import { ChevronRight, KeyRound, Mail, ShieldCheck } from 'lucide-react';
import LoadingIndicator from '../../components/common/LoadingIndicator';
import useAdminProfile from '../../hooks/useAdminProfile';

/** Format a genuine password-change timestamp locally; absent/malformed values have no inferred date. */
function passwordDate(value) {
  if (!value || !Number.isFinite(Date.parse(value))) return 'Not available';
  // Render the genuine server timestamp in the viewer's local timezone; never infer history.
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit',
  }).format(new Date(value));
}

/**
 * Load the administrator's own email/password-change timestamp through useAdminProfile.
 * Render loading, safe errors/retry or read-only details, then link to dedicated email/password
 * workflows. This overview neither edits credentials nor requests another user's account/chat.
 */
export default function AdminAccountPage() {
  const { profile, error, reload } = useAdminProfile();
  return <div className="admin-account-overview"><div className="admin-page-heading"><div><p className="admin-eyebrow"><ShieldCheck className="admin-account-shield" size={16} aria-hidden="true" />ACCOUNT & SECURITY</p><h1>My Account</h1><p>Your sign-in details and account security.</p></div></div>
    {error ? <p role="alert" className="admin-feedback error">{error}<button className="admin-text-button" onClick={reload}>Try again</button></p> : !profile ? <LoadingIndicator /> : <div className="admin-own-account">
      <section className="admin-account-details" aria-labelledby="account-details-heading"><h2 id="account-details-heading">Account details</h2><dl>
        <div><dt>Email address</dt><dd>{profile.email}</dd></div>
        <div><dt>Password last changed</dt><dd>{profile.password_changed_at ? <time dateTime={profile.password_changed_at}>{passwordDate(profile.password_changed_at)}</time> : 'Not available'}</dd></div>
      </dl></section>
      <section className="admin-account-security" aria-labelledby="account-security-heading"><h2 id="account-security-heading">Security</h2>
        <Link to="/admin/account/change-email"><Mail size={19} aria-hidden="true" /><span>Change email address<small>Confirm your password and verify your new email.</small></span><ChevronRight size={19} aria-hidden="true" /></Link>
        <Link to="/admin/account/change-password"><KeyRound size={19} aria-hidden="true" /><span>Change password<small>Use your current password to choose a new one.</small></span><ChevronRight size={19} aria-hidden="true" /></Link>
      </section>
    </div>}
  </div>;
}
