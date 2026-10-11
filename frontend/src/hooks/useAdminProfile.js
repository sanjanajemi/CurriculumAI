/** Fetch only the session owner's safe profile. Abort stale reads on page departure. */
import { useEffect, useState } from 'react';
import { getProfile } from '../api/admin';
import { adminError } from '../utils/admin';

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
