'use client'
import useSWR from 'swr'
import type { MarketBreadth } from '@/lib/types'

const fetcher = async (url: string): Promise<MarketBreadth> => {
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`)
  }
  return response.json() as Promise<MarketBreadth>
}

export function useMarketBreadth() {
  const { data, error, isLoading, mutate } = useSWR('/api/v1/market/breadth', fetcher, { refreshInterval: 60000 })
  return { breadth: data, isLoading, isError: !!error, error, retry: () => mutate() }
}
