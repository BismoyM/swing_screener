'use client'
import useSWR from 'swr'
import type { Holding } from '@/lib/types'

const fetcher = async (url: string): Promise<Holding[]> => {
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`)
  }
  return response.json()
}

export function useHoldings() {
  const { data, error, isLoading, mutate } = useSWR<Holding[]>('/api/v1/portfolio/holdings', fetcher, {
    refreshInterval: 300000,
  })

  return {
    holdings: data ?? [],
    isLoading,
    isError: !!error,
    error,
    retry: () => mutate(),
  }
}
