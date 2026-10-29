import { Component } from 'react';

/**
 * Last-resort React boundary for descendant render/lazy-module failures.
 * Retain only a failure flag and offer a full reload without exposing exception details.
 * Ordinary rejected API requests and event-handler errors must be handled by their callers.
 */
export default class AppErrorBoundary extends Component {
  state = { failed: false };

  /** Retain only a failure flag: exception messages may contain private application data. */
  static getDerivedStateFromError() {
    return { failed: true };
  }

  /** Reload clears potentially inconsistent in-memory state; Django remains the session authority. */
  render() {
    if (this.state.failed) return <main className="app-recovery" id="main"><div role="alert">
      <h1>Let’s try that again.</h1><p>CurriculumAI couldn’t display this page. Reload to continue.</p>
      <button className="button button-primary" onClick={() => window.location.reload()}>Reload CurriculumAI</button>
    </div></main>;
    return this.props.children;
  }
}
