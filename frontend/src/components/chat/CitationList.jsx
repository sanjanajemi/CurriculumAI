import { BookOpen, ChevronDown } from 'lucide-react';
import { citationMarker } from '../../utils/chat';

/** Citation snapshots remain useful after source deletion. No private file URL is guessed. */
export default function CitationList({ citations }) {
  if (!citations?.length) return null;
  return <section className="citation-list" aria-label="Course citations"><p className="citation-heading"><BookOpen size={14} /> Course references</p>
    {citations.map((citation, index) => <details className="citation-card" key={`${citation.position}-${index}`}>
      <summary><span className="citation-marker">{citationMarker(citation)}</span><span className="citation-summary"><strong>{citation.source_title_snapshot || 'Course source'}</strong>
        <small>{[citation.page_number_snapshot != null && `Page ${citation.page_number_snapshot}`, citation.slide_number_snapshot != null && `Slide ${citation.slide_number_snapshot}`, citation.locator_snapshot].filter(Boolean).join(' · ')}</small>
      </span><ChevronDown size={16} /></summary>
      <div className="citation-details">
        {citation.original_filename_snapshot && <p><span>Document</span>{citation.original_filename_snapshot}</p>}
        {citation.source_type_snapshot && <p><span>Source type</span>{citation.source_type_snapshot}</p>}
        {citation.source_url_snapshot && <p><span>URL</span><span className="citation-url">{citation.source_url_snapshot}</span></p>}
        {citation.source_available === false && <p className="source-unavailable">Source no longer available</p>}
        {!citation.original_filename_snapshot && !citation.source_type_snapshot && !citation.source_url_snapshot && citation.source_available !== false && <p>Reference information is shown above.</p>}
      </div>
    </details>)}
  </section>;
}
