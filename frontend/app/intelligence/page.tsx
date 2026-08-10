'use client'

import { useMemo, useState } from 'react'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { GlassPanel } from '@/components/ui/GlassPanel'
import { KpiStrip } from '@/components/ui/KpiStrip'
import { LoadingSkeleton } from '@/components/ui/LoadingSkeleton'
import { DataTable } from '@/components/ui/DataTable'
import { MetricCard } from '@/components/ui/MetricCard'
import { ScoreRing } from '@/components/ui/ScoreRing'
import { StatusBadge } from '@/components/ui/StatusBadge'
import { useMarketBreadth } from '@/hooks/useMarketBreadth'
import { useSectorHeatmap, useSectorLeaders, useSectorRotation } from '@/hooks/useSectorRotation'
import type { SectorLeader, SectorRotationRow } from '@/lib/types'
import { gainLossClass, pct } from '@/lib/utils'

const TABS = ['Overview', 'Heatmap', 'Leaders', 'Rotation History'] as const

type TabKey = typeof TABS[number]

type LeaderRow = SectorLeader

const formatNumber = (value?: number | null, digits = 1): string => {
  if (value == null || Number.isNaN(value)) return '—'
  return value.toFixed(digits)
}

const formatScore = (value?: number | null): string => {
  if (value == null || Number.isNaN(value)) return '—'
  return value.toFixed(1)
}

const tabButtonClass = (active: boolean): string =>
  `rounded-full px-4 py-2 text-sm font-medium transition-colors ${active ? 'bg-[#7C6EFA] text-white' : 'bg-[#13131F] text-gray-300 hover:text-white'}`

export default function IntelligencePage() {
  const [activeTab, setActiveTab] = useState<TabKey>('Overview')
  const { rotation, isLoading: rotationLoading, isError: rotationError, retry: retryRotation } = useSectorRotation()
  const { breadth, isLoading: breadthLoading, isError: breadthError, retry: retryBreadth } = useMarketBreadth()
  const { heatmap, isLoading: heatmapLoading, isError: heatmapError, retry: retryHeatmap } = useSectorHeatmap()

  const sectors = rotation?.sectors ?? []
  const selectedSector = sectors[0]?.name ?? ''
  const [leaderSector, setLeaderSector] = useState<string>('')
  const activeSector = leaderSector || selectedSector
  const { leaders, isLoading: leadersLoading, isError: leadersError, retry: retryLeaders } = useSectorLeaders(activeSector)

  const kpis = useMemo(() => {
    const topSector = sectors[0]
    return [
      { label: 'Top Sector', value: topSector?.name ?? '—', colorClass: 'text-white' },
      { label: 'Breadth', value: breadth?.breadth_pct != null ? `${formatNumber(breadth.breadth_pct)}%` : '—', colorClass: 'text-[#00D4AA]' },
      { label: 'Regime', value: breadth?.market_regime ?? '—', colorClass: 'text-[#7C6EFA]' },
      { label: 'VIX', value: breadth?.vix != null ? formatNumber(breadth.vix, 2) : '—', colorClass: gainLossClass((breadth?.vix ?? 0) > 18 ? -1 : 1) },
    ]
  }, [breadth, sectors])

  const leaderColumns = useMemo(() => [
    { key: 'symbol', label: 'Symbol' },
    { key: 'sector_rank', label: 'Sector Rank', render: (value: LeaderRow['sector_rank']) => value ?? '—' },
    { key: 'momentum', label: 'Momentum', render: (value: LeaderRow['momentum']) => formatScore(value) },
    { key: 'rs', label: 'RS', render: (value: LeaderRow['rs']) => formatScore(value) },
    { key: 'vol_expansion', label: 'Vol', render: (value: LeaderRow['vol_expansion']) => value == null ? '—' : `${formatNumber(value, 2)}x` },
    { key: 'breakout_status', label: 'Breakout' },
  ] as const, [])

  const rotationColumns = useMemo(() => [
    { key: 'rank', label: 'Rank', sortable: true },
    { key: 'name', label: 'Sector', sortable: true },
    { key: 'score', label: 'Score', sortable: true, render: (value: SectorRotationRow['score']) => value == null ? '—' : <ScoreRing score={Math.round(value)} size={48} /> },
    { key: 'trend_1d', label: '1D', sortable: true, render: (value: SectorRotationRow['trend_1d']) => <span className={gainLossClass(value)}>{pct(value)}</span> },
    { key: 'trend_5d', label: '5D', sortable: true, render: (value: SectorRotationRow['trend_5d']) => <span className={gainLossClass(value)}>{pct(value)}</span> },
    { key: 'trend_20d', label: '20D', sortable: true, render: (value: SectorRotationRow['trend_20d']) => <span className={gainLossClass(value)}>{pct(value)}</span> },
    { key: 'breadth', label: 'Breadth', sortable: true, render: (value: SectorRotationRow['breadth']) => value == null ? '—' : `${formatNumber(value)}%` },
    { key: 'rs_ratio', label: 'RS Ratio', sortable: true, render: (value: SectorRotationRow['rs_ratio']) => formatScore(value) },
    { key: 'rank_change', label: 'Δ Rank', sortable: true, render: (value: SectorRotationRow['rank_change']) => value == null ? '—' : `${value > 0 ? '+' : ''}${value}` },
  ] as const, [])

  const renderOverview = () => {
    if (rotationLoading || breadthLoading) return <LoadingSkeleton rows={6} />
    if (rotationError || breadthError) return <ErrorState message="Failed to load sector intelligence" onRetry={() => { retryRotation(); retryBreadth() }} />
    if (!sectors.length) return <EmptyState icon="📊" title="No sector rotation data" sub="Backend returned empty sector rotation payload" />

    return (
      <div className="space-y-6">
        <KpiStrip items={kpis} />
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-[2fr_1fr]">
          <GlassPanel className="p-4">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-white">Sector Ranking</h2>
              <span className="font-mono text-xs text-gray-400">Updated {rotation?.last_updated ? new Date(rotation.last_updated).toLocaleTimeString() : '—'}</span>
            </div>
            <DataTable columns={rotationColumns as never} data={sectors as never} rowKey={'name' as never} />
          </GlassPanel>
          <div className="space-y-6">
            <GlassPanel className="p-4">
              <h3 className="mb-3 text-sm font-semibold uppercase tracking-[0.2em] text-gray-400">Top Gainers</h3>
              <div className="space-y-3">
                {rotation?.top_gainers.length ? rotation.top_gainers.map((sector) => <MetricCard key={sector} label={sector} value="Strong" colorClass="text-[#00D4AA]" />) : <EmptyState icon="📈" title="No gainers" sub="No strong sectors available" />}
              </div>
            </GlassPanel>
            <GlassPanel className="p-4">
              <h3 className="mb-3 text-sm font-semibold uppercase tracking-[0.2em] text-gray-400">Weak Sectors</h3>
              <div className="space-y-3">
                {rotation?.weak_sectors.length ? rotation.weak_sectors.map((sector) => <MetricCard key={sector} label={sector} value="Weak" colorClass="text-[#FF4757]" />) : <EmptyState icon="📉" title="No weak sectors" sub="No lagging sectors available" />}
              </div>
            </GlassPanel>
          </div>
        </div>
      </div>
    )
  }

  const renderHeatmap = () => {
    if (heatmapLoading) return <LoadingSkeleton rows={8} />
    if (heatmapError) return <ErrorState message="Failed to load heatmap" onRetry={() => retryHeatmap()} />
    if (!heatmap?.cells.length) return <EmptyState icon="🧩" title="No heatmap data" sub="Sector heatmap is empty" />
    return (
      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4">
        {heatmap.cells.map((cell) => (
          <GlassPanel key={cell.sector} className="p-4" >
            <div className="rounded-xl border border-white/5 p-4" style={{ background: `linear-gradient(135deg, ${cell.color}22, #13131F)` }}>
              <div className="mb-3 flex items-start justify-between gap-3">
                <div>
                  <div className="text-sm font-semibold text-white">{cell.sector}</div>
                  <div className="font-mono text-xs text-gray-400">1D {pct(cell.change_1d)}</div>
                </div>
                <StatusBadge status={cell.score != null && cell.score >= 70 ? 'LIVE' : cell.score != null && cell.score < 40 ? 'HOLIDAY' : 'UNKNOWN'} label={cell.score != null ? formatScore(cell.score) : '—'} />
              </div>
              <div className="flex items-center justify-between">
                <ScoreRing score={Math.round(cell.score ?? 0)} size={64} label="Score" />
                <div className="space-y-1 text-right text-xs font-mono">
                  <div className={gainLossClass(cell.change_5d)}>5D {pct(cell.change_5d)}</div>
                  <div className={gainLossClass(cell.change_20d)}>20D {pct(cell.change_20d)}</div>
                </div>
              </div>
            </div>
          </GlassPanel>
        ))}
      </div>
    )
  }

  const renderLeadersTable = (title: string, rows: LeaderRow[]) => (
    <GlassPanel className="p-4">
      <h3 className="mb-4 text-sm font-semibold uppercase tracking-[0.2em] text-gray-400">{title}</h3>
      {rows.length ? <DataTable columns={leaderColumns as never} data={rows as never} rowKey={'symbol' as never} /> : <EmptyState icon="⭐" title="No leaders" sub="No qualifying stocks found" />}
    </GlassPanel>
  )

  const renderLeaders = () => {
    if (rotationLoading) return <LoadingSkeleton rows={4} />
    if (!sectors.length) return <EmptyState icon="🧠" title="No sectors available" sub="Rotation data is required for leaders" />
    return (
      <div className="space-y-6">
        <GlassPanel className="p-4">
          <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
            <div>
              <h2 className="text-lg font-semibold text-white">Sector Leaders</h2>
              <p className="text-sm text-gray-400">Top leadership, emerging names, and volume leaders by sector</p>
            </div>
            <select
              className="rounded-xl border border-white/10 bg-[#13131F] px-4 py-2 text-sm text-white outline-none"
              value={activeSector}
              onChange={(event) => setLeaderSector(event.target.value)}
            >
              {sectors.map((sector) => <option key={sector.name} value={sector.name}>{sector.name}</option>)}
            </select>
          </div>
        </GlassPanel>
        {leadersLoading ? <LoadingSkeleton rows={5} /> : null}
        {leadersError ? <ErrorState message="Failed to load leaders" onRetry={() => retryLeaders()} /> : null}
        {!leadersLoading && !leadersError && leaders ? (
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
            {renderLeadersTable('Top Leaders', leaders.leaders.slice(0, 5))}
            {renderLeadersTable('Emerging Leaders', leaders.emerging.slice(0, 5))}
            {renderLeadersTable('Volume Leaders', leaders.volume_leaders.slice(0, 5))}
          </div>
        ) : null}
      </div>
    )
  }

  const renderHistory = () => (
    <GlassPanel className="p-6">
      <h2 className="mb-4 text-lg font-semibold text-white">Rotation History</h2>
      <div className="rounded-2xl border border-dashed border-white/10 bg-[#13131F] p-10 text-center">
        <div className="mb-4 h-32 rounded-xl bg-gradient-to-r from-[#7C6EFA]/20 via-[#00D4AA]/10 to-[#FF4757]/20" />
        <p className="text-lg font-semibold text-white">Rotation history coming soon</p>
        <p className="mt-2 text-sm text-gray-400">Historical rotation chart stub reserved for V2 premium analytics.</p>
      </div>
    </GlassPanel>
  )

  return (
    <div className="min-h-screen bg-[#0D0D1A] p-6 text-white">
      <div className="mx-auto max-w-7xl space-y-6">
        <div>
          <h1 className="text-3xl font-bold">Premium Sector Rotation</h1>
          <p className="mt-1 text-sm text-gray-400">Leadership, breadth, and rotation analytics for NSE swing trading.</p>
        </div>
        <div className="flex flex-wrap gap-3">
          {TABS.map((tab) => (
            <button key={tab} type="button" className={tabButtonClass(activeTab === tab)} onClick={() => setActiveTab(tab)}>
              {tab}
            </button>
          ))}
        </div>
        {activeTab === 'Overview' ? renderOverview() : null}
        {activeTab === 'Heatmap' ? renderHeatmap() : null}
        {activeTab === 'Leaders' ? renderLeaders() : null}
        {activeTab === 'Rotation History' ? renderHistory() : null}
      </div>
    </div>
  )
}
