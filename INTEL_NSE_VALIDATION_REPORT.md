# 1. Executive Summary

- Scope audited: `tab_market_intel.py`, `sector_engine.py`, `sector_rotation.py`, `breadth.py`, `decision_engine.py`, `market_data.py`, `config.py`, `dashboard.py`.
- Intel is read-only with respect to strategy/paper-trading state: no `paper_engine.open_position()`, no `vivek_paper_runner`, no `swing_paper_trading.db` / `phase9.db` writes found.
- Sector **returns** in `sector_engine.py` come from `sector_rotation._get_sector_price_context()`: for direct sectors, Intel uses the **NSE sector index ticker directly**, not constituent-stock averages.
- Current regime path used by Intel is **`decision_engine._nifty_regime_inline()`**, not `regime.detect_regime()`. Current result validated to **BULL, score 4**.
- Current breadth headline validated to **76 STRONG**, but it is based on **2 positive sectors out of 3 available**, not 8/8 universe coverage.
- Main audit findings:  
  1. `breadth.py` can silently shrink the breadth universe when Yahoo returns incomplete sector-index history.  
  2. `Financial Services -> ^CNXFIN` currently yields only one bar, so Intel computes **0.00% / 0.00% / 0.00%** returns there.  
  3. Freshness messaging is optimistic: pulse text shows render-time (`≤5 min`) rather than actual fetch timestamp.  
  4. `ohlcv_cache.py` caches daily bars for the full IST day, so **intraday partial daily candles can persist all day**.  
  5. Cold-path Intel work is expensive and duplicated across `sector_engine` and `sector_rotation`.

# 2. NSE vs Intel Sector Comparison

Current values were recomputed on 2026-08-12 using Yahoo daily history. For several Yahoo sector tickers, `5d/10d/15d` requests returned only one row; validation therefore used trailing bars from `120d` history, which matched Intel’s own direct-index path.

| Sector | NSE 1D% | Intel 1D% | Difference | Status |
|---|---:|---:|---:|---|
| Bank | -0.42 | -0.42 | 0.00 | MATCH |
| IT | +0.61 | +0.61 | 0.00 | MATCH |
| Metal | -0.47 | -0.47 | 0.00 | MATCH |
| Pharma | +1.02 | +1.02 | 0.00 | MATCH |
| Auto | +1.24 | +1.24 | 0.00 | MATCH |
| Energy | -0.17 | -0.17 | 0.00 | MATCH |
| FMCG | +0.70 | +0.70 | 0.00 | MATCH |
| Realty | +1.38 | +1.38 | 0.00 | MATCH |
| PSU Bank | +0.41 | +0.41 | 0.00 | MATCH |
| Media | +0.00 | +0.00 | 0.00 | MATCH |

Additional validation against **average constituent-stock returns** shows Intel is intentionally measuring something different for direct sectors:

| Sector | Index 5D% | Avg constituent 5D% |
|---|---:|---:|
| Bank | -0.80 | -1.16 |
| IT | +1.17 | +1.22 |
| Metal | -1.99 | +2.42 |
| Pharma | +0.58 | +0.73 |
| Auto | +0.89 | +1.19 |
| Energy | +0.09 | -1.29 |
| FMCG | -1.14 | -1.20 |
| Realty | -2.12 | -0.37 |
| PSU Bank | -0.83 | +1.96 |
| Media | +2.50 | -1.73 |

Conclusion: Intel’s direct sectors are **index-based**, not stock-average based.

# 3. Sector-to-NSE Mapping

`sector_engine.py` uses `sector_rotation.SECTOR_INDICES` / `SECTOR_STOCKS` / `SECTOR_BASKETS` as its true Intel mapping source, not `config.SECTOR_MAP`.

| Sector | Class | Reference | Constituents |
|---|---|---|---|
| Defence | INTERNAL | basket/fallback | HAL, BEL, BEML, MTAR, GRSE, PARAS, APOLLO, COCHINSHIP, MAZDOCK, BDL |
| Railways | INTERNAL | basket/fallback | IRFC, RVNL, TITAGARH, TEXRAIL, IRCTC, IRCON, RITES, RAILTEL |
| IT | DIRECT | `^CNXIT` | TCS, INFY, WIPRO, HCLTECH, TECHM, LTIM, MPHASIS, COFORGE, PERSISTENT, KPITTECH |
| Auto | DIRECT | `^CNXAUTO` | MARUTI, TVSMOTOR, BAJAJ-AUTO, HEROMOTOCO, M&M, EICHERMOT, ASHOKLEY, BALKRISIND |
| Bank | DIRECT | `^NSEBANK` | HDFCBANK, ICICIBANK, KOTAKBANK, SBIN, AXISBANK, INDUSINDBK, FEDERALBNK, AUBANK |
| Financial Services | DIRECT *(problematic feed)* | `^CNXFIN` | BAJFINANCE, BAJAJFINSV, CHOLAFIN, SHRIRAMFIN, LICHSGFIN, MUTHOOTFIN, JIOFIN, SBICARD |
| Pharma | DIRECT | `^CNXPHARMA` | SUNPHARMA, DRREDDY, CIPLA, DIVISLAB, BIOCON, ALKEM, TORNTPHARM, AUROPHARMA |
| Healthcare | DERIVED | basket/fallback | MAXHEALTH, APOLLOHOSP, FORTIS, ASTERDM, NH, KIMS, MEDANTA |
| Metal | DIRECT | `^CNXMETAL` | TATASTEEL, JSWSTEEL, HINDALCO, VEDL, SAIL, HINDCOPPER, NATIONALUM, APLAPOLLO |
| FMCG | DIRECT | `^CNXFMCG` | HINDUNILVR, ITC, NESTLEIND, BRITANNIA, DABUR, MARICO, COLPAL, GODREJCP |
| Realty | DIRECT | `^CNXREALTY` | DLF, GODREJPROP, OBEROIRLTY, PRESTIGE, BRIGADE, PHOENIXLTD, MAHLIFE |
| Capital Goods | DERIVED | basket/fallback | ABB, SIEMENS, BHEL, CUMMINSIND, THERMAX, KEC, VOLTAS, HAVELLS |
| PSU Bank | DIRECT | `^CNXPSUBANK` | SBIN, BANKBARODA, PNB, CANBK, UNIONBANK, INDIANB, MAHABANK |
| Energy | DIRECT | `^CNXENERGY` | RELIANCE, ONGC, NTPC, POWERGRID, ADANIGREEN, TATAPOWER, CESC |
| Oil & Gas | DERIVED | basket/fallback | RELIANCE, ONGC, IOC, BPCL, HINDPETRO, GAIL, OIL |
| Infrastructure | DIRECT | `^CNXINFRA` | LT, KEC, NBCC, KNRCON, IRB, PNCINFRA, ASHOKA |
| Media | DIRECT | `^CNXMEDIA` | SUNTV, ZEEL, NETWORK18, PVRINOX, SAREGAMA |
| Consumer Durables | DERIVED | basket/fallback | VOLTAS, WHIRLPOOL, HAVELLS, DIXON, BLUESTARCO, CROMPTON |
| Commodities | DERIVED | basket/fallback | ITC, RELIANCE, TATASTEEL, HINDALCO, ONGC, UPL |
| Services | DIRECT | `^CNXSERVICE` | ADANIPORTS, INDIGO, ETERNAL, IRCTC, EIHOTEL, ECLERX |
| PSE | DIRECT | `^CNXPSE` | ONGC, NTPC, COALINDIA, POWERGRID, BEL, CONCOR |
| CPSE | DERIVED | basket/fallback | ONGC, NTPC, COALINDIA, OIL, NHPC, NBCC |

Mapping validation:
- The 10 requested NSE sector mappings are correct.
- `Financial Services -> ^CNXFIN` is mapped, but the current Yahoo history returned only one bar, so the direct feed is not practically usable at the moment.
- Derived sectors intentionally fall back to equal-weight baskets because Yahoo/NSE history is unavailable or unreliable for the intended direct index.

# 4. Score Calculation

Exact `sector_engine.compute_sector()` formula:

## 4.1 Source fields

- **Sector returns (`return_1d`, `return_5d`, `return_1m`)**  
  Source: `sector_rotation._get_sector_price_context(sector_name, period='120d')`
  - Direct sector: uses `SECTOR_INDICES[sector]` close series
  - Else derived sector: uses equal-weight rebased basket from `SECTOR_BASKETS`
  - Else fallback: uses equal-weight rebased basket from `SECTOR_STOCKS`

- **Breadth / breakout / volume expansion / leaders**  
  Source: `sector_engine._build_stock_leaders(sector_name, frames, nifty_1m_return)`
  - `frames` comes from `market_data.get_ohlcv_bulk(symbols, days=90, interval='1d')`, then `get_candles(symbol, '1d', 90)` per miss

- **Nifty relative return for stock RS**  
  Source: `sector_rotation._get_nifty_returns()`

## 4.2 Exact formulas

### Returns

`_series_return(series, lookback) = (last / base - 1) * 100`, where `base = series.iloc[-lookback-1]`

### Return score

```python
return_score =
    clip(50 + return_1d * 10, 0, 100) * 0.20 +
    clip(50 + return_5d *  5, 0, 100) * 0.30 +
    clip(50 + return_1m *  3, 0, 100) * 0.50
```

### Breadth

- For each valid constituent:
  - `ema20 = EMA(close, 20)`
  - `above_ema20 = last_close >= ema20`
- `breadth_pct = (breadth_hits / total_valid) * 100`

### Coverage

- `coverage_pct = downloaded_symbols / total_symbols * 100`
- `coverage_ok = coverage_ratio >= 0.90`
- `unreliable = coverage_ratio < 0.50`
- UI flag:
  - `>= 90%` → `✅`
  - `>= 70%` → `⚠ Low Confidence`
  - `< 70%` → `❌ Unreliable`

### Volume expansion

For each valid constituent:

```python
avg_5 = mean(last 5 volumes)
avg_20 = mean(last 20 volumes)
vol_ratio = avg_5 / avg_20
```

Sector field:

```python
vol_expansion = mean(vol_ratio across valid constituents)
vol_score = clip((vol_expansion - 0.5) * 100, 0, 100)
```

### Breakout

- `high_52w = max(last 252 closes)`
- `near_52w_high = last_close >= high_52w * 0.95`
- `breakout_pct = breakout_hits / total_valid * 100`

### Trend proxy

`_trend_proxy_score(close)`:
- take last 20 closes
- compute slope of linear fit
- divide by 20-bar standard deviation
- map to `clip(50 + proxy * 100, 0, 100)`

### Final sector score

```python
score =
    return_score * 0.40 +
    breadth_pct  * 0.30 +
    vol_score    * 0.15 +
    breakout_pct * 0.10 +
    trend_score  * 0.05
```

Stored breakdown:

- `momentum`: `return_score * 0.40`
- `breadth`: `breadth_pct * 0.30`
- `vol`: `vol_score * 0.15`
- `breakout`: `breakout_pct * 0.10`
- `trend`: `trend_score * 0.05`

### Ranking

- Reliable sectors (`score is not None`) sorted by `(score, return_score)` descending
- Unreliable sectors appended alphabetically with no rank

# 5. Breadth Validation

Headline source:
- UI: `tab_market_intel._render_market_pulse()`
- Data: `_load_breadth()` → `breadth.get_breadth_data()`

Universe:
- `breadth.SECTOR_INDICES`
- Expected sectors: **IT, Bank, FMCG, Pharma, Metal, Auto, Realty, Energy** (8 total)

Positive definition:
- In `_analyse_sectors()`: `positive = sum(1 for v in sector_returns.values() if v > 0)`
- So “positive” means **5-day return > 0.00%**

Current live calculation observed:
- Returned sectors: `IT +0.34`, `Bank -1.38`, `Pharma +0.33`
- Missing from current breadth result: `FMCG, Metal, Auto, Realty, Energy`
- `positive_sectors = 2`
- `total_sectors = 3`
- `vix = 11.855` → VIX score = `90`

Exact formula:

```python
breadth_ratio = positive_sectors / total_sectors
score = int(breadth_ratio * 60 + vix_score * 0.4)
```

Manual recomputation:

```text
breadth_ratio = 2 / 3 = 0.6667
score = int(0.6667 * 60 + 90 * 0.4)
      = int(40.0 + 36.0)
      = 76
label = STRONG
```

Validation result:
- **Displayed 76 STRONG is mathematically correct**
- **But it is based on a reduced 3-sector universe, not the intended 8-sector universe**
- Therefore the number is correct per code, but **not robust per intent**

# 6. Leadership Validation

Current top 5 sectors from `sector_engine.compute_all_sectors(max_workers=1)`:

| Rank | Sector | Score | 1D | 5D | 1M | Breadth | Coverage | Verified leaders |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 1 | IT | 70.9 | +0.61 | +1.17 | +9.68 | 100.0% | 90.0% | HCLTECH, COFORGE, TCS, KPITTECH, TECHM |
| 2 | Defence | 70.3 | +0.27 | +4.68 | +4.35 | 77.8% | 90.0% | HAL, MAZDOCK, COCHINSHIP, PARAS |
| 3 | Auto | 69.7 | +1.24 | +0.89 | +1.40 | 100.0% | 100.0% | HEROMOTOCO, TVSMOTOR, BALKRISIND, BAJAJ-AUTO, EICHERMOT |
| 4 | Metal | 58.0 | -0.47 | -1.99 | -4.41 | 87.5% | 100.0% | APLAPOLLO, NATIONALUM, HINDALCO, HINDCOPPER, JSWSTEEL |
| 5 | Financial Services | 57.2 | +0.00 | +0.00 | +0.00 | 75.0% | 100.0% | SHRIRAMFIN, SBICARD, BAJFINANCE, CHOLAFIN, BAJAJFINSV |

Leader rule (`sector_engine._build_stock_leaders`):
- Sort by `(rs_score, momentum_score, vol_ratio)` descending
- `Leader` if:
  - `rs_score > 60`
  - `momentum_score > 55`
  - `above_ema20`
- `Emerging` if not leader and:
  - `rs_score > 50`
  - `momentum_score > 50`
  - `vol_ratio > 1.2`

Observation:
- IT / Defence / Auto leadership is internally consistent with constituent checks.
- Financial Services ranks top-5 despite **0.00 / 0.00 / 0.00 index returns**, because breadth/volume/constituent leader metrics still contribute to score.

# 7. Regime Validation

Intel regime path:
- UI source: `_load_market_decision()` in `tab_market_intel.py`
- Data source: `decision_engine.get_market_decision()`
- Actual classifier: `decision_engine._nifty_regime_inline()`
- `regime.py` contains a parallel classifier, but the Intel pulse uses `decision_engine`, not `regime.py`

Inputs:
- `market_data.get_candles('^NSEI', interval='1d', days=320)` → Yahoo fallback if Angel unavailable
- Signals:
  1. price vs EMA200
  2. price / EMA21 / EMA50 alignment
  3. RSI(14)
  4. 52-week range position
- VIX **does not set the regime label**; it only modifies capital deployment after regime is chosen

Current manual validation from Yahoo Nifty data:

| Signal | Current value | Score |
|---|---|---:|
| EMA200 distance | Nifty `+0.1%` vs EMA200 | +1 |
| EMA21/EMA50 alignment | `Price > EMA21 > EMA50` | +2 |
| RSI | `64.6` | +1 |
| 52W range position | `54%` of range | 0 |
| **Total** |  | **4** |

Thresholds:
- `>= 3` → `BULL`
- `<= -1` → `BEAR`
- else → `SIDEWAYS`

Validated result:
- `decision_engine.get_market_decision()` returned **BULL**, `regime_score = 4`
- `regime.detect_regime()` independently returned **BULL**, `score = 4`

Conclusion:
- **Current displayed regime is correct**

# 8. Timestamp/Freshness Validation

## Cache layers

### `market_data.py`
- `ohlcv_cache.py` disk cache key: `(days, interval, IST_date)`
- Validity: **same IST calendar day**
- Effect: zero network requests for same `(days, interval)` symbols once cached that day

### `sector_engine.py`
- in-memory + disk cache file: `sector_cache.json`
- TTL: `_CACHE_TTL = 1200` seconds (20 min)
- stale/empty calls trigger **background refresh**

### `sector_rotation.py`
- in-memory cache TTL: `_CACHE_TTL = 600` seconds (10 min)
- rotation history persisted to `sector_rotation_history.json`

### `tab_market_intel.py` Streamlit cache
- sector leaders: 300s
- PEAD: 1800s
- re-entry: 600s
- breadth: 300s
- market decision: 300s

## LIVE vs STALE display

- Sector grid: if cached data exists and refresh is running, caption says  
  `Showing cached sector data — fresh data computing in background`
- Pulse card: shows `≤5 min · HH:MM IST`, but this timestamp is **render time**, not fetch time

## Staleness risks

1. **After market close**
   - No explicit `LIVE` label exists for sectors
   - Pulse still shows `≤5 min` based on render time, which can overstate freshness

2. **During market hours (more important)**
   - `ohlcv_cache.py` keeps daily OHLCV for the full IST day
   - If daily candles are fetched intraday, the cached current-day bar can remain partial until midnight IST
   - Breadth / volume-expansion / return calculations may therefore reuse **partial daily bars**

3. **On Yahoo failure**
   - `market_data.get_ohlcv_bulk()` serves stale/partial cache if available, else returns `{}`
   - `sector_engine` degrades by coverage:
     - `<50%` coverage → sector marked unreliable
   - `breadth.py` does **not** enforce minimum coverage; it simply computes with whatever sectors remain

Validation:
- Sector cache is partially stale-safe
- Breadth cache is **not** coverage-safe
- Pulse freshness text is **not timestamp-safe**

# 9. Performance

Intel render path fans out into four independent loaders:

1. `sector_engine.get_cached_results()`
2. `sector_rotation.get_rotation_flow()` / `get_money_flow_summary()`
3. `breadth.get_breadth_data()`
4. `decision_engine.get_market_decision()`

Cold-path minimum request estimate from code structure:

| Component | Minimum request attempts |
|---|---:|
| `sector_engine` refresh | 45 |
| `sector_rotation` refresh | 42 |
| `breadth` | 2 |
| `decision_engine` | 2 |
| **Total** | **91** |

Why so high:
- `sector_engine` and `sector_rotation` each build their own sector universe independently
- They do **not** share the same direct-index fetches
- Their constituent OHLCV caches are also split by different day ranges (`90d` vs `380d`)

Duplicate work found:
- sector constituent downloads duplicated across `sector_engine` and `sector_rotation`
- direct sector index downloads duplicated across both modules
- VIX fetched separately by `breadth.py` and `decision_engine.py`
- Nifty fetched for regime and again for sector RS context

Positive note:
- Once caches are warm, the tab is much cheaper
- But cold-start / TTL-expiry cost is still high

# 10. Safety Confirmation

Confirmed by source inspection and tests:
- No `paper_engine.open_position()` calls from Intel modules
- No `vivek_paper_runner` calls from Intel modules
- No `swing_paper_trading.db` writes
- No `phase9.db` writes
- No SQLite write logic in Intel modules

Nuance:
- Intel **can** call Angel One **market-data** APIs through `market_data.py` when credentials are configured
- This is read-only data access, not order execution
- So:
  - **No trade execution broker calls found**
  - **Read-only broker data calls are possible**

Also note:
- Intel writes non-DB artifacts:
  - `sector_cache.json`
  - `sector_rotation_history.json`

# 11. Bugs Found

1. **Breadth universe collapse**
   - `breadth.py` expects 8 sectors
   - Current live run produced only 3 sectors
   - Breadth score still computed and displayed as if valid

2. **Financial Services direct feed issue**
   - `^CNXFIN` currently yielded one data point in validation
   - Intel therefore computed `0.00% / 0.00% / 0.00%` returns for that sector

3. **Freshness text uses render time**
   - `tab_market_intel.py` pulse card shows `≤5 min · HH:MM IST`
   - That is not an actual market-data fetch timestamp

4. **Full-day daily OHLCV cache**
   - `ohlcv_cache.py` treats same-day daily data as valid all day
   - Intraday partial bars can therefore persist as “fresh” inputs

5. **Process-wide socket side effect**
   - `sector_rotation._refresh_cache()` calls `socket.setdefaulttimeout(15)`
   - This is process-wide and can affect unrelated network operations

6. **Cold-path duplication**
   - `sector_engine` and `sector_rotation` recompute overlapping data sets independently

# 12. Recommendations

Audit-only recommendations; no strategy/scoring logic changes made.

1. Add a **minimum breadth coverage gate** (for example, require all 8 sectors or clearly label partial breadth).
2. Replace or fall back from `^CNXFIN` when only one bar is returned.
3. Store and render **actual fetch timestamps**, not render timestamps.
4. Invalidate same-day OHLCV cache more frequently during market hours, or exclude the still-forming current-day bar.
5. Remove `socket.setdefaulttimeout(15)` from Intel refresh code.
6. Consolidate sector data fetches so `sector_engine` and `sector_rotation` share one underlying snapshot.
7. Expose coverage on the pulse card for breadth/regime, not only in the sector table.

# 13. Test Results

Commands run:

```bash
python3 -m pytest tests/test_intel_validation.py -v
python3 -m pytest tests/ -q
```

Results:

| Metric | Value |
|---|---:|
| Previous count (provided / observed baseline) | 268 |
| New collected count | 295 |
| Added Intel validation tests | 10 |
| Final passed | 295 |
| Final failed | 0 |
| Regressions introduced | 0 |

Notes:
- `tests/test_intel_validation.py` passed **10/10**
- Full suite passed **295/295**
