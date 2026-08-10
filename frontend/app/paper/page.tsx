'use client'

import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSkeleton } from '@/components/ui/LoadingSkeleton'
import { MetricCard } from '@/components/ui/MetricCard'
import { gainLossClass, inr, pct } from '@/lib/utils'
import { usePaper } from '@/hooks/usePaper'

export default function PaperPage() {
  const { paper, isLoading, isError, retry } = usePaper()

  if (isLoading) return <div className="p-6 space-y-6"><h1 className="text-2xl font-bold">Paper</h1><LoadingSkeleton rows={6} /></div>
  if (isError || !paper) return <div className="p-6"><h1 className="text-2xl font-bold mb-6">Paper</h1><ErrorState message="Unable to load paper portfolio." onRetry={retry} /></div>

  const portfolio = paper.portfolio ?? {}
  const positions = Array.isArray(paper.positions) ? paper.positions : []
  const exits = Array.isArray(paper.recent_exits) ? paper.recent_exits : []

  return (
    <div className="p-6 space-y-6">
      <h1 className="text-2xl font-bold">Paper Trading</h1>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        <MetricCard label="Total Value" value={inr(portfolio.total_value)} />
        <MetricCard label="Cash" value={inr(portfolio.cash)} />
        <MetricCard label="Equity" value={inr(portfolio.equity_value)} />
        <MetricCard label="Total P&L" value={inr(portfolio.total_pnl)} colorClass={gainLossClass(portfolio.total_pnl)} />
        <MetricCard label="P&L%" value={pct(portfolio.total_pnl_pct, 2)} colorClass={gainLossClass(portfolio.total_pnl_pct)} />
      </div>

      {!positions.length ? <EmptyState icon="🧪" title="No paper positions" sub="Open paper trades will appear here." /> : (
        <div className="bg-bg-glass border border-border rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-border"><h2 className="text-lg font-semibold">Positions</h2></div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-black/10 text-text-secondary">
                <tr><th className="p-3 text-left">Symbol</th><th className="p-3 text-left">Entry</th><th className="p-3 text-left">CMP</th><th className="p-3 text-left">Shares</th><th className="p-3 text-left">Value</th><th className="p-3 text-left">Unrealised P&amp;L</th><th className="p-3 text-left">Stop</th></tr>
              </thead>
              <tbody>
                {positions.map((position) => (
                  <tr key={`${position.symbol}-${position.id ?? 'open'}`} className="border-t border-border">
                    <td className="p-3 font-semibold">{position.symbol}</td>
                    <td className="p-3 font-mono">{inr(position.entry_price)}</td>
                    <td className="p-3 font-mono">{inr(position.last_price)}</td>
                    <td className="p-3 font-mono">{position.shares_open ?? '—'}</td>
                    <td className="p-3 font-mono">{inr(position.position_value)}</td>
                    <td className={`p-3 font-mono ${gainLossClass(position.unrealised_pnl)}`}>{inr(position.unrealised_pnl)}</td>
                    <td className="p-3 font-mono">{inr(position.stop_loss)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="bg-bg-glass border border-border rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-border"><h2 className="text-lg font-semibold">Recent Exits</h2></div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-black/10 text-text-secondary">
              <tr><th className="p-3 text-left">Symbol</th><th className="p-3 text-left">Entry</th><th className="p-3 text-left">Exit</th><th className="p-3 text-left">P&amp;L</th><th className="p-3 text-left">R-Multiple</th></tr>
            </thead>
            <tbody>
              {exits.map((item, index) => (
                <tr key={`${item.symbol ?? 'exit'}-${index}`} className="border-t border-border">
                  <td className="p-3 font-semibold">{item.symbol ?? '—'}</td>
                  <td className="p-3 font-mono">{inr(item.entry_price)}</td>
                  <td className="p-3 font-mono">{inr(item.exit_price)}</td>
                  <td className={`p-3 font-mono ${gainLossClass(item.net_pnl)}`}>{inr(item.net_pnl)}</td>
                  <td className={`p-3 font-mono ${gainLossClass(item.r_multiple)}`}>{item.r_multiple != null ? item.r_multiple.toFixed(2) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
