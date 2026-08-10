'use client'
import { useMarketStatus } from '@/hooks/useMarketStatus'
import { pct, gainLossClass } from '@/lib/utils'
export function NiftyWidget() {
  const { status, isLoading } = useMarketStatus()
  if (isLoading) return <div className="animate-pulse h-10 w-40 bg-bg-glass rounded-lg" />
  return (
    <div className="flex items-baseline gap-2">
      <span className="font-mono text-lg font-bold text-text-primary">
        {(status?.nifty_ltp ?? status?.nifty_price)?.toLocaleString('en-IN') ?? '—'}
      </span>
      {status?.nifty_change_pct != null && (
        <span className={`text-xs font-mono ${gainLossClass(status.nifty_change_pct)}`}>{pct(status.nifty_change_pct, 2)}</span>
      )}
    </div>
  )
}
