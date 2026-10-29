import { useRef, useState } from 'react';
import { ApiError } from '../api/client';

/**
 * Share asynchronous form submission feedback without owning the form's input values.
 * @returns {object} pending disables controls; error is form-level text; fields maps input
 * names to validation messages; run validates and invokes one mutation at a time.
 * Unknown exceptions become a generic ApiError, so internal details are not rendered.
 */
export default function useForm() {
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(null);
  const [fields, setFields] = useState({});

  /**
   * Validate local fields and run one asynchronous submission, publishing UI feedback.
   * @param {Function} action Async mutation, invoked only when local validation is empty.
   * @param {object} [validation] Field-error map; any entries prevent the API call.
   * @returns {Promise<void>} Publishes success/failure state; does not rethrow action errors.
   * The ref locks immediately, before React renders disabled controls, to reject rapid duplicates.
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
