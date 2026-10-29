import { Check, Circle, LoaderCircle } from 'lucide-react';
import { PROCESSING_STAGES } from '../../utils/admin';
/**
 * Map the server's current stage onto the shared ordered pipeline labels.
 * Earlier steps appear complete, the current step is announced, and later/unknown steps wait;
 * this display does not estimate percentages/time or advance source status itself.
 */
export default function ProcessingProgress({ stage }) {
  const current = PROCESSING_STAGES.findIndex(([key]) => key === stage);
  return <ol className="admin-stages" aria-label="Processing stages">{PROCESSING_STAGES.map(([key, label], index) => {
    const state = index < current ? 'Complete' : index === current ? 'Current stage' : 'Waiting';
    const Icon = index < current ? Check : index === current ? LoaderCircle : Circle;
    return <li key={key} data-stage={state} aria-current={index === current ? 'step' : undefined}><Icon size={16} aria-hidden="true" /><span>{label}</span><small>{state}</small></li>;
  })}</ol>;
}
