import Markdown from 'react-markdown';
import { BookOpen, Globe2 } from 'lucide-react';
import CurriculumAIIcon from '../branding/CurriculumAIIcon';
import CitationList from './CitationList';
import CopyMessageButton from './CopyMessageButton';
import { answerBody, answerNotice } from '../../utils/chat';

// External images could disclose a student's visit to a third party. Render their
// alternative text only; raw HTML is ignored and no code execution is available.
const markdownComponents = {
  img: ({ alt }) => <span>{alt}</span>,
  a: ({ href, children }) => /^https?:\/\//i.test(href ?? '')
    ? <a href={href} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{children}</a> : <span>{children}</span>,
};

/** Identify course-grounded versus external answers with text as well as visual styling. */
export function TierBadge({ tier }) {
  const grounded = tier === 'TIER_1';
  return <span className={`tier-badge ${grounded ? 'tier-course' : 'tier-external'}`}>{grounded ? <BookOpen size={13} /> : <Globe2 size={13} />}{grounded ? 'Course Materials · Tier 1' : 'Tier 2 · General AI Answer'}</span>;
}

/**
 * Render normalized user/assistant turns and a pending-answer announcement from useChat.
 * Assistant Markdown excludes raw HTML/external images and restricts clickable URL schemes.
 * Tier 2 gets its reason-specific notice; only Tier 1 displays backend citation snapshots.
 * This presentation layer neither generates answers nor validates their evidential support.
 */
export default function MessageList({ messages, pending }) {
  return <section className="message-list" aria-label="Conversation messages">
    {messages.map((message) => <article className={`chat-message ${message.role === 'user' ? 'user-message' : 'assistant-message'}`} key={message.id} aria-label={message.role === 'user' ? 'Your question' : 'CurriculumAI answer'}>
      {message.role === 'user' ? <><div className="message-author">YOU</div><div className="user-message-text">{message.content}</div></> : <>
        <div className="assistant-heading"><CurriculumAIIcon size={28} /><span>CurriculumAI</span>{message.tier && <TierBadge tier={message.tier} />}</div>
        {message.tier === 'TIER_2' && <p className="fallback-notice">{answerNotice(message)}</p>}
        <div className="answer-markdown"><Markdown skipHtml components={markdownComponents}>{answerBody(message)}</Markdown></div>
        {message.tier === 'TIER_1' && <CitationList citations={message.citations} />}
      </>}
      <CopyMessageButton text={message.role === 'user' ? message.content : answerBody(message)} kind={message.role === 'user' ? 'question' : 'answer'} />
    </article>)}
    {pending && <div className="answer-loading" role="status"><CurriculumAIIcon size={27} /><span className="sr-only">CurriculumAI is preparing an answer.</span><span className="answer-dots" aria-hidden="true"><i /><i /><i /></span></div>}
  </section>;
}
