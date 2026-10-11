/** Two introductory Scala prompts share the normal send flow, including its abuse/duplicate safeguards. */
import { ArrowUpRight } from 'lucide-react';

// Core topics from the Scala Book/Tour, rather than a claimed popularity ranking.
const questions = [
  'What is the difference between val and var in Scala?',
  'How does pattern matching work in Scala?',
];

export default function ChatSuggestions({ onSend, disabled }) {
  return <div className="chat-suggestions" role="group" aria-label="Suggested Scala questions">
    {questions.map((question) => <button key={question} type="button" disabled={disabled} onClick={() => onSend(question)}>
      <span>{question}</span><ArrowUpRight size={17} aria-hidden="true" />
    </button>)}
  </div>;
}
