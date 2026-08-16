import { useEffect, useMemo, useState } from 'react'
import { AlertCircle, AlertTriangle, Clock, Inbox, Landmark, Package, ShoppingCart, TrendingUp, Truck, Undo2 } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useAuth } from '../context/AuthContext'
import { useProducts } from '../context/ProductsContext'
import { useFormatCurrency } from '../context/BusinessSettingsContext'
import AppLayout from '../components/layout/AppLayout'
import DualMetricTooltip from '../components/charts/DualMetricTooltip'
import MetricToggle from '../components/charts/MetricToggle'
import TopProductsBarChart from '../components/charts/TopProductsBarChart'
import { getAgingReport, getPayableReport } from '../services/reports'
import { listAllReturns, listSales } from '../services/sales'
import { onDataChanged } from '../utils/dataChangeBus'
import { formatDate, parseInstant } from '../utils/timestamp'
import { isSaleFullyReturned } from '../utils/saleReturns'
import FullyReturnedBadge from '../components/FullyReturnedBadge'

// A sale due within this many days (or already overdue) counts as
// "upcoming" for the dashboard card below - 0 or negative days_overdue
// means not yet due, so the cutoff is expressed as >= -UPCOMING_DUE_DAYS.
const UPCOMING_DUE_DAYS = 7

// Local calendar date as "YYYY-MM-DD" - matches the same helper used on
// Reports.jsx/Header.jsx for the same reason: toISOString() is UTC-based
// and rolls back a day for any positive-UTC-offset timezone (e.g.
// new Date('2026-08-01T00:00:00') in UTC+8 serializes to '2026-07-31').
function toISODate(date) {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

const MONTH_ABBR = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

// "Aug 5" - short enough to fit several per row without crowding, but
// (unlike the previous "08-05") doesn't make the reader translate a month
// number back into a name to know what they're looking at.
function toShortDayLabel(date) {
  return `${MONTH_ABBR[date.getMonth()]} ${date.getDate()}`
}

// "August 5, 2026" for the tooltip, where there's room to be unambiguous
// (the chart spans just 14 days, but always within a single glance's
// context - spelling out the year removes any doubt near a year boundary).
function toFullDayLabel(isoDate) {
  const date = new Date(`${isoDate}T00:00:00`)
  return `${MONTH_ABBR[date.getMonth()]} ${date.getDate()}, ${date.getFullYear()}`
}

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

// Compact, information-dense design: a small icon sits inline with the
// label on one tight top row (no separate floating badge/circle), the
// number follows immediately below with minimal gap, then the sublabel -
// everything close together rather than centered with air around it. The
// left-edge ribbon carries the tone color, same as before; a very light
// tone-tinted wash across the whole card (not plain white) is what gives
// each card its identity now, instead of an icon treatment.
const STAT_TONE_STYLES = {
  accent: {
    ribbon: 'bg-accent-500',
    cardBg: 'bg-accent-50/40',
    icon: 'text-accent-600',
    sublabel: 'text-slate-500',
  },
  brand: {
    ribbon: 'bg-brand-500',
    cardBg: 'bg-brand-50/40',
    icon: 'text-brand-700',
    sublabel: 'text-slate-500',
  },
  red: {
    ribbon: 'bg-red-500',
    cardBg: 'bg-red-50/40',
    icon: 'text-red-600',
    sublabel: 'font-medium text-red-600',
  },
}

function StatCard({ label, value, sublabel, icon: Icon, tone = 'accent' }) {
  const styles = STAT_TONE_STYLES[tone] ?? STAT_TONE_STYLES.accent

  return (
    <div
      className={`relative overflow-hidden rounded-2xl border border-slate-200 ${styles.cardBg} py-4 pr-5 pl-5 shadow-sm`}
    >
      <span className={`absolute inset-y-0 left-0 w-1.5 ${styles.ribbon}`} aria-hidden="true" />
      <div className="flex items-center gap-1.5">
        <Icon size={14} className={styles.icon} strokeWidth={2.5} />
        <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{label}</p>
      </div>
      <p className="mt-1 text-3xl font-bold tracking-tight text-slate-900">{value}</p>
      {sublabel && <p className={`mt-1.5 text-sm ${styles.sublabel}`}>{sublabel}</p>}
    </div>
  )
}

// Reuses compute_aging_report's own numbers (via GET /api/reports/aging,
// the same endpoint Reports.jsx's Receivables section and the chatbot's
// check_aging_report tool call) rather than re-deriving "who owes us
// money and when" from the raw sales list a second time here.
function UpcomingDuePaymentsCard({ rows, loading, error, formatCurrency }) {
  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex items-center gap-3 border-b border-slate-200 px-6 py-4">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
          <Landmark size={17} />
        </div>
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Upcoming due payments</h2>
          <p className="text-xs text-slate-500">Due within {UPCOMING_DUE_DAYS} days, or already overdue</p>
        </div>
      </div>

      {error ? (
        <div className="px-6 py-6 text-sm text-red-600">{error}</div>
      ) : loading ? (
        <div className="space-y-3 p-6" aria-hidden="true">
          {[0, 1, 2].map((row) => (
            <div key={row} className="h-4 animate-pulse rounded-full bg-slate-100" />
          ))}
        </div>
      ) : rows.length === 0 ? (
        <div className="flex flex-col items-center justify-center gap-2 px-6 py-10 text-sm text-slate-400">
          <Inbox size={22} className="text-slate-300" />
          No payments due soon.
        </div>
      ) : (
        <div className="max-h-72 overflow-y-auto">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
              <tr>
                <th className="px-6 py-2.5">Customer</th>
                <th className="px-6 py-2.5 text-right">Amount owed</th>
                <th className="px-6 py-2.5 text-right">Due</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((row) => (
                <tr key={row.sale_id} className="transition-colors hover:bg-slate-50">
                  <td className="px-6 py-3 font-medium text-slate-900">{row.customer_name}</td>
                  <td className="px-6 py-3 text-right text-slate-600 tabular-nums">
                    {formatCurrency(row.amount_owed)}
                  </td>
                  <td className="px-6 py-3 text-right tabular-nums">
                    {row.days_overdue > 0 ? (
                      <span className="font-semibold text-red-600">{row.days_overdue} days overdue</span>
                    ) : row.days_overdue === 0 ? (
                      <span className="font-medium text-amber-600">Due today</span>
                    ) : (
                      <span className="text-slate-500">Due {formatDate(row.due_date)}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

// Accounts-payable counterpart to UpcomingDuePaymentsCard above, reusing
// compute_payable_report's own numbers (via GET /api/reports/payable, the
// same endpoint Reports.jsx's Payables section and the chatbot's
// check_po_payments tool call) rather than re-deriving "who do we owe
// money and since when" a second time here. A PurchaseOrder has no
// due_date field (no payment-terms concept exists in this app), so this
// shows how long ago each order was placed instead of a due-date/overdue
// split - there's no "not yet due" state to distinguish, every unpaid
// order's order_date is already in the past.
function PaymentsDueToSuppliersCard({ rows, loading, error, formatCurrency }) {
  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex items-center gap-3 border-b border-slate-200 px-6 py-4">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-orange-50 text-orange-600">
          <Truck size={17} />
        </div>
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Payments due to suppliers</h2>
          <p className="text-xs text-slate-500">Unpaid purchase orders, oldest first</p>
        </div>
      </div>

      {error ? (
        <div className="px-6 py-6 text-sm text-red-600">{error}</div>
      ) : loading ? (
        <div className="space-y-3 p-6" aria-hidden="true">
          {[0, 1, 2].map((row) => (
            <div key={row} className="h-4 animate-pulse rounded-full bg-slate-100" />
          ))}
        </div>
      ) : rows.length === 0 ? (
        <div className="flex flex-col items-center justify-center gap-2 px-6 py-10 text-sm text-slate-400">
          <Inbox size={22} className="text-slate-300" />
          No unpaid purchase orders.
        </div>
      ) : (
        <div className="max-h-72 overflow-y-auto">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
              <tr>
                <th className="px-6 py-2.5">Supplier</th>
                <th className="px-6 py-2.5 text-right">Amount owed</th>
                <th className="px-6 py-2.5 text-right">Ordered</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((row) => (
                <tr key={row.po_id} className="transition-colors hover:bg-slate-50">
                  <td className="px-6 py-3 font-medium text-slate-900">{row.supplier_name}</td>
                  <td className="px-6 py-3 text-right text-slate-600 tabular-nums">
                    {formatCurrency(row.amount_owed)}
                  </td>
                  <td className="px-6 py-3 text-right tabular-nums">
                    {row.days_outstanding > 0 ? (
                      <span className="font-semibold text-orange-600">{row.days_outstanding} days ago</span>
                    ) : (
                      <span className="font-medium text-amber-600">Today</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export default function Dashboard() {
  const { user } = useAuth()
  const { products, loading: productsLoading, error: productsError } = useProducts()
  const formatCurrency = useFormatCurrency()

  const [sales, setSales] = useState([])
  const [returns, setReturns] = useState([])
  const [salesLoading, setSalesLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [topProductsMetric, setTopProductsMetric] = useState('revenue') // 'revenue' | 'units'

  useEffect(() => {
    async function loadSales() {
      setSalesLoading(true)
      setLoadError('')
      try {
        // Fetched together since a return is itself sale-scoped data and
        // both need to stay in sync with the same 'sale' change signal
        // below - listAllReturns failing shouldn't blank out the sales
        // figures that loaded fine, so this is allSettled rather than all.
        const [salesResult, returnsResult] = await Promise.allSettled([listSales(), listAllReturns()])
        if (salesResult.status === 'fulfilled') {
          setSales(salesResult.value)
        } else {
          setLoadError(extractErrorMessage(salesResult.reason, 'Failed to load dashboard data. Please try again.'))
        }
        if (returnsResult.status === 'fulfilled') {
          setReturns(returnsResult.value)
        } else {
          setLoadError((prev) => prev || extractErrorMessage(returnsResult.reason, 'Failed to load returns data.'))
        }
      } finally {
        setSalesLoading(false)
      }
    }
    loadSales()
    // A sale (or return) recorded through the AI assistant while this page
    // is already open (the floating widget is reachable from every page,
    // Dashboard included) used to leave "Sales today"/the trend chart
    // silently stale until a manual reload - see dataChangeBus.js.
    // Sales.jsx already re-fetches on this same signal; the Dashboard just
    // never did. A return's own write tool reuses the 'sale' resource
    // (see chatbot_tools.py's WRITE_TOOL_RESOURCE) rather than a separate
    // 'return' one, since it's sale-scoped data fetched right alongside it
    // here - one subscription covers both.
    return onDataChanged('sale', loadSales)
  }, [])

  // Independent of the sales/products load above - its own brief loading
  // flash inside the card (see UpcomingDuePaymentsCard) rather than
  // blocking the rest of the dashboard on a second endpoint.
  const [agingReport, setAgingReport] = useState(null)
  const [agingLoading, setAgingLoading] = useState(true)
  const [agingError, setAgingError] = useState('')

  useEffect(() => {
    function loadAging() {
      setAgingLoading(true)
      setAgingError('')
      getAgingReport()
        .then(setAgingReport)
        .catch((err) => setAgingError(extractErrorMessage(err, 'Failed to load upcoming due payments.')))
        .finally(() => setAgingLoading(false))
    }
    loadAging()
    // A sale marked paid, created unpaid, or returned all change what's
    // owed/overdue - same 'sale' signal the sales/returns load above
    // already subscribes to.
    return onDataChanged('sale', loadAging)
  }, [])

  // Independent of the AR aging load above - its own brief loading flash
  // inside the card (see PaymentsDueToSuppliersCard). Skipped entirely for
  // sales_manager, the one role with zero purchase-order access anywhere
  // in the app (GET /api/reports/payable mirrors PO_VIEW_ROLES) - firing a
  // request that's only ever going to 403 would just be wasted noise.
  const [payableReport, setPayableReport] = useState(null)
  const [payableLoading, setPayableLoading] = useState(true)
  const [payableError, setPayableError] = useState('')

  useEffect(() => {
    if (user?.role === 'sales_manager') {
      setPayableLoading(false)
      return undefined
    }
    function loadPayable() {
      setPayableLoading(true)
      setPayableError('')
      getPayableReport()
        .then(setPayableReport)
        .catch((err) => setPayableError(extractErrorMessage(err, 'Failed to load payments due to suppliers.')))
        .finally(() => setPayableLoading(false))
    }
    loadPayable()
    // A PO created, received, cancelled, or marked paid all change what's
    // owed to suppliers.
    return onDataChanged('purchase_order', loadPayable)
  }, [user?.role])

  const loading = productsLoading || salesLoading

  // Per-role widget visibility. business_owner sees everything; the other
  // three roles each get the subset relevant to their job so the dashboard
  // isn't cluttered with numbers they can't act on (mirrors the sidebar/page
  // RBAC gating already applied elsewhere in the app). Returns is NOT part
  // of that sales/financial-only group below, even though it lives right
  // next to it here - viewing returns is open to every role on the
  // backend (routes/sales.py's VIEW_ROLES includes inventory_manager) and
  // is already shown unrestricted on both Reports.jsx and Sales.jsx, so
  // this card follows the same rule rather than the sales-metrics one.
  const role = user?.role
  const showSalesToday = role !== 'inventory_manager'
  const showSalesThisMonth = role !== 'inventory_manager'
  const showReturnsThisMonth = true
  const showLowStock = role === 'business_owner' || role === 'inventory_manager'
  const showOutstandingUnpaid = role !== 'inventory_manager'
  const showSalesTrend = true
  const showTopProducts = role !== 'financial_analyst'
  const showRecentActivity = role !== 'inventory_manager'
  // Same gate as showRecentActivity/showOutstandingUnpaid, deliberately -
  // this card sits directly beside Recent Activity, so the two always
  // appear (or don't) together rather than one leaving an orphaned single
  // column in the grid below.
  const showUpcomingDue = role !== 'inventory_manager'
  // Mirrors GET /api/reports/payable's own role gate (PO_VIEW_ROLES) -
  // sales_manager is the one role with zero purchase-order access
  // anywhere in the app, everyone else can see this.
  const showPayablesDue = role !== 'sales_manager'

  const visibleStatCount = [
    showSalesToday,
    showSalesThisMonth,
    showReturnsThisMonth,
    showLowStock,
    showOutstandingUnpaid,
  ].filter(Boolean).length
  // Reflows the stat-card row to however many columns the visible cards
  // actually fill, instead of leaving empty grid tracks (e.g. a lone card
  // stretched across a 4-column row for inventory_manager). Stays at 4
  // across through lg (a normal laptop width) even at the new 5-card max
  // for business_owner, only going full 5-across at 2xl where there's
  // actually room per tile - same easing Reports.jsx's own 5-tile Profit
  // Snapshot row uses.
  const statGridClass =
    visibleStatCount >= 5
      ? 'sm:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-5'
      : visibleStatCount === 4
        ? 'sm:grid-cols-2 lg:grid-cols-4'
        : visibleStatCount === 3
          ? 'sm:grid-cols-2 lg:grid-cols-3'
          : visibleStatCount === 2
            ? 'sm:grid-cols-2'
            : 'max-w-sm'

  const visibleChartCount = [showSalesTrend, showTopProducts].filter(Boolean).length
  const chartGridClass = visibleChartCount >= 2 ? 'lg:grid-cols-2' : ''

  // Same "reflow to however many are actually visible" approach as
  // statGridClass above, for the Upcoming Due Payments / Recent Activity /
  // Payments Due to Suppliers row - the three don't share one role gate
  // (Payments Due to Suppliers excludes sales_manager instead of
  // inventory_manager), so the count genuinely varies per role rather
  // than always being the same 2 or 3.
  const visibleBottomCount = [showUpcomingDue, showRecentActivity, showPayablesDue].filter(Boolean).length
  const bottomGridClass =
    visibleBottomCount >= 3 ? 'lg:grid-cols-3' : visibleBottomCount === 2 ? 'lg:grid-cols-2' : ''

  const stats = useMemo(() => {
    const now = new Date()
    const todayStr = toISODate(now)
    const monthStr = todayStr.slice(0, 7)

    // formatDate (utils/timestamp.js) converts each sale's naive-UTC
    // sale_date to the viewer's local calendar date before comparing -
    // bucketing by a raw slice of the UTC string instead (the previous
    // approach) could put a sale made late at night local time into the
    // wrong day whenever that crossed the UTC day boundary.
    const salesToday = sales.filter((sale) => formatDate(sale.sale_date) === todayStr)
    const salesThisMonth = sales.filter((sale) => formatDate(sale.sale_date).slice(0, 7) === monthStr)
    const unpaidSales = sales.filter((sale) => sale.payment_status === 'unpaid')
    const lowStockProducts = products.filter((p) => p.stock_quantity <= p.reorder_level)
    // returned_at is a naive-UTC instant, stored the same way sale_date is
    // - formatDate converts to the viewer's local calendar day the same way.
    const returnsThisMonth = returns.filter((r) => formatDate(r.returned_at).slice(0, 7) === monthStr)
    // A return is recognized against the period it happened in, not
    // retroactively rewriting the period the original sale fell in (same
    // "contra-revenue in the period it occurs" treatment Reports.jsx uses) -
    // so "Sales today"/"Sales this month" net out only returns that
    // themselves happened today/this month, regardless of which day the
    // underlying sale was made.
    const returnsToday = returns.filter((r) => formatDate(r.returned_at) === todayStr)
    const sumReturns = (list) => list.reduce((sum, r) => sum + Number(r.amount || 0), 0)

    const sumTotals = (list) => list.reduce((sum, sale) => sum + Number(sale.total_amount || 0), 0)
    const netSumTotals = (salesList, returnsList) => sumTotals(salesList) - sumReturns(returnsList)

    // parseInstant (not raw `new Date()`) for the same reason formatDate is
    // used above - sale_date is a naive-UTC instant, and while a
    // consistent misinterpretation happens to preserve relative order in
    // practice, routing through the shared utility keeps this file free of
    // the anti-pattern rather than relying on that being true.
    const recentSales = [...sales]
      .sort((a, b) => parseInstant(b.sale_date) - parseInstant(a.sale_date))
      .slice(0, 5)

    // last 14 local-calendar days, oldest first, filled in with $0/0 so the
    // x-axis is continuous
    const dailyTotals = {}
    const dailyQuantities = {}
    const dailyTrend = []
    for (let i = 13; i >= 0; i -= 1) {
      const dayDate = new Date(now)
      dayDate.setDate(dayDate.getDate() - i)
      const day = toISODate(dayDate)
      dailyTotals[day] = 0
      dailyQuantities[day] = 0
      dailyTrend.push({ date: day, label: toShortDayLabel(dayDate), total: 0, qty: 0 })
    }
    for (const sale of sales) {
      const day = formatDate(sale.sale_date)
      if (day in dailyTotals) {
        dailyTotals[day] += Number(sale.total_amount || 0)
        // Every line item counts here (products and services alike) - this
        // is "how many items moved that day," the same scope as total_amount
        // itself, not the product-only scope topProducts below needs.
        for (const item of sale.items || []) {
          dailyQuantities[day] += Number(item.quantity || 0)
        }
      }
    }
    // Net out returns by the day they actually happened (returned_at), not
    // the day the original sale was made - same "contra-revenue in the
    // period it occurs" treatment as salesToday/salesThisMonth above and
    // Reports.jsx's own buildDailyRevenueTrend. Without this, a sale that's
    // since been fully returned still shows its full pre-return amount on
    // this chart forever.
    for (const r of returns) {
      const day = formatDate(r.returned_at)
      if (day in dailyTotals) {
        dailyTotals[day] -= Number(r.amount || 0)
      }
    }
    for (const point of dailyTrend) {
      point.total = dailyTotals[point.date]
      point.qty = dailyQuantities[point.date]
    }

    // Per-product revenue AND units sold, from each sale's nested line
    // items - feeds both "top products" rankings below, which can (and
    // often do) surface a different top 5 each: a handful of expensive
    // items can out-earn many cheap ones without ever being the
    // best-seller by volume.
    const productStats = {}
    for (const sale of sales) {
      for (const item of sale.items || []) {
        if (item.product_id == null) continue // service lines don't count toward product stats
        if (!productStats[item.product_id]) {
          productStats[item.product_id] = {
            productId: item.product_id,
            name: item.product_name || `Product #${item.product_id}`,
            revenue: 0,
            qty: 0,
          }
        }
        // Net of returns against this exact line item (all-time, matching
        // this ranking's own all-time scope) - a fully-returned line
        // contributes 0 revenue here rather than its stale pre-return
        // subtotal. qty stays gross (units that moved), the same "a
        // returned sale still happened" treatment a plain count gets
        // elsewhere on this page - only dollar figures are netted.
        const returnedAmount = Number(item.returned_quantity || 0) * Number(item.unit_price || 0)
        productStats[item.product_id].revenue += Number(item.subtotal || 0) - returnedAmount
        productStats[item.product_id].qty += Number(item.quantity || 0)
      }
    }
    const allProductStats = Object.values(productStats)
    const topProductsByRevenue = [...allProductStats].sort((a, b) => b.revenue - a.revenue).slice(0, 5)
    const topProductsByUnits = [...allProductStats].sort((a, b) => b.qty - a.qty).slice(0, 5)

    return {
      // Net of same-period returns - a return this month reduces this
      // month's revenue figure even if the original sale isn't itself in
      // this list (e.g. bought last month, returned this month).
      salesToday: { count: salesToday.length, total: netSumTotals(salesToday, returnsToday) },
      salesThisMonth: { count: salesThisMonth.length, total: netSumTotals(salesThisMonth, returnsThisMonth) },
      returnsThisMonth: {
        count: returnsThisMonth.length,
        total: sumReturns(returnsThisMonth),
      },
      lowStockCount: lowStockProducts.length,
      // Outstanding unpaid is a running balance, not a period figure - each
      // sale's own net_total (its total minus every return ever recorded
      // against it, from the backend) is what's actually still owed, same
      // figure the sale detail view now shows as "Total".
      unpaid: {
        count: unpaidSales.length,
        total: unpaidSales.reduce((sum, sale) => sum + Number(sale.net_total ?? sale.total_amount ?? 0), 0),
      },
      recentSales,
      dailyTrend,
      topProductsByRevenue,
      topProductsByUnits,
    }
  }, [products, sales, returns])

  // Flattened across every bucket compute_aging_report returns (not_due
  // included, since a sale due in the next few days still belongs here) -
  // days_overdue is present on every sale regardless of bucket, so no
  // per-bucket special-casing is needed beyond the cutoff/sort below. Most
  // overdue first, then soonest-due - both fall out of one descending sort
  // on the same field.
  const upcomingDueRows = useMemo(() => {
    if (!agingReport) return []
    return agingReport.buckets
      .flatMap((bucket) => bucket.sales)
      .filter((sale) => sale.days_overdue >= -UPCOMING_DUE_DAYS)
      .sort((a, b) => b.days_overdue - a.days_overdue)
  }, [agingReport])

  // Flattened across every bucket compute_payable_report returns, longest-
  // outstanding first - mirrors upcomingDueRows above, but there's no
  // "not yet due" cutoff to filter by since every unpaid order's
  // order_date is already in the past (no due_date field exists on a PO).
  const payablesDueRows = useMemo(() => {
    if (!payableReport) return []
    return payableReport.buckets
      .flatMap((bucket) => bucket.orders)
      .sort((a, b) => b.days_outstanding - a.days_outstanding)
  }, [payableReport])

  return (
    <AppLayout title="Dashboard" subtitle={user ? `Welcome back, ${user.name}` : 'Overview'}>
      <div className="space-y-8">
        {loadError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{loadError}</span>
          </div>
        )}

        {/* ProductsContext no longer silently swallows a fetch failure into
            an empty product list - surfacing it here means "Low stock"
            reads honestly as "couldn't load" instead of a misleading 0. */}
        {productsError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{productsError} Product-related figures below (low stock, top products) may be incomplete.</span>
          </div>
        )}

        {loading ? (
          <div className="space-y-8" aria-hidden="true">
            {visibleStatCount > 0 && (
              <div className={`grid grid-cols-1 gap-5 ${statGridClass}`}>
                {Array.from({ length: visibleStatCount }).map((_, index) => (
                  <div
                    key={index}
                    className="relative animate-pulse overflow-hidden rounded-2xl border border-slate-200 bg-slate-50 py-4 pr-5 pl-5"
                  >
                    <span className="absolute inset-y-0 left-0 w-1.5 bg-slate-200" aria-hidden="true" />
                    <div className="flex items-center gap-1.5">
                      <div className="h-3.5 w-3.5 rounded-full bg-slate-200" />
                      <div className="h-3 w-20 rounded-full bg-slate-200" />
                    </div>
                    <div className="mt-2 h-8 w-16 rounded-full bg-slate-200" />
                    <div className="mt-2 h-3 w-24 rounded-full bg-slate-100" />
                  </div>
                ))}
              </div>
            )}

            {visibleChartCount > 0 && (
              <div className={`grid grid-cols-1 gap-5 ${chartGridClass}`}>
                {Array.from({ length: visibleChartCount }).map((_, index) => (
                  <div key={index} className="animate-pulse rounded-2xl border border-slate-200 bg-white p-6">
                    <div className="h-3 w-32 rounded-full bg-slate-200" />
                    <div className="mt-2 h-3 w-24 rounded-full bg-slate-100" />
                    <div className="mt-6 h-60 rounded-lg bg-slate-100" />
                  </div>
                ))}
              </div>
            )}

            {showRecentActivity && (
              <div className="animate-pulse overflow-hidden rounded-2xl border border-slate-200 bg-white">
                <div className="border-b border-slate-200 px-6 py-4">
                  <div className="h-3 w-28 rounded-full bg-slate-200" />
                  <div className="mt-2 h-3 w-36 rounded-full bg-slate-100" />
                </div>
                <div className="space-y-3 p-6">
                  {[0, 1, 2].map((row) => (
                    <div key={row} className="h-4 rounded-full bg-slate-100" />
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          <>
            {visibleStatCount > 0 && (
              <div className={`grid grid-cols-1 gap-5 ${statGridClass}`}>
                {showSalesToday && (
                  <StatCard
                    label="Sales today"
                    value={stats.salesToday.count}
                    sublabel={formatCurrency(stats.salesToday.total)}
                    icon={TrendingUp}
                    tone="accent"
                  />
                )}
                {showSalesThisMonth && (
                  <StatCard
                    label="Sales this month"
                    value={stats.salesThisMonth.count}
                    sublabel={formatCurrency(stats.salesThisMonth.total)}
                    icon={ShoppingCart}
                    tone="brand"
                  />
                )}
                {showReturnsThisMonth && (
                  <StatCard
                    label="Returns this month"
                    value={stats.returnsThisMonth.count}
                    sublabel={`${formatCurrency(stats.returnsThisMonth.total)} refunded`}
                    icon={Undo2}
                    tone="red"
                  />
                )}
                {showLowStock && (
                  <StatCard
                    label="Low stock"
                    value={stats.lowStockCount}
                    sublabel="at or below reorder level"
                    icon={AlertTriangle}
                    tone="red"
                  />
                )}
                {showOutstandingUnpaid && (
                  <StatCard
                    label="Outstanding unpaid"
                    value={stats.unpaid.count}
                    sublabel={`${formatCurrency(stats.unpaid.total)} outstanding`}
                    icon={Clock}
                    tone="red"
                  />
                )}
              </div>
            )}

            {visibleChartCount > 0 && (
              <div className={`grid grid-cols-1 gap-5 ${chartGridClass}`}>
                {showSalesTrend && (
                  <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
                    <div className="flex items-center gap-3">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
                        <TrendingUp size={17} />
                      </div>
                      <div>
                        <h2 className="text-sm font-semibold text-slate-900">Sales trend</h2>
                        <p className="text-xs text-slate-500">Daily total, last 14 days</p>
                      </div>
                    </div>
                    <div className="mt-6 h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={stats.dailyTrend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                          <CartesianGrid vertical={false} stroke="var(--color-slate-200)" strokeDasharray="3 3" />
                          <XAxis
                            dataKey="label"
                            tick={{ fontSize: 10, fill: 'var(--color-slate-500)' }}
                            axisLine={{ stroke: 'var(--color-slate-200)' }}
                            tickLine={false}
                            interval={0}
                            angle={-40}
                            textAnchor="end"
                            height={48}
                            tickMargin={6}
                          />
                          <YAxis
                            tick={{ fontSize: 11, fill: 'var(--color-slate-500)' }}
                            axisLine={false}
                            tickLine={false}
                            width={44}
                            tickFormatter={(value) => formatCurrency(value)}
                          />
                          <Tooltip
                            cursor={{ fill: 'var(--color-slate-50)' }}
                            content={
                              <DualMetricTooltip
                                lines={[
                                  { key: 'total', label: 'Sales', format: (v) => formatCurrency(v) },
                                  { key: 'qty', label: 'Items sold', format: (v) => `${v}` },
                                ]}
                                labelFormatter={(_label, data) => toFullDayLabel(data.date)}
                              />
                            }
                          />
                          <Bar dataKey="total" fill="var(--color-accent-600)" radius={[4, 4, 0, 0]} maxBarSize={24} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                )}

                {showTopProducts && (
                  <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-3">
                        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-700">
                          <Package size={17} />
                        </div>
                        <div>
                          <h2 className="text-sm font-semibold text-slate-900">Top products</h2>
                          <p className="text-xs text-slate-500">From recorded sale line items</p>
                        </div>
                      </div>
                      <MetricToggle value={topProductsMetric} onChange={setTopProductsMetric} />
                    </div>
                    <div className="mt-6 h-64">
                      <TopProductsBarChart
                        data={topProductsMetric === 'revenue' ? stats.topProductsByRevenue : stats.topProductsByUnits}
                        metric={topProductsMetric}
                        formatCurrency={formatCurrency}
                      />
                    </div>
                  </div>
                )}
              </div>
            )}

            {(showUpcomingDue || showRecentActivity || showPayablesDue) && (
              <div className={`grid grid-cols-1 gap-5 ${bottomGridClass}`}>
                {showUpcomingDue && (
                  <UpcomingDuePaymentsCard
                    rows={upcomingDueRows}
                    loading={agingLoading}
                    error={agingError}
                    formatCurrency={formatCurrency}
                  />
                )}

                {showRecentActivity && (
                  <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
                    <div className="flex items-center gap-3 border-b border-slate-200 px-6 py-4">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
                        <ShoppingCart size={17} />
                      </div>
                      <div>
                        <h2 className="text-sm font-semibold text-slate-900">Recent activity</h2>
                        <p className="text-xs text-slate-500">The 5 most recent sales</p>
                      </div>
                    </div>

                    {stats.recentSales.length === 0 ? (
                      <div className="flex flex-col items-center justify-center gap-2 px-6 py-10 text-sm text-slate-400">
                        <Inbox size={22} className="text-slate-300" />
                        No sales recorded yet.
                      </div>
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-sm">
                          <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                            <tr>
                              <th className="px-6 py-2.5">Date</th>
                              <th className="px-6 py-2.5">Customer</th>
                              <th className="px-6 py-2.5 text-right">Total</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100">
                            {stats.recentSales.map((sale) => (
                              <tr key={sale.id} className="transition-colors hover:bg-slate-50">
                                <td className="px-6 py-3 text-slate-600">{formatDate(sale.sale_date)}</td>
                                <td className="px-6 py-3 font-medium text-slate-900">
                                  {sale.customer_name || 'Walk-in'}
                                </td>
                                <td className="px-6 py-3 text-right text-slate-600 tabular-nums">
                                  <div className="flex flex-col items-end gap-1">
                                    {formatCurrency(sale.net_total ?? sale.total_amount)}
                                    {isSaleFullyReturned(sale) && <FullyReturnedBadge />}
                                  </div>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                )}

                {showPayablesDue && (
                  <PaymentsDueToSuppliersCard
                    rows={payablesDueRows}
                    loading={payableLoading}
                    error={payableError}
                    formatCurrency={formatCurrency}
                  />
                )}
              </div>
            )}
          </>
        )}
      </div>
    </AppLayout>
  )
}
