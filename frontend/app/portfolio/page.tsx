'use client'

import { useMemo, useState } from 'react'
import { CapitalBar } from '@/components/portfolio/CapitalBar'
import { PositionCard } from '@/components/portfolio/PositionCard'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSkeleton } from '@/components/ui/LoadingSkeleton'
import { useHoldings } from '@/hooks/useHoldings'
import { usePortfolio } from '@/hooks/usePortfolio'
import { gainLossClass, inr, pct } from '@/lib/utils'

const tabs = ['Live Trades', 'MF Holdings', 'Risk'] as const

type Tab = typeof tabs[number]

const alertStyles: Record<string, string> = {
  NORMAL: 'text-gain border-gain/30 bg-gain/10',
  CAUTION: 'text-warn border-warn/30 bg-warn/10',
  DANGER: 'text-loss border-loss/30 bg-loss/10',
  STOP_TRADING: 'text-loss border-loss/30 bg-loss/10',
}

export default function PortfolioPage() {
  const [activeTab, setActiveTab] = useState<Tab>('Live Trades')
  const { portfolio, isLoading, isError, retry } = usePortfolio()
  const { holdings, isLoading: holdingsLoading, isError: holdingsError, retry: retryHoldings } = useHoldings()

  const holdingsRows = useMemo(
    () => holdings.map((holding) => ({ ...holding, currentValue: holding.current_price * holding.shares })),
    [holdings]
  )

  if (isLoading || holdingsLoading) {
    return (
      <div className="min-h-screen bg-[#0D0D1A] p-6 text-white space-y-6">
        <h1 className="text-2xl font-bold">Portfolio</h1>
        <LoadingSkeleton rows={6} />
      </div>
    )
  }

  if (isError || holdingsError || !portfolio) {
    return (
      <div className="min-h-screen bg-[#0D0D1A] p-6 text-white">
        <h1 className="text-2xl font-bold mb-6">Portfolio</h1>
        <ErrorState message="Unable to load portfolio data." onRetry={() => { retry(); retryHoldings() }} />
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-[#0D0D1A] p-6 text-white space-y-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold">Portfolio</h1>
        <div className="text-sm text-text-muted">Monitor live trades, long-term holdings, and risk posture.</div>
      </div>

      <div className="rounded-2xl border border-border bg-bg-glass p-4">
        <CapitalBar alloc={portfolio.capital} />
      </div>

      <div className="flex gap-2 border-b border-border">
        {tabs.map((tab) => (
          <button
            key={tab}
            type="button"
            onClick={() => setActiveTab(tab)}
            className={`rounded-t-lg px-4 py-2 text-sm font-medium transition-colors ${
              activeTab === tab ? 'bg-bg-glass text-white border border-border border-b-transparent' : 'text-text-muted hover:text-white'
            }`}
          >
            {tab}
          </button>
        ))}
      </div>

      {activeTab === 'Live Trades' && (
        portfolio.trades.length === 0 ? (
          <EmptyState icon="📭" title="No live trades" sub="No open swing positions are currently active." />
        ) : (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {portfolio.trades.map((trade) => (
              <div key={`${trade.symbol}-${trade.entry_date}`} className="rounded-2xl border border-border bg-bg-glass p-1">
                <PositionCard trade={trade} />
                <div className="grid grid-cols-2 gap-3 px-4 pb-4 text-xs">
                  <div>
                    <div className="text-text-muted">P&amp;L</div>
                    <div className={`font-mono ${gainLossClass(trade.pnl)}`}>{inr(trade.pnl)}</div>
                  </div>
                  <div>
                    <div className="text-text-muted">P&amp;L %</div>
                    <div className={`font-mono ${gainLossClass(trade.pnl_pct)}`}>{pct(trade.pnl_pct, 2)}</div>
                  </div>
                  <div>
                    <div className="text-text-muted">Stop</div>
                    <div className="font-mono">{inr(trade.stop_loss)}</div>
                  </div>
                  <div>
                    <div className="text-text-muted">Target</div>
                    <div className="font-mono">{inr(trade.target_1)}</div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )
      )}

      {activeTab === 'MF Holdings' && (
        holdingsRows.length === 0 ? (
          <EmptyState icon="🧺" title="No MF holdings" sub="No holdings were found in HOLDINGS_META." />
        ) : (
          <div className="overflow-x-auto rounded-2xl border border-border bg-bg-glass">
            <table className="min-w-full text-sm">
              <thead className="bg-black/20 text-text-muted">
                <tr>
                  <th className="p-3 text-left">Symbol</th>
                  <th className="p-3 text-left">Entry</th>
                  <th className="p-3 text-left">CMP</th>
                  <th className="p-3 text-left">Shares</th>
                  <th className="p-3 text-left">Invested</th>
                  <th className="p-3 text-left">Current Value</th>
                  <th className="p-3 text-left">P&amp;L%</th>
                </tr>
              </thead>
              <tbody>
                {holdingsRows.map((holding) => (
                  <tr key={holding.symbol} className="border-t border-border">
                    <td className="p-3 font-semibold">{holding.symbol}</td>
                    <td className="p-3 font-mono">{inr(holding.entry_price)}</td>
                    <td className="p-3 font-mono">{inr(holding.current_price)}</td>
                    <td className="p-3 font-mono">{holding.shares}</td>
                    <td className="p-3 font-mono">{inr(holding.allocated)}</td>
                    <td className="p-3 font-mono">{inr(holding.currentValue)}</td>
                    <td className={`p-3 font-mono ${gainLossClass(holding.pnl_pct)}`}>{pct(holding.pnl_pct, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}

      {activeTab === 'Risk' && (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <div className="rounded-2xl border border-border bg-bg-glass p-4">
            <div className="text-sm text-text-muted">Current Drawdown</div>
            <div className={`mt-2 text-3xl font-mono ${gainLossClass(-(portfolio.drawdown.drawdown_pct ?? 0))}`}>{pct(-portfolio.drawdown.drawdown_pct, 2)}</div>
          </div>
          <div className="rounded-2xl border border-border bg-bg-glass p-4">
            <div className="text-sm text-text-muted">Alert Level</div>
            <div className={`mt-3 inline-flex rounded-full border px-3 py-1 text-xs font-semibold ${alertStyles[portfolio.drawdown.alert_level] ?? alertStyles.NORMAL}`}>
              {portfolio.drawdown.alert_level}
            </div>
          </div>
          <div className="rounded-2xl border border-border bg-bg-glass p-4">
            <div className="text-sm text-text-muted">Consecutive Losses</div>
            <div className="mt-2 text-3xl font-mono">{portfolio.drawdown.consecutive_losses}</div>
          </div>
          <div className="rounded-2xl border border-border bg-bg-glass p-4">
            <div className="text-sm text-text-muted">R per Trade</div>
            <div className="mt-2 text-3xl font-mono">{inr(portfolio.drawdown.effective_risk)}</div>
            <div className="mt-1 text-xs text-text-muted">Size multiplier {portfolio.drawdown.size_multiplier.toFixed(2)}x</div>
          </div>
        </div>
      )}
    </div>
  )
}
