'use client'

import useSWR from 'swr'

export interface EntryCandidate {
  symbol: string
  score?: number | null
  setup_type?: string | null
  zone_low?: number | null
  zone_high?: number | null
  stop?: number | null
  target_1?: number | null
  rr_ratio?: number | null
  rr_t1?: number | null
  verdict?: string | null
}

export interface EntryMarketContext {
  regime?: string | null
  action?: string | null
  slots_available?: number | null
  max_risk_per_trade?: number | null
  nifty_now?: Record<string, unknown>
  reasons?: string[]
}

export interface EntryReport {
  candidates: EntryCandidate[]
  zones: EntryCandidate[]
  pretrade_checks: unknown[]
  market_context: EntryMarketContext
}

const fetcher = async <T,>(url: string): Promise<T> => {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  return response.json() as Promise<T>
}

export function useEntry() {
  const { data, error, isLoading, mutate } = useSWR<EntryReport>('/api/v1/entry/report', fetcher, { refreshInterval: 120000 })
  return { entry: data, isLoading, isError: !!error, error, retry: () => mutate() }
}

export function usePretrade(symbol: string | null) {
  const key = symbol ? `/api/v1/entry/pretrade/${symbol}` : null
  const { data, error, isLoading, mutate } = useSWR<Record<string, unknown>>(key, fetcher, { refreshInterval: 120000 })
  return { data, isLoading, isError: !!error, error, retry: () => mutate() }
}
