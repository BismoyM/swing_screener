'use client'
import useSWR from 'swr'
import type { CapitalAllocation, OpenTrade } from '@/lib/types'

interface PortfolioSummary {
  live_pnl: number
  live_pnl_pct: number
  paper_pnl: number
  paper_pnl_pct: number
  holdings_value: number
  total_deployed: number
}

interface PortfolioData {
  trades: OpenTrade[]
  capital: CapitalAllocation
  summary: PortfolioSummary
}

const fetcher = async (url: string) => {
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`)
  }
  return response.json()
}

export function usePortfolio() {
  const { data, error, isLoading, mutate } = useSWR<PortfolioData>(
    '/api/v1/dashboard/portfolio',
    async () => {
      const [trades, capital, summary] = await Promise.all([
        fetcher('/api/portfolio/trades'),
        fetcher('/api/portfolio/capital'),
        fetcher('/api/portfolio/summary'),
      ])
      return { trades, capital, summary }
    },
    { refreshInterval: 60000 }
  )
  return { portfolio: data, isLoading, isError: !!error, error, retry: () => mutate() }
}
