import { useCallback, useEffect, useRef, useState } from 'react';
import { uploadSource } from '../api/knowledge';
import { validateSourceFile, adminError } from '../utils/admin';
import { hashSourceFile } from '../utils/fileHash';

/**
 * Own File references, sequential worker hashing and one-at-a-time HTTP transfers above the dialog.
 * @param {boolean} enabled Allows new work only for the verified, non-logging-out admin session.
 * @param {Function} onSubmitted Refreshes source views after each confirmed upload acceptance.
 * @param {Function} onComplete Closes the dialog only after all rows were accepted, not indexed.
 * @returns {object} items carry selection/hash/transfer errors and statuses; add/start/retry/remove/
 * clearFinished edit the queue. selected/checking/running/pending drive controls and the shell banner.
 * Local/backend duplicates release File references; failed retained transfers can be retried while
 * other files continue. Unmount aborts workers/requests; closing only the dialog preserves this hook.
 */
export default function useUploadQueue(enabled, onSubmitted, onComplete) {
  const [items, setItems] = useState([]);
  const inFlight = useRef(null);
  const hashInFlight = useRef(null);
  const submitCallback = useRef(onSubmitted);
  const completeCallback = useRef(onComplete);
  useEffect(() => { submitCallback.current = onSubmitted; }, [onSubmitted]);
  useEffect(() => { completeCallback.current = onComplete; }, [onComplete]);
  useEffect(() => () => { inFlight.current?.controller.abort(); hashInFlight.current?.controller.abort(); }, []);
  useEffect(() => {
    if (!enabled || hashInFlight.current) return;
    const item = items.find((entry) => entry.status === 'checking');
    if (!item) return;
    const controller = new AbortController();
    hashInFlight.current = { id: item.id, controller };
    hashSourceFile(item.file, controller.signal).then((hash) => {
      if (controller.signal.aborted) return;
      setItems((old) => {
        // Compare bytes, including renamed selections; local duplicate rows do
        // not become reservations when their original selection is removed.
        const duplicate = old.some((entry) => entry.id !== item.id && entry.hash === hash && entry.duplicateKind !== 'local');
        return old.map((entry) => entry.id === item.id ? {
          ...entry, hash, status: duplicate ? 'duplicate' : 'selected',
          duplicateKind: duplicate ? 'local' : null,
          file: duplicate ? null : entry.file,
          error: duplicate ? 'This file is already selected in this upload batch.' : '',
        } : entry);
      });
    }).catch(() => {
      if (!controller.signal.aborted) setItems((old) => old.map((entry) => entry.id === item.id
        ? { ...entry, status: 'failed', error: 'File checking could not be completed. Select the file again.', file: null } : entry));
    }).finally(() => {
      hashInFlight.current = null;
      if (!controller.signal.aborted) setItems((old) => [...old]);
    });
  }, [enabled, items]);
  useEffect(() => {
    if (!enabled || inFlight.current) return;
    const item = items.find((entry) => entry.status === 'waiting');
    if (!item) {
      // A rejected selection or failed transfer keeps the batch available for
      // review/retry. Clear File references and close only after every acceptance.
      if (items.length && items.every((entry) => entry.status === 'submitted')) {
        setItems([]);
        completeCallback.current();
      }
      return;
    }
    const controller = new AbortController();
    inFlight.current = { id: item.id, controller };
    setItems((old) => old.map((entry) => entry.id === item.id ? { ...entry, status: 'uploading' } : entry));
    uploadSource(item.file, controller.signal).then(() => {
      if (controller.signal.aborted) return;
      // Release accepted File references; backend ingestion has its own status.
      setItems((old) => old.map((entry) => entry.id === item.id ? { ...entry, status: 'submitted', file: null } : entry));
      submitCallback.current();
    }).catch((error) => {
      const duplicate = error.status === 409 && error.code === 'DUPLICATE_SOURCE';
      if (!controller.signal.aborted) setItems((old) => old.map((entry) => entry.id === item.id ? {
        ...entry, status: duplicate ? 'duplicate' : 'failed', duplicateKind: duplicate ? 'backend' : null,
        file: duplicate ? null : entry.file,
        error: error.fields?.file || adminError(error, 'Submission wasn’t confirmed. Check the source list before retrying.'),
      } : entry));
    }).finally(() => {
      inFlight.current = null;
      if (!controller.signal.aborted) setItems((old) => [...old]);
    });
  }, [enabled, items]);
  /** Snapshot a FileList, validate metadata and enqueue hashing; selection alone never uploads. */
  const add = useCallback((files) => {
    // FileList is live: snapshot it before resetting the picker, rather than
    // reading it later inside React's deferred state updater.
    const entries = Array.from(files, (file) => {
      const error = validateSourceFile(file);
      return { id: crypto.randomUUID(), name: file.name, size: file.size, file: error ? null : file, status: error ? 'failed' : 'checking', error };
    });
    setItems((old) => [...old, ...entries]);
  }, []);
  // Selection and submission are separate: opening the native picker never
  // starts a network mutation. One deliberate action starts the selected batch.
  const start = () => setItems((old) => old.some((item) => item.status === 'checking') ? old
    : old.map((item) => item.status === 'selected' ? { ...item, status: 'waiting' } : item));
  // Retry only a retained transfer. Rejected files need reselection; persisted
  // sources with FAILED ingestion use the separate server-side retry action.
  const retry = (id) => setItems((old) => old.map((item) => item.id === id && item.file && item.status === 'failed' ? { ...item, status: 'waiting', error: '' } : item));
  const remove = (id) => {
    if (hashInFlight.current?.id === id) hashInFlight.current.controller.abort();
    setItems((old) => old.filter((item) => item.id !== id || ['waiting', 'uploading'].includes(item.status)));
  };
  const clearFinished = () => setItems((old) => old.filter((item) => ['checking', 'selected', 'waiting', 'uploading'].includes(item.status)));
  return { items, add, start, retry, remove, clearFinished,
    selected: items.filter((item) => item.status === 'selected').length,
    checking: items.some((item) => item.status === 'checking'),
    running: items.some((item) => ['waiting', 'uploading'].includes(item.status)),
    pending: items.filter((item) => ['selected', 'waiting', 'uploading'].includes(item.status)).length };
}
