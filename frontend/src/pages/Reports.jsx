import { useEffect, useMemo, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  ArrowDownRight,
  ArrowRight,
  ArrowUpDown,
  ArrowUpRight,
  CalendarRange,
  Clock,
  DollarSign,
  Inbox,
  Info,
  Landmark,
  Minus,
  Package,
  PackagePlus,
  Percent,
  PieChart,
  PiggyBank,
  Receipt,
  ShoppingCart,
  TrendingUp,
  Truck,
  Undo2,
  Users,
  X,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import AppLayout from '../components/layout/AppLayout'
import MetricToggle from '../components/charts/MetricToggle'
import TopProductsBarChart from '../components/charts/TopProductsBarChart'
import { useBusinessSettings, useFormatCurrency } from '../context/BusinessSettingsContext'
import { listAllReturns, listSales } from '../services/sales'
import { getAgingReport, getExpenseSummary, getPayableReport } from '../services/reports'
import { listPurchaseOrders } from '../services/purchaseOrders'
import { listProducts } from '../services/products'
import { listProductSuppliers } from '../services/productSuppliers'
import { onDataChanged } from '../utils/dataChangeBus'
import { formatDate as toLocalCalendarDay } from '../utils/timestamp'

function formatPercent(part, whole) {
  if (!whole) return '0%'
  return `${((part / whole) * 100).toFixed(1)}%`
}

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

// Formats using local calendar components, not toISOString() (which is
// UTC-based and rolls back a day for any positive-UTC-offset timezone when
// applied to a local midnight Date - e.g. new Date('2026-08-01T00:00:00')
// in UTC+8 serializes to '2026-07-31').
function toISODate(date) {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function defaultDateRange() {
  const to = new Date()
  const from = new Date()
  from.setDate(from.getDate() - 29)
  return { from: toISODate(from), to: toISODate(to) }
}

// `instant: true` (the default) is for fields that are genuine UTC
// instants - sale_date, order_date - and routes through the shared
// parseInstant-based converter so a sale/order near local midnight lands in
// the correct calendar day for the viewer, not the raw UTC day. Pass
// `instant: false` for a field that's stored as a datetime but doesn't
// actually mean a UTC instant (expense_date - see Expenses.jsx's own
// comment on why it deliberately skips this same conversion): reinterpreting
// that as UTC and reprojecting to local time would shift the displayed date
// for negative-UTC-offset viewers, since there's nothing real to convert.
function filterByDateRange(list, dateField, from, to, { instant = true } = {}) {
  return list.filter((item) => {
    const raw = item[dateField]
    if (!raw) return false
    const day = instant ? toLocalCalendarDay(raw) : raw.slice(0, 10)
    if (!day || day === '-') return false
    if (from && day < from) return false
    if (to && day > to) return false
    return true
  })
}

// The period of equal length immediately preceding [dateFrom, dateTo], used
// as the baseline for every "vs previous period" comparison on this page.
function getPreviousPeriod(dateFrom, dateTo) {
  if (!dateFrom || !dateTo) return null
  const from = new Date(`${dateFrom}T00:00:00`)
  const to = new Date(`${dateTo}T00:00:00`)
  if (to < from) return null

  const lengthDays = Math.round((to - from) / 86400000) + 1
  const prevTo = new Date(from)
  prevTo.setDate(prevTo.getDate() - 1)
  const prevFrom = new Date(prevTo)
  prevFrom.setDate(prevFrom.getDate() - (lengthDays - 1))

  return { from: toISODate(prevFrom), to: toISODate(prevTo), lengthDays }
}

function computeSalesAggregates(salesList) {
  const totalRevenue = salesList.reduce((sum, s) => sum + Number(s.total_amount || 0), 0)
  const totalDiscount = salesList.reduce((sum, s) => sum + Number(s.discount_amount || 0), 0)
  return { totalRevenue, totalDiscount, count: salesList.length }
}

function computeCogs(salesList, productCostById) {
  let cogs = 0
  for (const sale of salesList) {
    for (const item of sale.items || []) {
      if (item.product_id == null) continue // services carry no cost basis
      cogs += (productCostById.get(item.product_id) ?? 0) * Number(item.quantity || 0)
    }
  }
  return cogs
}

// Simple percentage change vs a prior-period baseline. A zero baseline can't
// produce a meaningful percentage, so it's omitted instead of divided by zero.
function computeChange(current, previous) {
  if (previous === 0) {
    if (current === 0) return { percent: 0, direction: 'flat' }
    return { percent: null, direction: current > 0 ? 'up' : 'down' }
  }
  const percent = ((current - previous) / Math.abs(previous)) * 100
  return { percent, direction: percent > 0 ? 'up' : percent < 0 ? 'down' : 'flat' }
}

const MONTH_ABBR = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

// Last `days` local-calendar days (today inclusive), oldest first, zero-
// filled so every day is visible on the x-axis regardless of whether it had
// any sales - same fixed, all-dates-visible window Dashboard.jsx's own
// "Sales trend" chart uses, deliberately independent of this page's own
// date-range filter above (that filter still scopes every KPI tile/other
// chart on the page; only this trend chart stays pinned to "recently").
// Computed from the FULL unfiltered sales/returns list, not filteredSales.
function buildDailyRevenueTrend(allSales, allReturns, days = 14) {
  const now = new Date()
  const dailyTotals = {}
  const trend = []
  for (let i = days - 1; i >= 0; i -= 1) {
    const dayDate = new Date(now)
    dayDate.setDate(dayDate.getDate() - i)
    const day = toISODate(dayDate)
    dailyTotals[day] = 0
    trend.push({ date: day, label: `${MONTH_ABBR[dayDate.getMonth()]} ${dayDate.getDate()}`, total: 0 })
  }
  for (const sale of allSales) {
    if (!sale.sale_date) continue
    const day = toLocalCalendarDay(sale.sale_date)
    if (day in dailyTotals) dailyTotals[day] += Number(sale.total_amount || 0)
  }
  for (const ret of allReturns) {
    if (!ret.returned_at) continue
    const day = toLocalCalendarDay(ret.returned_at)
    if (day in dailyTotals) dailyTotals[day] -= Number(ret.amount || 0)
  }
  for (const point of trend) point.total = dailyTotals[point.date]
  return trend
}

// Revenue per calendar month over the last `months` months (this month
// inclusive), oldest first, zero-filled the same way - the monthly-
// aggregated counterpart to the daily trend above, for spotting a
// longer-range pattern the 14-day window can't show.
function buildMonthlyRevenueTrend(allSales, allReturns, months = 12) {
  const now = new Date()
  const monthlyTotals = {}
  const trend = []
  for (let i = months - 1; i >= 0; i -= 1) {
    const monthDate = new Date(now.getFullYear(), now.getMonth() - i, 1)
    const key = `${monthDate.getFullYear()}-${String(monthDate.getMonth() + 1).padStart(2, '0')}`
    monthlyTotals[key] = 0
    trend.push({ date: key, label: `${MONTH_ABBR[monthDate.getMonth()]} ${String(monthDate.getFullYear()).slice(2)}`, total: 0 })
  }
  for (const sale of allSales) {
    if (!sale.sale_date) continue
    const key = toLocalCalendarDay(sale.sale_date).slice(0, 7)
    if (key in monthlyTotals) monthlyTotals[key] += Number(sale.total_amount || 0)
  }
  for (const ret of allReturns) {
    if (!ret.returned_at) continue
    const key = toLocalCalendarDay(ret.returned_at).slice(0, 7)
    if (key in monthlyTotals) monthlyTotals[key] -= Number(ret.amount || 0)
  }
  for (const point of trend) point.total = monthlyTotals[point.date]
  return trend
}

// Renders nothing when there's no prior-period baseline to compare against -
// a placeholder phrase would just be filler.
function ChangeBadge({ change }) {
  if (!change || change.percent === null) return null

  const Icon = change.direction === 'flat' ? Minus : change.direction === 'up' ? ArrowUpRight : ArrowDownRight
  const colorClasses =
    change.direction === 'flat'
      ? 'text-slate-400'
      : change.direction === 'up'
        ? 'text-emerald-600'
        : 'text-red-600'

  return (
    <p className={`mt-1.5 flex items-center gap-1 text-xs font-medium ${colorClasses}`}>
      <Icon size={13} />
      {change.direction === 'flat'
        ? 'No change'
        : `${change.percent > 0 ? '+' : ''}${change.percent.toFixed(1)}%`}{' '}
      <span className="font-normal text-slate-400">vs previous period</span>
    </p>
  )
}

// KPI tiles read most consistently when every tile within the same row/
// section shares one font size. Sizing each tile independently by its own
// value's length (the previous approach) made shorter numbers look bigger
// than longer ones in the very same row - a visual weight difference with
// no relation to actual importance. Instead, the caller picks ONE size for
// the whole group (see kpiGroupSizeClass below), based on the single
// longest value across every tile in that group, and every tile in the
// group is rendered at that shared size. `truncate` on the element itself
// is still the safety net for any single value that's too long even at the
// smallest tier.
//
// Thresholds are deliberately conservative - formatCurrency has no
// thousands separator (e.g. "RM 76543.21", 11 chars; a negative net-profit
// figure or a multi-char currency code like "SAR" pushes past 13-14) and
// the 5-tile Profit Snapshot row only has ~130-200px per tile at a normal
// laptop viewport (1024-1440px) even after the grid-column easing on that
// row (see its `2xl:grid-cols-5` below) - this used to size those values
// at text-2xl/3xl and truncate them mid-number. An extra, smaller tier
// plus lower thresholds means a typical currency value now lands on
// text-xl/2xl instead, which fits comfortably at those widths.
function kpiGroupSizeClass(values) {
  const maxLength = values.reduce((max, value) => Math.max(max, String(value).length), 0)
  if (maxLength > 15) return 'text-lg sm:text-xl'
  if (maxLength > 11) return 'text-xl sm:text-2xl'
  if (maxLength > 8) return 'text-2xl sm:text-3xl'
  return 'text-3xl sm:text-4xl'
}

// Tone drives the top strip + icon badge + (for success/warning) the value
// color, same system as Dashboard.jsx's StatCard - "accent" marks the one
// hero figure per row, "neutral" is every supporting figure, and
// "success"/"warning" carry an inherent positive/negative reading (net
// profit, low-stock count) the same way the value itself already did via
// the old ad-hoc valueClassName override.
const KPI_TONE_STYLES = {
  accent: {
    strip: 'bg-accent-400',
    badge: 'bg-accent-50 text-accent-600',
    border: 'border-slate-200',
    value: 'text-slate-900',
  },
  neutral: {
    strip: 'bg-slate-300',
    badge: 'bg-slate-100 text-slate-500',
    border: 'border-slate-200',
    value: 'text-slate-900',
  },
  success: {
    strip: 'bg-emerald-400',
    badge: 'bg-emerald-50 text-emerald-600',
    border: 'border-slate-200',
    value: 'text-emerald-600',
  },
  warning: {
    strip: 'bg-red-400',
    badge: 'bg-red-50 text-red-600',
    border: 'border-red-200',
    value: 'text-red-600',
  },
}

function KpiTile({ icon: Icon, label, value, change, tone = 'neutral', valueSizeClass }) {
  const styles = KPI_TONE_STYLES[tone] ?? KPI_TONE_STYLES.neutral

  return (
    <div className={`relative overflow-hidden rounded-xl border ${styles.border} bg-white p-4 sm:p-5`}>
      <span className={`absolute inset-x-0 top-0 h-1 ${styles.strip}`} aria-hidden="true" />
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{label}</p>
        <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${styles.badge}`}>
          <Icon size={15} />
        </div>
      </div>
      <p
        title={String(value)}
        className={`mt-3 truncate font-semibold tracking-tight tabular-nums ${valueSizeClass} ${styles.value}`}
      >
        {value}
      </p>
      {change !== undefined && <ChangeBadge change={change} />}
    </div>
  )
}

// A clickable <th> for the Receivables aging table - toggles direction on
// repeat clicks of the same column, defaults to descending on a new one
// (matches the table's own "most overdue first" default sort on mount).
function SortableTh({ label, sortKey, activeKey, dir, onSort, align = 'left' }) {
  const isActive = activeKey === sortKey
  return (
    <th className={`py-2 pr-3 ${align === 'right' ? 'text-right' : 'text-left'}`}>
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        className={`inline-flex items-center gap-1 transition-colors hover:text-slate-700 ${
          align === 'right' ? 'flex-row-reverse' : ''
        } ${isActive ? 'text-slate-700' : 'text-slate-500'}`}
      >
        {label}
        <ArrowUpDown
          size={11}
          className={`transition-transform ${isActive ? 'text-accent-600' : 'text-slate-300'} ${
            isActive && dir === 'asc' ? 'rotate-180' : ''
          }`}
        />
      </button>
    </th>
  )
}

function CardHeader({ icon: Icon, title, infoTooltip }) {
  return (
    <div className="flex items-center gap-3">
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
        <Icon size={18} />
      </div>
      <div className="flex items-center gap-1.5">
        <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
        {infoTooltip && (
          <span title={infoTooltip} className="text-slate-400">
            <Info size={13} />
          </span>
        )}
      </div>
    </div>
  )
}

function ReportCard({ icon, title, infoTooltip, badge, subtitle, children }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <CardHeader icon={icon} title={title} infoTooltip={infoTooltip} />
        {badge}
      </div>
      {subtitle && <p className="mt-1.5 pl-12 text-xs text-slate-500">{subtitle}</p>}
      <div className="mt-6 space-y-5">{children}</div>
    </section>
  )
}

// Lighter-weight than ReportCard's own chrome, deliberately - this nests
// inside an already-bordered, already-shadowed ReportCard, so it stays a
// flat tinted panel rather than stacking a second border+shadow on top.
function ChartFrame({ icon: Icon, title, action, children }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/40 p-4 sm:p-5">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white text-slate-500 ring-1 ring-inset ring-slate-200">
            <Icon size={15} />
          </div>
          <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
        </div>
        {action}
      </div>
      <div className="mt-4 h-56">{children}</div>
    </div>
  )
}

function EmptyChartState({ children }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 text-sm text-slate-400">
      <Inbox size={20} className="text-slate-300" />
      {children}
    </div>
  )
}

// Shown in place of a section's normal content when that section's own
// data dependency failed to load (most commonly a 403 for a role without
// access to that resource) - every other section keeps rendering normally,
// since this fix's whole point is that one failure no longer takes down
// the entire page.
function SectionUnavailable({ message }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-slate-300 bg-slate-50/60 px-6 py-10 text-center text-sm text-slate-500">
      <AlertCircle size={20} className="text-slate-400" />
      {message}
    </div>
  )
}

// Expense figures are fetched separately from the rest of the page (see the
// expense-summary effect) and re-fetch on every date-range change, unlike
// sales/purchase-orders/products which are fetched once and filtered
// client-side - so unlike the rest of the page, the Profit/Expense cards
// can be mid-refetch even after the main `loading` gate has cleared.
function SectionLoading() {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-slate-200 bg-slate-50/40 px-6 py-10 text-center text-sm text-slate-400">
      <PiggyBank size={20} className="animate-pulse text-slate-300" />
      Loading…
    </div>
  )
}

function RankedBarChart({ data, dataKey, nameKey = 'name', valueLabel }) {
  const formatCurrency = useFormatCurrency()

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, left: 0, bottom: 4 }}>
        <CartesianGrid horizontal={false} stroke="var(--color-slate-200)" strokeDasharray="3 3" />
        <XAxis
          type="number"
          tick={{ fontSize: 11, fill: 'var(--color-slate-500)' }}
          axisLine={{ stroke: 'var(--color-slate-200)' }}
          tickLine={false}
          tickFormatter={(value) => formatCurrency(value)}
        />
        <YAxis
          type="category"
          dataKey={nameKey}
          tick={{ fontSize: 12, fill: 'var(--color-slate-700)' }}
          axisLine={false}
          tickLine={false}
          width={110}
        />
        <Tooltip
          cursor={{ fill: 'var(--color-slate-50)' }}
          contentStyle={{ borderRadius: 8, borderColor: 'var(--color-slate-200)', fontSize: 12 }}
          labelStyle={{ color: 'var(--color-slate-700)', fontWeight: 600 }}
          formatter={(value) => [formatCurrency(value), valueLabel]}
        />
        <Bar dataKey={dataKey} fill="var(--color-accent-600)" radius={[0, 4, 4, 0]} maxBarSize={22} />
      </BarChart>
    </ResponsiveContainer>
  )
}

const TREND_VIEW_OPTIONS = [
  { value: 'daily', label: 'Last 14 days' },
  { value: 'monthly', label: 'Last 12 months' },
]

// Segmented control for the Revenue trend chart's own daily/monthly view -
// same visual language as MetricToggle (the Top 5 products chart's own
// revenue/units toggle) but a local pair of options specific to this chart.
function TrendViewToggle({ value, onChange }) {
  return (
    <div className="flex gap-0.5 rounded-lg border border-slate-200 bg-slate-100 p-1 text-xs font-semibold">
      {TREND_VIEW_OPTIONS.map((option) => (
        <button
          key={option.value}
          type="button"
          onClick={() => onChange(option.value)}
          aria-pressed={value === option.value}
          className={`rounded-md px-3 py-1.5 transition-colors ${
            value === option.value
              ? 'bg-accent-600 text-white shadow-sm'
              : 'text-slate-500 hover:bg-white hover:text-slate-700'
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

const inputClasses =
  'block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none'
const labelClasses = 'block text-sm font-medium text-slate-700'

const PRESETS = [
  { label: 'Last 7 days', days: 7 },
  { label: 'Last 30 days', days: 30 },
  { label: 'Last 90 days', days: 90 },
]

const SECTIONS = [
  { key: 'all', label: 'All' },
  { key: 'profit', label: 'Profit' },
  { key: 'sales', label: 'Sales' },
  { key: 'returns', label: 'Returns' },
  { key: 'receivables', label: 'Receivables' },
  { key: 'payables', label: 'Payables' },
  { key: 'expenses', label: 'Expenses' },
  { key: 'purchases', label: 'Purchases' },
  { key: 'inventory', label: 'Inventory' },
]

// Bucket display order/tone - "not_due" reads neutral (nothing wrong yet),
// severity ramps up through the overdue buckets. Keys match
// compute_aging_report's own bucket keys (routes/reports.py) exactly.
const AGING_BUCKET_TONE = {
  not_due: 'neutral',
  '0-30': 'warning',
  '31-60': 'warning',
  '61-90': 'warning',
  '90+': 'warning',
}

// Same idea as AGING_BUCKET_TONE, for compute_payable_report's own bucket
// keys - no "not_due" equivalent exists here (a PurchaseOrder has no
// due_date field), so 0-30 is the neutral "just ordered" bucket instead.
const PAYABLE_BUCKET_TONE = {
  '0-30': 'neutral',
  '31-60': 'warning',
  '61-90': 'warning',
  '90+': 'warning',
}

const REFUND_METHOD_LABELS = {
  cash: 'Cash',
  card: 'Card',
  cheque: 'Cheque',
  bank_transfer: 'Bank transfer',
}

export default function Reports() {
  const { settings } = useBusinessSettings()
  const formatCurrency = useFormatCurrency()

  const initialRange = useMemo(() => defaultDateRange(), [])
  const [dateFrom, setDateFrom] = useState(initialRange.from)
  const [dateTo, setDateTo] = useState(initialRange.to)
  const [activeSection, setActiveSection] = useState('all')
  const [topProductsMetric, setTopProductsMetric] = useState('revenue') // 'revenue' | 'units'
  const [trendView, setTrendView] = useState('daily') // 'daily' (last 14 days) | 'monthly' (last 12 months)
  const [agingSortKey, setAgingSortKey] = useState('days_overdue')
  const [agingSortDir, setAgingSortDir] = useState('desc') // most overdue first by default
  const [payableSortKey, setPayableSortKey] = useState('days_outstanding')
  const [payableSortDir, setPayableSortDir] = useState('desc') // oldest order first by default

  const [sales, setSales] = useState([])
  const [returns, setReturns] = useState([])
  const [purchaseOrders, setPurchaseOrders] = useState([])
  const [products, setProducts] = useState([])
  const [loading, setLoading] = useState(true)
  // One resource's fetch failing (most commonly purchase-orders, which
  // sales_manager has zero access to - the only role/resource combination
  // in this app where a viewer of this page is guaranteed to hit exactly
  // this) used to reject the whole Promise.all, wiping every section's data
  // back to empty with a single raw error banner at the top, even though
  // sales/products all loaded fine underneath. Promise.allSettled plus one
  // error slot per resource means each section below renders (or shows its
  // own "not available" state) independently of the others.
  const [salesError, setSalesError] = useState('')
  const [returnsError, setReturnsError] = useState('')
  const [purchaseOrdersError, setPurchaseOrdersError] = useState('')
  const [productsError, setProductsError] = useState('')

  // Products are fetched independently here rather than via ProductsContext:
  // that context fetches once per session and is never invalidated (same
  // reason Header.jsx's low-stock alert does its own fetch), so stock/reorder
  // edits made after the first page visit this session would otherwise still
  // read stale on the Inventory report below.
  //
  // Expenses are deliberately NOT fetched here - see the separate
  // expense-summary effect below. GET /api/expenses (raw, itemized rows) is
  // restricted to business_owner/financial_analyst; this page instead calls
  // the aggregate-only GET /api/reports/expense-summary, which every role
  // can reach and which is scoped by date range server-side rather than
  // fetched-once-and-filtered-client-side like the other three resources.
  useEffect(() => {
    async function loadAll() {
      setLoading(true)
      const [salesResult, returnsResult, purchaseOrdersResult, productsResult] = await Promise.allSettled([
        listSales(),
        listAllReturns(),
        listPurchaseOrders(),
        listProducts(),
      ])

      if (salesResult.status === 'fulfilled') {
        setSales(salesResult.value)
        setSalesError('')
      } else {
        setSalesError(extractErrorMessage(salesResult.reason, 'Failed to load sales data.'))
      }

      if (returnsResult.status === 'fulfilled') {
        setReturns(returnsResult.value)
        setReturnsError('')
      } else {
        setReturnsError(extractErrorMessage(returnsResult.reason, 'Failed to load returns data.'))
      }

      if (purchaseOrdersResult.status === 'fulfilled') {
        setPurchaseOrders(purchaseOrdersResult.value)
        setPurchaseOrdersError('')
      } else {
        setPurchaseOrdersError(
          extractErrorMessage(purchaseOrdersResult.reason, 'Purchase order data is not available.')
        )
      }

      if (productsResult.status === 'fulfilled') {
        setProducts(productsResult.value)
        setProductsError('')
      } else {
        setProductsError(extractErrorMessage(productsResult.reason, 'Failed to load product data.'))
      }

      setLoading(false)
    }
    loadAll()
    // A sale/purchase-order/product change made through the AI assistant
    // while this page is already open used to leave every section here
    // silently stale until a manual reload - the same class of bug fixed on
    // Dashboard.jsx, and the reason "today" could look right on one page
    // and wrong on the other depending on which had been open longer. See
    // dataChangeBus.js. A return's own write tool reuses the 'sale'
    // resource (it's sale-scoped data, fetched right alongside it above)
    // rather than a separate 'return' one, so the existing 'sale'
    // subscription already covers it.
    const unsubscribers = [
      onDataChanged('sale', loadAll),
      onDataChanged('purchase_order', loadAll),
      onDataChanged('product', loadAll),
    ]
    return () => unsubscribers.forEach((unsubscribe) => unsubscribe())
  }, [])

  function applyPreset(days) {
    const to = new Date()
    const from = new Date()
    from.setDate(from.getDate() - (days - 1))
    setDateFrom(toISODate(from))
    setDateTo(toISODate(to))
  }

  const showSection = (key) => activeSection === 'all' || activeSection === key

  const filteredSales = useMemo(
    () => filterByDateRange(sales, 'sale_date', dateFrom, dateTo),
    [sales, dateFrom, dateTo]
  )
  const filteredReturns = useMemo(
    () => filterByDateRange(returns, 'returned_at', dateFrom, dateTo),
    [returns, dateFrom, dateTo]
  )
  const filteredPurchaseOrders = useMemo(
    () => filterByDateRange(purchaseOrders, 'order_date', dateFrom, dateTo),
    [purchaseOrders, dateFrom, dateTo]
  )

  const previousPeriod = useMemo(() => getPreviousPeriod(dateFrom, dateTo), [dateFrom, dateTo])
  const prevFilteredSales = useMemo(
    () => (previousPeriod ? filterByDateRange(sales, 'sale_date', previousPeriod.from, previousPeriod.to) : []),
    [sales, previousPeriod]
  )
  // Returns recognized against the period they themselves happened in
  // (returned_at), not retroactively rewriting the period of the original
  // sale - the previous-period counterpart of filteredReturns, needed so
  // the "vs previous period" revenue/profit comparisons net out returns on
  // both sides consistently.
  const prevFilteredReturns = useMemo(
    () =>
      previousPeriod ? filterByDateRange(returns, 'returned_at', previousPeriod.from, previousPeriod.to) : [],
    [returns, previousPeriod]
  )

  // Expense figures come from the server pre-aggregated (GET
  // /api/reports/expense-summary), scoped by date range via query params -
  // unlike sales/purchase-orders/products above, there's no local raw list
  // to filter client-side, since the raw endpoint is role-restricted and
  // this page deliberately never touches it. Re-fetches (both the current
  // range and the equal-length previous-period range, for the "vs previous
  // period" comparisons) whenever the date range changes.
  const [expenseReport, setExpenseReport] = useState({ total: 0, categories: [], topCategories: [] })
  const [prevExpenseTotal, setPrevExpenseTotal] = useState(0)
  const [expensesLoading, setExpensesLoading] = useState(true)
  const [expensesError, setExpensesError] = useState('')

  useEffect(() => {
    let cancelled = false
    async function loadExpenseSummary() {
      setExpensesLoading(true)
      const currentParams = {}
      if (dateFrom) currentParams.date_from = dateFrom
      if (dateTo) currentParams.date_to = dateTo

      const [currentResult, prevResult] = await Promise.allSettled([
        getExpenseSummary(currentParams),
        previousPeriod
          ? getExpenseSummary({ date_from: previousPeriod.from, date_to: previousPeriod.to })
          : Promise.resolve({ total: 0, categories: [] }),
      ])
      if (cancelled) return

      if (currentResult.status === 'fulfilled') {
        const categories = currentResult.value.categories || []
        setExpenseReport({
          total: currentResult.value.total || 0,
          categories,
          topCategories: categories.slice(0, 5),
        })
        setExpensesError('')
      } else {
        setExpensesError(extractErrorMessage(currentResult.reason, 'Failed to load expense data.'))
      }

      setPrevExpenseTotal(prevResult.status === 'fulfilled' ? prevResult.value.total || 0 : 0)
      setExpensesLoading(false)
    }
    loadExpenseSummary()
    return () => {
      cancelled = true
    }
  }, [dateFrom, dateTo, previousPeriod])

  // Accounts-receivable aging - a live snapshot (today vs. each unpaid
  // sale's own due_date), not scoped to the date-range picker above, same
  // "not scoped to date range" treatment the Inventory report already gets
  // below. Server-computed (GET /api/reports/aging, routes/reports.py's
  // compute_aging_report) rather than derived from the sales/returns
  // already fetched above, so this can never drift from what the Sale
  // detail view / the chatbot's check_aging_report tool report for the
  // same sale.
  const [agingReport, setAgingReport] = useState({ overall_total_owed: 0, overall_count: 0, buckets: [] })
  const [agingLoading, setAgingLoading] = useState(true)
  const [agingError, setAgingError] = useState('')

  useEffect(() => {
    let cancelled = false
    async function loadAging() {
      setAgingLoading(true)
      try {
        const data = await getAgingReport()
        if (!cancelled) {
          setAgingReport(data)
          setAgingError('')
        }
      } catch (err) {
        if (!cancelled) setAgingError(extractErrorMessage(err, 'Failed to load the aging report.'))
      } finally {
        if (!cancelled) setAgingLoading(false)
      }
    }
    loadAging()
    // A sale/return/mark-paid change (manual or AI) can move a sale in or
    // out of "unpaid", or change what's owed on one - reuses the 'sale'
    // dataChangeBus resource, same as the primary loadAll effect above.
    const unsubscribe = onDataChanged('sale', loadAging)
    return () => {
      cancelled = true
      unsubscribe()
    }
  }, [])

  // Accounts-payable counterpart to the aging effect above - a live
  // snapshot (today vs. each unpaid order's own order_date), not scoped to
  // the date-range picker. Server-computed (GET /api/reports/payable,
  // routes/reports.py's compute_payable_report), entirely independent of
  // agingReport above - neither reads the other's data or total, so there
  // is nothing here that could double-count against the Receivables
  // section. Fetched unconditionally regardless of role, same as
  // listPurchaseOrders() in the primary loadAll effect above - sales_manager
  // (the one role without purchase-order access) simply sees this
  // section's own error state, matching how the Purchases section already
  // behaves for that role.
  const [payableReport, setPayableReport] = useState({ overall_total_owed: 0, overall_count: 0, buckets: [] })
  const [payableLoading, setPayableLoading] = useState(true)
  const [payableError, setPayableError] = useState('')

  useEffect(() => {
    let cancelled = false
    async function loadPayable() {
      setPayableLoading(true)
      try {
        const data = await getPayableReport()
        if (!cancelled) {
          setPayableReport(data)
          setPayableError('')
        }
      } catch (err) {
        if (!cancelled) setPayableError(extractErrorMessage(err, 'Payable data is not available.'))
      } finally {
        if (!cancelled) setPayableLoading(false)
      }
    }
    loadPayable()
    // A PO created, received, cancelled, or marked paid all change what's
    // owed to suppliers.
    const unsubscribe = onDataChanged('purchase_order', loadPayable)
    return () => {
      cancelled = true
      unsubscribe()
    }
  }, [])

  // COGS prefers real per-supplier cost over the product-level cost_price
  // fallback, since Products.jsx no longer collects cost_price from the
  // form - new products default it to 0 and rely entirely on supplier
  // links for actual cost. Falls back to cost_price only when a product
  // has no supplier links yet (e.g. legacy products, or ones not yet
  // linked), so historical data isn't silently zeroed out.
  const [supplierLinksByProductId, setSupplierLinksByProductId] = useState({})

  useEffect(() => {
    if (products.length === 0) return
    let cancelled = false
    Promise.all(
      products.map((product) =>
        listProductSuppliers(product.id)
          .then((links) => [product.id, links])
          .catch(() => [product.id, []])
      )
    ).then((results) => {
      if (!cancelled) setSupplierLinksByProductId(Object.fromEntries(results))
    })
    return () => {
      cancelled = true
    }
  }, [products])

  const productCostById = useMemo(() => {
    return new Map(
      products.map((product) => {
        const links = supplierLinksByProductId[product.id]
        const effectiveCost =
          links && links.length > 0
            ? Math.min(...links.map((link) => Number(link.cost_price)))
            : Number(product.cost_price || 0)
        return [product.id, effectiveCost]
      })
    )
  }, [products, supplierLinksByProductId])

  const salesReport = useMemo(() => {
    const { totalRevenue: grossRevenue, totalDiscount, count } = computeSalesAggregates(filteredSales)
    // Net of returns recorded within this same date range (by returned_at,
    // same "contra-revenue in the period it occurs" treatment used
    // throughout this page) - this is the figure shown as "Total revenue"
    // everywhere below and fed into the profit snapshot, so a return is
    // reflected in both without double-counting it. grossRevenue is kept
    // separately only for returnRate's own denominator.
    const totalReturnedInRange = filteredReturns.reduce((sum, r) => sum + Number(r.amount || 0), 0)
    const totalRevenue = grossRevenue - totalReturnedInRange

    const dailyTrend = buildDailyRevenueTrend(sales, returns, 14)
    const monthlyTrend = buildMonthlyRevenueTrend(sales, returns, 12)

    // Net of returns recorded within this same filtered date range (by
    // returned_at, via filteredReturns - not item.returned_quantity, which
    // is all-time and would pull in returns outside the selected range,
    // the same "contra-revenue in the period it occurs" scope totalRevenue
    // above already uses). Keyed two ways: per sale_item_id for the
    // product breakdown (a sale can have several lines), per sale_id for
    // the customer breakdown (summed across every line on that sale).
    const returnedAmountBySaleItemId = {}
    const returnedAmountBySaleId = {}
    for (const r of filteredReturns) {
      returnedAmountBySaleItemId[r.sale_item_id] = (returnedAmountBySaleItemId[r.sale_item_id] || 0) + Number(r.amount || 0)
      returnedAmountBySaleId[r.sale_id] = (returnedAmountBySaleId[r.sale_id] || 0) + Number(r.amount || 0)
    }

    const revenueByProduct = {}
    const revenueByCustomer = {}
    for (const sale of filteredSales) {
      for (const item of sale.items || []) {
        if (item.product_id == null) continue
        if (!revenueByProduct[item.product_id]) {
          revenueByProduct[item.product_id] = {
            productId: item.product_id,
            name: item.product_name || `Product #${item.product_id}`,
            revenue: 0,
            qty: 0,
          }
        }
        // qty stays gross (units that moved) - only the dollar figure is
        // netted, same "a returned sale still happened" treatment count
        // gets everywhere else on this page.
        revenueByProduct[item.product_id].revenue +=
          Number(item.subtotal || 0) - (returnedAmountBySaleItemId[item.id] || 0)
        revenueByProduct[item.product_id].qty += Number(item.quantity || 0)
      }

      // Walk-in (no customer_id) sales are grouped into one "Walk-in" entry
      // rather than excluded - they're real revenue and often the bulk of it
      // for a small in-store business, so dropping them would hide most of
      // the picture rather than clean it up.
      const key = sale.customer_id != null ? sale.customer_id : 'walk-in'
      const name = sale.customer_id != null ? sale.customer_name || `Customer #${sale.customer_id}` : 'Walk-in'
      if (!revenueByCustomer[key]) {
        revenueByCustomer[key] = { name, revenue: 0 }
      }
      revenueByCustomer[key].revenue += Number(sale.total_amount || 0) - (returnedAmountBySaleId[sale.id] || 0)
    }
    const allProductStats = Object.values(revenueByProduct)
    const topProductsByRevenue = [...allProductStats].sort((a, b) => b.revenue - a.revenue).slice(0, 5)
    const topProductsByUnits = [...allProductStats].sort((a, b) => b.qty - a.qty).slice(0, 5)
    const topCustomers = Object.values(revenueByCustomer)
      .sort((a, b) => b.revenue - a.revenue)
      .slice(0, 5)

    return {
      totalRevenue,
      grossRevenue,
      totalReturnedInRange,
      totalDiscount,
      count,
      dailyTrend,
      monthlyTrend,
      topProductsByRevenue,
      topProductsByUnits,
      topCustomers,
    }
  }, [filteredSales, filteredReturns, sales, returns])

  const returnsReport = useMemo(() => {
    const totalReturns = filteredReturns.length
    const totalRefunded = filteredReturns.reduce((sum, r) => sum + Number(r.amount || 0), 0)
    // Refunded amount as a share of the same period's own GROSS revenue
    // (before netting out returns) - "what fraction of what was sold came
    // back", not diluted by the fact that totalRevenue above is already
    // net. "0%" rather than a divide-by-zero when there's no revenue to
    // compare against yet.
    const returnRate = salesReport.grossRevenue > 0 ? (totalRefunded / salesReport.grossRevenue) * 100 : 0

    const byProduct = {}
    const byMethod = {}
    for (const ret of filteredReturns) {
      const name = ret.product_name || ret.service_name || `Item #${ret.sale_item_id}`
      if (!byProduct[name]) byProduct[name] = { name, amount: 0, qty: 0 }
      byProduct[name].amount += Number(ret.amount || 0)
      byProduct[name].qty += Number(ret.quantity || 0)

      // null for a return against an unpaid sale - nothing was refunded
      // (see validate_return_payload on the backend).
      const methodLabel = ret.refund_method ? REFUND_METHOD_LABELS[ret.refund_method] || ret.refund_method : 'No refund (unpaid)'
      if (!byMethod[methodLabel]) byMethod[methodLabel] = { method: methodLabel, amount: 0 }
      byMethod[methodLabel].amount += Number(ret.amount || 0)
    }
    const topReturnedProducts = Object.values(byProduct)
      .sort((a, b) => b.amount - a.amount)
      .slice(0, 5)
    const byRefundMethod = Object.values(byMethod).sort((a, b) => b.amount - a.amount)

    return { totalReturns, totalRefunded, returnRate, topReturnedProducts, byRefundMethod }
  }, [filteredReturns, salesReport.grossRevenue])

  const prevSalesAggregates = useMemo(() => computeSalesAggregates(prevFilteredSales), [prevFilteredSales])
  const prevTotalReturnedAmount = useMemo(
    () => prevFilteredReturns.reduce((sum, r) => sum + Number(r.amount || 0), 0),
    [prevFilteredReturns]
  )
  const prevNetRevenue = prevSalesAggregates.totalRevenue - prevTotalReturnedAmount
  const prevCogs = useMemo(
    () => computeCogs(prevFilteredSales, productCostById),
    [prevFilteredSales, productCostById]
  )
  // expenseReport and prevExpenseTotal are state now, set by the
  // expense-summary effect above - the backend does this date-range
  // aggregation server-side, so there's nothing left to derive here.

  const purchaseReport = useMemo(() => {
    const received = filteredPurchaseOrders.filter((po) => po.status === 'received')
    const totalReceivedSpend = received.reduce(
      (sum, po) => sum + (po.items || []).reduce((s, item) => s + Number(item.subtotal || 0), 0),
      0
    )

    const statusCounts = { pending: 0, received: 0, cancelled: 0 }
    for (const po of filteredPurchaseOrders) {
      if (statusCounts[po.status] !== undefined) statusCounts[po.status] += 1
    }

    const spendBySupplier = {}
    for (const po of received) {
      const key = po.supplier_id ?? 'unknown'
      const name = po.supplier_name || `Supplier #${po.supplier_id}`
      const poSpend = (po.items || []).reduce((s, item) => s + Number(item.subtotal || 0), 0)
      if (!spendBySupplier[key]) spendBySupplier[key] = { name, spend: 0 }
      spendBySupplier[key].spend += poSpend
    }
    const topSuppliers = Object.values(spendBySupplier)
      .sort((a, b) => b.spend - a.spend)
      .slice(0, 5)

    return { totalReceivedSpend, statusCounts, topSuppliers }
  }, [filteredPurchaseOrders])

  const inventoryReport = useMemo(() => {
    // Mirrors COGS's cost lookup below: per-supplier cost first, falling
    // back to product.cost_price only when a product has no supplier link
    // - cost_price alone is now frozen at a placeholder 0 for new products.
    const totalStockValue = products.reduce(
      (sum, p) => sum + (productCostById.get(p.id) ?? 0) * Number(p.stock_quantity || 0),
      0
    )
    const lowStock = products
      .filter((p) => p.stock_quantity <= p.reorder_level)
      .sort((a, b) => a.stock_quantity - b.stock_quantity)

    return { totalStockValue, lowStock }
  }, [products, productCostById])

  const profitSnapshot = useMemo(() => {
    // Already net of returns (salesReport.totalRevenue) - a return reduces
    // revenue here, which flows straight through to gross/net profit below,
    // without touching cogs: returned stock is never restored to inventory
    // (a deliberate business rule, see create_return_core on the backend),
    // so the cost of goods sold was genuinely incurred regardless of the
    // return and stays exactly what it would be without one.
    const revenue = salesReport.totalRevenue
    const cogs = computeCogs(filteredSales, productCostById)
    const totalExpenses = expenseReport.total
    const grossProfit = revenue - cogs
    const netProfit = grossProfit - totalExpenses

    return { revenue, cogs, totalExpenses, grossProfit, netProfit }
  }, [filteredSales, productCostById, salesReport.totalRevenue, expenseReport.total])

  const prevGrossProfit = prevNetRevenue - prevCogs
  const prevNetProfit = prevGrossProfit - prevExpenseTotal

  const changes = {
    revenue: computeChange(profitSnapshot.revenue, prevNetRevenue),
    discount: computeChange(salesReport.totalDiscount, prevSalesAggregates.totalDiscount),
    count: computeChange(salesReport.count, prevSalesAggregates.count),
    cogs: computeChange(profitSnapshot.cogs, prevCogs),
    totalExpenses: computeChange(profitSnapshot.totalExpenses, prevExpenseTotal),
    grossProfit: computeChange(profitSnapshot.grossProfit, prevGrossProfit),
    netProfit: computeChange(profitSnapshot.netProfit, prevNetProfit),
  }

  // Formatted once per section so the group's size class and each tile's
  // displayed value are computed from the exact same strings.
  const profitValues = {
    revenue: formatCurrency(profitSnapshot.revenue),
    cogs: formatCurrency(profitSnapshot.cogs),
    totalExpenses: formatCurrency(profitSnapshot.totalExpenses),
    grossProfit: formatCurrency(profitSnapshot.grossProfit),
    netProfit: formatCurrency(profitSnapshot.netProfit),
  }
  const profitSizeClass = kpiGroupSizeClass(Object.values(profitValues))

  const salesKpiValues = {
    totalRevenue: formatCurrency(salesReport.totalRevenue),
    totalDiscount: formatCurrency(salesReport.totalDiscount),
    count: salesReport.count,
  }
  const salesKpiSizeClass = kpiGroupSizeClass(Object.values(salesKpiValues))

  const returnsKpiValues = {
    totalReturns: returnsReport.totalReturns,
    totalRefunded: formatCurrency(returnsReport.totalRefunded),
    returnRate: `${returnsReport.returnRate.toFixed(1)}%`,
  }
  const returnsKpiSizeClass = kpiGroupSizeClass(Object.values(returnsKpiValues))

  const expenseKpiValues = {
    total: formatCurrency(expenseReport.total),
    categoryCount: expenseReport.categories.length,
    largestCategory: expenseReport.categories[0]?.category || '-',
  }
  const expenseKpiSizeClass = kpiGroupSizeClass(Object.values(expenseKpiValues))

  const purchaseKpiValues = {
    totalReceivedSpend: formatCurrency(purchaseReport.totalReceivedSpend),
    pending: purchaseReport.statusCounts.pending,
    received: purchaseReport.statusCounts.received,
    cancelled: purchaseReport.statusCounts.cancelled,
  }
  const purchaseKpiSizeClass = kpiGroupSizeClass(Object.values(purchaseKpiValues))

  const inventoryKpiValues = {
    totalStockValue: formatCurrency(inventoryReport.totalStockValue),
    lowStockCount: inventoryReport.lowStock.length,
  }
  const inventoryKpiSizeClass = kpiGroupSizeClass(Object.values(inventoryKpiValues))

  const agingBuckets = agingReport.buckets || []
  const notDueBucket = agingBuckets.find((b) => b.key === 'not_due')
  const overdueBuckets = agingBuckets.filter((b) => b.key !== 'not_due')
  const overdueTotal = overdueBuckets.reduce((sum, b) => sum + b.total_owed, 0)
  const overdueCount = overdueBuckets.reduce((sum, b) => sum + b.count, 0)

  const agingKpiValues = {
    totalOutstanding: formatCurrency(agingReport.overall_total_owed),
    totalOverdue: formatCurrency(overdueTotal),
    overdueCount,
    notDueTotal: formatCurrency(notDueBucket?.total_owed || 0),
  }
  const agingKpiSizeClass = kpiGroupSizeClass(Object.values(agingKpiValues))

  // Every overdue sale (every bucket except "not yet due"), flattened into
  // one sortable table - most-overdue-first by default, matching the
  // bucket-level lists compute_aging_report already returns pre-sorted
  // that way.
  const agingTableRows = [...overdueBuckets.flatMap((b) => b.sales)].sort((a, b) => {
    let cmp = 0
    if (agingSortKey === 'customer_name') cmp = a.customer_name.localeCompare(b.customer_name)
    else if (agingSortKey === 'amount_owed') cmp = a.amount_owed - b.amount_owed
    else if (agingSortKey === 'due_date') cmp = (a.due_date || '').localeCompare(b.due_date || '')
    else cmp = a.days_overdue - b.days_overdue
    return agingSortDir === 'asc' ? cmp : -cmp
  })

  function toggleAgingSort(key) {
    if (agingSortKey === key) {
      setAgingSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'))
    } else {
      setAgingSortKey(key)
      setAgingSortDir('desc')
    }
  }

  // Accounts-payable counterpart to the aging derivations above. No
  // "not yet due" split exists here (see PAYABLE_BUCKET_TONE) so every
  // bucket counts toward the one overall total - unlike overdueTotal
  // above, which deliberately excludes the not_due bucket.
  const payableBuckets = payableReport.buckets || []
  const oldestPayableBucket = payableBuckets.find((b) => b.key === '90+')

  const payableKpiValues = {
    totalOutstanding: formatCurrency(payableReport.overall_total_owed),
    outstandingOrders: payableReport.overall_count,
    over90Days: formatCurrency(oldestPayableBucket?.total_owed || 0),
  }
  const payableKpiSizeClass = kpiGroupSizeClass(Object.values(payableKpiValues))

  // Every unpaid order, flattened into one sortable table - oldest-order-
  // first by default, matching the bucket-level lists compute_payable_report
  // already returns pre-sorted that way.
  const payableTableRows = [...payableBuckets.flatMap((b) => b.orders)].sort((a, b) => {
    let cmp = 0
    if (payableSortKey === 'supplier_name') cmp = a.supplier_name.localeCompare(b.supplier_name)
    else if (payableSortKey === 'amount_owed') cmp = a.amount_owed - b.amount_owed
    else if (payableSortKey === 'order_date') cmp = (a.order_date || '').localeCompare(b.order_date || '')
    else cmp = a.days_outstanding - b.days_outstanding
    return payableSortDir === 'asc' ? cmp : -cmp
  })

  function togglePayableSort(key) {
    if (payableSortKey === key) {
      setPayableSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'))
    } else {
      setPayableSortKey(key)
      setPayableSortDir('desc')
    }
  }

  return (
    <AppLayout title="Reports" subtitle="Analytics">
      <div className="space-y-6">
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4 flex items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
              <CalendarRange size={15} />
            </div>
            <h2 className="text-sm font-semibold text-slate-900">Date range</h2>
          </div>

          {/* One connected filter bar: custom range, a divider, then presets
              - all left-aligned in the same row instead of the range pinned
              left and presets pushed to the far right with a dead gap
              between them (the previous `justify-between` layout). */}
          <div className="flex flex-wrap items-end gap-4">
            <div className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-3">
              <div>
                <label htmlFor="report_date_from" className={labelClasses}>
                  From
                </label>
                <input
                  id="report_date_from"
                  type="date"
                  value={dateFrom}
                  max={dateTo || undefined}
                  onChange={(event) => setDateFrom(event.target.value)}
                  className={`mt-1.5 ${inputClasses} bg-white`}
                />
              </div>
              <ArrowRight size={16} className="mb-2.5 hidden shrink-0 text-slate-300 sm:block" />
              <div>
                <label htmlFor="report_date_to" className={labelClasses}>
                  To
                </label>
                <input
                  id="report_date_to"
                  type="date"
                  value={dateTo}
                  min={dateFrom || undefined}
                  onChange={(event) => setDateTo(event.target.value)}
                  className={`mt-1.5 ${inputClasses} bg-white`}
                />
              </div>
            </div>

            <div className="hidden h-9 w-px shrink-0 self-center bg-slate-200 sm:block" aria-hidden="true" />

            <div>
              <p className={labelClasses}>Quick range</p>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {PRESETS.map((preset) => (
                  <button
                    key={preset.label}
                    type="button"
                    onClick={() => applyPreset(preset.days)}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900"
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </section>

        <div className="flex flex-wrap gap-1 rounded-full border border-slate-200 bg-slate-100 p-1 w-fit">
          {SECTIONS.map((section) => (
            <button
              key={section.key}
              type="button"
              onClick={() => setActiveSection(section.key)}
              className={`rounded-full px-4 py-2 text-sm font-medium transition-colors ${
                activeSection === section.key
                  ? 'bg-white text-slate-900 font-semibold shadow-sm'
                  : 'text-slate-500 hover:text-slate-700'
              }`}
            >
              {section.label}
            </button>
          ))}
        </div>

        {loading ? (
          <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-slate-200 bg-white p-16 text-slate-400 shadow-sm">
            <PiggyBank size={24} className="animate-pulse text-slate-300" />
            <p className="text-sm">Loading reports…</p>
          </div>
        ) : (
          <>
            {showSection('profit') && (
              <ReportCard
                icon={PiggyBank}
                title="Profit snapshot"
                infoTooltip={`Simplified estimate: services cost ${settings.currency_symbol} 0, not audited. Cost of goods sold uses the lowest linked-supplier cost price per product (or cost_price as a fallback for products with no supplier link yet) - the app has no per-sale record of which supplier actually fulfilled an order, so this can overstate margin.`}
              >
                {expensesLoading ? (
                  <SectionLoading />
                ) : salesError || expensesError || productsError ? (
                  <SectionUnavailable
                    message={
                      salesError || expensesError || productsError
                    }
                  />
                ) : (
                  // Stays at 3 columns (2 rows: 3+2) through lg/xl - normal
                  // laptop widths (1024-1440px) - and only goes to a full
                  // 5-across row at 2xl (1536px+), where there's actually
                  // enough width per tile for a full currency figure.
                  <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 2xl:grid-cols-5">
                    <KpiTile
                      icon={DollarSign}
                      label="Revenue"
                      value={profitValues.revenue}
                      change={changes.revenue}
                      valueSizeClass={profitSizeClass}
                      tone="accent"
                    />
                    <KpiTile
                      icon={Package}
                      label="Cost of goods sold"
                      value={profitValues.cogs}
                      change={changes.cogs}
                      valueSizeClass={profitSizeClass}
                    />
                    <KpiTile
                      icon={Receipt}
                      label="Total expenses"
                      value={profitValues.totalExpenses}
                      change={changes.totalExpenses}
                      valueSizeClass={profitSizeClass}
                    />
                    <KpiTile
                      icon={TrendingUp}
                      label="Gross profit"
                      value={profitValues.grossProfit}
                      change={changes.grossProfit}
                      valueSizeClass={profitSizeClass}
                    />
                    <KpiTile
                      icon={PiggyBank}
                      label="Net profit"
                      value={profitValues.netProfit}
                      change={changes.netProfit}
                      valueSizeClass={profitSizeClass}
                      tone={profitSnapshot.netProfit < 0 ? 'warning' : 'success'}
                    />
                  </div>
                )}
              </ReportCard>
            )}

            {showSection('sales') && (
              <ReportCard icon={ShoppingCart} title="Sales report">
                {salesError ? (
                  <SectionUnavailable message={salesError} />
                ) : (
                  <>
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                      <KpiTile
                        icon={DollarSign}
                        label="Total revenue"
                        value={salesKpiValues.totalRevenue}
                        change={changes.revenue}
                        valueSizeClass={salesKpiSizeClass}
                        tone="accent"
                      />
                      <KpiTile
                        icon={Percent}
                        label="Total discount given"
                        value={salesKpiValues.totalDiscount}
                        change={changes.discount}
                        valueSizeClass={salesKpiSizeClass}
                      />
                      <KpiTile
                        icon={ShoppingCart}
                        label="Number of sales"
                        value={salesKpiValues.count}
                        change={changes.count}
                        valueSizeClass={salesKpiSizeClass}
                      />
                    </div>

                    <ChartFrame
                      icon={TrendingUp}
                      title="Revenue trend"
                      action={<TrendViewToggle value={trendView} onChange={setTrendView} />}
                    >
                      {(() => {
                        const trendData = trendView === 'monthly' ? salesReport.monthlyTrend : salesReport.dailyTrend
                        if (trendData.every((point) => point.total === 0)) {
                          return (
                            <EmptyChartState>
                              No sales in the last {trendView === 'monthly' ? '12 months' : '14 days'}.
                            </EmptyChartState>
                          )
                        }
                        return (
                        <ResponsiveContainer width="100%" height="100%">
                          <AreaChart data={trendData} margin={{ top: 8, right: 24, left: 0, bottom: 0 }}>
                            <defs>
                              <linearGradient id="revenueTrendFill" x1="0" y1="0" x2="0" y2="1">
                                <stop offset="5%" stopColor="var(--color-accent-500)" stopOpacity={0.35} />
                                <stop offset="95%" stopColor="var(--color-accent-500)" stopOpacity={0.03} />
                              </linearGradient>
                            </defs>
                            <CartesianGrid vertical={false} stroke="var(--color-slate-200)" strokeDasharray="3 3" />
                            <XAxis
                              dataKey="label"
                              tick={{ fontSize: 11, fill: 'var(--color-slate-500)' }}
                              axisLine={{ stroke: 'var(--color-slate-200)' }}
                              tickLine={false}
                              interval={0}
                              // Without this, the last tick's label (and the
                              // line/area right up to its final point) sits
                              // flush against the chart's right edge and gets
                              // clipped by the SVG viewport - the extra
                              // margin above reserves room for the label's
                              // own text width, and this padding keeps the
                              // final data point itself from touching the
                              // very edge either. Same issue in both the
                              // daily and monthly trendView, since both use
                              // this one chart.
                              padding={{ left: 8, right: 8 }}
                            />
                            <YAxis
                              tick={{ fontSize: 11, fill: 'var(--color-slate-500)' }}
                              axisLine={false}
                              tickLine={false}
                              width={44}
                              tickFormatter={(value) => formatCurrency(value)}
                            />
                            <Tooltip
                              cursor={{ stroke: 'var(--color-slate-300)', strokeWidth: 1 }}
                              contentStyle={{
                                borderRadius: 8,
                                borderColor: 'var(--color-slate-200)',
                                fontSize: 12,
                              }}
                              labelStyle={{ color: 'var(--color-slate-700)', fontWeight: 600 }}
                              formatter={(value) => [formatCurrency(value), 'Revenue']}
                            />
                            <Area
                              type="monotone"
                              dataKey="total"
                              stroke="var(--color-accent-600)"
                              strokeWidth={2.5}
                              fill="url(#revenueTrendFill)"
                              activeDot={{ r: 4 }}
                            />
                          </AreaChart>
                        </ResponsiveContainer>
                        )
                      })()}
                    </ChartFrame>

                    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                      <ChartFrame
                        icon={Package}
                        title="Top 5 products"
                        action={<MetricToggle value={topProductsMetric} onChange={setTopProductsMetric} />}
                      >
                        <TopProductsBarChart
                          data={
                            topProductsMetric === 'revenue'
                              ? salesReport.topProductsByRevenue
                              : salesReport.topProductsByUnits
                          }
                          metric={topProductsMetric}
                          formatCurrency={formatCurrency}
                          emptyMessage="No product sales in this range."
                        />
                      </ChartFrame>

                      <ChartFrame icon={Users} title="Top 5 customers by revenue">
                        {salesReport.topCustomers.length === 0 ? (
                          <EmptyChartState>No sales in this range.</EmptyChartState>
                        ) : (
                          <RankedBarChart data={salesReport.topCustomers} dataKey="revenue" valueLabel="Revenue" />
                        )}
                      </ChartFrame>
                    </div>
                  </>
                )}
              </ReportCard>
            )}

            {showSection('returns') && (
              <ReportCard icon={Undo2} title="Returns report">
                {returnsError ? (
                  <SectionUnavailable message={returnsError} />
                ) : (
                  <>
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                      <KpiTile
                        icon={Undo2}
                        label="Total returns"
                        value={returnsKpiValues.totalReturns}
                        valueSizeClass={returnsKpiSizeClass}
                        tone="accent"
                      />
                      <KpiTile
                        icon={DollarSign}
                        label="Total refunded"
                        value={returnsKpiValues.totalRefunded}
                        valueSizeClass={returnsKpiSizeClass}
                        tone="warning"
                      />
                      <KpiTile
                        icon={Percent}
                        label="Refunded vs revenue"
                        value={returnsKpiValues.returnRate}
                        valueSizeClass={returnsKpiSizeClass}
                      />
                    </div>

                    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                      <ChartFrame icon={Package} title="Top 5 returned products">
                        {returnsReport.topReturnedProducts.length === 0 ? (
                          <EmptyChartState>No returns in this range.</EmptyChartState>
                        ) : (
                          <RankedBarChart
                            data={returnsReport.topReturnedProducts}
                            dataKey="amount"
                            valueLabel="Refunded"
                          />
                        )}
                      </ChartFrame>

                      <ChartFrame icon={Receipt} title="Refunds by method">
                        {returnsReport.byRefundMethod.length === 0 ? (
                          <EmptyChartState>No returns in this range.</EmptyChartState>
                        ) : (
                          <RankedBarChart
                            data={returnsReport.byRefundMethod}
                            dataKey="amount"
                            nameKey="method"
                            valueLabel="Refunded"
                          />
                        )}
                      </ChartFrame>
                    </div>
                  </>
                )}
              </ReportCard>
            )}

            {showSection('receivables') && (
              <ReportCard
                icon={Landmark}
                title="Receivables aging"
                subtitle="Every currently-unpaid sale, bucketed by how overdue it is - not scoped to the date range above."
                badge={
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-600/20">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                    Live snapshot
                  </span>
                }
              >
                {agingLoading ? (
                  <SectionLoading />
                ) : agingError ? (
                  <SectionUnavailable message={agingError} />
                ) : (
                  <>
                    <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                      <KpiTile
                        icon={DollarSign}
                        label="Total outstanding"
                        value={agingKpiValues.totalOutstanding}
                        valueSizeClass={agingKpiSizeClass}
                        tone="accent"
                      />
                      <KpiTile
                        icon={AlertTriangle}
                        label="Total overdue"
                        value={agingKpiValues.totalOverdue}
                        valueSizeClass={agingKpiSizeClass}
                        tone={overdueTotal > 0 ? 'warning' : 'neutral'}
                      />
                      <KpiTile
                        icon={Clock}
                        label="Overdue sales"
                        value={agingKpiValues.overdueCount}
                        valueSizeClass={agingKpiSizeClass}
                        tone={overdueCount > 0 ? 'warning' : 'neutral'}
                      />
                      <KpiTile
                        icon={Receipt}
                        label="Not yet due"
                        value={agingKpiValues.notDueTotal}
                        valueSizeClass={agingKpiSizeClass}
                      />
                    </div>

                    <div>
                      <p className="mb-3 text-xs font-semibold tracking-wide text-slate-400 uppercase">
                        Outstanding by age
                      </p>
                      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
                        {agingBuckets.map((bucket) => {
                          const tone = AGING_BUCKET_TONE[bucket.key] || 'neutral'
                          const toneClasses =
                            tone === 'warning' && bucket.total_owed > 0
                              ? 'border-red-200 bg-red-50/50'
                              : 'border-slate-200 bg-slate-50/40'
                          return (
                            <div key={bucket.key} className={`rounded-xl border p-3.5 ${toneClasses}`}>
                              <p className="text-xs font-medium text-slate-500">{bucket.label}</p>
                              <p
                                className={`mt-1 text-lg font-semibold tabular-nums ${
                                  tone === 'warning' && bucket.total_owed > 0 ? 'text-red-700' : 'text-slate-900'
                                }`}
                              >
                                {formatCurrency(bucket.total_owed)}
                              </p>
                              <p className="mt-0.5 text-xs text-slate-400">
                                {bucket.count} sale{bucket.count === 1 ? '' : 's'}
                              </p>
                            </div>
                          )
                        })}
                      </div>
                    </div>

                    <div className="rounded-xl border border-slate-200 bg-slate-50/40 p-4 sm:p-5">
                      <div className="flex items-center gap-2.5">
                        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white text-slate-500 ring-1 ring-inset ring-slate-200">
                          <Clock size={15} />
                        </div>
                        <h3 className="text-sm font-semibold text-slate-900">Overdue sales</h3>
                      </div>
                      {agingTableRows.length === 0 ? (
                        <div className="mt-4 flex flex-col items-center justify-center gap-2 py-6 text-sm text-slate-400">
                          <Inbox size={20} className="text-slate-300" />
                          Nothing overdue right now.
                        </div>
                      ) : (
                        <div className="mt-4 max-h-96 overflow-y-auto">
                          <table className="w-full text-left text-sm">
                            <thead className="border-b border-slate-200 text-xs font-medium tracking-wide text-slate-500 uppercase">
                              <tr>
                                <th className="py-2 pr-3">Sale</th>
                                <SortableTh label="Customer" sortKey="customer_name" activeKey={agingSortKey} dir={agingSortDir} onSort={toggleAgingSort} />
                                <SortableTh label="Amount owed" sortKey="amount_owed" activeKey={agingSortKey} dir={agingSortDir} onSort={toggleAgingSort} align="right" />
                                <SortableTh label="Due date" sortKey="due_date" activeKey={agingSortKey} dir={agingSortDir} onSort={toggleAgingSort} align="right" />
                                <SortableTh label="Days overdue" sortKey="days_overdue" activeKey={agingSortKey} dir={agingSortDir} onSort={toggleAgingSort} align="right" />
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-200">
                              {agingTableRows.map((row) => (
                                <tr key={row.sale_id}>
                                  <td className="py-2.5 pr-3 text-slate-500 tabular-nums">#{row.sale_id}</td>
                                  <td className="py-2.5 pr-3 font-medium text-slate-900">{row.customer_name}</td>
                                  <td className="py-2.5 pr-3 text-right font-semibold text-slate-900 tabular-nums">
                                    {formatCurrency(row.amount_owed)}
                                  </td>
                                  <td className="py-2.5 pr-3 text-right text-slate-500 tabular-nums">{row.due_date}</td>
                                  <td className="py-2.5 text-right font-semibold text-red-600 tabular-nums">
                                    {row.days_overdue}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </>
                )}
              </ReportCard>
            )}

            {showSection('payables') && (
              <ReportCard
                icon={Truck}
                title="Payables aging"
                subtitle="Every currently-unpaid purchase order, bucketed by days since ordered - not scoped to the date range above."
                badge={
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-600/20">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                    Live snapshot
                  </span>
                }
              >
                {payableLoading ? (
                  <SectionLoading />
                ) : payableError ? (
                  <SectionUnavailable message={payableError} />
                ) : (
                  <>
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                      <KpiTile
                        icon={DollarSign}
                        label="Total outstanding"
                        value={payableKpiValues.totalOutstanding}
                        valueSizeClass={payableKpiSizeClass}
                        tone="accent"
                      />
                      <KpiTile
                        icon={Truck}
                        label="Unpaid orders"
                        value={payableKpiValues.outstandingOrders}
                        valueSizeClass={payableKpiSizeClass}
                        tone={payableReport.overall_count > 0 ? 'warning' : 'neutral'}
                      />
                      <KpiTile
                        icon={AlertTriangle}
                        label="Over 90 days"
                        value={payableKpiValues.over90Days}
                        valueSizeClass={payableKpiSizeClass}
                        tone={(oldestPayableBucket?.total_owed || 0) > 0 ? 'warning' : 'neutral'}
                      />
                    </div>

                    <div>
                      <p className="mb-3 text-xs font-semibold tracking-wide text-slate-400 uppercase">
                        Outstanding by age
                      </p>
                      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                        {payableBuckets.map((bucket) => {
                          const tone = PAYABLE_BUCKET_TONE[bucket.key] || 'neutral'
                          const toneClasses =
                            tone === 'warning' && bucket.total_owed > 0
                              ? 'border-orange-200 bg-orange-50/50'
                              : 'border-slate-200 bg-slate-50/40'
                          return (
                            <div key={bucket.key} className={`rounded-xl border p-3.5 ${toneClasses}`}>
                              <p className="text-xs font-medium text-slate-500">{bucket.label}</p>
                              <p
                                className={`mt-1 text-lg font-semibold tabular-nums ${
                                  tone === 'warning' && bucket.total_owed > 0 ? 'text-orange-700' : 'text-slate-900'
                                }`}
                              >
                                {formatCurrency(bucket.total_owed)}
                              </p>
                              <p className="mt-0.5 text-xs text-slate-400">
                                {bucket.count} order{bucket.count === 1 ? '' : 's'}
                              </p>
                            </div>
                          )
                        })}
                      </div>
                    </div>

                    <div className="rounded-xl border border-slate-200 bg-slate-50/40 p-4 sm:p-5">
                      <div className="flex items-center gap-2.5">
                        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white text-slate-500 ring-1 ring-inset ring-slate-200">
                          <Truck size={15} />
                        </div>
                        <h3 className="text-sm font-semibold text-slate-900">Unpaid purchase orders</h3>
                      </div>
                      {payableTableRows.length === 0 ? (
                        <div className="mt-4 flex flex-col items-center justify-center gap-2 py-6 text-sm text-slate-400">
                          <Inbox size={20} className="text-slate-300" />
                          Nothing owed to suppliers right now.
                        </div>
                      ) : (
                        <div className="mt-4 max-h-96 overflow-y-auto">
                          <table className="w-full text-left text-sm">
                            <thead className="border-b border-slate-200 text-xs font-medium tracking-wide text-slate-500 uppercase">
                              <tr>
                                <th className="py-2 pr-3">Order</th>
                                <SortableTh label="Supplier" sortKey="supplier_name" activeKey={payableSortKey} dir={payableSortDir} onSort={togglePayableSort} />
                                <SortableTh label="Amount owed" sortKey="amount_owed" activeKey={payableSortKey} dir={payableSortDir} onSort={togglePayableSort} align="right" />
                                <SortableTh label="Order date" sortKey="order_date" activeKey={payableSortKey} dir={payableSortDir} onSort={togglePayableSort} align="right" />
                                <SortableTh label="Days outstanding" sortKey="days_outstanding" activeKey={payableSortKey} dir={payableSortDir} onSort={togglePayableSort} align="right" />
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-200">
                              {payableTableRows.map((row) => (
                                <tr key={row.po_id}>
                                  <td className="py-2.5 pr-3 text-slate-500 tabular-nums">#{row.po_id}</td>
                                  <td className="py-2.5 pr-3 font-medium text-slate-900">{row.supplier_name}</td>
                                  <td className="py-2.5 pr-3 text-right font-semibold text-slate-900 tabular-nums">
                                    {formatCurrency(row.amount_owed)}
                                  </td>
                                  <td className="py-2.5 pr-3 text-right text-slate-500 tabular-nums">{row.order_date}</td>
                                  <td className="py-2.5 text-right font-semibold text-orange-600 tabular-nums">
                                    {row.days_outstanding}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </>
                )}
              </ReportCard>
            )}

            {showSection('expenses') && (
              <ReportCard icon={Receipt} title="Expense report">
                {expensesLoading ? (
                  <SectionLoading />
                ) : expensesError ? (
                  <SectionUnavailable message={expensesError} />
                ) : (
                  <>
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                      <KpiTile
                        icon={Receipt}
                        label="Total expenses"
                        value={expenseKpiValues.total}
                        valueSizeClass={expenseKpiSizeClass}
                        tone="accent"
                      />
                      <KpiTile
                        icon={Percent}
                        label="Categories"
                        value={expenseKpiValues.categoryCount}
                        valueSizeClass={expenseKpiSizeClass}
                      />
                      <KpiTile
                        icon={AlertTriangle}
                        label="Largest category"
                        value={expenseKpiValues.largestCategory}
                        valueSizeClass={expenseKpiSizeClass}
                      />
                    </div>

                    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                      <ChartFrame icon={PieChart} title="Spending by category">
                        {expenseReport.categories.length === 0 ? (
                          <EmptyChartState>No expenses in this range.</EmptyChartState>
                        ) : (
                          <RankedBarChart
                            data={expenseReport.categories.slice(0, 8)}
                            dataKey="amount"
                            nameKey="category"
                            valueLabel="Spent"
                          />
                        )}
                      </ChartFrame>

                      <div className="rounded-xl border border-slate-200 bg-slate-50/40 p-4 sm:p-5">
                        <div className="flex items-center gap-2.5">
                          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white text-slate-500 ring-1 ring-inset ring-slate-200">
                            <Percent size={15} />
                          </div>
                          <h3 className="text-sm font-semibold text-slate-900">Top expense categories</h3>
                        </div>
                        {expenseReport.topCategories.length === 0 ? (
                          <div className="mt-4 flex flex-col items-center justify-center gap-2 py-6 text-sm text-slate-400">
                            <Inbox size={20} className="text-slate-300" />
                            No expenses in this range.
                          </div>
                        ) : (
                          <ul className="mt-4 divide-y divide-slate-200">
                            {expenseReport.topCategories.map((entry) => (
                              <li key={entry.category} className="flex items-center justify-between py-2.5 text-sm">
                                <span className="font-medium text-slate-700">{entry.category}</span>
                                <span className="flex items-center gap-2 text-slate-500">
                                  <span className="text-xs tabular-nums">
                                    {formatPercent(entry.amount, expenseReport.total)}
                                  </span>
                                  <span className="font-semibold text-slate-900 tabular-nums">
                                    {formatCurrency(entry.amount)}
                                  </span>
                                </span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>
                  </>
                )}
              </ReportCard>
            )}

            {showSection('purchases') && (
              <ReportCard icon={PackagePlus} title="Purchase report">
                {purchaseOrdersError ? (
                  <SectionUnavailable message={purchaseOrdersError} />
                ) : (
                  <>
                    {/* Same easing as the Profit Snapshot grid above - the
                        "Received spend" tile is currency-formatted and
                        risked the same truncation at 4-across on a normal
                        laptop width. */}
                    <div className="grid grid-cols-2 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                      <KpiTile
                        icon={DollarSign}
                        label="Received spend"
                        value={purchaseKpiValues.totalReceivedSpend}
                        valueSizeClass={purchaseKpiSizeClass}
                        tone="accent"
                      />
                      <KpiTile
                        icon={Clock}
                        label="Pending"
                        value={purchaseKpiValues.pending}
                        valueSizeClass={purchaseKpiSizeClass}
                      />
                      <KpiTile
                        icon={Truck}
                        label="Received"
                        value={purchaseKpiValues.received}
                        valueSizeClass={purchaseKpiSizeClass}
                      />
                      <KpiTile
                        icon={X}
                        label="Cancelled"
                        value={purchaseKpiValues.cancelled}
                        valueSizeClass={purchaseKpiSizeClass}
                      />
                    </div>

                    <ChartFrame icon={Truck} title="Top 5 suppliers by spend (received orders)">
                      {purchaseReport.topSuppliers.length === 0 ? (
                        <EmptyChartState>No received purchase orders in this range.</EmptyChartState>
                      ) : (
                        <RankedBarChart data={purchaseReport.topSuppliers} dataKey="spend" valueLabel="Spend" />
                      )}
                    </ChartFrame>
                  </>
                )}
              </ReportCard>
            )}

            {showSection('inventory') && (
              <ReportCard
                icon={Package}
                title="Inventory report"
                subtitle="Reflects current stock levels - not scoped to the date range above."
                badge={
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-600/20">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                    Live snapshot
                  </span>
                }
              >
                {productsError ? (
                  <SectionUnavailable message={productsError} />
                ) : (
                  <>
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                      <KpiTile
                        icon={Package}
                        label="Total current stock value"
                        value={inventoryKpiValues.totalStockValue}
                        valueSizeClass={inventoryKpiSizeClass}
                        tone="accent"
                      />
                      <KpiTile
                        icon={AlertTriangle}
                        label="Low-stock products"
                        value={inventoryKpiValues.lowStockCount}
                        valueSizeClass={inventoryKpiSizeClass}
                        tone={inventoryReport.lowStock.length > 0 ? 'warning' : 'neutral'}
                      />
                    </div>

                    <div className="rounded-xl border border-slate-200 bg-slate-50/40 p-4 sm:p-5">
                      <div className="flex items-center gap-2.5">
                        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white text-slate-500 ring-1 ring-inset ring-slate-200">
                          <AlertTriangle size={15} />
                        </div>
                        <h3 className="text-sm font-semibold text-slate-900">Products at or below reorder level</h3>
                      </div>
                      {inventoryReport.lowStock.length === 0 ? (
                        <div className="mt-4 flex flex-col items-center justify-center gap-2 py-6 text-sm text-slate-400">
                          <Inbox size={20} className="text-slate-300" />
                          No products are low on stock.
                        </div>
                      ) : (
                        <div className="mt-4 max-h-72 overflow-y-auto">
                          <table className="w-full text-left text-sm">
                            <thead className="border-b border-slate-200 text-xs font-medium tracking-wide text-slate-500 uppercase">
                              <tr>
                                <th className="py-2 pr-3">Product</th>
                                <th className="py-2 pr-3 text-right">Stock</th>
                                <th className="py-2 text-right">Reorder level</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-200">
                              {inventoryReport.lowStock.map((product) => (
                                <tr key={product.id}>
                                  <td className="py-2.5 pr-3 font-medium text-slate-900">{product.name}</td>
                                  <td className="py-2.5 pr-3 text-right font-semibold text-red-600 tabular-nums">
                                    {product.stock_quantity}
                                  </td>
                                  <td className="py-2.5 text-right text-slate-500 tabular-nums">
                                    {product.reorder_level}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </>
                )}
              </ReportCard>
            )}
          </>
        )}
      </div>
    </AppLayout>
  )
}
