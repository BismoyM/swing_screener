'use client'
import useSWR from 'swr'
import type { MarketStatus } from '@/lib/types'

const fetcher = async (url: string): Promise<MarketStatus> => {
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`)
  }
  return response.json()
}

export function useMarketStatus() {
  const { data, error, isLoading, mutate } = useSWR('/api/v1/market/status', fetcher, { refreshInterval: 30000 })
  return { status: data, isLoading, isError: !!error, error, retry: () => mutate() }
}
