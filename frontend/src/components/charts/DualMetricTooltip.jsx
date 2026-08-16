// Bar charts here each plot a single metric (revenue, or units) but the
// tooltip should always surface both at once rather than force a hover-vs-
// toggle tradeoff on the viewer - a plain Tooltip formatter only ever sees
// the one dataKey actually plotted, so this reads every field it needs
// straight off the hovered point's own payload instead. `labelFormatter` is
// applied here explicitly (not left to the <Tooltip> prop of the same name)
// because recharts only auto-applies that prop to its own default content
// renderer - a custom `content` component like this one has to do it itself.
export default function DualMetricTooltip({ active, payload, label, lines, labelFormatter }) {
  if (!active || !payload?.length) return null
  const data = payload[0].payload
  const displayLabel = labelFormatter ? labelFormatter(label, data) : label
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-md">
      <p className="font-semibold text-slate-700">{displayLabel}</p>
      {lines.map((line) => (
        <p key={line.key} className="mt-0.5 text-slate-600">
          {line.label}: <span className="font-medium text-slate-900">{line.format(data[line.key])}</span>
        </p>
      ))}
    </div>
  )
}
