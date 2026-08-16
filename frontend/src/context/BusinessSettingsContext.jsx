import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { useAuth } from './AuthContext'
import { getBusinessSettings } from '../services/settings'

const DEFAULT_SETTINGS = {
  business_name: '',
  address: '',
  contact_email: '',
  contact_phone: '',
  currency_symbol: 'RM',
}

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

const BusinessSettingsContext = createContext(null)

export function BusinessSettingsProvider({ children }) {
  const { isAuthenticated } = useAuth()
  const [settings, setSettingsState] = useState(DEFAULT_SETTINGS)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  // True only once real data has actually been received from the server
  // (by a fetch or a successful save) - distinct from `settings` itself,
  // which starts out holding DEFAULT_SETTINGS and would otherwise be
  // indistinguishable from a business that has genuinely never set up its
  // settings. Settings.jsx uses this to refuse to save until it's true, so
  // a failed initial load can never be masked by clicking Save and quietly
  // overwriting the real row with these defaults.
  const [loaded, setLoaded] = useState(false)
  const requestId = useRef(0)

  const refetch = useCallback(async () => {
    const id = ++requestId.current
    if (!isAuthenticated) {
      setSettingsState(DEFAULT_SETTINGS)
      setLoaded(false)
      setError('')
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    try {
      const data = await getBusinessSettings()
      if (id !== requestId.current) return
      setSettingsState(data)
      setLoaded(true)
    } catch (err) {
      if (id !== requestId.current) return
      // No longer silently falls back to DEFAULT_SETTINGS on failure - the
      // stale/default `settings` value stays whatever it already was, but
      // `loaded` stays false and `error` is now surfaced, which is what
      // Settings.jsx checks before allowing a save (see its own comment).
      setError(extractErrorMessage(err, 'Failed to load business settings.'))
    } finally {
      if (id === requestId.current) setLoading(false)
    }
  }, [isAuthenticated])

  useEffect(() => {
    refetch()
  }, [refetch])

  // Called after a successful save so the context immediately reflects the
  // server's response (and counts as "loaded" from here on), without a
  // second round-trip.
  const applySettings = useCallback((data) => {
    setSettingsState(data)
    setLoaded(true)
    setError('')
  }, [])

  return (
    <BusinessSettingsContext.Provider
      value={{ settings, loading, error, loaded, refetch, setSettings: applySettings }}
    >
      {children}
    </BusinessSettingsContext.Provider>
  )
}

export function useBusinessSettings() {
  const ctx = useContext(BusinessSettingsContext)
  if (!ctx) {
    throw new Error('useBusinessSettings must be used within a BusinessSettingsProvider')
  }
  return ctx
}

// Returns a formatting function bound to the current currency symbol, so
// pages can swap `formatCurrency(value)` in for a hardcoded "$"-prefixed
// version without touching every call site.
export function useFormatCurrency() {
  const { settings } = useBusinessSettings()
  const symbol = settings.currency_symbol || 'RM'

  return useCallback(
    (value) => {
      const num = Number(value)
      if (!Number.isFinite(num)) return '-'
      const sign = num < 0 ? '-' : ''
      return `${sign}${symbol} ${Math.abs(num).toFixed(2)}`
    },
    [symbol]
  )
}
