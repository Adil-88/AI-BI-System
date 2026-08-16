import { AlertCircle, Bot, User } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

// Hand-styled instead of pulling in @tailwindcss/typography just for a chat
// bubble - only the elements the assistant's replies actually use (bold,
// lists, the occasional table/code snippet) need an override; everything
// else falls back to the browser default, which is fine at this font size.
const markdownComponents = {
  p: ({ children }) => <p className="mt-2 first:mt-0">{children}</p>,
  strong: ({ children }) => <strong className="font-semibold">{children}</strong>,
  ul: ({ children }) => <ul className="mt-2 list-disc space-y-1 pl-5 first:mt-0">{children}</ul>,
  ol: ({ children }) => <ol className="mt-2 list-decimal space-y-1 pl-5 first:mt-0">{children}</ol>,
  li: ({ children }) => <li>{children}</li>,
  a: ({ children, href }) => (
    <a href={href} target="_blank" rel="noopener noreferrer" className="text-accent-600 underline hover:text-accent-700">
      {children}
    </a>
  ),
  pre: ({ children }) => (
    <pre className="mt-2 overflow-x-auto rounded-lg bg-slate-900 p-3 text-xs text-slate-100 first:mt-0">{children}</pre>
  ),
  code: ({ children, className }) => (
    <code
      className={
        className ? 'font-mono text-xs' : 'rounded bg-slate-100 px-1 py-0.5 font-mono text-xs text-slate-700'
      }
    >
      {children}
    </code>
  ),
  blockquote: ({ children }) => (
    <blockquote className="mt-2 border-l-2 border-slate-300 pl-3 text-slate-500 italic first:mt-0">
      {children}
    </blockquote>
  ),
  hr: () => <hr className="my-2 border-slate-200" />,
  table: ({ children }) => (
    <div className="mt-2 overflow-x-auto first:mt-0">
      <table className="min-w-full border-collapse text-left text-xs">{children}</table>
    </div>
  ),
  th: ({ children }) => (
    <th className="border-b border-slate-200 px-2 py-1.5 font-semibold text-slate-700">{children}</th>
  ),
  td: ({ children }) => <td className="border-b border-slate-100 px-2 py-1.5">{children}</td>,
}

// Shared by the live chat (Assistant.jsx) and the read-only admin
// conversation viewer (ChatConversationsAdmin.jsx) - one bubble style/
// markdown-rendering rule set for both, rather than two copies drifting
// apart over time. quickReplies/onQuickReply are only ever passed by the
// live chat (ChatPanel) for the most recent assistant message - the admin
// viewer never passes them, so it never renders buttons.
export default function ChatBubble({ role, text, quickReplies, onQuickReply }) {
  const isUser = role === 'user'
  const isError = role === 'error'
  // Only the AI's own replies are markdown - user input and our own
  // client-side error strings are plain text, rendered as-is.
  const isMarkdown = role === 'assistant'

  return (
    <div className="flex flex-col gap-2">
      <div className={`flex items-start gap-2.5 ${isUser ? 'flex-row-reverse' : ''}`}>
        <div
          className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${
            isUser ? 'bg-brand-800 text-white' : isError ? 'bg-red-100 text-red-600' : 'bg-accent-50 text-accent-600'
          }`}
        >
          {isUser ? <User size={15} /> : isError ? <AlertCircle size={15} /> : <Bot size={15} />}
        </div>
        <div
          className={`max-w-[75%] rounded-2xl px-4 py-2.5 text-sm ${isMarkdown ? '' : 'whitespace-pre-wrap'} ${
            isUser
              ? 'rounded-tr-sm bg-brand-800 text-white'
              : isError
                ? 'rounded-tl-sm border border-red-200 bg-red-50 text-red-700'
                : 'rounded-tl-sm border border-slate-200 bg-white text-slate-700 shadow-sm'
          }`}
        >
          {isMarkdown ? (
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
              {text}
            </ReactMarkdown>
          ) : (
            text
          )}
        </div>
      </div>
      {quickReplies && quickReplies.length > 0 && (
        <div className="ml-10 flex flex-wrap gap-2">
          {quickReplies.map((option) => (
            <button
              key={option}
              type="button"
              onClick={() => onQuickReply?.(option)}
              className="rounded-full border border-accent-200 bg-accent-50 px-3.5 py-1.5 text-xs font-medium text-accent-700 transition-colors hover:bg-accent-100"
            >
              {option}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
