# Price Sources

## Home tab

### Open position mini-cards (`dashboard.py` ~1790)
- **Displayed:** CMP, unrealised P&L, unrealised %, stop distance, T1 distance
- **Source:** `exit_signals.run_exit_signals(verbose=False)` via `_load_exit_signals_fresh()`
- **Flow:** `dashboard._load_exit_signals_fresh()` → `exit_signals.run_exit_signals()` → `exit_signals._fetch_data()` → `market_data.get_candles()` → Angel One / yfinance fallback
- **TTL:** 60s
- **Timestamp basis:** last candle close from `market_data`

## Market tab

### Market regime strip (`dashboard.py` ~1950)
- **Displayed:** Nifty 50, India VIX
- **Source:** `_load_market()` / decision layer
- **Flow:** `decision_engine.get_market_decision()` → `market_data.get_nifty()` / `market_data.get_vix()`
- **TTL:** 600s

## Screener tab

### Opportunity cards (`dashboard.py` ~2236–2465, ~2668–2846)
- **Displayed:** entry zone, stop, T1/T2/T3, risk-per-unit, 30-day close chart
- **Source:** snapshot-backed opportunity rows from `_load_opportunities()`
- **Flow:** `dashboard._load_opportunities()` → `opportunity_finder.get_top_opportunities_from_snapshot()`; snapshot written by `opportunity_finder.get_top_opportunities()` using `_compute_indicators()` → `market_data.get_ohlcv_bulk()`
- **TTL:** dashboard cache 600s; snapshot freshness owned by scheduled scan
- **Latest-close field:** `opp["close"]` / `snapshot_close` comes from latest available OHLCV close

## Entry tab

### Entry hero + analysis cards (`dashboard.py` ~2561, ~2835)
- **Displayed:** Nifty price, entry zone, stop, T1/T2/T3, risk-per-unit
- **Source:** `entry_report.get_entry_confirmation()`
- **Flow:** `_load_entry()` → `entry_report` + cached screener opportunities
- **TTL:** 120s

## Portfolio tab

### Journal open positions (`dashboard.py` ~3068–3129)
- **Displayed:** CMP, MTM P&L, MTM %, entry, stop, T1, T2
- **Source:** live supplement from `_load_live_prices()` with EOD fallback
- **Flow:** `_load_live_prices()` → `exit_signals.run_exit_signals()` → `market_data.get_candles()`; fallback `_load_eod()` → `eod_report.get_eod_data()`
- **TTL:** live 120s, EOD on demand

### Long-term holdings (`dashboard.py` ~3169–3180)
- **Displayed:** current price-derived P&L, avg price
- **Source:** `holdings_advisor.get_all_holdings_actions()`
- **Flow:** `_load_holdings()` → `holdings_advisor._get_indicators_with_snapshot()` → snapshot/live OHLCV + Yahoo live price helper
- **TTL:** 300s

## Journal tab

### Journal positions (`dashboard.py` ~3612)
- **Displayed:** current close/CMP, MTM P&L, MTM %, entry, stop, T1
- **Source:** live supplement from `_load_live_prices()` with EOD fallback
- **Flow:** same as Portfolio tab journal positions
- **TTL:** live 120s, EOD on demand

### Long-term holdings (`dashboard.py` ~3722)
- **Displayed:** current price-derived P&L, avg price
- **Source:** `holdings_advisor.get_all_holdings_actions()`
- **TTL:** 300s

## Paper trading tab

### Paper portfolio hero + open positions (`dashboard.py` ~4518, ~4788–4825)
- **Displayed:** portfolio value, total P&L, invested value, cash, open-position CMP, unrealised P&L, unrealised %
- **Source:** `paper_engine` DB after real-time refresh
- **Flow:** `_load_paper_portfolio()` → `paper_engine.refresh_open_position_prices()` → `paper_engine.get_live_price()` → `market_data.get_ltp()` → Angel One / yfinance; persisted into `positions.last_price`, `positions.position_value`, `positions.unrealised_*`, and `portfolio.*`
- **TTL:** 30s

### Paper signal cards (`dashboard.py` ~4983)
- **Displayed:** entry, stop, T1, T2
- **Source:** `signals` table populated by paper scan
- **Flow:** `_load_paper_signals()` → `paper_engine.get_signals_today()`
- **TTL:** 60s

## Authoritative market-data modules

### `market_data.py`
- Primary price/ohlcv source for trading UI
- Priority: Angel One → yfinance fallback

### `market_data_service.py`
- Exists and is valid
- Adds provenance metadata (`source`, `timestamp`, `delay_seconds`, `confidence`, `market_status`) on top of `market_data.py`
- Currently used by dashboard market-status badge; safe for future UI provenance display
