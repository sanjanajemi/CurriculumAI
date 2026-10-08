import { useEffect, useState } from 'react';
import { AnimatePresence, motion as Motion, useReducedMotion } from 'framer-motion';
import CurriculumAIIcon from '../branding/CurriculumAIIcon';
import CurriculumAIWordmark from '../branding/CurriculumAIWordmark';

const SEEN = 'curriculumai.startup-seen';
let seenInMemory = false;
function alreadySeen() {
  try { return seenInMemory || sessionStorage.getItem(SEEN) === '1'; } catch { return seenInMemory; }
}

/** The single sessionStorage flag is presentation only; it contains no identity or authentication material. */
export default function Startup({ children }) {
  const [show, setShow] = useState(() => !alreadySeen());
  const reduced = useReducedMotion();
  useEffect(() => {
    if (!show) return;
    seenInMemory = true;
    try { sessionStorage.setItem(SEEN, '1'); } catch { /* Restricted storage still permits opening the app. */ }
    const timer = setTimeout(() => setShow(false), reduced ? 180 : 1550);
    return () => clearTimeout(timer);
  }, [show, reduced]);
  useEffect(() => {
    if (!show) document.getElementById('page-title')?.focus({ preventScroll: true });
  }, [show]);
  return <>
    <div inert={show || undefined} aria-hidden={show || undefined}>{children}</div>
    <AnimatePresence>{show && <Motion.div className="startup" role="status" aria-label="Opening CurriculumAI" data-testid="startup" exit={{ opacity: 0 }} transition={{ duration: reduced ? 0 : 0.22, ease: [0.22, 1, 0.36, 1] }}>
      <div className="startup-content brand-dark">
        <Motion.div className="startup-light" aria-hidden="true" initial={reduced ? false : { opacity: 0, x: -36 }} animate={reduced ? { opacity: 0, x: 0 } : { opacity: [0, 0.65, 0], x: [-36, 10, 40] }} transition={{ duration: reduced ? 0 : 1.45, ease: 'easeInOut' }} />
        <Motion.div className="startup-emblem" initial={reduced ? false : { opacity: 0, scale: 0.94, filter: 'blur(4px)' }} animate={{ opacity: 1, scale: 1, filter: 'blur(0px)' }} transition={{ duration: reduced ? 0 : 0.72, ease: [0.22, 1, 0.36, 1] }}><CurriculumAIIcon size={100} /></Motion.div>
        <Motion.div initial={reduced ? false : { opacity: 0, y: 7, filter: 'blur(2px)' }} animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }} transition={{ delay: reduced ? 0 : 0.45, duration: reduced ? 0 : 0.48, ease: [0.22, 1, 0.36, 1] }}><CurriculumAIWordmark /></Motion.div>
      </div>
    </Motion.div>}</AnimatePresence>
  </>;
}
