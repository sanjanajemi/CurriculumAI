import { useEffect, useRef } from 'react';
import { motion as Motion, useReducedMotion } from 'framer-motion';

/**
 * Shared auth-page heading and content surface with an optional progress indicator/style class.
 * Changing title updates document.title and focuses the heading without scrolling. Entrance
 * motion respects the user's preference; child pages own all validation and API operations.
 */
export default function AuthCard({ title, description, eyebrow, children, progress, className = '' }) {
  const titleRef = useRef(null);
  const reduced = useReducedMotion();
  useEffect(() => { titleRef.current?.focus({ preventScroll: true }); document.title = `${title} · CurriculumAI`; }, [title]);
  return <Motion.section className={`auth-card${className ? ` ${className}` : ''}`} initial={reduced ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: reduced ? 0 : 0.24 }} aria-labelledby="page-title">
    {progress}
    <div className="card-heading">{eyebrow && <p className="eyebrow form-eyebrow">{eyebrow}</p>}<h1 ref={titleRef} id="page-title" tabIndex={-1}>{title}</h1><p className="card-description">{description}</p></div>
    {children}
  </Motion.section>;
}
