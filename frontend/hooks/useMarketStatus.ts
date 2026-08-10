'use client'
import useSWR from 'swr'
const fetcher = (url: string) => fetch(url).then(r => r.json())
export function useMarketStatus() {
  const { data, error, isLoading } = useSWR('/api/market/status', fetcher, { refreshInterval: 30000 })
  return { status: data, isLoading, isError: !!error }
}
