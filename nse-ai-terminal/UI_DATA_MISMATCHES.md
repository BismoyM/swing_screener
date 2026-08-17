# UI Data Mismatches

Every mismatch found in this pass, with root cause, classification, and verification.
Classification key: A=frontend mapping, B=API contract, E=demo leakage, F=formatting, G=timezone, H=state, I=UI display, C=backend (reported, not silently patched).

---
### M-01 · Portfolio · Command Center hero
- **Backend value:** Deployed ₹289,831 · Cash ₹10,169 · 4/5 positions · 8 holdings · Heat HOT · Total Return +₹13,228 (88.9% WR, 9 trades) · Avg R 1.87 · Today MTM −₹2,526.
- **UI value (before):** Read removed keys `current_value / invested / unrealized_pnl / return_pct / drawdown_pct` → rendered `—`/`NaN`; page effectively broken. This was the "most mismatching" tab the user reported.
- **Root cause:** `_portfolio_from` totals were reshaped to mirror the platform hero; frontend still bound the old keys.
- **Classification:** A (frontend mapping). **Severity:** Critical. **Fixed:** Yes.
- **Verification:** `/api/portfolio` totals curl + headless screenshot — all 7 hero cells match `dashboard.py` tab_portfolio exactly.

### M-02 · Portfolio · holdings prices not shown ("doesn't show all data price stuffs")
- **Backend:** holdings carry `entry / current / current_value / pnl / pnl_pct / days_held / qty / sector`.
- **UI (before):** hero broken → whole page failed to populate the table.
- **Root cause:** same as M-01 (hero crash starved the render).
- **Classification:** A. **Severity:** High. **Fixed:** Yes (table now shows Entry/LTP/Value/P&L/P&L%/Days for JLHL, MANCREDIT, FSL, APOLLO).

### M-03 · Portfolio · Sector Allocation pie renders as a sliver
- **Root cause:** Recharts `Pie` captured mid-animation (also affected headless).
- **Classification:** I (UI display). **Severity:** Low. **Fixed:** `isAnimationActive={false}`. Verified: donut renders (Hospital 32.6 / Diversified 24.6 / Logistics 22 / Defence 20.8).

### M-04 · Stock Workspace · chart tooltip shows "close" twice
- **Backend:** candles = `{date, open, high, low, close, volume}`.
- **UI (before):** an `<Area dataKey="close">` **and** a redundant invisible `<Line dataKey="close">` → tooltip listed close twice; Open never shown. (User: "should use open and close".)
- **Root cause:** duplicate close series + default tooltip formatter.
- **Classification:** I. **Severity:** Medium. **Fixed:** removed duplicate Line; added custom `OHLCTooltip` (Open/High/Low/Close/Volume).

### M-05 · Top bar · "FRESH · 12s" + "Market Open" on a weekend
- **Backend:** session `{status:WEEKEND, is_live:false, data_age_str:"1d 20h"}`.
- **UI (before):** `<FreshnessPill seconds={12}/>` hardcoded; status only OPEN/CLOSED. (User: "FRESH · 12s Market Open 11:50:17 IST this is wrong too".)
- **Root cause:** hardcoded freshness + missing status mapping.
- **Classification:** G/I (timezone/display). **Severity:** High. **Fixed:** FreshnessPill now shows `EOD · 1d 20h` (or `LIVE` when `is_live`); TopBar maps OPEN/PRE_OPEN/AFTER_HOURS/WEEKEND/HOLIDAY/CLOSED. Verified: shows `EOD · 1D 20H` + `WEEKEND`.

### M-06 · Paper Trading · kill-switch "not working"
- **Backend:** `GET /killswitch` + `POST /killswitch/toggle` exist; toggle persists local override, never mutates platform.
- **UI (before):** static, non-clickable badge; also semantically inverted (green when "Active"). Endpoints not in the API client.
- **Root cause:** missing client methods + no mutation wired.
- **Classification:** A/I. **Severity:** High. **Fixed:** added `killswitch`/`killswitchToggle` to api.js; badge is now a functional toggle button (`KILL-SWITCH OFF` green / `ENGAGED` red). Verified: engage→release round-trip via curl, `platform_active` stays false.

### M-07 · Paper Trading · "vs Nifty" shows a number from a null benchmark
- **Backend:** `benchmark_return_pct: null`.
- **UI (before):** `return_pct - benchmark_return_pct` coerced null→0 → displayed a misleading alpha.
- **Root cause:** no null guard.
- **Classification:** I. **Severity:** Medium. **Fixed:** shows `—` when benchmark is unavailable (honest).

### M-08 · AI Research · templated/invented research ("I don't understand this")
- **Backend (before):** `get_ai_research` returned a seeded-RNG generic "Make-in-India capex" thesis for **any** symbol, under a "LIVE" watermark → integrity violation.
- **Fix (backend, prior pass):** wired real `swing_screener/data/research_profiles/*.json` (concall evidence + citations + ts_score + ready_for_conviction). Non-researched symbols now return `available:false` instead of inventing.
- **UI (this pass):** default symbol was `ADANIENT` (not researched) → NaN score ring; no citations; no empty state.
- **Root cause:** frontend didn't consume the real shape (`source/source_page/confidence/ready_for_conviction/coverage/available`).
- **Classification:** E (demo leakage) + A. **Severity:** Critical. **Fixed:** default `THYROCARE`; researched-symbol picker; honest `available:false` empty state; per-verdict source + confidence; READY·V2 badge; YES/UNKNOWN counts; evidence coverage + generated-at.
- **Verification:** THYROCARE → 100/100, 5/5 YES, real BSE concall citations; ADANIENT → honest "No research profile" state.

### M-09 · Overview · "Good morning" shown at 12:36 PM IST
- **Classification:** G (timezone). **Severity:** Low. **Fixed:** greeting derived from IST hour (morning/afternoon/evening).

### M-10 · System Health · fully fabricated demo (fake latencies, "all green")
- **Backend (before):** `/system-health` served hardcoded demo — fake per-service `latency_ms`, invented "News/Sentiment partial outage", and "Paper Engine · Kill-switch active" (wrong) — under the global LIVE watermark. A demo-as-live integrity failure.
- **Root cause:** endpoint never wired to a real health source; frontend rendered a fabricated `latency_ms` column.
- **Classification:** E (demo leakage) + I. **Severity:** High. **Fixed:** wired `live_bridge.get_system_health` → `daily_health.get_health_report()` (offline-safe: snapshot/cron/paper/db/disk/replay/holiday/automation). Frontend reshaped to show real overall status + PASS/WARN/FAIL tallies + snapshot age; the fabricated latency column was removed. Demo fallback rebuilt to the same honest shape and tagged `source:"demo"`.
- **Verification:** `/system-health` `source:live`, "9 checks: 6 PASS, 3 WARN, 0 FAIL"; screenshot shows real details (592 symbols, 7 cron jobs, 602.82 MB DB, 277 GB disk, 7d replay 56.7% win, Weekend).

---
## Reported backend/data items (NOT silently patched — Classification C)
- **C-01 · Market breadth** (advances/declines/new-highs) is snapshot-derived; provenance not yet asserted end-to-end. **Action:** confirm against platform breadth source (follow-up).
- **C-03 · Alerts timestamps** are generated "now" while alert **content** is real (derived from screener top setups). Acceptable, but noted.

## Resolved (previously classification C)
### M-11 · Paper Trading · missing sub-tabs ("has subtabs but here nothing")
- **Before:** new Paper screen was a single flat view; the platform's 6 sub-tabs (Overview/Positions/Signals/Analytics/Risk & Learning/Rotation) and their data (monthly returns, sector/setup performance, exit breakdown, risk gauges, rotation advisor, closed trades) were absent.
- **Classification:** I (missing UI data). **Severity:** High. **Fixed:** collector `_paperextra()` pulls the real offline-safe analytics + rotation advisor; `_paper_from` surfaces them; `PaperTrading.jsx` rebuilt with all six sub-tabs. Verified per-subtab against platform values.

### M-12 (was C-02) · Paper "Signal Feed" served demo rows
- **Before:** `/paper-trading/signals` returned `demo_data.get_paper_signals()` — fabricated PAYTM/SBILIFE/TITAN rows with fake "12m ago" timestamps, shown under the LIVE watermark.
- **Classification:** E (demo leakage). **Severity:** Med-High. **Fixed:** collector `_papersignals()` reads the real `signals` table (read-only); `/paper-trading/signals` live-first; feed now shows real symbols (JSWDULUX/INNOVACAP/…), real scores, real skip reasons ("Score 83 < min 95 (BEAR mode)") and truthful timestamps. Demo retained only as fallback.

### M-13 · Portfolio · "8 holdings" header but only 4 rows shown
- **Before:** the Portfolio omitted the platform's **Long-term Holdings** section (8 broker `HOLDINGS_META` entries); only the 4 open swing positions were rendered, so the header count and the table disagreed.
- **Backend value:** 8 holdings, invested ₹190,362.75 / value ₹199,841.22 / P&L +₹9,478.47 (+4.98%). **UI value (before):** 4 rows. **Expected:** both sections.
- **Classification:** I (missing UI data). **Severity:** High. **Fixed:** `_ltholdings()` + `long_term_holdings`/`lt_totals`; Portfolio.jsx adds a Long-term Holdings table and renames the swing panel to "Open Positions". **Verification:** 8 real holdings render with correct totals (screenshot).

### M-14 (was C-03 leak) · Home · fabricated "OUR EDGE" contradicting the real "0" badge
- **Before:** badge honestly showed "0 OUR EDGE" but the Top-Opportunity sublabel read "Score 100 · **OUR EDGE**" and the AI Morning Brief said "…68 setups, **13 of them OUR EDGE**" — both baked in `demo_data.get_home()`.
- **Backend value:** real phase-9 crossup count = **0**. **UI value (before):** "OUR EDGE" / "13 OUR EDGE". **Expected:** 0 / real setup label.
- **Classification:** E (demo leakage) + I. **Severity:** High. **Fixed:** `_home_from` rebuilds `top_opportunity` (real signal only if the symbol is in `our_symbols`) and `ai_morning_brief` factually; `_ouredge()` returns `our_symbols`. **Verification:** `/home` → signal "MOMENTUM", brief "…0 of them OUR EDGE crossups"; badge/sublabel/brief now agree (screenshot).

### M-15 · Alerts · entire screen was fabricated demo (incl. "13 Our Edge"); wrong concept
- **Before:** `/alerts` = pure `demo_data.get_alerts()` advisory cards (ENTRY/RISK/EXIT) including "Morning scan finished — 594 symbols scanned, 68 setups, **13 Our Edge**". The real platform tab is **Volume Spike Alerts** (`tab_alerts.py` reading `intraday_log`), a different concept entirely — so 100% of the Alerts screen was demo-as-live.
- **Backend value:** 338 real volume-spike alerts (Critical 78 / High 71 / Medium 189) from `intraday_log_2026-08-14.json`. **UI value (before):** 7 fabricated advisory cards. **Expected:** the 338 real alerts.
- **Classification:** E (demo leakage) + I. **Severity:** Critical. **Fixed:** live `_alerts()` reproduces `tab_alerts.py` age/score/lifetime maths; route `_live_or`; Alerts.jsx rebuilt as a Volume-Spike table + KPI strip; demo rewritten to the same schema (no "Our Edge") and labelled DEMO DATA. **Verification:** `/alerts` `source:live`, KPIs identical to the raw log's tier counts; no "13 Our Edge" anywhere (screenshot).

### M-16 · Screener · missing filter "sub-tabs" + default view differed from platform
- **Before:** the new Screener had only search + sector chips + column sort; the platform's Min Score / Setup / Risk / Min Confidence / Min Volume / IPO Age / Pattern filters and the "SHOWING x/y · avg" bar had no equivalent, and the default showed all 68 vs the platform's Min-Score-50 default (65).
- **Classification:** I (missing UI data) + F. **Severity:** Med-High. **Fixed:** screener rows carry `vol_ratio/ipo_age_days/setup_type/candlestick_patterns/patterns`; meta carries `setup_types/all_sectors`; Screener.jsx rebuilt with all 10 controls (defaults matching the platform) + reactive summary bar, using the exact dashboard.py filter maths/pattern maps.
- **Verification — parity harness:** 24 filter combinations (Streamlit logic on raw finder opps vs React logic on API rows) → **0 mismatches**; default view **65/68** matches; 250 core-field comparisons across top 25 symbols → **0 mismatches**.
- **Fresh re-verification (this session, live):** the harness was re-run end-to-end (reference = `get_top_opportunities_from_snapshot()` in the swing_screener venv vs live `/api/screener`). Result: symbol-set **0** mismatch, **25** filter combos **0** mismatch (identical filtered lists AND ordering), **1020** field comparisons (15 fields × 68 symbols) **0** mismatch, default **65/68**. **PASS ✅**
  - Sub-finding fixed during re-verification: the adapter's `_clean_name()` stripped the `" Limited"` suffix (and title-cased ALL-CAPS names), so all 68 company-name labels diverged from the platform (which renders `opp["company_name"]` verbatim, incl. genuine ALL-CAPS like "BOROSIL RENEWABLES LIMITED"). Fixed by making `_screener_from` emit the raw `company_name` (no cleaning) for the screener only; `_clean_name` left unchanged for the other screens. Classification A/I, low severity. Re-run → 0 name mismatches.

### M-17 · Portfolio / Market / Stock · prices were the EOD snapshot, not live
- **Before:** only the Screener (and Paper) showed live LTP. **Portfolio holdings** valued at the snapshot close (e.g. BSE ₹3,527 snap vs ₹3,330 live, −5.6% — mis-stating every open + long-term P&L); **Market index cards** baked (Nifty 24366, **BankNifty 53180 vs 57563 live**, VIX 11.31); **Stock Workspace** price = snapshot close, so the same symbol could differ from the Screener.
- **Root cause:** the live-price overlay was wired only into `get_screener`; the price precompute fetched **only opportunity symbols** (so held names were never priced), and Portfolio/Market/Stock consumed snapshot/baked values by design (see the `_ltholdings()` "no network" note).
- **Classification:** I (stale data shown as current) + D. **Severity:** High (financial values). **Fixed:** see UI_FIXES_APPLIED §Fix 15 — the precompute now also prices portfolio holdings and fetches live Nifty/VIX/BankNifty; `_portfolio_from` overlays live LTP and recomputes all derived P&L/totals; new `_overlay_stock_price` + `_overlay_market_indices` make Stock and Market live. Adapter-only, no business-logic or `swing_screener` change; snapshot stays the labelled fallback.
- **Verification (market OPEN, this session):** Market `indices_live:true` (Nifty/BankNifty/VIX all `live:true`); Portfolio `prices_live:true`, `mtm_source:live`, **open 5/5 + long-term 8/8 live**; Stock ASTRAL `price_live:true` and **cross-screen-identical to the Screener** (1537.4 == 1537.4). **PASS ✅**

## Reported backend/data items (NOT silently patched — Classification C)
- **C-04 · Market regime** — the snapshot stores per-row `market_regime='BULL'` (morning scan), but the platform's Home directive computes regime **live** via `decision_engine._nifty_regime_inline()` (network Nifty fetch) — not offline-reproducible. The terminal shows the baked `SIDEWAYS/58` regime baseline (labelled `morning_snapshot`). **Not silently changed** — it is a genuine live-vs-EOD freshness limitation to report, not a UI bug.
- **C-05 · Alerts freshness** — the latest available `intraday_log` is `2026-08-14` (same date as the rest of the terminal's snapshot); on a weekend the live Streamlit Alerts tab (which keys off `date.today()`) would show empty. The terminal shows the last real log, honestly dated ("Log 2026-08-14", "2d Xh" ages, EXPIRED state) — consistent with every other screen's EOD-snapshot basis. Real data, staleness surfaced, not hidden.
