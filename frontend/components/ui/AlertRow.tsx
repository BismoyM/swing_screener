export interface AlertItem { id: string | number; symbol: string; message: string; severity: 'high' | 'medium' | 'low'; time?: string }
const SEV: Record<string, string> = {
  high: 'text-loss', medium: 'text-warn', low: 'text-text-secondary'
}
export function AlertRow({ alert }: { alert: AlertItem }) {
  return (
    <div className="flex items-center gap-3 px-4 py-3 border-b border-border last:border-0 hover:bg-bg-glass transition-colors">
      <span className={`w-2 h-2 rounded-full flex-shrink-0 ${alert.severity === 'high' ? 'bg-loss' : alert.severity === 'medium' ? 'bg-warn' : 'bg-text-muted'}`} />
      <span className="font-mono text-sm font-bold text-text-primary w-20 flex-shrink-0">{alert.symbol}</span>
      <span className={`text-sm flex-1 ${SEV[alert.severity]}`}>{alert.message}</span>
      {alert.time && <span className="text-xs text-text-muted font-mono">{alert.time}</span>}
    </div>
  )
}
