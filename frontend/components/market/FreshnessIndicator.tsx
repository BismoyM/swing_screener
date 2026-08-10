import { age } from '@/lib/utils'
import type { DataFreshness } from '@/lib/types'
export function FreshnessIndicator({ freshness }: { freshness?: DataFreshness }) {
  if (!freshness) return null
  const color = freshness.is_live ? 'text-gain' : freshness.age_seconds && freshness.age_seconds < 300 ? 'text-warn' : 'text-loss'
  return (
    <span className={`text-xs font-mono ${color}`}>
      {freshness.source} · {age(freshness.age_seconds)}
    </span>
  )
}
