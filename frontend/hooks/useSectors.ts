'use client'
import useSWR from 'swr'
const fetcher = (url: string) => fetch(url).then(r => r.json())
export function useSectors() {
  const { data, error, isLoading } = useSWR('/api/v1/sectors', fetcher, { refreshInterval: 60000 })
  return { sectors: data, isLoading, isError: !!error }
}
