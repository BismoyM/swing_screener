interface KpiItem { label: string; value: string; colorClass?: string }
export function KpiStrip({ items }: { items: KpiItem[] }) {
  return (
    <div className="flex items-center gap-6 px-4 py-2 bg-bg-secondary border border-border rounded-xl overflow-x-auto">
      {items.map((item, i) => (
        <div key={i} className="flex flex-col items-center min-w-fit">
          <span className="text-xs text-text-muted uppercase tracking-widest">{item.label}</span>
          <span className={`font-mono font-bold text-sm ${item.colorClass ?? 'text-text-primary'}`}>{item.value}</span>
        </div>
      ))}
    </div>
  )
}
