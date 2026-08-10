'use client'

import useSWR from 'swr'

export interface ExitSignalTrade {
  symbol?: string
  stop_loss?: number | null
}

export interface ExitSignal {
  verdict?: string | null
  signal?: string | null
  price?: number | null
  stop?: number | null
  trade?: ExitSignalTrade
}

export interface IntradayAlert {
  symbol?: string | null
  signal?: string | null
  alert_type?: string | null
  score?: number | null
  timestamp?: string | null
  time?: string | null
}

const fetcher = async <T,>(url: string): Promise<T> => {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  return response.json() as Promise<T>
}

export function useAlerts() {
  const exits = useSWR<ExitSignal[]>('/api/v1/alerts/exits', fetcher, { refreshInterval: 60000 })
  const today = useSWR<IntradayAlert[]>('/api/v1/alerts/today', fetcher, { refreshInterval: 60000 })
  return {
    exitSignals: exits.data,
    intradayAlerts: today.data,
    isLoading: exits.isLoading || today.isLoading,
    isError: !!exits.error || !!today.error,
    retry: () => { void exits.mutate(); void today.mutate() },
  }
}
