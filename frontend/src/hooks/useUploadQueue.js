/** Files stay in memory; closing the upload dialog does not interrupt sequential submission. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { uploadSource } from '../api/knowledge';
import { validateSourceFile, adminError } from '../utils/admin';

export default function useUploadQueue(enabled, onSubmitted, onComplete) {
  const [items, setItems] = useState([]);
  const inFlight = useRef(null);
  const submitCallback = useRef(onSubmitted);
  const completeCallback = useRef(onComplete);
  useEffect(() => { submitCallback.current = onSubmitted; }, [onSubmitted]);
  useEffect(() => { completeCallback.current = onComplete; }, [onComplete]);
  useEffect(() => () => { inFlight.current?.controller.abort(); }, []);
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
      if (!controller.signal.aborted) setItems((old) => old.map((entry) => entry.id === item.id ? { ...entry, status: 'failed', error: error.fields?.file || adminError(error, 'Submission wasn’t confirmed. Check the source list before retrying.') } : entry));
    }).finally(() => {
      inFlight.current = null;
      if (!controller.signal.aborted) setItems((old) => [...old]);
    });
  }, [enabled, items]);
  const add = useCallback((files) => {
    // FileList is live: snapshot it before resetting the picker, rather than
    // reading it later inside React's deferred state updater.
    const entries = Array.from(files, (file) => {
      const error = validateSourceFile(file);
      return { id: crypto.randomUUID(), name: file.name, size: file.size, file: error ? null : file, status: error ? 'failed' : 'selected', error };
    });
    setItems((old) => [...old, ...entries]);
  }, []);
  // Selection and submission are separate: opening the native picker never
  // starts a network mutation. One deliberate action starts the selected batch.
  const start = () => setItems((old) => old.map((item) => item.status === 'selected' ? { ...item, status: 'waiting' } : item));
  const retry = (id) => setItems((old) => old.map((item) => item.id === id && item.file && item.status === 'failed' ? { ...item, status: 'waiting', error: '' } : item));
  const remove = (id) => setItems((old) => old.filter((item) => item.id !== id || ['waiting', 'uploading'].includes(item.status)));
  const clearFinished = () => setItems((old) => old.filter((item) => ['selected', 'waiting', 'uploading'].includes(item.status)));
  return { items, add, start, retry, remove, clearFinished,
    selected: items.filter((item) => item.status === 'selected').length,
    running: items.some((item) => ['waiting', 'uploading'].includes(item.status)),
    pending: items.filter((item) => ['selected', 'waiting', 'uploading'].includes(item.status)).length };
}
