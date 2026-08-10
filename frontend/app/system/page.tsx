'use client'

import { ErrorState } from '@/components/ui/ErrorState'
import { GlassPanel } from '@/components/ui/GlassPanel'
import { LoadingSkeleton } from '@/components/ui/LoadingSkeleton'
import { useSystem } from '@/hooks/useSystem'
import type { HealthCheck } from '@/lib/types'

const OVERALL_BADGES: Record<string, string> = {
  healthy: 'border-gain/30 bg-gain/10 text-gain',
  degraded: 'border-warn/30 bg-warn/10 text-warn',
  error: 'border-loss/30 bg-loss/10 text-loss',
}

const CHECK_BADGES: Record<string, string> = {
  ok: 'border-gain/30 bg-gain/10 text-gain',
  stale: 'border-warn/30 bg-warn/10 text-warn',
  unknown: 'border-border bg-bg-glass text-text-muted',
  error: 'border-loss/30 bg-loss/10 text-loss',
}

function badgeClass(status: string, kind: 'overall' | 'check'): string {
  if (kind === 'overall') return OVERALL_BADGES[status] ?? OVERALL_BADGES.error
  return CHECK_BADGES[status] ?? CHECK_BADGES.unknown
}

function metricFor(name: string, check?: HealthCheck): string {
  if (!check) return 'Unavailable'
  if (name === 'journal_db') return check.open_trades != null ? `${check.open_trades} open trades` : check.error ?? 'Unavailable'
  if (name === 'paper_db') return check.open_positions != null ? `${check.open_positions} open positions` : check.error ?? 'Unavailable'
  if (name === 'market_status') return check.value ? `${check.value}${check.is_live ? ' • live' : ''}` : check.error ?? 'Unavailable'
  if (name === 'snapshot') return check.age_minutes != null && check.age_minutes >= 0 ? `${check.age_minutes} min ago` : check.error ?? 'Unavailable'
  return check.error ?? 'Unavailable'
}

function titleFor(name: string): string {
  if (name === 'journal_db') return 'Journal DB'
  if (name === 'paper_db') return 'Paper DB'
  if (name === 'market_status') return 'Market Status'
  if (name === 'snapshot') return 'Snapshot'
  return name
}

export default function SystemPage() {
  const { system, isLoading, isError, retry } = useSystem()

  if (isLoading) {
    return <div className="p-6"><LoadingSkeleton rows={6} /></div>
  }

  if (isError || !system) {
    return (
      <div className="p-6">
        <h1 className="mb-6 text-2xl font-bold">System</h1>
        <ErrorState message="Unable to load system health." onRetry={() => retry()} />
      </div>
    )
  }

  const checks = [
    ['journal_db', system.checks.journal_db],
    ['paper_db', system.checks.paper_db],
    ['market_status', system.checks.market_status],
    ['snapshot', system.checks.snapshot],
  ] as const

  return (
    <div className="p-6 space-y-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="text-2xl font-bold">System</h1>
          <p className="text-sm text-text-secondary">Backend health, market status, and data freshness.</p>
        </div>
        <span className={`inline-flex w-fit items-center rounded-full border px-4 py-2 text-sm font-mono font-semibold uppercase ${badgeClass(system.overall, 'overall')}`}>
          {system.overall}
        </span>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        {checks.map(([name, check]) => (
          <GlassPanel key={name} className="p-5">
            <div className="mb-4 flex items-start justify-between gap-3">
              <div>
                <p className="text-xs uppercase tracking-widest text-text-muted">{titleFor(name)}</p>
                <p className="mt-2 text-lg font-semibold">{metricFor(name, check)}</p>
              </div>
              <span className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-mono font-semibold uppercase ${badgeClass(check?.status ?? 'unknown', 'check')}`}>
                {check?.status ?? 'unknown'}
              </span>
            </div>
            {'last_scan' in (check ?? {}) && check?.last_scan ? (
              <p className="text-xs text-text-secondary">Last scan: {check.last_scan}</p>
            ) : null}
          </GlassPanel>
        ))}
      </div>

      <GlassPanel className="p-4 text-sm text-text-secondary">
        <div className="flex flex-wrap gap-x-6 gap-y-2 font-mono">
          <span>V1 Streamlit :8501</span>
          <span>V2 API :8000</span>
          <span>V2 UI :3000</span>
        </div>
      </GlassPanel>
    </div>
  )
}
