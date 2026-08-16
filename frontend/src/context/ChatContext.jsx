import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { useAuth } from './AuthContext'
import { getConversation, streamChatMessage } from '../services/chatbot'
import { notifyDataChanged } from '../utils/dataChangeBus'

const ChatContext = createContext(null)

let nextMessageId = 1

function toBubble(role, text, extra = {}) {
  return { id: nextMessageId++, role, text, ...extra }
}

// Lives above <BrowserRouter/> (see App.jsx) so the active conversation
// survives client-side navigation between pages instead of resetting every
// time Assistant.jsx remounts - only logging out (or, defensively,
// switching to a different account without a full page reload) clears it.
export function ChatProvider({ children }) {
  const { user } = useAuth()
  const [conversationId, setConversationId] = useState(null)
  const [messages, setMessages] = useState([])
  const [sending, setSending] = useState(false)
  // True from the moment a message is sent until the first bit of reply
  // text actually arrives (tool-call resolution happens invisibly on the
  // server first - see chatbot.py - so there's a real gap before any text
  // shows up). ChatPanel uses this to show the typing-dots indicator only
  // for that gap, swapping to the growing reply bubble once text starts.
  const [awaitingFirstToken, setAwaitingFirstToken] = useState(false)
  const [loadingConversation, setLoadingConversation] = useState(false)

  const previousUserId = useRef(user?.id)
  useEffect(() => {
    if (previousUserId.current !== user?.id) {
      setConversationId(null)
      setMessages([])
      previousUserId.current = user?.id
    }
  }, [user?.id])

  const startNewChat = useCallback(() => {
    setConversationId(null)
    setMessages([])
  }, [])

  const loadConversation = useCallback(async (id) => {
    setLoadingConversation(true)
    try {
      const data = await getConversation(id)
      setConversationId(data.id)
      setMessages(data.messages.map((m) => toBubble(m.role, m.content)))
    } finally {
      setLoadingConversation(false)
    }
  }, [])

  const sendMessage = useCallback(
    async (text) => {
      const trimmed = text.trim()
      if (!trimmed || sending) return

      setMessages((prev) => [...prev, toBubble('user', trimmed)])
      setSending(true)
      setAwaitingFirstToken(true)

      // Allocated once, up front, and never reassigned - every callback
      // below reads this same fixed value rather than mutating it. It used
      // to be assigned *inside* the setMessages updater passed to onDelta,
      // which is unsafe: React StrictMode invokes updater functions twice
      // in development to catch exactly this kind of impurity, and that
      // side effect only actually "landing" on one of the two invocations
      // meant the very first delta's bubble sometimes never made it into
      // committed state - every later delta's `.map()` then found no
      // matching id and silently did nothing, even though the full reply
      // was still generated and saved correctly server-side. Keeping this
      // id fixed and only ever *read* inside updaters makes them pure
      // functions of (prev, deltaText), safe under double-invocation.
      const assistantMessageId = nextMessageId++

      await streamChatMessage(trimmed, conversationId, {
        onDelta: (deltaText) => {
          setAwaitingFirstToken(false)
          setMessages((prev) => {
            const exists = prev.some((m) => m.id === assistantMessageId)
            if (!exists) {
              return [...prev, { id: assistantMessageId, role: 'assistant', text: deltaText }]
            }
            return prev.map((m) => (m.id === assistantMessageId ? { ...m, text: m.text + deltaText } : m))
          })
        },
        onDone: ({ conversation_id, reply, quick_replies, changed_resources }) => {
          if (conversation_id) setConversationId(conversation_id)
          // Tells any currently-mounted list page for these resources to
          // silently refetch, so a customer/supplier/category/etc created,
          // edited, or deleted by the AI shows up immediately instead of
          // only after some unrelated action (a filter change, a page
          // navigation) happens to trigger that page's own next fetch.
          changed_resources?.forEach(notifyDataChanged)
          // Reconciled to the server's authoritative final text rather
          // than trusting the client's accumulated deltas - this is what
          // was actually generated and persisted, so it's what should end
          // up on screen regardless of anything that happened (or didn't)
          // while streaming. Also the fallback that shows the reply at
          // all for the rare turn that produces no visible delta chunks.
          setMessages((prev) => {
            const exists = prev.some((m) => m.id === assistantMessageId)
            const updated = { id: assistantMessageId, role: 'assistant', text: reply, quickReplies: quick_replies || null }
            if (!exists) {
              return [...prev, updated]
            }
            return prev.map((m) => (m.id === assistantMessageId ? { ...m, ...updated } : m))
          })
        },
        onError: ({ error, conversation_id }) => {
          // A conversation may already exist server-side even though this
          // particular exchange errored out (the user's turn is persisted
          // before the Bedrock call happens) - pick up its id so a retry
          // continues the same thread instead of silently starting another.
          if (conversation_id) setConversationId(conversation_id)
          // Any text that streamed in before the failure stays visible -
          // it's genuine partial output, not something to hide - with the
          // error appended as its own bubble underneath rather than
          // replacing it.
          setMessages((prev) => [
            ...prev,
            toBubble('error', error || 'Something went wrong talking to the AI assistant. Please try again.'),
          ])
        },
      })

      setAwaitingFirstToken(false)
      setSending(false)
    },
    [conversationId, sending]
  )

  const value = {
    conversationId,
    messages,
    sending,
    awaitingFirstToken,
    loadingConversation,
    sendMessage,
    startNewChat,
    loadConversation,
  }

  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>
}

export function useChat() {
  const ctx = useContext(ChatContext)
  if (!ctx) {
    throw new Error('useChat must be used within a ChatProvider')
  }
  return ctx
}
