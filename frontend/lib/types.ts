export type MarketStatusType = 'LIVE' | 'PRE-MARKET' | 'AFTER-MARKET' | 'CLOSED' | 'HOLIDAY' | 'WEEKEND' | 'UNKNOWN'

export interface MarketStatus {
  status: MarketStatusType
  label: string
  exchange: string
  is_trading_hours: boolean
  last_update?: string
  nifty_price?: number
  vix?: number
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
  id: number
  symbol: string
  entry_price: number
  stop_loss: number
  target_1?: number
  target_2?: number
  shares: number
  current_price?: number
  mtm?: number
  mtm_pct?: number
  verdict?: string
}

export interface CapitalAllocation {
  total_capital: number
  cash_available: number
  deployed: number
  deployed_pct: number
  max_risk_per_trade: number
  max_new_trades: number
  open_risk_pct: number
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
