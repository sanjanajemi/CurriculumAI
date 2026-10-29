import { Link } from 'react-router-dom';
import { BookOpen, ShieldCheck } from 'lucide-react';
import CurriculumAILogo from '../branding/CurriculumAILogo';

/**
 * Frame authentication/recovery children with shared branding, responsive navigation and main landmark.
 * The child AuthCard supplies page content; this layout neither checks identity nor submits forms.
 * CSS selects the login-only entry treatment without changing registration/recovery responsibilities.
 */
export default function AuthLayout({ children }) {
  return <div className="auth-layout">
    <a className="skip-link" href="#main">Skip to content</a>
    <aside className="brand-panel" aria-label="About CurriculumAI">
      <Link to="/" className="logo-link" aria-label="CurriculumAI home"><CurriculumAILogo dark /></Link>
      <div className="brand-story">
        <p className="eyebrow"><span className="eyebrow-line" /> YOUR COURSE. YOUR CURIOSITY.</p>
        <h2>Less confusion.<br />More <span>understanding.</span></h2>
        <p className="brand-description">Ask programming questions with answers grounded in your course materials.</p>
        <div className="knowledge-illustration" aria-hidden="true">
          <div className="illustration-orbit orbit-one" /><div className="illustration-orbit orbit-two" />
          <div className="illustration-center"><BookOpen size={31} strokeWidth={1.3} /></div>
          <div className="illustration-node node-one" /><div className="illustration-node node-two" /><div className="illustration-node node-three" />
          <span className="illustration-caption">From questions to clarity</span>
        </div>
        <div className="brand-principles"><span><BookOpen size={16} /> Course focused</span><span><ShieldCheck size={16} /> Privacy minded</span></div>
      </div>
    </aside>
    <div className="auth-surface">
      <header className="auth-header"><Link to="/" className="mobile-brand logo-link" aria-label="CurriculumAI home"><CurriculumAILogo size={35} /></Link></header>
      <main id="main" className="auth-main">{children}</main>
      <footer className="auth-footer">CurriculumAI</footer>
    </div>
  </div>;
}
