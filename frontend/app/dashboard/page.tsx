'use client'

import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSkeleton } from '@/components/ui/LoadingSkeleton'
import { MarketStatusWidget } from '@/components/market/MarketStatus'
import { MetricCard } from '@/components/ui/MetricCard'
import { useMarketStatus } from '@/hooks/useMarketStatus'
import { usePortfolio } from '@/hooks/usePortfolio'
import { gainLossClass, inr, pct } from '@/lib/utils'

export default function DashboardPage() {
  const { portfolio, isLoading: portfolioLoading, isError: portfolioError, retry: retryPortfolio } = usePortfolio()
  const { status, isLoading: marketLoading, isError: marketError, retry: retryMarket } = useMarketStatus()

  if (portfolioLoading || marketLoading) {
    return (
      <div className="p-6 space-y-6">
        <h1 className="text-2xl font-bold">Home Dashboard</h1>
        <LoadingSkeleton rows={6} />
      </div>
    )
  }

  if (portfolioError || marketError || !portfolio || !status) {
    return (
      <div className="p-6">
        <h1 className="text-2xl font-bold mb-6">Home Dashboard</h1>
        <ErrorState message="Unable to load market or portfolio data." onRetry={() => { retryPortfolio(); retryMarket() }} />
      </div>
    )
  }

  const { trades, capital, summary } = portfolio
  const riskDeployed = capital.capital > 0 ? (summary.total_deployed / capital.capital) * 100 : 0

  return (
    <div className="p-6 space-y-6">
      <h1 className="text-2xl font-bold mb-6">Home Dashboard</h1>

      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
        <MarketStatusWidget />
        <div className="text-sm text-text-secondary font-mono">
          {status.nifty_change_pct != null ? `NIFTY ${pct(status.nifty_change_pct, 2)}` : 'NIFTY —'}
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
        <MetricCard label="Open Positions" value={capital.open_positions} />
        <MetricCard label="Total P&L" value={inr(summary.live_pnl)} colorClass={gainLossClass(summary.live_pnl)} />
        <MetricCard label="Cash Available" value={inr(capital.cash)} />
        <MetricCard label="Risk Deployed" value={pct(riskDeployed, 1)} />
      </div>

      <div className="bg-bg-glass border border-border rounded-xl p-4">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-lg font-semibold">Capital Allocation</h2>
          <span className="text-sm text-text-secondary">{capital.open_positions}/{capital.max_positions} slots used</span>
        </div>
        <div className="h-3 rounded-full bg-border overflow-hidden flex">
          <div className="bg-accent" style={{ width: `${capital.capital > 0 ? (capital.deployed / capital.capital) * 100 : 0}%` }} />
          <div className="bg-gain/60" style={{ width: `${capital.capital > 0 ? (capital.cash / capital.capital) * 100 : 0}%` }} />
        </div>
        <div className="mt-3 grid grid-cols-1 md:grid-cols-3 gap-3 text-sm">
          <div><span className="text-text-muted">Capital</span><div className="font-mono">{inr(capital.capital)}</div></div>
          <div><span className="text-text-muted">Deployed</span><div className="font-mono">{inr(capital.deployed)}</div></div>
          <div><span className="text-text-muted">Cash</span><div className="font-mono">{inr(capital.cash)}</div></div>
        </div>
      </div>

      {trades.length === 0 ? (
        <EmptyState icon="📭" title="No open positions" sub="No live swing trades are currently open." />
      ) : (
        <div className="bg-bg-glass border border-border rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-border">
            <h2 className="text-lg font-semibold">Open Positions</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-black/10 text-text-secondary">
                <tr>
                  <th className="text-left p-3">Symbol</th>
                  <th className="text-left p-3">Entry</th>
                  <th className="text-left p-3">CMP</th>
                  <th className="text-left p-3">P&amp;L</th>
                  <th className="text-left p-3">P&amp;L%</th>
                  <th className="text-left p-3">Stop</th>
                  <th className="text-left p-3">Action</th>
                </tr>
              </thead>
              <tbody>
                {trades.map((trade) => (
                  <tr key={`${trade.symbol}-${trade.entry_date}`} className="border-t border-border">
                    <td className="p-3 font-semibold">{trade.symbol}</td>
                    <td className="p-3 font-mono">{inr(trade.entry_price)}</td>
                    <td className="p-3 font-mono">{inr(trade.current_price)}</td>
                    <td className={`p-3 font-mono ${gainLossClass(trade.pnl)}`}>{inr(trade.pnl)}</td>
                    <td className={`p-3 font-mono ${gainLossClass(trade.pnl_pct)}`}>{pct(trade.pnl_pct, 2)}</td>
                    <td className="p-3 font-mono">{inr(trade.stop_loss)}</td>
                    <td className="p-3"><span className="text-xs px-2 py-1 rounded-full border border-border">{trade.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
