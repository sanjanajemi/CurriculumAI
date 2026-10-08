/** Show the real pipeline stage, without invented percentages or completion times. */
import { Check, Circle, LoaderCircle } from 'lucide-react';
import { PROCESSING_STAGES } from '../../utils/admin';
export default function ProcessingProgress({ stage }) {
  const current = PROCESSING_STAGES.findIndex(([key]) => key === stage);
  return <ol className="admin-stages" aria-label="Processing stages">{PROCESSING_STAGES.map(([key, label], index) => {
    const state = index < current ? 'Complete' : index === current ? 'Current stage' : 'Waiting';
    const Icon = index < current ? Check : index === current ? LoaderCircle : Circle;
    return <li key={key} data-stage={state} aria-current={index === current ? 'step' : undefined}><Icon size={16} aria-hidden="true" /><span>{label}</span><small>{state}</small></li>;
  })}</ol>;
}
