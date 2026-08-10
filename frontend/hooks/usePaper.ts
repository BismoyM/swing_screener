'use client'

import useSWR from 'swr'

export interface PaperPosition {
  id?: number
  symbol: string
  entry_price?: number | null
  last_price?: number | null
  shares_open?: number | null
  position_value?: number | null
  unrealised_pnl?: number | null
  unrealised_pct?: number | null
  stop_loss?: number | null
}

export interface PaperExit {
  symbol?: string
  entry_price?: number | null
  exit_price?: number | null
  net_pnl?: number | null
  r_multiple?: number | null
}

export interface PaperPortfolioState {
  total_value?: number | null
  cash?: number | null
  equity_value?: number | null
  total_pnl?: number | null
  total_pnl_pct?: number | null
}

export interface PaperPortfolioResponse {
  portfolio: PaperPortfolioState
  positions: PaperPosition[]
  recent_exits: PaperExit[]
}

const fetcher = async <T,>(url: string): Promise<T> => {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  return response.json() as Promise<T>
}

export function usePaper() {
  const { data, error, isLoading, mutate } = useSWR<PaperPortfolioResponse>('/api/v1/paper/portfolio', fetcher, { refreshInterval: 30000 })
  return { paper: data, isLoading, isError: !!error, error, retry: () => mutate() }
}
