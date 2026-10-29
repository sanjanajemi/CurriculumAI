import { Check } from 'lucide-react';
/** Show the zero-based email/verify/password UI step; progress is not proof of server verification. */
export default function RegistrationSteps({ step }) {
  return <ol className="registration-steps" aria-label="Registration progress">
    {['Email', 'Verify', 'Password'].map((label, index) => <li key={label} className={index < step ? 'complete' : index === step ? 'current' : ''} aria-current={index === step ? 'step' : undefined}>
      <span className="step-number">{index < step ? <Check size={13} aria-hidden="true" /> : index + 1}</span><span>{label}</span>
    </li>)}
  </ol>;
}
