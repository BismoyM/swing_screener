'use client'

import { useState } from 'react'

import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSkeleton } from '@/components/ui/LoadingSkeleton'
import { SignalBadge } from '@/components/ui/SignalBadge'
import { inr } from '@/lib/utils'
import { useAlerts } from '@/hooks/useAlerts'

function alertSignal(value?: string | null): string {
  if (value === 'EXIT NOW') return 'SELL'
  if (value === 'REVIEW' || value === 'WATCH') return 'WATCH'
  return value === 'HOLD' ? 'HOLD' : 'HOLD'
}

export default function AlertsPage() {
  const { exitSignals, intradayAlerts, isLoading, isError, retry } = useAlerts()
  const [tab, setTab] = useState<'exits' | 'intraday'>('exits')

  if (isLoading) return <div className="p-6 space-y-6"><h1 className="text-2xl font-bold">Alerts</h1><LoadingSkeleton rows={6} /></div>
  if (isError) return <div className="p-6"><h1 className="text-2xl font-bold mb-6">Alerts</h1><ErrorState message="Unable to load alerts." onRetry={retry} /></div>

  const exits = Array.isArray(exitSignals) ? exitSignals : []
  const intraday = Array.isArray(intradayAlerts) ? intradayAlerts : []

  return (
    <div className="p-6 space-y-6">
      <h1 className="text-2xl font-bold">Alerts</h1>
      <div className="flex gap-2">
        <button className={`rounded-lg px-4 py-2 text-sm ${tab === 'exits' ? 'bg-accent/20 text-accent' : 'bg-bg-glass text-text-secondary'}`} onClick={() => setTab('exits')}>Exit Signals</button>
        <button className={`rounded-lg px-4 py-2 text-sm ${tab === 'intraday' ? 'bg-accent/20 text-accent' : 'bg-bg-glass text-text-secondary'}`} onClick={() => setTab('intraday')}>Intraday Alerts</button>
      </div>

      {tab === 'exits' ? (
        exits.length ? (
          <div className="bg-bg-glass border border-border rounded-xl overflow-hidden">
            <table className="w-full text-sm">
              <thead className="bg-black/10 text-text-secondary">
                <tr><th className="p-3 text-left">Symbol</th><th className="p-3 text-left">CMP</th><th className="p-3 text-left">Stop</th><th className="p-3 text-left">Signal</th></tr>
              </thead>
              <tbody>
                {exits.map((item, index) => {
                  const symbol = item.trade?.symbol ?? '—'
                  const signal = item.verdict ?? item.signal ?? 'HOLD'
                  return (
                    <tr key={`${symbol}-${index}`} className="border-t border-border">
                      <td className="p-3 font-semibold">{symbol}</td>
                      <td className="p-3 font-mono">{inr(item.price)}</td>
                      <td className="p-3 font-mono">{inr(item.trade?.stop_loss ?? item.stop)}</td>
                      <td className="p-3"><SignalBadge signal={alertSignal(signal)} /></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : <EmptyState icon="🚦" title="No exit signals" sub="No open-trade exit actions available." />
      ) : (
        intraday.length ? (
          <div className="bg-bg-glass border border-border rounded-xl overflow-hidden">
            <table className="w-full text-sm">
              <thead className="bg-black/10 text-text-secondary">
                <tr><th className="p-3 text-left">Time</th><th className="p-3 text-left">Symbol</th><th className="p-3 text-left">Signal</th><th className="p-3 text-left">Score</th></tr>
              </thead>
              <tbody>
                {intraday.map((alert, index) => (
                  <tr key={`${alert.symbol ?? 'alert'}-${index}`} className="border-t border-border">
                    <td className="p-3 font-mono">{alert.time ?? alert.timestamp ?? '—'}</td>
                    <td className="p-3 font-semibold">{alert.symbol ?? '—'}</td>
                    <td className="p-3">{alert.signal ?? alert.alert_type ?? '—'}</td>
                    <td className="p-3 font-mono">{alert.score ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState icon="🔔" title="No intraday alerts" sub="No alerts logged for today." />
      )}
    </div>
  )
}
