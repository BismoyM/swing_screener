const CONFIG: Record<string, string> = {
  'BUY':   'text-gain border-gain/30 bg-gain/10',
  'SELL':  'text-loss border-loss/30 bg-loss/10',
  'HOLD':  'text-warn border-warn/30 bg-warn/10',
  'WATCH': 'text-accent border-accent/30 bg-accent/10',
}
export function SignalBadge({ signal }: { signal: string }) {
  const cls = CONFIG[signal] ?? 'text-text-muted border-border bg-bg-glass'
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded border text-xs font-mono font-bold ${cls}`}>
      {signal}
    </span>
  )
}
