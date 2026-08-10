'use client'
const CONFIG: Record<string, { color: string; dot: string }> = {
  'LIVE':        { color: 'text-gain border-gain/30 bg-gain/10', dot: 'bg-gain animate-pulse' },
  'PRE-MARKET':  { color: 'text-warn border-warn/30 bg-warn/10', dot: 'bg-warn' },
  'AFTER-MARKET':{ color: 'text-warn border-warn/30 bg-warn/10', dot: 'bg-warn' },
  'CLOSED':      { color: 'text-text-muted border-border bg-bg-glass', dot: 'bg-text-muted' },
  'HOLIDAY':     { color: 'text-loss border-loss/30 bg-loss/10', dot: 'bg-loss' },
  'WEEKEND':     { color: 'text-text-muted border-border bg-bg-glass', dot: 'bg-text-muted' },
  'UNKNOWN':     { color: 'text-text-muted border-border bg-bg-glass', dot: 'bg-text-muted' },
}
export function StatusBadge({ status, label }: { status: string; label: string }) {
  const cfg = CONFIG[status] ?? CONFIG['UNKNOWN']
  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-xs font-mono font-semibold ${cfg.color}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${cfg.dot}`} />
      {label}
    </span>
  )
}
