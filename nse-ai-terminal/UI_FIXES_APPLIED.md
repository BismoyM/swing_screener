# UI Fixes Applied

All fixes are on `ui/premium-redesign`. Frontend/mapping/format/timezone/demo issues fixed automatically; backend-value issues were reported (see UI_DATA_MISMATCHES.md §C), not silently patched.

---
### Fix 1 — Portfolio hero rebound to real totals (M-01, M-02)
- **File:** `frontend/src/pages/Portfolio.jsx`
- **Change:** replaced the removed keys (`current_value/invested/unrealized_pnl/return_pct/drawdown_pct`) with the platform Command Center cells: Today MTM, Total Return (+win rate/trades), Avg R, Deployed (% of ₹3,00,000), Cash (% free), Positions (n/max + holdings), Heat. Added `sub` support to the `Metric` component. Whole-rupee cells use `en-IN` grouping (`₹2,89,831`) to match the platform, not compact.
- **Why safe:** display-only remap to backend keys that mirror `dashboard.py` tab_portfolio; no business logic.
- **Test:** `curl /api/portfolio` totals + headless screenshot — 7/7 cells match.

### Fix 2 — Portfolio pie animation (M-03)
- **File:** `frontend/src/pages/Portfolio.jsx`
- **Change:** `isAnimationActive={false}` on the sector `Pie`.
- **Why safe:** rendering-only.

### Fix 3 — Stock Workspace OHLC tooltip (M-04)
- **File:** `frontend/src/pages/StockWorkspace.jsx`
- **Change:** removed the duplicate invisible `<Line dataKey="close">`; removed the unused `Line` import; added a custom `OHLCTooltip` rendering Open/High/Low/Close/Volume from the candle datum.
- **Why safe:** presentation-only; candle values unchanged.

### Fix 4 — Freshness pill + market status (M-05)
- **Files:** `frontend/src/components/FreshnessPill.jsx`, `frontend/src/components/TopBar.jsx`
- **Change:** FreshnessPill now takes `{isLive, ageStr}` → `LIVE` (green) when the market is live, else `EOD · <age>` (amber). TopBar maps `market_status` → OPEN/PRE_OPEN/AFTER_HOURS/WEEKEND/HOLIDAY/CLOSED with correct dot colour and binds `session.is_live` + `market.data_age_str`.
- **Why safe:** reads existing `/market` fields; no value transformation beyond label mapping.

### Fix 5 — Functional kill-switch + null benchmark (M-06, M-07)
- **Files:** `frontend/src/lib/api.js`, `frontend/src/pages/PaperTrading.jsx`
- **Change:** added `endpoints.killswitch` + `endpoints.killswitchToggle`; wired a `useMutation` toggle with query invalidation; badge is now a clickable button with correct semantics (Engaged=red, Off=green). "vs Nifty" shows `—` when `benchmark_return_pct` is null.
- **Why safe:** toggle writes only the terminal-local override; platform KillSwitch is read-only. Verified `platform_active` stays `false` across engage/release.

### Fix 6 — AI Research consumes real profiles (M-08)
- **File:** `frontend/src/pages/AIResearch.jsx`
- **Change:** default symbol `THYROCARE`; researched-symbol picker (10 real profiles); honest `available:false` empty state (no invented verdicts); per-verdict `source` + `confidence`; `ready_for_conviction` (READY·V2) badge; `yes_count/total_checks/unknown_count`; Evidence Coverage panel + `generated_at`; guarded score ring against undefined.
- **Why safe:** display-only; all verdicts/scores/citations come from `/research-agent/analyze`. The UI now refuses to render a thesis for un-researched symbols.

### Fix 7 — Time-based greeting (M-09)
- **File:** `frontend/src/pages/Overview.jsx`
- **Change:** greeting derived from the IST hour.
- **Why safe:** cosmetic/time-correctness only.

### Fix 8 — System Health wired to real daily_health (M-10)
- **Files:** `backend/live_bridge.py`, `backend/server.py`, `backend/demo_data.py`, `frontend/src/pages/SystemHealth.jsx`
- **Change:** collector now runs `daily_health.get_health_report()` (offline-safe checks); `_system_health_from` maps PASS/WARN/FAIL→green/amber/red with real details and check tallies; `/system-health` is live-first; the fabricated `latency_ms` column and hardcoded freshness-seconds were removed; demo fallback rebuilt to the same honest shape tagged `source:"demo"`.
- **Why safe:** read-only health checks (files/DB/cron/disk); no platform writes/network; frontend is display-only.
- **Test:** `curl /system-health` → `source:live`, 6 PASS / 3 WARN / 0 FAIL; screenshot verified.

### Fix 9 — Paper Trading: 6 sub-tabs wired to real analytics (M-11) + real signal feed (M-12 / C-02 resolved)
- **Files:** `backend/live_bridge.py`, `backend/server.py`, `backend/demo_data.py`, `frontend/src/pages/PaperTrading.jsx`
- **Problem:** the new Paper screen was a single flat view (KPIs + equity + open positions). The Streamlit platform's Paper tab has **6 sub-tabs** — Overview, Positions, Signals, Analytics, Risk & Learning, Rotation — most of which the new UI simply did not have ("has subtabs but here nothing"). Separately, the Signal Feed was served entirely from `demo_data.get_paper_signals()` (fabricated PAYTM/SBILIFE rows with fake "12m ago" timestamps) — a demo leak.
- **Change (backend):**
  - collector `_paperextra()` pulls offline-safe deep analytics: `get_monthly_returns / get_sector_performance / get_setup_performance / get_learning_insights / get_exit_reason_stats / get_signal_accuracy` (paper_analytics), `get_portfolio_risk_summary` (paper_risk), `get_recent_exits` (closed trades), and the rotation advisor (`rank_portfolio` + `get_rotation_recommendations` over snapshot opportunities).
  - collector `_papersignals()` reads the **real** `signals` table (read-only SELECT, last 15) with symbol/score/confidence/action/skip_reason/setup_type/created_at.
  - `_paper_from` now surfaces `monthly`, `analytics{sectors,setups,exits_by_reason,signal_acc}`, `risk`, `learning`, `closed_trades[]`, `rotation{ranked,recommendations}`, plus a truthful `price_source` label ("EOD Snapshot · last close" when the market isn't live; Angel One/Yahoo intraday) and `is_live`.
  - `/paper-trading/signals` is now live-first (`live.get_paper_signals`), status derived from the real `action`/`position_id` (BUY+position→EXECUTED, BUY→ENTERED, else SKIPPED); demo kept only as fallback.
- **Change (frontend):** `PaperTrading.jsx` rebuilt with a sub-tab bar (deep-linkable via `?tab=`) and six panes rendering the real fields, honest empty states (e.g. Learning "No insights yet"), a price-source chip answering "is this Angel One?", and a Refresh button; queries refetch every 60s.
- **Why safe:** every added backend call is a read-only DB/snapshot query (no writes, no network); the rotation advisor is the platform's own business logic (frontend only displays it); no scoring/risk/trading logic re-implemented in the UI.
- **Test:** `curl /paper-trading` → real `analytics`/`risk`/`rotation`/`closed_trades`; `curl /paper-trading/signals` → real JSWDULUX/INNOVACAP rows with real skip reasons and 2026-08-14 timestamps (no demo symbols). Screenshots of all 6 sub-tabs verified against the platform values (5 open positions, 9 closed trades, heat COOL, 5 rotation recs). `vite build` clean.

---
## Verification performed
- `vite build` → **success** (2561 modules, no errors).
- Headless screenshots of Portfolio, Stock Workspace, Paper Trading, AI Research (researched + empty), Home, Research Agent, System Health — all render real, consistent values.
- `curl` comparison of `/home /market /portfolio /paper-trading /killswitch /research-agent/analyze /research-agent/profiles /system-health` against `swing_screener` ground truth — match.

---
## Session 2 fixes (Portfolio holdings, OHLC, Home edge, Alerts, Screener sub-tabs)

### Fix 10 — Portfolio: Long-term Holdings section (M-13)
- **Files:** `backend/live_bridge.py` (`_ltholdings`, `_portfolio_from`), `backend/demo_data.py`, `frontend/src/pages/Portfolio.jsx`
- **Problem:** header said "8 holdings" but the table showed only 4 rows. Two distinct concepts were conflated: `positions_open` (4, journal swing trades) vs the broker's 8 long-term `HOLDINGS_META` entries. The platform Portfolio tab has a dedicated **"Long-term Holdings"** section (dashboard.py L3353) the new UI omitted entirely.
- **Change:** collector `_ltholdings()` reads `notify.HOLDINGS_META` + offline snapshot closes + sector/name meta (no network, no holdings_advisor). `_portfolio_from` emits `long_term_holdings[]` + `lt_totals`. Portfolio.jsx renames the swing panel to **Open Positions** and adds a full **Long-term Holdings** table (Symbol/Sector/Qty/Entry/LTP/Invested/Value/P&L/P&L%).
- **Why safe:** read-only reads; current price = latest EOD snapshot close (offline); no business logic re-implemented.
- **Test:** `/portfolio` serves 8 real holdings (RELIANCE, RADICO, BSE, PARAS, ANANTRAJ, AZAD, TITAN, HFCL); invested ₹190,362.75 / value ₹199,841.22 / P&L +₹9,478.47 (+4.98%). Screenshot verified.

### Fix 11 — Stock Workspace: real latest-session OHLC row + score-breakdown bar chart
- **Files:** `backend/live_bridge.py` (`_opps` OHLC enrichment, `_stock_from_opp` `ohlc`), `backend/demo_data.py`, `frontend/src/pages/StockWorkspace.jsx`
- **Problem (a):** the "showing both close" complaint — chart used close-only; user wanted open & close. Only 30 daily closes exist offline (no 30-day OHLC history), but the snapshot has the **latest day's real O/H/L/C**. **(b)** the 5-component score breakdown rendered as an `Area`/line chart that visually dropped the last two points.
- **Change:** `_opps()` attaches `day_open/high/low/close` from `snapshot.get_latest()`; `ohlc` block added to the stock payload; a "LATEST SESSION" O/H/L/C row added to the chart header. Score breakdown switched from `Area` to `Bar`+`Cell`.
- **Why safe:** OHLC is the finder/snapshot's own last-session data; chart-type change only.
- **Test:** OHLC matches platform exactly (WSTCSTPAPR O 609.70 / H 616.45 / L 604.65 / C 611.35); all 5 score bars render (Trend/ADX/RelStr/RSI/Volume = ema25/adx20/rs15/rsi20/vol20). Screenshot verified.

### Fix 12 — Home: remove fabricated "OUR EDGE" leakage (M-14, was C-03)
- **Files:** `backend/live_bridge.py` (`_home_from`, `_ouredge`)
- **Problem:** the badge honestly showed "0 OUR EDGE", but two baked `demo_data.get_home()` strings contradicted it — the Top-Opportunity sublabel read "Score 100 · OUR EDGE" and the AI Morning Brief claimed "…68 setups, **13 of them OUR EDGE**". Fabricated.
- **Change:** `_home_from` now rebuilds `top_opportunity` from the real #1 opp (signal = "OUR_EDGE" **only** if the symbol is genuinely in the real phase-9 crossup set `our_symbols`, else the real setup label) and rebuilds `ai_morning_brief` factually from real opps + real edge count + scan meta. `_ouredge()` extended to return `our_symbols` for precise membership.
- **Why safe:** frontend/adapter only; the real edge count/logic (`vivek_entry_section`) is unchanged and remains the source.
- **Test:** `/home` → `top_opportunity.signal="MOMENTUM"` (real, WSTCSTPAPR not in edge set), brief "…surfaced 68 qualifying setups. **0** of them OUR EDGE crossups…". Badge, sublabel and brief now agree. Screenshot verified.

### Fix 13 — Alerts: fabricated advisory demo → REAL volume-spike alerts (M-15, demo-leak)
- **Files:** `backend/live_bridge.py` (`_alerts`, `_alerts_from`, `_age_label`, `get_alerts`), `backend/server.py`, `backend/demo_data.py`, `frontend/src/lib/api.js`, `frontend/src/pages/Alerts.jsx`
- **Problem:** `/alerts` returned pure `demo_data.get_alerts()` — fabricated advisory cards (ENTRY/RISK/EXIT text) including a **"Morning scan finished — 594 symbols scanned, 68 setups, 13 Our Edge"** system alert. Conceptually wrong: the platform's Alerts tab is **Volume Spike Alerts** (`tab_alerts.py`, reads `intraday_log_YYYY-MM-DD.json`), never advisory text.
- **Change:** collector `_alerts()` loads the latest real `intraday_log` and reproduces `tab_alerts.py`'s exact age/score/lifetime maths (weights volume35/price30/freshness20/liquidity15; NEW≤15m / EXPIRED>90m after 15:20 close). `_alerts_from` sorts like the platform default ("Score ↓" = tier order then score) and emits a KPI strip + honest `log_date`. Route is now `_live_or(live.get_alerts, dd.get_alerts)`; demo rewritten to the same volume-spike schema (no "Our Edge" strings) and clearly labelled **DEMO DATA** in the UI. `Alerts.jsx` rebuilt as a Volume-Spike table (Tier/Symbol/Price/Move/Vol×/Volume/Score/Age/State) with Tier/Lifetime/Sort filters and a Critical/High/Medium/New/Total KPI strip.
- **Why safe:** read-only JSON load; scoring maths mirror the platform (not new business logic); staleness surfaced honestly (data-date badge, "2d Xh" ages, EXPIRED state).
- **Test:** `/alerts` → `source:live`, `log_date 2026-08-14`, 338 alerts, KPIs **Critical 78 / High 71 / Medium 189 / Total 338** — identical to the raw log's tier counts. Screenshot verified. No "13 Our Edge" anywhere.

### Fix 14 — Screener: full filter bar + every "sub-tab" (filter view) at data parity (M-16)
- **Files:** `backend/live_bridge.py` (`_opps` keep-list, `_sectors`, `_screener_from`), `backend/demo_data.py`, `frontend/src/pages/Screener.jsx`
- **Problem:** the platform Screener has a rich filter bar (Min Score, Setup, Sector, Risk, Sort, Search, Min Confidence, Min Volume, IPO Age, Pattern) + a reactive "SHOWING x/y · avg score/RR/conf" bar. The new Screener only had search + sector chips + column sort, so most platform "sub-tabs" (filter views) had no equivalent to compare, and its default view (all 68) differed from the platform default (Min Score **50**).
- **Change:** screener rows now carry `setup_type`, `vol_ratio`, `ipo_age_days`, `candlestick_patterns`, `patterns`; meta carries `setup_types` + `all_sectors` (from `config.SECTOR_MAP`). `Screener.jsx` rebuilt with the exact same 10 controls (defaults Min Score 50, Min Conf 0), the exact filter maths/pattern maps from dashboard.py, and the reactive summary bar. Filtering stays client-side (matches the platform's reactive behaviour).
- **Why safe:** display/mapping only; every filter threshold and pattern map copied verbatim from `dashboard.py`; no scoring/ranking re-implemented (the backend supplies score/RR/conf).
- **Test — parity harness (Streamlit filter logic on raw finder opps vs React filter logic on API rows):** **24 filter combinations → 0 mismatches** (default, Min Score 40/80, each Setup, each Risk, Min Conf 50/80, Vol >2×/>3×, each IPO band, 3 patterns, 2 sectors, R:R & Conf sorts, search, and a 4-filter combo). Default view **65 / 68** matches the platform. Separately, **250 core-field comparisons across top 25 symbols → 0 mismatches** (incl. new vol_ratio/ipo_age/setup_type).

### Fix 15 — Live LTP overlay extended to Portfolio, Market indices & Stock Workspace (M-17)
- **Files:** `backend/live_bridge.py` only (`_PRICES_PRECOMPUTE`, `get_live_prices`, `_portfolio_from`, new `_overlay_stock_price` + `_overlay_market_indices`, `get_stock`, `get_market`).
- **Problem:** only the Screener (and Paper, via the paper engine) showed live prices. **Portfolio holdings** displayed the snapshot EOD close (e.g. BSE ₹3,527 snapshot vs ₹3,330 live — a −5.6% stale gap that mis-stated every P&L), **Market index cards** showed baked baseline values (Nifty 24366, **BankNifty 53180 vs live 57563 — a huge stale gap**, VIX 11.31), and the **Stock Workspace** price was the snapshot close, so the same symbol could differ from the Screener.
- **Change (adapter-only, no business logic):**
  1. The short-TTL price precompute now gathers **portfolio symbols first** (`notify.HOLDINGS_META` + `journal.get_open_trades()`) so every held name is priced even when it is not in today's top-120 opportunities, and additionally fetches **live index quotes** (Nifty via `market_data.get_nifty()` with a yfinance-pct fallback, India VIX and Bank Nifty via the same Yahoo chart endpoint) into an `indices` block.
  2. `_portfolio_from` overlays live LTP onto each **open + long-term holding** (`current`, `snapshot_close`, `live_price`, `price_live`) and recomputes the derived `current_value / pnl / pnl_pct` and all roll-ups (open MTM, sector exposure, risk buckets, LT totals) from the live price; sets `mtm_source` / `price_source` = `live` and top-level `prices_live/count/as_of/source/stale`.
  3. `_overlay_stock_price` sets the Stock Workspace `price` + `change_pct` from the same cache using the **identical convention as the Screener overlay** (so a symbol's price is identical on both screens); `_overlay_market_indices` replaces the Nifty/VIX/BankNifty card values with the live cache values and flags each `live:true`.
- **Why safe:** reuses the existing proven, non-blocking, collector-safe 20s-TTL cache (`market_data.get_ltp_bulk` run in the swing venv — Angel→yfinance fallback, no auth needed); **only the price column and values derived directly from it change** — score/R:R/targets/setup and every business rule stay the scan's own output; no `swing_screener` edit; no frontend change (field names preserved). Snapshot remains the labelled fallback when live is unavailable.
- **Test (market OPEN, 2026-08-17 ~14:26 IST):** Market `indices_live:true` — Nifty 24326.15 / BankNifty 57562.8 / VIX 11.3 all `live:true`; Portfolio `prices_live:true`, `mtm_source:live`, **open holdings 5/5 + long-term 8/8 live**; Screener `prices_live:true` (68); Stock ASTRAL 1537.4 `price_live:true`; **cross-screen ASTRAL screener 1537.4 == stock 1537.4 (MATCH)**. `npm run build` clean.

---
## Verification performed (session 2)
- `vite build` → **success**, clean.
- Backend restarted (NSE_LIVE=1); all 14 endpoints healthy and `source:live` (screener 68, alerts 338).
- Screenshots verified: Home (no OUR EDGE fabrication), Alerts (real volume-spike table), Screener (full filter bar + summary + Vol× column), Portfolio (long-term holdings), Stock Workspace (OHLC row + bar chart).
- Screener parity harness: 24 filter combos + 250 field comparisons → **0 mismatches**.
- `swing_screener` confirmed untouched (only the user's own pre-existing modified/untracked files).
