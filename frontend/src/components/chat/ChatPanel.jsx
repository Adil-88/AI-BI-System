import { useEffect, useMemo, useRef, useState } from 'react'
import { Bot, History, MessageSquarePlus, Send, Sparkles } from 'lucide-react'
import ChatBubble from './ChatBubble'
import { useAuth } from '../../context/AuthContext'
import { useChat } from '../../context/ChatContext'
import { listConversations } from '../../services/chatbot'
import { formatRelativeTime } from '../../utils/timestamp'

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

// Business-data examples only - the assistant is scoped to Pulse's own
// data, not general questions - picked at random each time the empty
// state renders so it doesn't always suggest the same thing.
const EXAMPLE_PROMPTS = [
  'Try "How much stock do we have of <product name>?"',
  'Try "What were our sales this week?"',
  'Try "Are any purchase orders still pending?"',
]

// Caps how tall the auto-growing textarea can get before it scrolls
// internally instead of pushing the rest of the panel around.
const MAX_TEXTAREA_HEIGHT = 140

function TypingIndicator() {
  return (
    <div className="flex items-start gap-2.5">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-50 text-accent-600">
        <Bot size={15} />
      </div>
      <div className="flex items-center gap-1 rounded-2xl rounded-tl-sm border border-slate-200 bg-white px-4 py-3 shadow-sm">
        {[0, 1, 2].map((dot) => (
          <span
            key={dot}
            className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-300"
            style={{ animationDelay: `${dot * 120}ms` }}
          />
        ))}
      </div>
    </div>
  )
}

// Toggled open/closed rather than kept permanently visible - a persistent
// sidebar would compete with the chat for width on every visit, when most
// visits are just "continue/start a chat," not "browse history." `compact`
// caps the list shorter so it comfortably fits inside the floating
// widget's popup instead of the full page's much taller panel.
function HistoryDropdown({ onSelect, onClose, compact }) {
  const ref = useRef(null)
  const [conversations, setConversations] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    listConversations()
      .then((data) => {
        if (!cancelled) setConversations(data)
      })
      .catch((err) => {
        if (!cancelled) setError(extractErrorMessage(err, 'Failed to load conversation history.'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    function handleClickOutside(event) {
      if (ref.current && !ref.current.contains(event.target)) {
        onClose()
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [onClose])

  return (
    <div
      ref={ref}
      className="absolute top-full right-0 z-50 mt-2 w-72 rounded-lg border border-slate-200 bg-white shadow-sm"
    >
      <div className="border-b border-slate-200 px-4 py-3">
        <p className="text-sm font-semibold text-slate-900">Chat history</p>
      </div>
      <div className={`overflow-y-auto ${compact ? 'max-h-52' : 'max-h-96'}`}>
        {loading && <p className="px-4 py-6 text-center text-sm text-slate-400">Loading…</p>}
        {!loading && error && <p className="px-4 py-6 text-center text-sm text-red-600">{error}</p>}
        {!loading && !error && conversations.length === 0 && (
          <p className="px-4 py-6 text-center text-sm text-slate-400">No past conversations yet.</p>
        )}
        {!loading && !error && conversations.length > 0 && (
          <ul className="divide-y divide-slate-100">
            {conversations.map((conversation) => (
              <li key={conversation.id}>
                <button
                  type="button"
                  onClick={() => onSelect(conversation.id)}
                  className="flex w-full flex-col items-start gap-0.5 px-4 py-2.5 text-left transition-colors hover:bg-slate-50"
                >
                  <span className="truncate text-sm font-medium text-slate-900">{conversation.title}</span>
                  <span className="text-xs text-slate-400">{formatRelativeTime(conversation.updated_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

const headerIconBtn =
  'flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-300 bg-white text-slate-600 transition-colors hover:bg-slate-100'
const headerLabeledBtn =
  'flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100'

// The chat surface itself, shared between the full /assistant page and the
// floating widget's popup - both read/write the exact same ChatContext
// state, so a message typed in one and continued in the other is one
// underlying conversation, not two synced copies of it.
export default function ChatPanel({ compact = false, headerActions, className = '' }) {
  const { user } = useAuth()
  const { messages, sending, awaitingFirstToken, loadingConversation, sendMessage, startNewChat, loadConversation } =
    useChat()
  const [input, setInput] = useState('')
  const [historyOpen, setHistoryOpen] = useState(false)
  const bottomRef = useRef(null)
  const textareaRef = useRef(null)
  const wasBusyRef = useRef(false)

  // Picked once per mount, so it changes each time the widget popup is
  // reopened or the full page is (re)visited, without flickering between
  // examples while the user is looking at it.
  const examplePrompt = useMemo(() => EXAMPLE_PROMPTS[Math.floor(Math.random() * EXAMPLE_PROMPTS.length)], [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  // Auto-grow the textarea with its content, up to MAX_TEXTAREA_HEIGHT,
  // then let it scroll internally instead of growing further.
  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_HEIGHT)}px`
  }, [input])

  const busy = sending || loadingConversation

  // Refocuses the input the moment it's re-enabled after a send completes -
  // covers typed sends, Enter-to-send, and quick-reply clicks alike (they
  // all go through sendMessage, which is what toggles `busy`), so the user
  // never has to click back into the box to keep typing.
  useEffect(() => {
    if (wasBusyRef.current && !busy) {
      textareaRef.current?.focus()
    }
    wasBusyRef.current = busy
  }, [busy])

  async function submitCurrentInput() {
    const trimmed = input.trim()
    if (!trimmed || busy) return
    setInput('')
    await sendMessage(trimmed)
  }

  function handleSubmit(event) {
    event.preventDefault()
    submitCurrentInput()
  }

  function handleKeyDown(event) {
    // Enter alone sends; Shift+Enter inserts a newline (the browser's
    // default textarea behavior, so just let it through unprevented).
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      submitCurrentInput()
    }
  }

  async function handleQuickReply(option) {
    if (busy) return
    // Reuses the exact same send path as typing - no separate code path
    // for a quick-reply click vs. typed text.
    await sendMessage(option)
  }

  async function handleSelectConversation(id) {
    setHistoryOpen(false)
    try {
      await loadConversation(id)
    } catch {
      // loadConversation surfaces nothing itself on failure (e.g. the
      // conversation was deleted between opening the list and clicking
      // it) - the chat view just stays on whatever it showed before.
    }
  }

  const headerPad = compact ? 'px-4 py-3' : 'px-6 py-4'
  const bodyPad = compact ? 'px-4 py-4' : 'px-6 py-6'

  return (
    <div
      className={`flex flex-col overflow-hidden rounded-2xl border border-slate-200 bg-slate-50 shadow-sm ${className}`}
    >
      <div className={`flex items-center justify-between gap-3 border-b border-slate-200 bg-white ${headerPad}`}>
        <div className="flex items-center gap-2.5">
          <div
            className={`flex shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600 ${compact ? 'h-8 w-8' : 'h-9 w-9'}`}
          >
            <Sparkles size={compact ? 15 : 17} />
          </div>
          <h2 className="text-sm font-semibold text-slate-900">Pulse Assistant</h2>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={startNewChat}
            title="New chat"
            aria-label="New chat"
            className={compact ? headerIconBtn : headerLabeledBtn}
          >
            <MessageSquarePlus size={14} />
            {!compact && 'New chat'}
          </button>
          <div className="relative">
            <button
              type="button"
              onClick={() => setHistoryOpen((prev) => !prev)}
              title="History"
              aria-label="Chat history"
              className={compact ? headerIconBtn : headerLabeledBtn}
            >
              <History size={14} />
              {!compact && 'History'}
            </button>
            {historyOpen && (
              <HistoryDropdown
                onSelect={handleSelectConversation}
                onClose={() => setHistoryOpen(false)}
                compact={compact}
              />
            )}
          </div>
          {headerActions}
        </div>
      </div>

      <div className={`flex-1 space-y-4 overflow-y-auto ${bodyPad}`}>
        {loadingConversation ? (
          <p className="flex h-full items-center justify-center text-sm text-slate-400">Loading conversation…</p>
        ) : messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 text-center text-slate-400">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-accent-50 text-accent-500">
              <Bot size={22} />
            </div>
            <p className="text-sm font-medium text-slate-500">
              {user?.name ? `Hi ${user.name.split(' ')[0]}, ask me about your business.` : 'Ask me about your business.'}
            </p>
            <p className="max-w-xs text-xs text-slate-400">{examplePrompt}</p>
          </div>
        ) : (
          messages.map((message, index) => (
            <ChatBubble
              key={message.id}
              role={message.role}
              text={message.text}
              // Buttons only ever show on the most recent message - once
              // anything else is sent, the moment they applied to has
              // passed, so stale buttons don't linger in the scrollback.
              quickReplies={index === messages.length - 1 ? message.quickReplies : null}
              onQuickReply={handleQuickReply}
            />
          ))
        )}
        {awaitingFirstToken && <TypingIndicator />}
        <div ref={bottomRef} />
      </div>

      <form onSubmit={handleSubmit} className={`flex items-end gap-3 border-t border-slate-200 bg-white ${headerPad}`}>
        <textarea
          ref={textareaRef}
          rows={1}
          value={input}
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask about stock, sales, purchase orders, or expenses..."
          disabled={busy}
          className="block w-full resize-none rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none disabled:bg-slate-50"
        />
        <button
          type="submit"
          disabled={busy || !input.trim()}
          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-600 text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
          aria-label="Send message"
        >
          <Send size={16} />
        </button>
      </form>
    </div>
  )
}
