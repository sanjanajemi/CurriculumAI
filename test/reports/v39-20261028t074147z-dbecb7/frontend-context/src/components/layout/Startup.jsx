import { useEffect, useState } from 'react';
import { AnimatePresence, motion as Motion, useReducedMotion } from 'framer-motion';
import CurriculumAIIcon from '../branding/CurriculumAIIcon';
import CurriculumAIWordmark from '../branding/CurriculumAIWordmark';

const SEEN = 'curriculumai.startup-seen';
let seenInMemory = false;
/** Read the presentation-only session flag, falling back to module memory if storage is restricted. */
function alreadySeen() {
  try { return seenInMemory || sessionStorage.getItem(SEEN) === '1'; } catch { return seenInMemory; }
}

/**
 * Cover already-mounted children with the once-per-tab-session logo fade, leaving them inert/hidden.
 * Reserve wordmark space until its font loads, then reveal it without scaling or blur. The normal
 * hold is 3050ms plus the exit fade; reduced motion uses 180ms. Cleanup clears the timer and ignores
 * stale font readiness; the page heading receives focus after the hold. No identity is stored here.
 */
export default function Startup({ children }) {
  const [show, setShow] = useState(() => !alreadySeen());
  const [wordmarkReady, setWordmarkReady] = useState(false);
  const reduced = useReducedMotion();
  useEffect(() => {
    let active = true;
    // Keep the reserved wordmark space empty until its font is ready, avoiding a fallback-font flash.
    const ready = document.fonts?.load('750 34px "Plus Jakarta Sans Variable"', 'CurriculumAI');
    Promise.resolve(ready).then(() => { if (active) setWordmarkReady(true); }, () => { if (active) setWordmarkReady(true); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (!show) return;
    seenInMemory = true;
    try { sessionStorage.setItem(SEEN, '1'); } catch { /* Restricted storage still permits opening the app. */ }
    const timer = setTimeout(() => setShow(false), reduced ? 180 : 3050);
    return () => clearTimeout(timer);
  }, [show, reduced]);
  useEffect(() => {
    if (!show) document.getElementById('page-title')?.focus({ preventScroll: true });
  }, [show]);
  return <>
    <div inert={show || undefined} aria-hidden={show || undefined}>{children}</div>
    <AnimatePresence>{show && <Motion.div className="startup" role="status" aria-label="Opening CurriculumAI" data-testid="startup" exit={{ opacity: 0 }} transition={{ duration: reduced ? 0 : 0.22, ease: [0.22, 1, 0.36, 1] }}>
      <div className="startup-content brand-dark">
        <Motion.div className="startup-emblem" initial={reduced ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: reduced ? 0 : 0.4, ease: 'easeOut' }}><CurriculumAIIcon size={104} /></Motion.div>
        <Motion.div className="startup-wordmark" initial={{ opacity: 0 }} animate={{ opacity: wordmarkReady ? 1 : 0 }} transition={{ duration: reduced ? 0 : 0.3, delay: reduced ? 0 : 0.15 }}><CurriculumAIWordmark /></Motion.div>
      </div>
    </Motion.div>}</AnimatePresence>
  </>;
}
