import { useState } from 'react';
import { UploadCloud, CheckCircle2, Globe, FileUp } from 'lucide-react';
import Dialog from '../common/Dialog';
import FormField from '../common/FormField';
import Button from '../common/Button';
import { registerWebsite } from '../../api/knowledge';
import { websiteError, adminError } from '../../utils/admin';

/**
 * Validate URL shape and register one website with an optional title through the source API.
 * Keep field/general errors locally; clear accepted values and notify the shell to refresh.
 * DNS/SSRF checks and subsequent fetching/extraction belong to Django, not this form.
 */
function WebsiteSourceForm({ onSubmitted }) {
  const [url, setUrl] = useState(''); const [title, setTitle] = useState('');
  const [busy, setBusy] = useState(false); const [errors, setErrors] = useState({}); const [notice, setNotice] = useState('');
  const submit = async (event) => {
    event.preventDefault(); setNotice('');
    const invalid = websiteError(url.trim());
    if (invalid) { setErrors({ source_url: invalid }); return; }
    setBusy(true); setErrors({});
    try {
      await registerWebsite({ source_url: url.trim(), ...(title.trim() ? { title: title.trim() } : {}) });
      setUrl(''); setTitle(''); setNotice('Website submitted. Backend processing is queued.'); onSubmitted();
    } catch (error) { setErrors({ ...error.fields, general: adminError(error, 'The website wasn’t accepted. Check that it is a valid public URL and try again.') }); }
    finally { setBusy(false); }
  };
  return <section className="admin-website"><h3><Globe size={18} aria-hidden="true" />Register a website</h3><p>One public page per source. The server checks the address before processing.</p><form onSubmit={submit} noValidate>
    <FormField name="source_url" label="Website URL" type="url" value={url} onChange={(event) => setUrl(event.target.value)} maxLength={2048} placeholder="https://example.edu/programming" error={errors.source_url} disabled={busy} />
    <FormField name="website-title" label="Title (optional)" value={title} onChange={(event) => setTitle(event.target.value)} maxLength={255} error={errors.title} disabled={busy} />
    {errors.general && <p className="admin-feedback error" role="alert">{errors.general}</p>}{notice && <p className="admin-feedback" role="status">{notice}</p>}
    <Button type="submit" pending={busy}>Register website</Button>
  </form></section>;
}

/**
 * Present useUploadQueue's file picker/dropzone, checking/transfer states and explicit upload/retry actions.
 * The shell owns the queue, so closing preserves selected Files and does not stop accepted ingestion.
 * suspended keeps the native input mounted across identity rechecks. WebsiteSourceForm has separate
 * submission state; browser 'submitted' confirms source acceptance, not backend indexing completion.
 */
export default function UploadPanel({ queue, onClose, onSubmitted, suspended = false }) {
  const [dragging, setDragging] = useState(false);
  return <Dialog title="Add knowledge sources" className="admin-upload-dialog" onClose={onClose} suspended={suspended}>
    <p className="admin-dialog-intro">Add course materials for users to learn from. Each source is submitted separately.</p>
    <section aria-labelledby="file-upload-title"><h3 id="file-upload-title"><FileUp size={18} aria-hidden="true" />Upload documents</h3>
      <div className={`admin-dropzone ${dragging ? 'dragging' : ''}`} onDragOver={(event) => { event.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={(event) => { event.preventDefault(); setDragging(false); queue.add(event.dataTransfer.files); }}>
        <UploadCloud size={32} aria-hidden="true" /><strong>Course materials, ready to share</strong><span>PDF, PowerPoint (.pptx) or Word (.docx) · Up to 200 MB each</span>
        <label className="admin-file-picker">Choose files<input aria-label="Choose course files" type="file" accept=".pdf,.pptx,.docx" multiple onChange={(event) => { queue.add(event.target.files); event.target.value = ''; }} /></label><small>or drag and drop here</small>
      </div>
      {queue.items.length > 0 && <div className="admin-upload-queue"><div className="admin-section-heading"><h4>Submission queue</h4><button className="admin-text-button" onClick={queue.clearFinished}>Clear finished</button></div><p>Review your selection, then choose Upload files. Transfers run one at a time; backend processing continues after submission.</p><ul aria-label="File submission queue">{queue.items.map((item) => <li key={item.id}><div><strong title={item.name}>{item.name}</strong><small>{(item.size / (1000 * 1000)).toFixed(1)} MB</small>{item.error && <p className="field-error" role="alert">{item.error}</p>}</div><span className={`upload-state upload-${item.status}`}>{item.status === 'submitted' && <CheckCircle2 size={15} aria-hidden="true" />}{item.status === 'submitted' ? 'Submitted' : item.status === 'uploading' ? 'Uploading…' : item.status === 'checking' ? 'Checking file…' : item.status === 'duplicate' ? (item.duplicateKind === 'local' ? 'Duplicate selected' : 'Already uploaded') : item.status === 'waiting' ? 'Waiting' : item.status === 'selected' ? 'Ready to upload' : 'Failed'}</span>{item.status === 'failed' && item.file && <button className="admin-text-button" onClick={() => queue.retry(item.id)}>Retry upload</button>}{['checking', 'selected', 'failed', 'duplicate'].includes(item.status) && <button className="admin-text-button" aria-label={`Remove ${item.name}`} onClick={() => queue.remove(item.id)}>Remove</button>}</li>)}</ul><Button type="button" onClick={queue.start} disabled={!queue.selected || queue.running || queue.checking}>Upload files</Button></div>}
      <p className="sr-only" role="status">{queue.items.filter((item) => item.status === 'submitted').length} submitted. {queue.pending} selected, waiting or uploading. {queue.items.filter((item) => item.status === 'checking').length} checking. {queue.items.filter((item) => item.status === 'duplicate').length} duplicates. {queue.items.filter((item) => item.status === 'failed').length} failed.</p>
    </section><WebsiteSourceForm onSubmitted={onSubmitted} />
  </Dialog>;
}
