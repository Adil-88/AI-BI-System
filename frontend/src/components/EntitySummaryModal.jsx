import { useEffect, useMemo, useState } from 'react'
import { AlertCircle, X } from 'lucide-react'
import { useFormatCurrency } from '../context/BusinessSettingsContext'
import { formatDate } from '../utils/timestamp'

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

// Local calendar date as "YYYY-MM-DD" - same helper duplicated on
// Dashboard.jsx/Reports.jsx/Header.jsx for the same reason: toISOString()
// is UTC-based and rolls back a day for any positive-UTC-offset timezone.
function toISODate(date) {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function SummaryTile({ label, value, tone }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className={`mt-1 text-lg font-semibold ${tone || 'text-slate-900'}`}>{value}</p>
    </div>
  )
}

// The entity's own existing record fields (contact info, type, etc.) -
// passed in as {label, value} pairs by the calling page (Customers.jsx/
// Suppliers.jsx), since each entity has a different field set. Rendered
// straight from the `entity` prop already in hand, so it shows instantly
// without waiting on the async summary fetch below.
function InfoList({ fields }) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 text-sm">
      {fields.map((field) => (
        <div key={field.label}>
          <dt className="text-xs font-medium text-slate-500">{field.label}</dt>
          <dd className="mt-0.5 text-slate-900">{field.value}</dd>
        </div>
      ))}
    </dl>
  )
}

// Read-only summary popup for a single Customer or Supplier row - shared
// by Customers.jsx/Suppliers.jsx, which each pass a `fetchSummary(id)` that
// normalizes their own /summary endpoint into { total, paid, outstanding,
// count, records: [{ date, amount }] }. No history list, no navigation -
// matches the fetch-on-open, read-only popup pattern already established
// by Suppliers.jsx's own SupplierProductsModal.
//
// "This month"/"last month" are bucketed here, client-side, from the raw
// per-record list rather than computed on the backend, because the app's
// established "this month" convention (see Dashboard.jsx's salesThisMonth)
// buckets by the viewer's own local calendar day - something only the
// frontend can determine.
export default function EntitySummaryModal({
  entity,
  icon,
  iconClassName,
  subtitle,
  infoFields,
  fetchSummary,
  totalLabel,
  countLabel,
  onClose,
}) {
  const formatCurrency = useFormatCurrency()
  const [summary, setSummary] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    fetchSummary(entity.id)
      .then((data) => {
        if (!cancelled) setSummary(data)
      })
      .catch((err) => {
        if (!cancelled) setError(extractErrorMessage(err, 'Failed to load summary.'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entity.id])

  const monthly = useMemo(() => {
    if (!summary) return { thisMonth: 0, lastMonth: 0 }
    const now = new Date()
    const todayStr = toISODate(now)
    const thisMonthStr = todayStr.slice(0, 7)
    const lastMonthDate = new Date(now.getFullYear(), now.getMonth() - 1, 1)
    const lastMonthStr = toISODate(lastMonthDate).slice(0, 7)

    let thisMonth = 0
    let lastMonth = 0
    for (const record of summary.records) {
      const monthStr = formatDate(record.date).slice(0, 7)
      if (monthStr === thisMonthStr) thisMonth += record.amount
      else if (monthStr === lastMonthStr) lastMonth += record.amount
    }
    return { thisMonth, lastMonth }
  }, [summary])

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg ${iconClassName}`}>
              {icon}
            </div>
            <div>
              <h2 className="text-lg font-semibold text-slate-900">{entity.name}</h2>
              <p className="text-xs text-slate-500">{subtitle}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600"
          >
            <X size={20} />
          </button>
        </div>

        {infoFields && infoFields.length > 0 && (
          <div className="mb-5 border-b border-slate-100 pb-5">
            <InfoList fields={infoFields} />
          </div>
        )}

        {loading && (
          <div className="flex items-center justify-center py-10 text-sm text-slate-400">Loading…</div>
        )}

        {!loading && error && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {!loading && !error && summary && (
          <div className="grid grid-cols-2 gap-3">
            <SummaryTile label={totalLabel} value={formatCurrency(summary.total)} />
            <SummaryTile label={countLabel} value={summary.count} />
            <SummaryTile label="Paid" value={formatCurrency(summary.paid)} tone="text-emerald-600" />
            <SummaryTile
              label="Outstanding"
              value={formatCurrency(summary.outstanding)}
              tone={summary.outstanding > 0 ? 'text-amber-600' : undefined}
            />
            <SummaryTile label="This month" value={formatCurrency(monthly.thisMonth)} />
            <SummaryTile label="Last month" value={formatCurrency(monthly.lastMonth)} />
            {/* Returns are customer-specific (a Supplier's fetchSummary never sets
                these two fields, so this row simply doesn't render there) - there's
                no equivalent "return to supplier" concept in this app. */}
            {summary.returnsCount !== undefined && (
              <SummaryTile label="Items returned" value={summary.returnsCount} />
            )}
            {summary.returnsValue !== undefined && (
              <SummaryTile label="Value of returns" value={formatCurrency(summary.returnsValue)} />
            )}
          </div>
        )}
      </div>
    </div>
  )
}
