import { useEffect, useState } from 'react';
import { getProfile } from '../api/admin';
import { adminError } from '../utils/admin';

/**
 * Fetch the current administrator's own safe profile, cancelling reads on reload/unmount.
 * @returns {object} profile is null until loaded; error is safe display text; reload requests
 * another read without first clearing the previous profile. No other user's data is requested.
 */
export default function useAdminProfile() {
  const [profile, setProfile] = useState(null);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    getProfile(controller.signal).then((data) => {
      if (!controller.signal.aborted) { setProfile(data); setError(''); }
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(adminError(failure, 'Your account couldn’t be loaded. Please try again.'));
    });
    return () => controller.abort();
  }, [revision]);
  return { profile, error, reload: () => setRevision((value) => value + 1) };
}
