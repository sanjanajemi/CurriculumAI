/** Shared form feedback and an immediate lock to prevent even rapid duplicate submissions. */
import { useRef, useState } from 'react';
import { ApiError } from '../api/client';

export default function useForm() {
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(null);
  const [fields, setFields] = useState({});

  /** Run one validated mutation; map failures to safe form/field feedback.
   * The ref locks immediately, before React can render the disabled button.
   */
  async function run(action, validation = {}) {
    if (lock.current) return;
    setError(null);
    setFields(validation);
    if (Object.keys(validation).length) {
      setError('Please check the highlighted fields.');
      return;
    }
    lock.current = true;
    setPending(true);
    try {
      await action();
    } catch (caught) {
      const safe = caught instanceof ApiError ? caught : new ApiError('Something went wrong. Please try again.');
      setError(safe.message);
      setFields(safe.fields);
    } finally {
      lock.current = false;
      setPending(false);
    }
  }
  return { pending, error, fields, run };
}
