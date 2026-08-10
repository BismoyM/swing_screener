import type { CapitalAllocation } from '@/lib/types'
import { inr, pct } from '@/lib/utils'
export function CapitalBar({ alloc }: { alloc: CapitalAllocation }) {
  const deployedPct = alloc.deployed_pct ?? 0
  return (
    <div className="space-y-2">
      <div className="flex justify-between text-xs text-text-muted">
        <span>Deployed {pct(deployedPct)}</span>
        <span>Cash {inr(alloc.cash_available)}</span>
      </div>
      <div className="h-2 bg-bg-glass rounded-full overflow-hidden">
        <div className="h-full bg-accent rounded-full transition-all" style={{ width: `${Math.min(deployedPct, 100)}%` }} />
      </div>
      <div className="flex justify-between text-xs text-text-muted">
        <span>Total {inr(alloc.total_capital)}</span>
        <span>Max {alloc.max_new_trades} new trades</span>
      </div>
    </div>
  )
}
