import { Inbox } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import DualMetricTooltip from './DualMetricTooltip'

// Ranked horizontal bar chart for a product's revenue vs units sold, driven
// by the `metric` toggle - shared by Dashboard and Reports so both plot the
// exact same bar/tooltip/empty-state logic instead of two divergent copies.
// `data` items need `name`, `revenue`, and `qty` fields.
export default function TopProductsBarChart({ data, metric, formatCurrency, emptyMessage = 'No product sales yet.' }) {
  const isRevenue = metric === 'revenue'

  if (!data || data.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 text-sm text-slate-400">
        <Inbox size={22} className="text-slate-300" />
        {emptyMessage}
      </div>
    )
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, left: 0, bottom: 4 }}>
        <CartesianGrid horizontal={false} stroke="var(--color-slate-200)" strokeDasharray="3 3" />
        <XAxis
          type="number"
          tick={{ fontSize: 11, fill: 'var(--color-slate-500)' }}
          axisLine={{ stroke: 'var(--color-slate-200)' }}
          tickLine={false}
          tickFormatter={(value) => (isRevenue ? formatCurrency(value) : value)}
        />
        <YAxis
          type="category"
          dataKey="name"
          tick={{ fontSize: 12, fill: 'var(--color-slate-700)' }}
          axisLine={false}
          tickLine={false}
          width={110}
        />
        <Tooltip
          cursor={{ fill: 'var(--color-slate-50)' }}
          content={
            <DualMetricTooltip
              lines={[
                { key: 'revenue', label: 'Revenue', format: (v) => formatCurrency(v) },
                { key: 'qty', label: 'Units sold', format: (v) => `${v}` },
              ]}
              labelFormatter={(_label, data) => data.name}
            />
          }
        />
        <Bar
          dataKey={isRevenue ? 'revenue' : 'qty'}
          fill="var(--color-accent-600)"
          radius={[0, 4, 4, 0]}
          maxBarSize={22}
        />
      </BarChart>
    </ResponsiveContainer>
  )
}
