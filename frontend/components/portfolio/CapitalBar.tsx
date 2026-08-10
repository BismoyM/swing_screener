import type { CapitalAllocation } from '@/lib/types'
import { inr, pct } from '@/lib/utils'
export function CapitalBar({ alloc }: { alloc: CapitalAllocation }) {
  const totalCapital = alloc.capital ?? alloc.total_capital ?? 0
  const cashAvailable = alloc.cash ?? alloc.cash_available ?? 0
  const deployedPct = alloc.deployed_pct ?? (totalCapital > 0 ? (alloc.deployed / totalCapital) * 100 : 0)
  return (
    <div className="space-y-2">
      <div className="flex justify-between text-xs text-text-muted">
        <span>Deployed {pct(deployedPct)}</span>
        <span>Cash {inr(cashAvailable)}</span>
      </div>
      <div className="h-2 bg-bg-glass rounded-full overflow-hidden">
        <div className="h-full bg-accent rounded-full transition-all" style={{ width: `${Math.min(deployedPct, 100)}%` }} />
      </div>
      <div className="flex justify-between text-xs text-text-muted">
        <span>Total {inr(totalCapital)}</span>
        <span>Max {alloc.max_new_trades ?? alloc.max_positions} new trades</span>
      </div>
    </div>
  )
}
