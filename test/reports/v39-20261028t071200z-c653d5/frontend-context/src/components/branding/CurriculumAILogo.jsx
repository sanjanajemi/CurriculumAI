import CurriculumAIIcon from './CurriculumAIIcon';
import CurriculumAIWordmark from './CurriculumAIWordmark';

/** Compact and stacked variants share the same emblem on light or dark surfaces. */
export default function CurriculumAILogo({ dark = false, stacked = false, size = 44 }) {
  return <span className={`brand ${dark ? 'brand-dark' : ''} ${stacked ? 'brand-stacked' : ''}`}>
    <CurriculumAIIcon size={size} /><CurriculumAIWordmark />
  </span>;
}
