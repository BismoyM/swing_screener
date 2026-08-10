import type { SectorResult } from '@/lib/types'
import { pct, gainLossClass } from '@/lib/utils'
export function SectorCard({ sector }: { sector: SectorResult }) {
  return (
    <div className="bg-bg-glass border border-border rounded-xl p-4">
      <div className="flex items-center justify-between mb-2">
        <span className="font-semibold text-text-primary text-sm">{sector.sector}</span>
        {sector.quadrant && <span className="text-xs text-text-muted">{sector.quadrant}</span>}
      </div>
      <div className="grid grid-cols-3 gap-1 text-xs mb-2">
        <div><span className="text-text-muted">1D</span><br /><span className={`font-mono ${gainLossClass(sector.return_1d)}`}>{pct(sector.return_1d)}</span></div>
        <div><span className="text-text-muted">5D</span><br /><span className={`font-mono ${gainLossClass(sector.return_5d)}`}>{pct(sector.return_5d)}</span></div>
        <div><span className="text-text-muted">1M</span><br /><span className={`font-mono ${gainLossClass(sector.return_1m)}`}>{pct(sector.return_1m)}</span></div>
      </div>
      <div className="text-xs text-text-muted">
        Breadth: {sector.breadth_above}/{sector.breadth_total} ({pct(sector.breadth_pct, 0)})
      </div>
    </div>
  )
}
