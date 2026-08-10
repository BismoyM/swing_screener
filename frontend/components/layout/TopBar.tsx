'use client'
import { MarketStatusWidget } from '@/components/market/MarketStatus'
export function TopBar() {
  return (
    <div className="h-12 bg-bg-secondary border-b border-border flex items-center justify-between px-6">
      <MarketStatusWidget />
      <span className="text-xs text-text-muted font-mono">NSE Swing Screener V2</span>
    </div>
  )
}
