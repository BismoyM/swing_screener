'use client'
import { useMarketStatus } from '@/hooks/useMarketStatus'
import { pct, gainLossClass } from '@/lib/utils'
export function NiftyWidget() {
  const { status, isLoading } = useMarketStatus()
  if (isLoading) return <div className="animate-pulse h-10 w-40 bg-bg-glass rounded-lg" />
  return (
    <div className="flex items-baseline gap-2">
      <span className="font-mono text-lg font-bold text-text-primary">
        {status?.nifty_price?.toLocaleString('en-IN') ?? '—'}
      </span>
      {status?.regime && (
        <span className="text-xs text-text-muted uppercase">{status.regime}</span>
      )}
    </div>
  )
}
