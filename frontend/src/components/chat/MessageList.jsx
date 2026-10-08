import Markdown from 'react-markdown';
import { BookOpen, Globe2 } from 'lucide-react';
import CurriculumAIIcon from '../branding/CurriculumAIIcon';
import CitationList from './CitationList';
import { answerBody, answerNotice } from '../../utils/chat';

// External images could disclose a student's visit to a third party. Render their
// alternative text only; raw HTML is ignored and no code execution is available.
const markdownComponents = {
  img: ({ alt }) => <span>{alt}</span>,
  a: ({ href, children }) => /^https?:\/\//i.test(href ?? '')
    ? <a href={href} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{children}</a> : <span>{children}</span>,
};

export function TierBadge({ tier }) {
  const grounded = tier === 'TIER_1';
  return <span className={`tier-badge ${grounded ? 'tier-course' : 'tier-external'}`}>{grounded ? <BookOpen size={13} /> : <Globe2 size={13} />}{grounded ? 'Course Materials · Tier 1' : 'External AI · Tier 2'}</span>;
}

/** Model text is rendered as safe Markdown, while only backend citations establish provenance. */
export default function MessageList({ messages, pending }) {
  return <section className="message-list" aria-label="Conversation messages">
    {messages.map((message) => <article className={`chat-message ${message.role === 'user' ? 'user-message' : 'assistant-message'}`} key={message.id} aria-label={message.role === 'user' ? 'Your question' : 'CurriculumAI answer'}>
      {message.role === 'user' ? <><div className="message-author">YOU</div><div className="user-message-text">{message.content}</div></> : <>
        <div className="assistant-heading"><CurriculumAIIcon size={28} /><span>CurriculumAI</span>{message.tier && <TierBadge tier={message.tier} />}</div>
        {message.tier === 'TIER_2' && <p className="fallback-notice">{answerNotice(message)}</p>}
        <div className="answer-markdown"><Markdown skipHtml components={markdownComponents}>{answerBody(message)}</Markdown></div>
        {message.tier === 'TIER_1' && <CitationList citations={message.citations} />}
      </>}
    </article>)}
    {pending && <div className="answer-loading" role="status"><CurriculumAIIcon size={27} /><span className="sr-only">CurriculumAI is preparing an answer.</span><span className="answer-dots" aria-hidden="true"><i /><i /><i /></span></div>}
  </section>;
}
