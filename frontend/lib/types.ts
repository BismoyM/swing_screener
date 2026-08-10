export type MarketStatusType = 'LIVE' | 'PRE-MARKET' | 'AFTER-MARKET' | 'CLOSED' | 'HOLIDAY' | 'WEEKEND' | 'UNKNOWN'

export interface MarketStatus {
  status: MarketStatusType
  label: string
  is_live: boolean
  nifty_ltp?: number
  nifty_change_pct?: number
  nifty_price?: number
  regime?: string
}

export interface MarketQuote {
  symbol: string
  exchange: string
  price?: number
  change_pct?: number
  volume?: number
  timestamp?: string
  source: string
  is_live: boolean
  confidence: 'HIGH' | 'MEDIUM' | 'LOW' | 'UNAVAILABLE'
}

export interface OpenTrade {
  symbol: string
  entry_date: string
  entry_price: number
  stop_loss: number
  target_1?: number
  shares: number
  current_price: number
  pnl: number
  pnl_pct: number
  status: string
  mtm?: number
  mtm_pct?: number
  verdict?: string
}

export interface Holding {
  symbol: string
  entry_price: number
  shares: number
  allocated: number
  current_price: number
  pnl: number
  pnl_pct: number
}

export interface DrawdownStats {
  drawdown_pct: number
  alert_level: string
  consecutive_losses: number
  size_multiplier: number
  effective_risk: number
}

export interface ScreenerOpportunity {
  symbol: string
  pattern?: string | null
  setup_type?: string | null
  score?: number | null
  entry?: number | null
  entry_zone_low?: number | null
  entry_zone_high?: number | null
  stop_loss?: number | null
  stop?: number | null
  target_1?: number | null
  target_2?: number | null
  target_3?: number | null
  risk_reward?: number | null
  rr_ratio?: number | null
  confidence_pct?: number | null
  sector?: string | null
  notes?: string | null
}

export interface SnapshotAge {
  scan_time?: string | null
  age_minutes?: number | null
  symbol_count: number
}

export interface CapitalAllocation {
  capital: number
  deployed: number
  cash: number
  open_positions: number
  max_positions: number
  total_capital?: number
  cash_available?: number
  deployed_pct?: number
  max_new_trades?: number
}

export interface SectorResult {
  sector: string
  rank?: number
  score?: number
  quadrant?: string
  breadth_above: number
  breadth_total: number
  breadth_pct: number
  coverage_flag: string
  return_1d?: number
  return_5d?: number
  return_1m?: number
  rs_ratio?: number
  volume_expansion?: number
  leaders: string[]
}

export interface SectorRotationRow {
  name: string
  score?: number | null
  rs_ratio?: number | null
  rs_momentum?: number | null
  breadth?: number | null
  volume_ratio?: number | null
  breakout_pct?: number | null
  trend_1d?: number | null
  trend_5d?: number | null
  trend_20d?: number | null
  rank?: number | null
  prev_rank?: number | null
  rank_change?: number | null
  quadrant?: string | null
  coverage_flag?: string | null
}

export interface SectorRotation {
  sectors: SectorRotationRow[]
  top_gainers: string[]
  weak_sectors: string[]
  last_updated?: string | null
}

export interface SectorLeader {
  symbol: string
  sector: string
  industry: string
  sector_rank?: number | null
  momentum?: number | null
  rs?: number | null
  breakout_status: string
  vol_expansion?: number | null
  is_new_high: boolean
  leadership_rank: number
}

export interface SectorLeaders {
  sector: string
  leaders: SectorLeader[]
  emerging: SectorLeader[]
  volume_leaders: SectorLeader[]
}

export interface MarketBreadth {
  market_regime: string
  breadth_pct?: number | null
  stocks_above_50dma?: number | null
  vix?: number | null
  vix_label: string
  distribution_days?: number | null
  accumulation_days?: number | null
  institutional_score?: number | null
}

export interface HeatmapCell {
  sector: string
  score?: number | null
  change_1d?: number | null
  change_5d?: number | null
  change_20d?: number | null
  color: string
}

export interface DataFreshness {
  source: string
  timestamp?: string
  age_seconds?: number
  is_live: boolean
  confidence: string
}

export interface APIResponse<T> {
  success: boolean
  data?: T
  error?: string
  freshness?: DataFreshness
}


export interface HealthCheck {
  status: string
  open_trades?: number
  last_scan?: string | null
  open_positions?: number
  value?: string | null
  is_live?: boolean | null
  age_minutes?: number
  error?: string
}

export interface SystemHealth {
  overall: string
  checks: Record<string, HealthCheck>
  timestamp: string
}
