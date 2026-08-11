'use client'
import useSWR from 'swr'
import type { ScreenerOpportunity, SnapshotAge } from '@/lib/types'

interface ScreenerResponse {
  opportunities: ScreenerOpportunity[]
  count: number
  scan_time?: string | null
}

const fetcher = async (url: string) => {
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`)
  }
  return response.json()
}

export function useScreener() {
  const { data: screenerData, error: screenerError, isLoading: screenerLoading, mutate: retryScreener } = useSWR<ScreenerResponse>(
    '/api/v1/screener/opportunities',
    () => fetcher('/api/v1/screener/opportunities'),
    { refreshInterval: 120000 }
  )
  const { data: snapshot, error: snapshotError, isLoading: snapshotLoading, mutate: retrySnapshot } = useSWR<SnapshotAge>(
    '/api/v1/screener/snapshot-age',
    () => fetcher('/api/v1/screener/snapshot-age'),
    { refreshInterval: 120000 }
  )

  return {
    opportunities: screenerData?.opportunities ?? [],
    count: screenerData?.count ?? 0,
    scanTime: screenerData?.scan_time ?? null,
    snapshot: snapshot ?? { scan_time: null, age_minutes: null, symbol_count: 0 },
    isLoading: screenerLoading || snapshotLoading,
    isError: !!screenerError || !!snapshotError,
    error: screenerError ?? snapshotError,
    retry: () => {
      retryScreener()
      retrySnapshot()
    },
  }
}
