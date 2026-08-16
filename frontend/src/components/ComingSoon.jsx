export default function ComingSoon({ title }) {
  return (
    <div className="flex min-h-[240px] flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-white/60 text-center">
      <p className="text-sm font-medium text-slate-500">{title} page coming soon</p>
      <p className="mt-1 text-xs text-slate-400">This section hasn&rsquo;t been built yet.</p>
    </div>
  )
}
