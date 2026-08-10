import type { APIResponse, MarketStatus, SectorResult } from './types'

const API_BASE = process.env.NEXT_PUBLIC_API_URL || '/api'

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
  health: () => fetchAPI('/health'),
  marketStatus: () => fetchAPI<MarketStatus>('/market/status'),
  screener: () => fetchAPI('/screener'),
  portfolio: () => fetchAPI('/portfolio'),
  sectors: () => fetchAPI<SectorResult[]>('/sectors'),
  alerts: () => fetchAPI('/alerts'),
  intraday: () => fetchAPI('/intraday'),
}
