import { useEffect, useMemo, useState } from 'react'
import { AlertCircle, ArrowLeft, ChevronRight, Inbox, MessagesSquare } from 'lucide-react'
import AppLayout from '../components/layout/AppLayout'
import ChatBubble from '../components/chat/ChatBubble'
import { getAnyConversation, listAllConversations } from '../services/chatbot'
import { listUsers } from '../services/users'
import { formatDateTime, formatRelativeTime } from '../utils/timestamp'
import { roleLabel } from '../utils/roles'

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

function initials(name) {
  if (!name) return '?'
  const parts = name.trim().split(/\s+/)
  return parts
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join('')
}

// Clickable up to (but not including) the current page, matching the usual
// breadcrumb convention - the last crumb is plain text, not a button.
function Breadcrumb({ items }) {
  return (
    <nav className="flex flex-wrap items-center gap-1.5 text-sm">
      {items.map((item, index) => (
        <span key={index} className="flex items-center gap-1.5">
          {index > 0 && <ChevronRight size={14} className="text-slate-300" />}
          {item.onClick ? (
            <button
              type="button"
              onClick={item.onClick}
              className="text-slate-500 transition-colors hover:text-accent-600 hover:underline"
            >
              {item.label}
            </button>
          ) : (
            <span className="font-medium text-slate-900">{item.label}</span>
          )}
        </span>
      ))}
    </nav>
  )
}

function BackButton({ onClick, label }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100"
    >
      <ArrowLeft size={14} />
      {label}
    </button>
  )
}

function UserRow({ summary, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full items-center gap-4 rounded-2xl border border-slate-200 bg-white p-5 text-left shadow-sm transition-colors hover:border-accent-200 hover:shadow-md"
    >
      <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-brand-800 text-sm font-semibold text-white">
        {initials(summary.userName)}
      </div>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold text-slate-900">
          {summary.userName || `User #${summary.userId}`}
        </p>
        <p className="text-xs text-slate-500">{roleLabel(summary.role) || 'Unknown role'}</p>
      </div>
      <div className="shrink-0 text-right">
        <p className="text-sm font-semibold text-slate-900">
          {summary.count} conversation{summary.count === 1 ? '' : 's'}
        </p>
        <p className="text-xs text-slate-400">Active {formatRelativeTime(summary.lastActive)}</p>
      </div>
      <ChevronRight size={18} className="shrink-0 text-slate-300" />
    </button>
  )
}

function ConversationRow({ conversation, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white px-5 py-4 text-left shadow-sm transition-colors hover:border-accent-200 hover:shadow-md"
    >
      <div className="min-w-0">
        <p className="truncate text-sm font-medium text-slate-900">{conversation.title}</p>
        <p className="text-xs text-slate-400">Last updated {formatRelativeTime(conversation.updated_at)}</p>
      </div>
      <ChevronRight size={16} className="shrink-0 text-slate-300" />
    </button>
  )
}

function SkeletonRows({ count = 5 }) {
  return (
    <div className="space-y-3">
      {Array.from({ length: count }).map((_, index) => (
        <div key={index} className="h-[4.5rem] animate-pulse rounded-2xl border border-slate-200 bg-white" />
      ))}
    </div>
  )
}

export default function ChatConversationsAdmin() {
  const [conversations, setConversations] = useState([])
  const [users, setUsers] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [selectedUserId, setSelectedUserId] = useState(null)
  const [selectedConversationId, setSelectedConversationId] = useState(null)
  const [thread, setThread] = useState(null)
  const [threadLoading, setThreadLoading] = useState(false)
  const [threadError, setThreadError] = useState('')

  useEffect(() => {
    let cancelled = false
    Promise.all([listAllConversations(), listUsers()])
      .then(([conversationData, userData]) => {
        if (cancelled) return
        setConversations(conversationData)
        setUsers(userData)
      })
      .catch((err) => {
        if (!cancelled) setLoadError(extractErrorMessage(err, 'Failed to load conversations.'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!selectedConversationId) {
      setThread(null)
      return
    }
    let cancelled = false
    setThreadLoading(true)
    setThreadError('')
    getAnyConversation(selectedConversationId)
      .then((data) => {
        if (!cancelled) setThread(data)
      })
      .catch((err) => {
        if (!cancelled) setThreadError(extractErrorMessage(err, 'Failed to load this conversation.'))
      })
      .finally(() => {
        if (!cancelled) setThreadLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [selectedConversationId])

  // One row per user who has at least one conversation - users with none
  // never appear, since there's nothing under them to drill into.
  const usersSummary = useMemo(() => {
    const roleById = new Map(users.map((u) => [u.id, u.role]))
    const byUser = new Map()
    for (const c of conversations) {
      const existing = byUser.get(c.user_id)
      if (existing) {
        existing.count += 1
        if (c.updated_at > existing.lastActive) existing.lastActive = c.updated_at
      } else {
        byUser.set(c.user_id, {
          userId: c.user_id,
          userName: c.user_name,
          role: roleById.get(c.user_id),
          count: 1,
          lastActive: c.updated_at,
        })
      }
    }
    return Array.from(byUser.values()).sort((a, b) => (a.lastActive < b.lastActive ? 1 : -1))
  }, [conversations, users])

  const selectedUserSummary = usersSummary.find((u) => u.userId === selectedUserId)

  const userConversations = useMemo(
    () =>
      conversations
        .filter((c) => c.user_id === selectedUserId)
        .sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1)),
    [conversations, selectedUserId]
  )

  function goToUsers() {
    setSelectedUserId(null)
    setSelectedConversationId(null)
  }

  function goToUserConversations(userId) {
    setSelectedUserId(userId)
    setSelectedConversationId(null)
  }

  const step = selectedConversationId ? 'thread' : selectedUserId ? 'conversations' : 'users'

  const breadcrumbItems = [{ label: 'AI Conversations', onClick: step !== 'users' ? goToUsers : undefined }]
  if (step !== 'users') {
    breadcrumbItems.push({
      label: selectedUserSummary?.userName || `User #${selectedUserId}`,
      onClick: step === 'thread' ? () => setSelectedConversationId(null) : undefined,
    })
  }
  if (step === 'thread') {
    breadcrumbItems.push({ label: thread?.title || 'Conversation' })
  }

  return (
    <AppLayout title="AI Conversations" subtitle="Read-only view of every user's chatbot history">
      <div className="space-y-5">
        <div className="flex items-center justify-between gap-3">
          <Breadcrumb items={breadcrumbItems} />
          {step === 'conversations' && <BackButton onClick={goToUsers} label="All users" />}
          {step === 'thread' && (
            <BackButton onClick={() => setSelectedConversationId(null)} label="Back to conversations" />
          )}
        </div>

        {loadError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{loadError}</span>
          </div>
        )}

        {loading && <SkeletonRows />}

        {!loading && !loadError && step === 'users' && (
          <>
            {usersSummary.length === 0 ? (
              <div className="flex flex-col items-center gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-16 text-slate-400">
                <Inbox size={22} className="text-slate-300" />
                No conversations yet.
              </div>
            ) : (
              <div className="space-y-3">
                {usersSummary.map((summary) => (
                  <UserRow key={summary.userId} summary={summary} onClick={() => goToUserConversations(summary.userId)} />
                ))}
              </div>
            )}
          </>
        )}

        {!loading && !loadError && step === 'conversations' && (
          <div className="space-y-3">
            {userConversations.map((conversation) => (
              <ConversationRow
                key={conversation.id}
                conversation={conversation}
                onClick={() => setSelectedConversationId(conversation.id)}
              />
            ))}
          </div>
        )}

        {step === 'thread' && (
          <div className="flex h-[calc(100vh-16rem)] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-slate-50 shadow-sm">
            <div className="flex items-center gap-3 border-b border-slate-200 bg-white px-6 py-4">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
                <MessagesSquare size={17} />
              </div>
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-slate-900">{thread?.title || 'Conversation'}</p>
                {thread && (
                  <p className="text-xs text-slate-500">Last updated {formatDateTime(thread.updated_at)}</p>
                )}
              </div>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto px-6 py-6">
              {threadLoading && <p className="py-8 text-center text-sm text-slate-400">Loading…</p>}
              {!threadLoading && threadError && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
                >
                  <AlertCircle size={16} className="mt-0.5 shrink-0" />
                  <span>{threadError}</span>
                </div>
              )}
              {!threadLoading &&
                !threadError &&
                thread?.messages.map((message) => (
                  <ChatBubble key={message.id} role={message.role} text={message.content} />
                ))}
            </div>
          </div>
        )}
      </div>
    </AppLayout>
  )
}
