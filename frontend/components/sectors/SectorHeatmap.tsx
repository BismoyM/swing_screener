import type { SectorResult } from '@/lib/types'
import { SectorCard } from './SectorCard'
export function SectorHeatmap({ sectors }: { sectors: SectorResult[] }) {
  return (
    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
      {sectors.map(s => <SectorCard key={s.sector} sector={s} />)}
    </div>
  )
}
