import { ArrowUpRight } from 'lucide-react';

// Core topics from the Scala Book/Tour, rather than a claimed popularity ranking.
const questions = [
  'What is the difference between val and var in Scala?',
  'How does pattern matching work in Scala?',
  'What is recursion in Scala?',
  'How do I define a function with multiple parameters in Scala?',
];

/**
 * Offer four starter prompts; ChatPage mounts them only for an empty, idle thread.
 * Pass the selected question directly to the normal send action rather than updating
 * draft state first. The parent supplies session/busy disabling and all request safeguards.
 */
export default function ChatSuggestions({ onSend, disabled }) {
  return <div className="chat-suggestions" role="group" aria-label="Suggested Scala questions">
    {questions.map((question) => <button key={question} type="button" disabled={disabled} onClick={() => onSend(question)}>
      <span>{question}</span><ArrowUpRight size={17} aria-hidden="true" />
    </button>)}
  </div>;
}
