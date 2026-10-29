import { useId } from 'react';

/**
 * Render the original scalable emblem with a per-instance gradient ID to avoid SVG collisions.
 * size sets both dimensions; the icon is decorative, so its parent supplies any accessible name.
 * The open C/connected nodes represent learning connections, independently of answer tiers.
 */
export default function CurriculumAIIcon({ className = '', size = 44 }) {
  const gradient = useId();
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" aria-hidden="true" className={`brand-icon ${className}`}>
      <defs><linearGradient id={gradient} x1="10" y1="56" x2="54" y2="8" gradientUnits="userSpaceOnUse"><stop stopColor="#2563EB" /><stop offset="1" stopColor="#38BDF8" /></linearGradient></defs>
      <rect x=".75" y=".75" width="62.5" height="62.5" rx="18" fill="#101C33" stroke="#2C4771" strokeWidth="1.5" />
      <path d="M45 17.5a20 20 0 1 0 0 29" stroke={`url(#${gradient})`} strokeWidth="5.5" strokeLinecap="round" />
      <path d="M45 17.5 32 32l13 14.5" stroke="#60A5FA" strokeWidth="1.3" strokeDasharray="2 3.5" />
      <circle cx="32" cy="32" r="3" fill="#EFF6FF" />
      <circle cx="45" cy="17.5" r="3.5" fill="#38BDF8" />
      <circle cx="45" cy="46.5" r="3.5" fill="#60A5FA" />
    </svg>
  );
}
