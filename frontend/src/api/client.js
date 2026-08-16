import axios from 'axios'

// Exported so callers that can't go through axios (the chatbot's streaming
// fetch() call in services/chatbot.js, which needs a raw ReadableStream
// axios doesn't expose in the browser) can still hit the same backend and
// attach the same auth header.
export const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:5000/api'

const api = axios.create({
  baseURL: API_BASE_URL,
})

// Must match AuthContext.jsx's STORAGE_KEY. Duplicated as a literal rather
// than imported - AuthContext.jsx imports `api` from this file, so an
// import in the other direction would be circular.
const AUTH_STORAGE_KEY = 'ai-bi-auth'

// Read by Login.jsx on mount to explain why it's showing up unprompted
// (e.g. mid-session, after clicking into a different page) - set by
// handleUnauthorized below, immediately before it force-navigates there.
export const SESSION_MESSAGE_KEY = 'ai-bi-session-message'

// Reads the token straight from sessionStorage on every single call,
// instead of relying on a shared default header that's set at some earlier
// point in time (e.g. once, in a useEffect). That approach is inherently
// timing-dependent - a call fired before the header happens to be
// (re)attached goes out unauthenticated, which is exactly the class of
// intermittent "Missing or invalid Authorization header" bug this project
// has already hit more than once. Reading storage fresh per call removes
// the timing dependency entirely: whatever's actually stored at send time
// is what goes out, regardless of render/effect order. Exported for the
// same reason as API_BASE_URL above - the streaming fetch() call needs it
// too.
//
// sessionStorage (not localStorage): the token should not survive the tab
// closing - see AuthContext.jsx's matching read/write for the full
// rationale, since both must agree on which storage holds the real value.
export function getAuthToken() {
  try {
    const raw = sessionStorage.getItem(AUTH_STORAGE_KEY)
    return raw ? (JSON.parse(raw)?.token ?? null) : null
  } catch {
    return null
  }
}

// A session that's no longer valid (expired/revoked token) means the same
// thing regardless of which call noticed it first - axios's response
// interceptor below, or the chatbot's streaming fetch() call, which can't
// go through that interceptor since it doesn't use axios. Both call this
// rather than each duplicating the "clear storage, flag why, force back to
// /login" sequence.
export function handleUnauthorized() {
  sessionStorage.removeItem(AUTH_STORAGE_KEY)
  delete api.defaults.headers.common.Authorization
  sessionStorage.setItem(SESSION_MESSAGE_KEY, 'Your session has expired. Please sign in again.')
  window.location.href = '/login'
}

api.interceptors.request.use((config) => {
  const token = getAuthToken()

  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  } else {
    delete config.headers.Authorization
  }

  return config
})

// A 401 means the caller's token is missing, expired, or has been revoked
// (token_version bump from a deactivation or role/email change - see
// backend/app/utils/auth.py's token_required) - every one of those means
// "this session is no longer valid," regardless of which page or request
// triggered it. Without this, a 401 arriving mid-session just surfaced as
// that one page's local "Failed to load X" banner: the user stayed
// nominally logged in (token still in sessionStorage) while every
// subsequent call kept failing the same way, with no path back to the
// login screen short of noticing and clicking Logout themselves. This
// catches it at the source, once, for every request.
//
// The login endpoint's own 401 (wrong email/password) is deliberately
// excluded - that's Login.jsx's own inline validation, not a session going
// bad, and force-navigating to /login *from* /login would stomp the real
// "Invalid email or password" message with a generic one.
api.interceptors.response.use(
  (response) => response,
  (error) => {
    const isUnauthorized = error.response?.status === 401
    const isLoginRequest = error.config?.url?.includes('/auth/login')

    if (isUnauthorized && !isLoginRequest && window.location.pathname !== '/login') {
      handleUnauthorized()
    }

    return Promise.reject(error)
  }
)

export const checkHealth = () => api.get('/health/')

export const login = (email, password) => api.post('/auth/login', { email, password })

export const updateProfile = (payload) => api.put('/auth/me', payload)

export default api
