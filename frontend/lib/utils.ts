export const inr = (v?: number | null): string => {
  if (v == null) return '—'
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(v)
}
export const pct = (v?: number | null, decimals = 1): string => {
  if (v == null) return '—'
  const sign = v >= 0 ? '+' : ''
  return `${sign}${v.toFixed(decimals)}%`
}
export const age = (seconds?: number | null): string => {
  if (seconds == null) return '—'
  if (seconds < 60) return `${seconds}s ago`
  if (seconds < 3600) return `${Math.floor(seconds/60)}m ago`
  return `${Math.floor(seconds/3600)}h ago`
}
export const gainLossClass = (v?: number | null): string =>
  v == null ? 'text-text-muted' : v >= 0 ? 'text-gain' : 'text-loss'
