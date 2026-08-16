import { useEffect, useState } from 'react'
import { AlertCircle, ChevronLeft, ChevronRight, Inbox, Search, SlidersHorizontal } from 'lucide-react'
import AppLayout from '../components/layout/AppLayout'
import { listActivityLog } from '../services/activityLog'
import { listUsers } from '../services/users'
// This file was the original place the naive-UTC-timestamp fix was written
// (see the module comment in utils/timestamp.js) before being extracted
// into this shared utility - now imported instead of carrying its own
// verbatim copy of the same parseInstant/formatDateTime logic, so a future
// edge-case fix to one doesn't silently drift from the other.
import { formatDateTime } from '../utils/timestamp'

// The date filter inputs give a bare local calendar date (e.g.
// "2026-08-05"). Sending that straight through as date_from/date_to would
// have the backend compare it against raw UTC timestamps using UTC's day
// boundary, not the viewer's local one - the same root-cause class as the
// display timezone bug, just on the filter/query side. Converting to the
// viewer's actual local midnight (start) / end-of-day (end) instant, in
// UTC, before sending makes the filter match what the viewer actually
// sees. `new Date(y, m, d, h, ...)` (component form, not a parsed string)
// always builds from local time components, so .toISOString() correctly
// yields the equivalent UTC instant.
function localDayStartToUtcIso(value) {
  if (!value) return undefined
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day, 0, 0, 0, 0).toISOString()
}

function localDayEndToUtcIso(value) {
  if (!value) return undefined
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day, 23, 59, 59, 999).toISOString()
}

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

const SOURCE_LABELS = {
  manual: 'Manual',
  ai: 'AI',
}

// Dot + soft-tint pill, same pattern as PaymentStatusPill (Sales.jsx) -
// keeps the existing neutral-slate/brand-blue tone choice, just re-skinned.
const SOURCE_PILL_CLASSES = {
  manual: 'bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-300',
  ai: 'bg-brand-50 text-brand-700 ring-1 ring-inset ring-brand-600/20',
}

const SOURCE_DOT_CLASSES = {
  manual: 'bg-slate-400',
  ai: 'bg-brand-500',
}

function SourcePill({ source }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
        SOURCE_PILL_CLASSES[source] || 'bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-300'
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${SOURCE_DOT_CLASSES[source] || 'bg-slate-400'}`} />
      {SOURCE_LABELS[source] || source}
    </span>
  )
}

const inputClasses =
  'block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none'
const labelClasses = 'block text-sm font-medium text-slate-700'

const PER_PAGE = 25
// Search fires a server request per change - debounced so it doesn't send
// one per keystroke while the user is still typing.
const SEARCH_DEBOUNCE_MS = 350

export default function ActivityLog() {
  const [entries, setEntries] = useState([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [users, setUsers] = useState([])

  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [userIdFilter, setUserIdFilter] = useState('')
  const [sourceFilter, setSourceFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  // Populates the user filter's options - best-effort only, the log itself
  // still works (just without that one filter) if this fails for any reason.
  useEffect(() => {
    listUsers()
      .then(setUsers)
      .catch(() => setUsers([]))
  }, [])

  useEffect(() => {
    const id = setTimeout(() => setSearchQuery(searchInput.trim()), SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [searchInput])

  // Any filter change resets back to page 1 - staying on, say, page 4 of a
  // result set a new filter just shrank to 1 page would otherwise show an
  // empty page instead of the (now differently-numbered) matching entries.
  useEffect(() => {
    setPage(1)
  }, [searchQuery, userIdFilter, sourceFilter, dateFrom, dateTo])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setLoadError('')

    const params = { page, per_page: PER_PAGE }
    if (searchQuery) params.search = searchQuery
    if (userIdFilter) params.user_id = userIdFilter
    if (sourceFilter) params.source = sourceFilter
    if (dateFrom) params.date_from = localDayStartToUtcIso(dateFrom)
    if (dateTo) params.date_to = localDayEndToUtcIso(dateTo)

    listActivityLog(params)
      .then((data) => {
        if (cancelled) return
        setEntries(data.items)
        setTotal(data.total)
        setTotalPages(data.total_pages)
      })
      .catch((err) => {
        if (!cancelled) setLoadError(extractErrorMessage(err, 'Failed to load activity log. Please try again.'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [page, searchQuery, userIdFilter, sourceFilter, dateFrom, dateTo])

  const hasEntries = entries.length > 0

  return (
    <AppLayout title="Activity Log" subtitle="Audit trail">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <p className="text-sm text-slate-500">
            {loading ? 'Loading…' : `${total} entr${total === 1 ? 'y' : 'ies'}`}
          </p>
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

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4 flex items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
              <SlidersHorizontal size={15} />
            </div>
            <h2 className="text-sm font-semibold text-slate-900">Filters</h2>
          </div>

          <div className="flex flex-wrap items-end gap-4">
            <div className="min-w-[220px] flex-1">
              <label htmlFor="filter_search" className={labelClasses}>
                Search
              </label>
              <div className="relative mt-1.5">
                <Search
                  size={16}
                  className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-slate-400"
                />
                <input
                  id="filter_search"
                  type="text"
                  value={searchInput}
                  onChange={(event) => setSearchInput(event.target.value)}
                  placeholder="Search action or details…"
                  className={`${inputClasses} pl-9`}
                />
              </div>
            </div>

            <div className="min-w-[180px]">
              <label htmlFor="filter_user" className={labelClasses}>
                User
              </label>
              <select
                id="filter_user"
                value={userIdFilter}
                onChange={(event) => setUserIdFilter(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              >
                <option value="">All users</option>
                {users.map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="min-w-[160px]">
              <label htmlFor="filter_source" className={labelClasses}>
                Source
              </label>
              <select
                id="filter_source"
                value={sourceFilter}
                onChange={(event) => setSourceFilter(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              >
                <option value="">All</option>
                <option value="manual">Manual</option>
                <option value="ai">AI</option>
              </select>
            </div>

            <div>
              <label htmlFor="filter_date_from" className={labelClasses}>
                From
              </label>
              <input
                id="filter_date_from"
                type="date"
                value={dateFrom}
                max={dateTo || undefined}
                onChange={(event) => setDateFrom(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              />
            </div>

            <div>
              <label htmlFor="filter_date_to" className={labelClasses}>
                To
              </label>
              <input
                id="filter_date_to"
                type="date"
                value={dateTo}
                min={dateFrom || undefined}
                onChange={(event) => setDateTo(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              />
            </div>
          </div>
        </div>

        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-3">Timestamp</th>
                  <th className="px-4 py-3">User</th>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Details</th>
                  <th className="px-4 py-3">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loading &&
                  Array.from({ length: 8 }).map((_, index) => (
                    <tr key={index} className="animate-pulse">
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-32 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-24 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-28 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-40 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-5 w-16 rounded-full bg-slate-200" />
                      </td>
                    </tr>
                  ))}

                {!loading && !hasEntries && !loadError && (
                  <tr>
                    <td colSpan={5} className="px-4 py-12 text-center text-slate-400">
                      <div className="flex flex-col items-center gap-2">
                        <Inbox size={22} className="text-slate-300" />
                        {total === 0 && !searchQuery && !userIdFilter && !sourceFilter && !dateFrom && !dateTo
                          ? 'No activity recorded yet.'
                          : 'No entries match your search or filters.'}
                      </div>
                    </td>
                  </tr>
                )}

                {!loading &&
                  entries.map((entry) => (
                    <tr key={entry.id} className="transition-colors hover:bg-slate-50">
                      <td className="px-4 py-3.5 text-slate-600">{formatDateTime(entry.timestamp)}</td>
                      <td className="px-4 py-3.5 text-slate-600">
                        {entry.user_name || (entry.user_id ? `User #${entry.user_id}` : '-')}
                      </td>
                      <td className="px-4 py-3.5 font-medium text-slate-900">{entry.action}</td>
                      <td className="px-4 py-3.5 text-slate-600">{entry.details || '-'}</td>
                      <td className="px-4 py-3.5">
                        <SourcePill source={entry.source} />
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>

        {totalPages > 1 && (
          <div className="flex items-center justify-center gap-4">
            <button
              type="button"
              onClick={() => setPage((prev) => Math.max(1, prev - 1))}
              disabled={loading || page <= 1}
              className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <ChevronLeft size={14} />
              Previous
            </button>
            <p className="text-sm text-slate-500 tabular-nums">
              Page {page} of {totalPages}
            </p>
            <button
              type="button"
              onClick={() => setPage((prev) => Math.min(totalPages, prev + 1))}
              disabled={loading || page >= totalPages}
              className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Next
              <ChevronRight size={14} />
            </button>
          </div>
        )}
      </div>
    </AppLayout>
  )
}
