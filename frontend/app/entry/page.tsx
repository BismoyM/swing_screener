'use client'

import { useState } from 'react'

import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSkeleton } from '@/components/ui/LoadingSkeleton'
import { MetricCard } from '@/components/ui/MetricCard'
import { gainLossClass, inr } from '@/lib/utils'
import { useEntry, usePretrade } from '@/hooks/useEntry'

function PretradePanel({ symbol }: { symbol: string }) {
  const { data, isLoading } = usePretrade(symbol)
  const checksRaw = data && Array.isArray((data as Record<string, unknown>).get ? [] : (data as { checks?: unknown[] }).checks) ? ((data as { checks?: unknown[] }).checks as unknown[]) : []
  const checks = checksRaw.filter((item): item is Record<string, unknown> => typeof item === 'object' && item !== null)

  return (
    <div className="rounded-lg border border-border bg-black/10 p-4">
      {isLoading ? <LoadingSkeleton rows={2} /> : checks.length ? (
        <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
          {checks.slice(0, 7).map((check, index) => {
            const passed = Boolean(check.passed ?? check.pass)
            const label = typeof check.label === 'string' ? check.label : typeof check.name === 'string' ? check.name : `Check ${index + 1}`
            return (
              <div key={`${symbol}-${label}`} className="flex items-center justify-between rounded-md border border-border px-3 py-2 text-sm">
                <span>{label}</span>
                <span className={`rounded-full px-2 py-0.5 text-xs font-mono ${passed ? 'bg-gain/10 text-gain' : 'bg-loss/10 text-loss'}`}>{passed ? 'PASS' : 'FAIL'}</span>
              </div>
            )
          })}
        </div>
      ) : (
        <div className="text-sm text-text-muted">No pretrade checklist available.</div>
      )}
    </div>
  )
}

export default function EntryPage() {
  const { entry, isLoading, isError, retry } = useEntry()
  const [expandedSymbol, setExpandedSymbol] = useState<string | null>(null)

  if (isLoading) return <div className="p-6 space-y-6"><h1 className="text-2xl font-bold">Entry</h1><LoadingSkeleton rows={6} /></div>
  if (isError || !entry) return <div className="p-6"><h1 className="text-2xl font-bold mb-6">Entry</h1><ErrorState message="Unable to load entry report." onRetry={retry} /></div>

  const candidates = Array.isArray(entry.candidates) ? entry.candidates : []
  const market = entry.market_context ?? {}

  return (
    <div className="p-6 space-y-6">
      <h1 className="text-2xl font-bold">Entry</h1>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <MetricCard label="Regime" value={market.regime ?? '—'} />
        <MetricCard label="Action" value={market.action ?? '—'} />
        <MetricCard label="Slots Available" value={market.slots_available ?? '—'} />
        <MetricCard label="Max Risk/Trade" value={typeof market.max_risk_per_trade === 'number' ? String(market.max_risk_per_trade) : '—'} />
      </div>

      {!candidates.length ? <EmptyState icon="🌅" title="No candidates — run morning screener first" /> : (
        <div className="bg-bg-glass border border-border rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-border">
            <h2 className="text-lg font-semibold">Entry Candidates</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-black/10 text-text-secondary">
                <tr>
                  <th className="p-3 text-left">Symbol</th>
                  <th className="p-3 text-left">Score</th>
                  <th className="p-3 text-left">Setup</th>
                  <th className="p-3 text-left">Entry Zone</th>
                  <th className="p-3 text-left">Stop</th>
                  <th className="p-3 text-left">Target</th>
                  <th className="p-3 text-left">R:R</th>
                  <th className="p-3 text-left">Pretrade</th>
                </tr>
              </thead>
              <tbody>
                {candidates.map((candidate) => {
                  const symbol = candidate.symbol
                  const expanded = expandedSymbol === symbol
                  return (
                    <>
                      <tr key={symbol} className="border-t border-border">
                        <td className="p-3 font-semibold">
                          <button className="text-left" onClick={() => setExpandedSymbol(expanded ? null : symbol)}>{symbol}</button>
                        </td>
                        <td className="p-3 font-mono">{candidate.score ?? '—'}</td>
                        <td className="p-3">{candidate.setup_type ?? '—'}</td>
                        <td className="p-3 font-mono">{candidate.zone_low != null && candidate.zone_high != null ? `${inr(candidate.zone_low)} - ${inr(candidate.zone_high)}` : '—'}</td>
                        <td className="p-3 font-mono">{inr(candidate.stop)}</td>
                        <td className="p-3 font-mono">{inr(candidate.target_1)}</td>
                        <td className={`p-3 font-mono ${gainLossClass(candidate.rr_ratio)}`}>{candidate.rr_ratio != null ? candidate.rr_ratio.toFixed(2) : '—'}</td>
                        <td className="p-3">{candidate.verdict === 'IN ZONE' ? '✅' : '❌'}</td>
                      </tr>
                      {expanded ? (
                        <tr key={`${symbol}-checks`} className="border-t border-border bg-black/5">
                          <td className="p-3" colSpan={8}>
                            <PretradePanel symbol={symbol} />
                          </td>
                        </tr>
                      ) : null}
                    </>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
