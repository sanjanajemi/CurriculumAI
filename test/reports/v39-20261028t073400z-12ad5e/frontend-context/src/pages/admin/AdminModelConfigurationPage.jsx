import { useEffect, useState } from 'react';
import { Settings2 } from 'lucide-react';
import { getModelConfiguration, saveModelConfiguration } from '../../api/admin';
import { adminError } from '../../utils/admin';
import Dialog from '../../components/common/Dialog';
import LoadingIndicator from '../../components/common/LoadingIndicator';

/**
 * Read independent Tier 1/Tier 2 generation choices and confirm changes before saving.
 * Loading/error feedback stays on this page; model IDs are sent through the existing
 * CSRF/session transport. No browser provider calls, secrets or localStorage overrides.
 */
export default function AdminModelConfigurationPage() {
  const [configuration, setConfiguration] = useState(null);
  const [model, setModel] = useState('');
  const [fallbackModel, setFallbackModel] = useState('');
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    getModelConfiguration(controller.signal).then((data) => {
      if (!controller.signal.aborted) { setConfiguration(data); setModel(data.tier_1_model_id ?? ''); setFallbackModel(data.tier_2_model_id ?? ''); setError(''); setLoading(false); }
    }).catch((failure) => {
      if (!controller.signal.aborted) { setError(adminError(failure, 'AI model configuration couldn’t be loaded.')); setLoading(false); }
    });
    return () => controller.abort();
  }, [revision]);

  /** Save once after confirmation; backend validates the selection and records its audit atomically. */
  async function save() {
    if (busy) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await saveModelConfiguration(model, fallbackModel);
      setConfiguration(result); setModel(result.tier_1_model_id); setFallbackModel(result.tier_2_model_id); setConfirming(false);
      setNotice('Model configuration saved. Future answers will use the selected models.');
    } catch (failure) {
      setError(adminError(failure, 'The model change couldn’t be saved. Please try again.'));
    } finally { setBusy(false); }
  }
  const selected = configuration?.options.find((option) => option.id === model);
  const fallbackSelected = configuration?.options.find((option) => option.id === fallbackModel);
  return <div className="admin-model-configuration">
    <div className="admin-page-heading"><div><p className="admin-eyebrow"><Settings2 size={16} aria-hidden="true" />GENERATION SETTINGS</p><h1>AI Model Configuration</h1><p>Choose separate models for course-grounded and external answers.</p></div></div>
    {loading ? <LoadingIndicator /> : !configuration ? <div className="admin-feedback error" role="alert">{error}<button className="admin-text-button" onClick={() => { setLoading(true); setRevision((value) => value + 1); }}>Try again</button></div> : <>
      {notice && <p className="admin-feedback" role="status">{notice}</p>}
      {error && !confirming && <p className="admin-feedback error" role="alert">{error}</p>}
      <form className="admin-account-form" onSubmit={(event) => { event.preventDefault(); setError(''); setNotice(''); setConfirming(true); }}>
        <h2>Tier 1 · Course-grounded answers</h2><p>Current model: <strong>{configuration.tier_1_model_id ?? 'Not configured'}</strong> · {configuration.source === 'database' ? 'Administrator selection' : 'Environment default'}</p>
        <div className="form-field"><label htmlFor="generation-model">Tier 1 model</label><select id="generation-model" className="input" value={model} onChange={(event) => { setModel(event.target.value); setNotice(''); }} disabled={busy} required aria-describedby="generation-model-help">
          <option value="" disabled>Select a model</option>{configuration.options.map((option) => <option value={option.id} key={option.id}>{option.display_name} ({option.id})</option>)}
        </select></div>
        <h2>Tier 2 · External answers</h2><p>Current model: <strong>{configuration.tier_2_model_id ?? 'Not configured'}</strong> · {configuration.tier_2_source === 'database' ? 'Administrator selection' : 'Environment default'}</p>
        <div className="form-field"><label htmlFor="fallback-model">Tier 2 model</label><select id="fallback-model" className="input" value={fallbackModel} onChange={(event) => { setFallbackModel(event.target.value); setNotice(''); }} disabled={busy} required aria-describedby="generation-model-help">
          <option value="" disabled>Select a model</option>{configuration.options.map((option) => <option value={option.id} key={option.id}>{option.display_name} ({option.id})</option>)}
        </select></div>
        <p id="generation-model-help">Choose a model to balance running cost, response speed and answer quality. GPT-5.4 nano and GPT-5.4 mini are lower-cost options.</p>
        <p>Changes apply to future answers for all users. Existing chats remain unchanged.</p>
        <button className="admin-button primary" type="submit" disabled={busy || !selected || !fallbackSelected || (model === configuration.tier_1_model_id && fallbackModel === configuration.tier_2_model_id)}>Save Changes</button>
      </form>
    </>}
    {confirming && <Dialog title="Change generation model?" onClose={() => setConfirming(false)} busy={busy}>
      <p>Use <strong>{selected?.display_name}</strong> ({model}) for Tier 1 and <strong>{fallbackSelected?.display_name}</strong> ({fallbackModel}) for Tier 2? Changes apply to future answers for all users and may affect running cost, response speed and answer quality.</p>
      {error && <p className="admin-feedback error" role="alert">{error}</p>}
      <div className="admin-dialog-actions"><button className="admin-button quiet" disabled={busy} onClick={() => setConfirming(false)}>Cancel</button><button className="admin-button primary" disabled={busy} onClick={save}>{busy ? 'Saving…' : 'Confirm change'}</button></div>
    </Dialog>}
  </div>;
}
