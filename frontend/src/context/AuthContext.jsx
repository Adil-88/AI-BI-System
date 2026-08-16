import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import api, { login as loginRequest } from '../api/client'

const AuthContext = createContext(null)
const STORAGE_KEY = 'ai-bi-auth'

// sessionStorage, not localStorage: the token (and the user info alongside
// it) should not survive the tab/window closing - a fresh sign-in is
// required each new session instead of staying logged in indefinitely.
// api/client.js's own getAuthToken/handleUnauthorized read and clear this
// same key from the same storage - both must agree, since client.js can't
// import this module's constant directly without a circular import (see
// its own AUTH_STORAGE_KEY comment).
function readStoredAuth() {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : null
    // Set the header synchronously here, during the lazy useState
    // initializer, rather than in a useEffect below. React fires effects
    // child-first on mount, so any descendant's own mount-time fetch (a
    // page, a context provider) would otherwise run before AuthProvider's
    // effect got a chance to attach the header - a real race that caused a
    // stray "Missing or invalid Authorization header" flash on hard
    // refresh. Doing it here, in the initializer, means it's applied
    // during AuthProvider's render, before any component's effects
    // (including its own descendants') have a chance to fire.
    if (parsed?.token) {
      api.defaults.headers.common.Authorization = `Bearer ${parsed.token}`
    }
    return parsed
  } catch {
    return null
  }
}

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState(readStoredAuth)

  useEffect(() => {
    if (auth?.token) {
      api.defaults.headers.common.Authorization = `Bearer ${auth.token}`
    } else {
      delete api.defaults.headers.common.Authorization
    }
  }, [auth])

  const login = useCallback(async (email, password) => {
    const { data } = await loginRequest(email, password)
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(data))
    setAuth(data)
    return data
  }, [])

  const logout = useCallback(() => {
    sessionStorage.removeItem(STORAGE_KEY)
    setAuth(null)
  }, [])

  const updateUser = useCallback((userData) => {
    setAuth((prev) => {
      if (!prev) return prev
      const next = { ...prev, user: { ...prev.user, ...userData } }
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next))
      return next
    })
  }, [])

  const value = {
    user: auth?.user ?? null,
    token: auth?.token ?? null,
    isAuthenticated: Boolean(auth?.token),
    login,
    logout,
    updateUser,
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return ctx
}
