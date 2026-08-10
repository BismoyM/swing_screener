'use client'
import { useMarketStatus } from '@/hooks/useMarketStatus'
import { StatusBadge } from '@/components/ui/StatusBadge'
export function MarketStatusWidget() {
  const { status, isLoading } = useMarketStatus()
  if (isLoading) return <div className="animate-pulse h-8 w-32 bg-bg-glass rounded-full" />
  if (!status) return <StatusBadge status="UNKNOWN" label="Unknown" />
  return (
    <div className="flex items-center gap-3">
      <StatusBadge status={status.status ?? 'UNKNOWN'} label={status.label ?? 'Unknown'} />
      {status.nifty_price && (
        <span className="font-mono text-sm text-text-secondary">
          NIFTY {status.nifty_price.toLocaleString('en-IN')}
        </span>
      )}
    </div>
  )
}
