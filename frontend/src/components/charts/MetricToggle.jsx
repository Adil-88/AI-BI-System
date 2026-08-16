const OPTIONS = [
  { value: 'revenue', label: 'Revenue' },
  { value: 'units', label: 'Units sold' },
]

// Segmented control for switching a chart between revenue and units-sold.
// The active option gets a solid accent fill (not just a white pill on grey)
// and the "View by" caption above it, so the control reads as an
// interactive toggle at a glance rather than a quiet label pair.
export default function MetricToggle({ value, onChange, label = 'View by' }) {
  return (
    <div className="flex shrink-0 flex-col items-end gap-1">
      {label && <span className="text-[10px] font-semibold tracking-wide text-slate-400 uppercase">{label}</span>}
      <div className="flex gap-0.5 rounded-lg border border-slate-200 bg-slate-100 p-1 text-xs font-semibold">
        {OPTIONS.map((option) => (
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
    </div>
  )
}
