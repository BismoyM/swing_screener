'use client'
import useSWR from 'swr'
const fetcher = (url: string) => fetch(url).then(r => r.json())
export function usePortfolio() {
  const { data, error, isLoading } = useSWR('/api/portfolio', fetcher, { refreshInterval: 60000 })
  return { portfolio: data, isLoading, isError: !!error }
}
