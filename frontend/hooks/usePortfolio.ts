'use client'
import useSWR from 'swr'
import type { CapitalAllocation, DrawdownStats, OpenTrade } from '@/lib/types'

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
  drawdown: DrawdownStats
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
    '/api/v1/portfolio',
    async () => {
      const [trades, capital, summary, drawdown] = await Promise.all([
        fetcher('/api/v1/portfolio/trades'),
        fetcher('/api/v1/portfolio/capital'),
        fetcher('/api/v1/portfolio/summary'),
        fetcher('/api/v1/portfolio/drawdown'),
      ])
      return { trades, capital, summary, drawdown }
    },
    { refreshInterval: 60000 }
  )
  return { portfolio: data, isLoading, isError: !!error, error, retry: () => mutate() }
}
