import { useState } from 'react';
import { Eye, EyeOff } from 'lucide-react';

/**
 * Label a caller-controlled native input, associate hint/error text and forward input props/events.
 * Password visibility is local UI state. digitSlots mirrors a single six-digit input rather than
 * creating six fields, retaining native paste, selection, backspace and one-time-code autofill.
 * Validation and digit sanitization remain the parent form's responsibility.
 */
export default function FormField({ name, label, error, hint, type = 'text', accessory, digitSlots = false, ...props }) {
  const [visible, setVisible] = useState(false);
  const [digitPosition, setDigitPosition] = useState(0);
  const password = type === 'password';
  const describedBy = [hint && `${name}-hint`, error && `${name}-error`].filter(Boolean).join(' ') || undefined;
  return <div className="form-field">
    <div className="label-row"><label htmlFor={name}>{label}</label>{accessory}</div>
    <div className={`input-wrap${digitSlots ? ' code-control' : ''}`}>
      <input id={name} name={name} type={password && visible ? 'text' : type} className={digitSlots ? 'input code-input' : password ? 'input input-password' : 'input'} aria-invalid={!!error} aria-describedby={describedBy} {...props} onChange={digitSlots ? (event) => { setDigitPosition(event.currentTarget.selectionStart ?? 0); props.onChange?.(event); } : props.onChange} onSelect={digitSlots ? (event) => setDigitPosition(event.currentTarget.selectionStart ?? 0) : props.onSelect} />
      {/* Slots mirror the native input; the browser still owns paste, selection and backspace. */}
      {digitSlots && <div className="digit-slots" aria-hidden="true">{Array.from({ length: 6 }, (_, index) => <span className="digit-slot" key={index} data-active={index === Math.min(digitPosition, props.value?.length ?? 0, 5)} data-filled={!!props.value?.[index]}>{props.value?.[index] || ''}</span>)}</div>}
      {password && <button type="button" className="password-toggle" aria-label={visible ? 'Hide password' : 'Show password'} aria-pressed={visible} onClick={() => setVisible(!visible)}>
        {visible ? <EyeOff size={19} aria-hidden="true" /> : <Eye size={19} aria-hidden="true" />}
      </button>}
    </div>
    {hint && <p id={`${name}-hint`} className="field-hint">{hint}</p>}
    {error && <p id={`${name}-error`} className="field-error">{error}</p>}
  </div>;
}
