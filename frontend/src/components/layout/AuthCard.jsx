import { useEffect, useRef } from 'react';
import { motion as Motion, useReducedMotion } from 'framer-motion';

export default function AuthCard({ title, description, eyebrow, children, progress }) {
  const titleRef = useRef(null);
  const reduced = useReducedMotion();
  useEffect(() => { titleRef.current?.focus({ preventScroll: true }); document.title = `${title} · CurriculumAI`; }, [title]);
  return <Motion.section className="auth-card" initial={reduced ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: reduced ? 0 : 0.24 }} aria-labelledby="page-title">
    {progress}
    <div className="card-heading">{eyebrow && <p className="eyebrow form-eyebrow">{eyebrow}</p>}<h1 ref={titleRef} id="page-title" tabIndex={-1}>{title}</h1><p className="card-description">{description}</p></div>
    {children}
  </Motion.section>;
}
