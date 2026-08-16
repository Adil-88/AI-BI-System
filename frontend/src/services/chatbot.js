import api, { API_BASE_URL, getAuthToken, handleUnauthorized } from '../api/client'

const FALLBACK_ERROR = 'Something went wrong talking to the AI assistant. Please try again.'

// The backend streams the reply as Server-Sent Events instead of one JSON
// blob (see backend/app/routes/chatbot.py's send_message) - axios doesn't
// expose a browser ReadableStream, so this uses fetch() directly, manually
// attaching the same Bearer token axios's interceptor would have added and
// reusing the same 401 handling for a session that's gone bad mid-stream.
//
// handlers: { onDelta(text), onDone({conversation_id, reply, quick_replies}),
// onError({error, conversation_id}) } - onDelta may fire many times before
// exactly one of onDone/onError fires once.
export async function streamChatMessage(message, conversationId, handlers = {}) {
  const { onDelta, onDone, onError } = handlers
  const token = getAuthToken()

  let response
  try {
    response = await fetch(`${API_BASE_URL}/chatbot/message`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ message, conversation_id: conversationId ?? null }),
    })
  } catch {
    onError?.({ error: FALLBACK_ERROR })
    return
  }

  if (response.status === 401) {
    handleUnauthorized()
    return
  }

  if (!response.ok || !response.body) {
    // The route failed before it could even start streaming (e.g. a 400
    // for a missing message, a 404/403 for a bad conversation_id) - still
    // a plain JSON body at this point, not SSE.
    let error = FALLBACK_ERROR
    let conversation_id
    try {
      const data = await response.json()
      error = data.error || error
      conversation_id = data.conversation_id
    } catch {
      // body wasn't JSON either - keep the fallback message
    }
    onError?.({ error, conversation_id })
    return
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    const events = buffer.split('\n\n')
    buffer = events.pop() // last chunk may be an incomplete event - keep for next read

    for (const rawEvent of events) {
      const line = rawEvent.trim()
      if (!line.startsWith('data:')) continue
      let payload
      try {
        payload = JSON.parse(line.slice(5).trim())
      } catch {
        continue
      }
      if (payload.type === 'delta') {
        onDelta?.(payload.text)
      } else if (payload.type === 'done') {
        onDone?.(payload)
      } else if (payload.type === 'error') {
        onError?.(payload)
      }
    }
  }
}

export const listConversations = () => api.get('/chatbot/conversations').then((res) => res.data)

export const getConversation = (id) => api.get(`/chatbot/conversations/${id}`).then((res) => res.data)

export const listAllConversations = () => api.get('/chatbot/admin/conversations').then((res) => res.data)

export const getAnyConversation = (id) => api.get(`/chatbot/admin/conversations/${id}`).then((res) => res.data)
