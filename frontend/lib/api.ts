import type { APIResponse, MarketStatus, SectorResult } from './types'

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

async function fetchAPI<T>(path: string): Promise<APIResponse<T>> {
  try {
    const res = await fetch(`${API_BASE}${path}`, { next: { revalidate: 30 } })
    if (!res.ok) return { success: false, error: `HTTP ${res.status}` }
    return { success: true, data: await res.json() }
  } catch (e) {
    return { success: false, error: String(e) }
  }
}

export const api = {
  health:         () => fetchAPI('/health'),
  marketStatus:   () => fetchAPI<MarketStatus>('/market/status'),
  marketBreadth:  () => fetchAPI('/market/breadth'),
  // Screener
  opportunities:  () => fetchAPI('/screener/opportunities'),
  snapshotAge:    () => fetchAPI('/screener/snapshot-age'),
  // Portfolio
  trades:         () => fetchAPI('/portfolio/trades'),
  capital:        () => fetchAPI('/portfolio/capital'),
  holdings:       () => fetchAPI('/portfolio/holdings'),
  drawdown:       () => fetchAPI('/portfolio/drawdown'),
  portfolioSummary: () => fetchAPI('/portfolio/summary'),
  // Entry
  entryReport:    () => fetchAPI('/entry/report'),
  pretrade:       (symbol: string) => fetchAPI(`/entry/pretrade/${symbol}`),
  // Sectors
  sectors:        () => fetchAPI<SectorResult[]>('/sectors'),
  sectorRotation: () => fetchAPI('/sectors/rotation'),
  sectorHeatmap:  () => fetchAPI('/sectors/heatmap'),
  sectorLeaders:  (sector: string) => fetchAPI(`/sectors/${sector}/leaders`),
  // Alerts
  exitSignals:    () => fetchAPI('/alerts/exits'),
  todayAlerts:    () => fetchAPI('/alerts/today'),
  // Paper trading
  paperPortfolio: () => fetchAPI('/paper/portfolio'),
  paperPositions: () => fetchAPI('/paper/positions'),
  paperExits:     () => fetchAPI('/paper/exits'),
  // System
  systemHealth:   () => fetchAPI('/system/health'),
  systemInfo:     () => fetchAPI('/system/info'),
}
