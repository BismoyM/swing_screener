# V2 API Specification
Base URL: http://localhost:8000

## Market
GET /api/v1/market/status → {status, label, is_live, nifty_ltp, nifty_change_pct}
GET /api/v1/market/breadth → {market_regime, breadth_pct, vix, vix_label, distribution_days}

## Portfolio
GET /api/v1/portfolio/trades → [{symbol, entry_date, entry_price, stop_loss, target_1, shares, current_price, pnl, pnl_pct}]
GET /api/v1/portfolio/capital → {capital, deployed, cash, open_positions, max_positions}
GET /api/v1/portfolio/summary → {live_pnl, paper_pnl, holdings_value, total_deployed}
GET /api/v1/portfolio/holdings → [{symbol, entry_price, shares, allocated, current_price, pnl, pnl_pct}]
GET /api/v1/portfolio/drawdown → {drawdown_pct, alert_level, consecutive_losses, size_multiplier}

## Screener
GET /api/v1/screener/opportunities → [{symbol, score, setup_type, entry_zone_low, entry_zone_high, stop, target_1, rr, confidence_pct}]
GET /api/v1/screener/snapshot-age → {scan_time, age_minutes, symbol_count}

## Entry
GET /api/v1/entry/report → {candidates, pretrade_checks, market_context}
GET /api/v1/entry/pretrade/{symbol} → {symbol, checks: [{name, passed, reason}], overall_pass}

## Sectors
GET /api/v1/sectors/rotation → {sectors: [...], top_gainers, weak_sectors, last_updated}
GET /api/v1/sectors/{sector}/leaders → {sector, leaders, emerging, volume_leaders}
GET /api/v1/sectors/heatmap → {cells: [...]} 

## Alerts
GET /api/v1/alerts/today → [{symbol, signal, time, score, action}]
GET /api/v1/alerts/exits → [{symbol, signal, current_price, stop_loss, action}]

## Paper Trading
GET /api/v1/paper/portfolio → {portfolio: {cash, equity_value, total_value, total_pnl}, positions: [...], recent_exits: [...]}
GET /api/v1/paper/positions → [{symbol, entry_price, shares_open, unrealised_pnl, stop_loss}]
GET /api/v1/paper/exits → [{symbol, entry_price, exit_price, pnl, r_multiple}]

## System
GET /api/v1/system/health → {overall, checks: {journal_db, paper_db, market_status, snapshot}, timestamp}
GET /api/v1/system/info → {version, v1_port, v2_api_port, v2_ui_port}
