interface MetricCardProps {
  label: string
  value: string | number
  sub?: string
  colorClass?: string
}
export function MetricCard({ label, value, sub, colorClass = 'text-text-primary' }: MetricCardProps) {
  return (
    <div className="bg-bg-glass border border-border rounded-xl p-4">
      <p className="text-xs text-text-muted uppercase tracking-widest mb-1">{label}</p>
      <p className={`text-2xl font-bold font-mono ${colorClass}`}>{value}</p>
      {sub && <p className="text-xs text-text-secondary mt-1">{sub}</p>}
    </div>
  )
}
