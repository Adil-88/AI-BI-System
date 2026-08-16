// Backend timestamps that are genuine "when did this really happen"
// instants (sale_date, order_date, received_at, created_at,
// activity_log.timestamp - all set via Python's datetime.utcnow()) are
// naive UTC (datetime.isoformat() with no tzinfo, e.g.
// "2026-08-04T19:10:49" - no 'Z', no offset). The JS Date constructor
// treats a date-TIME string with no timezone designator as LOCAL time, not
// UTC, so parsing it as-is silently skips the UTC→local conversion
// entirely and just echoes the raw stored value back. Appending 'Z' (when
// the string doesn't already carry a timezone marker) makes the UTC origin
// explicit so it converts correctly to the viewer's own timezone, wherever
// that is. Mirrors the fix already applied to ActivityLog.jsx.
export function parseInstant(value) {
  if (!value) return null
  const hasTimezone = /Z$|[+-]\d{2}:\d{2}$/.test(value)
  return new Date(hasTimezone ? value : `${value}Z`)
}

// Local calendar date as "YYYY-MM-DD", for a genuine UTC-instant field
// (recognizable by its 'T' time component, e.g. sale_date/order_date/
// created_at). A *pure* calendar date with no time component at all (e.g.
// "2026-08-15", from a field like Sale.due_date that represents a day
// rather than a moment in time) is returned unchanged - there's nothing to
// convert, since that value already means the same date to every viewer
// everywhere, regardless of timezone. Branching on whether 'T' is present
// lets one function serve both kinds of value correctly without every call
// site needing to know which kind it has.
export function formatDate(value) {
  if (!value) return '-'
  if (!value.includes('T')) return value.slice(0, 10)
  const date = parseInstant(value)
  if (!date) return '-'
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

// Local date + time, for the places that need the clock time too (e.g.
// Header.jsx's "Received <time>" notification line).
export function formatDateTime(value) {
  const date = parseInstant(value)
  return date ? date.toLocaleString() : '-'
}

const RELATIVE_UNITS = [
  { limit: 60, divisor: 1, unit: 'second' },
  { limit: 3600, divisor: 60, unit: 'minute' },
  { limit: 86400, divisor: 3600, unit: 'hour' },
  { limit: 604800, divisor: 86400, unit: 'day' },
  { limit: 2629800, divisor: 604800, unit: 'week' },
  { limit: 31557600, divisor: 2629800, unit: 'month' },
]

// "2 hours ago" style label (chat history list, etc.) - falls back to a
// plain formatted date once it's old enough that "N months ago" stops
// being a useful summary.
export function formatRelativeTime(value) {
  const date = parseInstant(value)
  if (!date) return '-'

  const seconds = Math.round((Date.now() - date.getTime()) / 1000)
  if (seconds < 5) return 'just now'

  for (const { limit, divisor, unit } of RELATIVE_UNITS) {
    if (seconds < limit) {
      const amount = Math.floor(seconds / divisor)
      return `${amount} ${unit}${amount === 1 ? '' : 's'} ago`
    }
  }
  return formatDate(value)
}
