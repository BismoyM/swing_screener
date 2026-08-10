'use client'

import { useMemo, useState } from 'react'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSkeleton } from '@/components/ui/LoadingSkeleton'
import { useScreener } from '@/hooks/useScreener'
import type { ScreenerOpportunity } from '@/lib/types'
import { inr } from '@/lib/utils'

const SETUP_OPTIONS = ['ALL', 'MOMENTUM', 'BREAKOUT', 'PULLBACK'] as const

type SetupFilter = typeof SETUP_OPTIONS[number]

function getAgeTone(ageMinutes?: number | null): string {
  if (ageMinutes == null) return 'border-border bg-bg-glass text-text-muted'
  if (ageMinutes < 60) return 'border-gain/30 bg-gain/10 text-gain'
  if (ageMinutes < 120) return 'border-warn/30 bg-warn/10 text-warn'
  return 'border-loss/30 bg-loss/10 text-loss'
}

function formatScanTime(scanTime?: string | null): string {
  if (!scanTime) return 'No snapshot'
  const parsed = new Date(scanTime)
  if (Number.isNaN(parsed.getTime())) return scanTime
  return parsed.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })
}

function matchesSetup(opportunity: ScreenerOpportunity, setup: SetupFilter): boolean {
  if (setup === 'ALL') return true
  const value = (opportunity.setup_type ?? opportunity.pattern ?? '').toUpperCase()
  return value.includes(setup)
}

function entryZoneText(opportunity: ScreenerOpportunity): string {
  if (opportunity.entry_zone_low != null && opportunity.entry_zone_high != null) {
    return `${inr(opportunity.entry_zone_low)} - ${inr(opportunity.entry_zone_high)}`
  }
  return inr(opportunity.entry)
}

export default function ScreenerPage() {
  const { opportunities, snapshot, isLoading, isError, retry } = useScreener()
  const [minScore, setMinScore] = useState<number>(65)
  const [setup, setSetup] = useState<SetupFilter>('ALL')

  const filtered = useMemo(
    () => opportunities.filter((opportunity) => (opportunity.score ?? 0) >= minScore && matchesSetup(opportunity, setup)),
    [opportunities, minScore, setup]
  )

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#0D0D1A] p-6 text-white space-y-6">
        <h1 className="text-2xl font-bold">Screener</h1>
        <LoadingSkeleton rows={6} />
      </div>
    )
  }

  if (isError) {
    return (
      <div className="min-h-screen bg-[#0D0D1A] p-6 text-white">
        <h1 className="text-2xl font-bold mb-6">Screener</h1>
        <ErrorState message="Unable to load screener snapshot." onRetry={retry} />
      </div>
    )
  }

  const hasSnapshot = !!snapshot.scan_time && snapshot.symbol_count > 0

  return (
    <div className="min-h-screen bg-[#0D0D1A] p-6 text-white space-y-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold">Screener</h1>
        <div className={`rounded-full border px-4 py-2 text-sm ${getAgeTone(snapshot.age_minutes)}`}>
          {hasSnapshot
            ? `Last scan: ${formatScanTime(snapshot.scan_time)} · ${snapshot.symbol_count} symbols · ${snapshot.age_minutes ?? 0} min ago`
            : 'No snapshot available'}
        </div>
      </div>

      <div className="grid gap-4 rounded-2xl border border-border bg-bg-glass p-4 md:grid-cols-[1fr_220px] md:items-end">
        <label className="space-y-2 text-sm">
          <span className="text-text-muted">Min score: {minScore}</span>
          <input
            type="range"
            min={65}
            max={100}
            value={minScore}
            onChange={(event) => setMinScore(Number(event.target.value))}
            className="w-full"
          />
        </label>
        <label className="space-y-2 text-sm">
          <span className="text-text-muted">Setup type</span>
          <select
            value={setup}
            onChange={(event) => setSetup(event.target.value as SetupFilter)}
            className="w-full rounded-lg border border-border bg-[#0D0D1A] px-3 py-2 text-white outline-none"
          >
            {SETUP_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </label>
      </div>

      {!hasSnapshot ? (
        <EmptyState icon="🌅" title="Run morning scan to populate opportunities" sub="Snapshot data is empty right now." />
      ) : filtered.length === 0 ? (
        <EmptyState icon="🔎" title="No opportunities match filters" sub="Try lowering the minimum score or changing setup type." />
      ) : (
        <div className="overflow-x-auto rounded-2xl border border-border bg-bg-glass">
          <table className="min-w-full text-sm">
            <thead className="bg-black/20 text-text-muted">
              <tr>
                <th className="p-3 text-left">Rank</th>
                <th className="p-3 text-left">Symbol</th>
                <th className="p-3 text-left">Score</th>
                <th className="p-3 text-left">Setup</th>
                <th className="p-3 text-left">Entry Zone</th>
                <th className="p-3 text-left">Stop</th>
                <th className="p-3 text-left">Target</th>
                <th className="p-3 text-left">R:R</th>
                <th className="p-3 text-left">Confidence</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((opportunity, index) => (
                <tr key={`${opportunity.symbol}-${index}`} className="border-t border-border">
                  <td className="p-3 font-mono">{index + 1}</td>
                  <td className="p-3 font-semibold">{opportunity.symbol}</td>
                  <td className="p-3 font-mono">{opportunity.score ?? '—'}</td>
                  <td className="p-3">{opportunity.setup_type ?? opportunity.pattern ?? '—'}</td>
                  <td className="p-3 font-mono">{entryZoneText(opportunity)}</td>
                  <td className="p-3 font-mono">{inr(opportunity.stop ?? opportunity.stop_loss)}</td>
                  <td className="p-3 font-mono">{inr(opportunity.target_1)}</td>
                  <td className="p-3 font-mono">{(opportunity.rr_ratio ?? opportunity.risk_reward ?? 0).toFixed(1)}</td>
                  <td className="p-3 font-mono">{opportunity.confidence_pct != null ? `${opportunity.confidence_pct}%` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
