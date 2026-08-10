'use client'

import useSWR from 'swr'
import type { SystemHealth } from '@/lib/types'

const fetcher = async (url: string): Promise<SystemHealth> => {
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`)
  }
  return response.json()
}

export function useSystem() {
  const { data, error, isLoading, mutate } = useSWR<SystemHealth>('/api/v1/system/health', fetcher, {
    refreshInterval: 30000,
  })

  return { system: data, isLoading, isError: !!error, error, retry: () => mutate() }
}
