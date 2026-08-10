import type { OpenTrade } from '@/lib/types'
import { inr, pct, gainLossClass } from '@/lib/utils'
import { SignalBadge } from '@/components/ui/SignalBadge'
export function PositionCard({ trade }: { trade: OpenTrade }) {
  return (
    <div className="bg-bg-glass border border-border rounded-xl p-4 space-y-2">
      <div className="flex items-center justify-between">
        <span className="font-mono font-bold text-text-primary">{trade.symbol}</span>
        {trade.verdict && <SignalBadge signal={trade.verdict} />}
      </div>
      <div className="grid grid-cols-3 gap-2 text-xs">
        <div><span className="text-text-muted">Entry</span><br /><span className="font-mono">{inr(trade.entry_price)}</span></div>
        <div><span className="text-text-muted">CMP</span><br /><span className="font-mono">{inr(trade.current_price)}</span></div>
        <div><span className="text-text-muted">MTM</span><br />
          <span className={`font-mono ${gainLossClass(trade.mtm_pct ?? trade.pnl_pct)}`}>{pct(trade.mtm_pct ?? trade.pnl_pct)}</span>
        </div>
      </div>
    </div>
  )
}
