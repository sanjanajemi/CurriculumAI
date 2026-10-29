import { useEffect, useState } from 'react';
import Dialog from '../common/Dialog';
import LoadingIndicator from '../common/LoadingIndicator';
import SourceStatusBadge from './SourceStatusBadge';
import ProcessingProgress from './ProcessingProgress';
import { UndoDeletion } from './SourceTable';
import { getSource } from '../../api/knowledge';
import { adminError, sourceName, stageLabel, needsSourceRefresh, SOURCE_POLL_MS } from '../../utils/admin';

/**
 * Seed a modal from the selected source row, then fetch fresh metadata and aggregate usage.
 * revision invalidates reads after shell mutations; active states poll serially while visible.
 * Cleanup aborts requests/timers/listeners, and errors provide explicit retry rather than silently
 * continuing polling. Lifecycle buttons call shell actions; no chunks or individual chats are read.
 */
export default function SourceDetails({ initial, onClose, onRetry, onDelete, onUndo, busyId, revision }) {
  const [source, setSource] = useState(initial); const [loading, setLoading] = useState(true); const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let stopped = false; let timer; let running = false; let controller;
    const read = async () => {
      if (stopped || running || document.visibilityState === 'hidden') return;
      running = true; controller = new AbortController();
      try {
        const result = await getSource(initial.id, controller.signal);
        if (!stopped) { setSource(result); setError(''); if (needsSourceRefresh({ results: [result] })) timer = setTimeout(read, SOURCE_POLL_MS); }
      } catch (failure) { if (!stopped) setError(adminError(failure, 'Source details couldn’t be refreshed. Please try again.')); }
      finally { running = false; if (!stopped) setLoading(false); }
    };
    const visible = () => { clearTimeout(timer); if (document.visibilityState !== 'hidden') read(); };
    read(); document.addEventListener('visibilitychange', visible);
    return () => { stopped = true; controller?.abort(); clearTimeout(timer); document.removeEventListener('visibilitychange', visible); };
  }, [initial.id, revision, attempt]);
  return <Dialog title="Source details" onClose={onClose} className="admin-source-dialog"><div className="admin-detail-title"><span>{source.source_type === 'WEBSITE' ? 'Website' : source.source_type}</span><h3>{sourceName(source)}</h3><SourceStatusBadge status={source.status} /></div>
    {loading && <LoadingIndicator />}{error && <p role="alert" className="admin-feedback error">{error}<button className="admin-text-button" onClick={() => setAttempt((value) => value + 1)}>Refresh details</button></p>}
    {!error && <><dl className="admin-detail-data">{source.original_filename && <><dt>Original filename</dt><dd>{source.original_filename}</dd></>}{source.source_url && <><dt>Website URL</dt><dd>{source.source_url}</dd></>}<dt>Uploaded</dt><dd>{new Date(source.uploaded_at).toLocaleString()}</dd><dt>Users who used this source</dt><dd>{source.distinct_user_count ?? '—'}</dd><dt>Conversations using this source</dt><dd>{source.conversation_count ?? '—'}</dd></dl>
      <p className="admin-caption">Usage is aggregated from course-grounded citations. Individual user activity remains private.</p>
      {source.status === 'PROCESSING' && <ProcessingProgress stage={source.current_stage} />}
      {source.status === 'QUEUED' && <p className="admin-feedback">Waiting for backend processing. You can close this page.</p>}
      {source.status === 'FAILED' && <div className="admin-feedback error"><h4>Processing stopped{stageLabel(source.failed_stage) ? ` · ${stageLabel(source.failed_stage)}` : ''}</h4><p>{source.error_message || 'The source could not be processed.'}</p><p>Retry starts the full processing pipeline again.</p><button className="admin-button" disabled={busyId === source.id} onClick={() => onRetry(source)}>Retry processing</button></div>}
      {source.status === 'PENDING_DELETION' && <div className="admin-feedback warning"><strong>Scheduled for deletion</strong><p>This source is excluded from new answers. Historical citations remain.</p><UndoDeletion source={source} onUndo={onUndo} busy={busyId === source.id} /></div>}
      {source.status !== 'PENDING_DELETION' && <div className="admin-detail-footer"><button className="admin-button danger-outline" disabled={busyId === source.id} onClick={() => onDelete(source)}>Delete source</button></div>}
    </>}
  </Dialog>;
}
