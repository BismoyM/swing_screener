'use client'
import useSWR from 'swr'
import type { HeatmapCell, SectorLeaders, SectorRotation } from '@/lib/types'

const fetcher = async <T,>(url: string): Promise<T> => {
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`)
  }
  return response.json() as Promise<T>
}

export function useSectorRotation() {
  const { data, error, isLoading, mutate } = useSWR<SectorRotation>(
    '/api/v1/sectors/rotation',
    fetcher,
    { refreshInterval: 300000 }
  )
  return { rotation: data, isLoading, isError: !!error, error, retry: () => mutate() }
}

export function useSectorHeatmap() {
  const { data, error, isLoading, mutate } = useSWR<{ cells: HeatmapCell[] }>(
    '/api/v1/sectors/heatmap',
    fetcher,
    { refreshInterval: 300000 }
  )
  return { heatmap: data, isLoading, isError: !!error, error, retry: () => mutate() }
}

export function useSectorLeaders(sectorName?: string) {
  const key = sectorName ? `/api/v1/sectors/${encodeURIComponent(sectorName)}/leaders` : null
  const { data, error, isLoading, mutate } = useSWR<SectorLeaders>(key, fetcher, { refreshInterval: 300000 })
  return { leaders: data, isLoading, isError: !!error, error, retry: () => mutate() }
}
