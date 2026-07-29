# NSE Swing Screener — Copilot Context

Personal swing trading platform for Indian equity market (NSE). ₹3L capital, max 5 positions, 1% risk per trade.

---

## Architecture — Four Tiers (strict downward imports only)

```
Presentation  →  dashboard.py, automate.py, morning_brief.py
Decision      →  decision_engine.py, plan_engine.py, entry_report.py, eod_report.py, weekly_review.py
Analysis      →  opportunity_finder.py, exit_signals.py, holdings_advisor.py, breadth.py, screener.py
Data          →  journal.py, fetch.py, regime.py, technical.py, drawdown.py, ipo.py, learning.py
```

**Rules:**
- `dashboard.py` is presentation-only — never add business logic here
- `morning_brief.py` is a coordinator only — no business logic (ADR-011)
- New feature logic → new focused module, never into the coordinator
- Python 3.9 minimum — no `float | None` union syntax, no `match`/`case`
- All imports inside `@st.cache_data` functions to avoid circular imports at module load

---

## Config Constants (config.py — source of truth)

```python
CAPITAL            = 300_000   # ₹3L total capital
RISK_PER_TRADE_PCT = 1.0       # 1% per trade = ₹3,000 max loss
MAX_POSITIONS      = 5         # max concurrent open positions
MIN_SCORE          = 50        # screener minimum to qualify
ATR_MULTIPLIER     = 1.5       # stop = entry - ATR * 1.5
```

Never hardcode `300_000`, `5`, or `3_000` — always import from `config`.

---

## Module API Reference

### decision_engine.py

```python
get_market_decision(drawdown_stats=None) -> dict
# Keys: regime (BULL/SIDEWAYS/BEAR), nifty_price, vix, regime_score,
#       capital_deploy_pct, deploy_reasons (list[str]), regime_signals (list[dict])

get_capital_allocation(market_decision, drawdown_stats, open_trades, holdings_deployed=0) -> dict
# Keys: cash_available (int), max_capital_to_deploy (int), slots_available (int),
#       max_risk_per_trade (int), open_risk_pct (float), notes (list[str])
# IMPORTANT: always pass holdings_deployed=sum(HOLDINGS_META[m]['allocated'] for m in HOLDINGS_META)
# Without holdings_deployed it only counts journal trades → returns wrong cash figure

get_portfolio_health(holdings, open_trades, drawdown_stats, holdings_deployed=0) -> dict
# Keys: portfolio_heat (COOL/WARM/HOT), diversification_score (int),
#       cash_pct (float), open_risk_pct (float), sector_concentration (str),
#       correlation_warning (str|None)

build_ai_summary(market_decision, holdings, exit_results, capital_alloc, breadth_data) -> str
# Returns 4-6 sentence plain-text executive summary
```

### plan_engine.py

```python
get_todays_plan(market_decision, capital_alloc, open_trades, exit_results,
                opportunities, drawdown_stats, stats, breadth_data) -> dict
# Keys: overall_action (str, may contain HTML entities e.g. '&#9888; Trade Selectively'),
#       avoid_rules (list[str]), regime (str), regime_icon (str), regime_color (str),
#       conf_pct (int), deploy_amt (float), deploy_pct (int), max_trades (int),
#       top_sym (str), top_stars (str), top_score (int), review_needed (bool),
#       cash (int), open_count (int), action_color (str), action_bg (str),
#       nifty_price (float), vix (float), vix_label (str)
# NOTE: no 'focus', 'action_items', 'mode', 'stance' keys — use overall_action + avoid_rules

get_risk_warnings(market_decision, open_trades, opportunities,
                  portfolio_health, breadth_data) -> list[tuple[str, str]]
# Returns list of (severity, message) tuples — e.g. ('MEDIUM', 'Market is SIDEWAYS...')
# NOT list of strings or dicts — always handle with isinstance checks
```

### exit_signals.py

```python
run_exit_signals(verbose=False) -> list[dict]
# Each dict: {'verdict': str, 'trade': {full trade dict}, 'exit_signals': list[str],
#             'watch_signals': list[str], 'price': float|None, 'unrealised_pnl': float|None,
#             'unrealised_pct': float|None, 'days_held': int|None, ...}
# IMPORTANT: symbol is at e['trade']['symbol'], NOT e['symbol']
# verdict values: 'EXIT NOW', 'WATCH', 'HOLD'
```

### entry_report.py

```python
get_entry_confirmation(open_trades=None) -> dict
# Keys: generated_at (str), nifty_now (dict), signal ('GO'|'CAUTIOUS'|'NO_GO'),
#       groups: {'entry_ready': [...], 'wait': [...], 'watch': [...], 'expired': [...]},
#       stats: {'total': int, 'qualified': int, 'ready': int},
#       open_alerts: list[dict]
```

### eod_report.py

```python
get_eod_data() -> dict
# Keys: date (str), nifty (dict), positions (list[dict]), total_mtm (float),
#       top_gainers (list[dict]), top_losers (list[dict]), all_time (get_stats() result)
# positions[i] keys: id, symbol, entry, stop, target_1, shares, close,
#                    mtm_pnl, mtm_pct, pct_to_stop, pct_to_target1,
#                    near_stop (bool), near_target (bool), setup_type
```

### weekly_review.py

```python
get_weekly_stats() -> dict
# Returns get_stats() merged with:
# week_trades (list[dict]), week_pnl (float), week_wins (int), week_losses (int),
# avg_holding_days (float|None), best_trade (dict|None), worst_trade (dict|None),
# biggest_mistake (dict|None), lessons (list[dict]), consecutive_losses (int),
# nifty_benchmark (dict|None), stcg (dict|None), monthly_pnl (dict)
#
# nifty_benchmark keys: week_pct, month_pct, ytd_pct, fy_pct, latest_close
# stcg keys: fy_start, fy_trades, gross_profit, gross_loss, net_stcg, estimated_tax,
#            net_after_tax, tax_rate_pct
# monthly_pnl: {'YYYY-MM': pnl_float, ...}
# week_trades is a LIST — use len(week_trades) for count, not directly as metric
```

### holdings_advisor.py

```python
get_all_holdings_actions(skip_fundamentals=False) -> list[dict]
# Each dict: symbol, action ('ADD'|'HOLD'|'WATCH'|'REDUCE'|'EXIT'), score (int),
#            reason (str), priority ('HIGH'|'MEDIUM'|'LOW'), price (float|None),
#            unrealised_pct (float|None)
```

### breadth.py

```python
get_breadth_data() -> dict
# Keys: breadth_score (float), breadth_label (str), positive_sectors (int),
#       total_sectors (int), sector_returns (dict: {sector_name: pct_float})
```

### drawdown.py

```python
get_drawdown_stats() -> dict
# Keys: drawdown_pct (float), max_drawdown_pct (float|None), alert_level (str),
#       consecutive_losses (int), size_multiplier (float)
# alert_level: 'NORMAL' | 'CAUTION' | 'DANGER' | 'STOP_TRADING'
```

### learning.py

```python
get_todays_lesson() -> dict
# Keys: title (str), body (str), application (str)
# NOT 'lesson', 'text', or 'source' — always use 'body' and 'title'
```

### ipo.py

```python
get_ipo_data() -> dict
# Keys: open_ipos (list[dict]), recent_listings (list[dict]), error (str|None)
# open_ipos[i] keys: name, symbol, open_date, close_date, price_band, gmp, gmp_pct, verdict
# recent_listings[i] keys: name, ipo_price, listing_price, listing_gain, live_price, verdict
```

### health_report.py

```python
get_health_data() -> dict
# Keys: signal ('HEALTHY'|'WARNING'|'CRITICAL'), issues (list[str]),
#       universe (dict), delivery (dict)
```

### journal.py

```python
get_open_trades() -> list[dict]
get_stats() -> dict   # win_rate, total_pnl, avg_r, expectancy_r, setup_breakdown, monthly_pnl, ...
get_all_trades() -> list[dict]
```

### notify.py

```python
HOLDINGS_META = {
    'ANANTRAJ':  {'allocated': 11212, 'shares': 20, 'entry_price': 560.60,  'entry_date': '...'},
    'AZAD':      {'allocated': 4886,  'shares': 2,  'entry_price': 2442.95, 'entry_date': '...'},
    'PARAS':     {'allocated': 12268, 'shares': 10, 'entry_price': 1226.80, 'entry_date': '...'},
    'RADICO':    {'allocated': 44352, 'shares': 11, 'entry_price': 4032.00, 'entry_date': '...'},
    'RELIANCE':  {'allocated': 67296, 'shares': 52, 'entry_price': 1294.15, 'entry_date': '...'},
    'BSE':       {'allocated': 40688, 'shares': 11, 'entry_price': 3698.91, 'entry_date': '...'},
    'HFCL':      {'allocated': 4668,  'shares': 22, 'entry_price': 212.19,  'entry_date': '...'},
    'COALINDIA': {'allocated': 878,   'shares': 2,  'entry_price': 439.17,  'entry_date': '...'},
}
# Total allocated = 186,248 — always pass this as holdings_deployed to decision_engine functions
```

---

## Dashboard (dashboard.py) — Design System

**Streamlit version**: 1.50.0

**CSS tokens:**
```css
--amber: #F59E0B      /* accent */
--base:  #0C0C0C      /* page background */
--surf:  #141414      /* card background */
--bord:  #262626      /* borders */
--mono:  JetBrains Mono   /* data values */
--body:  DM Sans          /* prose */
```

**CSS helper functions** (always use these, never raw st.write):
```python
_section("Title")          # amber section header
_spacer(h=24)              # vertical gap
_badge("text", "kind")     # kind: ok/warn/bad/buy/watch/zone/skip/neutral
_verdict_badge(verdict)    # auto-colors verdict string
_inr(val)                  # formats ₹ — handles None → "—", large → "₹X.XXL"
_pct(val, decimals=1)      # "+X.X%" — handles None → "—"
_age(ts_str)               # "Xm ago" / "Xh Ym ago"
```

**Cached loaders** (all use `@st.cache_data`):
```python
_load_market()      # ttl=600 — returns (market_dict, dd_dict, cap_alloc_dict)
_load_breadth()     # ttl=600 — returns breadth dict
_load_opportunities() # ttl=600 — returns list of opportunity dicts
_load_portfolio()   # ttl=60  — returns list of open_trades
_load_holdings()    # ttl=300 — returns list of holdings_advisor dicts
_load_eod()         # ttl=60  — returns eod_data dict
_load_entry()       # ttl=300 — returns entry_confirmation dict
_load_weekly()      # ttl=3600 — returns weekly_stats dict
_load_home()        # ttl=300 — returns {plan, warnings, ai_summary, lesson,
                    #                   capital_alloc, portfolio_health, holdings, exit_results}
_load_health()      # ttl=300 — returns health_data dict
```

**Plotly charts** — use `use_container_width=True`, NOT `width="stretch"`:
```python
st.plotly_chart(fig, use_container_width=True)   # correct
st.plotly_chart(fig, width="stretch")            # deprecated — triggers warning
```

**DataFrames** — never mix str "—" with numeric in same column (pyarrow crash):
```python
# Wrong — crashes Arrow serialization:
{"Current": r.get("live_price") or "—"}

# Right — None is Arrow-safe:
{"Current": r.get("live_price")}
```

---

## Common Anti-Patterns (bugs that have already been fixed — don't reintroduce)

```python
# 1. Calling .get() on a tuple (get_risk_warnings returns tuples, not dicts)
txt = w.get("message", str(w))   # CRASH if w is tuple
# Fix:
if isinstance(w, str):    txt = w
elif isinstance(w, tuple): txt = w[1] if len(w) > 1 else str(w[0])
else:                     txt = w.get("message", str(w))

# 2. Wrong symbol key in exit_signals result
sym = e.get("symbol", "—")   # always returns "—" — symbol is nested
# Fix:
sym = e.get("symbol") or (e.get("trade") or {}).get("symbol", "—")

# 3. Missing holdings_deployed → wrong cash figure
cap = get_capital_allocation(md, dd, trades)   # returns ₹2.85L (WRONG)
# Fix:
hd = sum(m.get('allocated', 0) for m in HOLDINGS_META.values())  # = 186248
cap = get_capital_allocation(md, dd, trades, holdings_deployed=hd)  # returns ₹99,202 ✓

# 4. Wrong lesson keys
lesson.get("lesson")   # always None
lesson.get("text")     # always None
# Fix: lesson.get("body"), lesson.get("title"), lesson.get("application")

# 5. get_todays_plan() key mismatch
plan.get("action_items")  # always None — key doesn't exist
plan.get("focus")         # always None
plan.get("mode")          # always None
# Fix: plan.get("overall_action"), plan.get("avoid_rules"), plan.get("regime")

# 6. Hardcoded capital in module files
CAPITAL = 300_000   # in decision_engine.py / plan_engine.py — stale if config changes
# Fix: from config import CAPITAL, MAX_POSITIONS, RISK_PER_TRADE_PCT
```

---

## Current Portfolio State (as of 2026-07-29)

**Journal open trades (1):**
- INDOMIM: IPO allotment, ₹485 × 30 shares = ₹14,550. Listing ~Aug 4–5. ID=7.

**Long-term holdings (8) via HOLDINGS_META:**
| Symbol | Qty | Entry | Action |
|--------|-----|-------|--------|
| ANANTRAJ | 20 | ₹560.60 | ADD HIGH |
| AZAD | 2 | ₹2,442.95 | HOLD |
| PARAS | 10 | ₹1,226.80 | HOLD |
| RADICO | 11 | ₹4,032.00 | WATCH |
| RELIANCE | 52 | ₹1,294.15 | WATCH |
| BSE | 11 | ₹3,698.91 | EXIT WATCH |
| HFCL | 22 | ₹212.19 | EXIT WATCH |
| COALINDIA | 2 | ₹439.17 | EXIT WATCH |

**Capital:** Total ₹3,00,000 | Deployed ₹2,00,798 | Cash ₹99,202 | Slots: 4

**Duplicate journal entries:** IDs 1–3 are duplicates of 4–6 (E2E, HEG, KSHINTL). Clean up:
```bash
python3 journal_cli.py delete 1
python3 journal_cli.py delete 2
python3 journal_cli.py delete 3
```

---

## Test Suite

```bash
python3 -m pytest tests/ -v                          # full suite (212 tests)
python3 -m pytest tests/test_core.py -v              # 89 core tests (risk, indicators, patterns)
python3 -m pytest tests/test_dashboard.py -v         # 123 dashboard tests
```

All tests: 0 failures. No network calls in tests — yfinance mocked.

---

## Run Commands

```bash
# Dashboard
python3 -m streamlit run dashboard.py --browser.gatherUsageStats false

# Reports
python3 automate.py morning     # morning brief
python3 automate.py entry       # 9:50 AM entry confirmation
python3 automate.py eod         # 3:40 PM EOD review
python3 automate.py weekly      # Saturday weekly review
python3 automate.py screener    # full NSE screener email

# Screener
python3 main.py                 # full (~60s)
python3 main.py --fast          # tech only (~10s)
python3 main.py --sector defence

# Journal
python3 journal_cli.py add SYMBOL 485 --stop 460 --shares 30 --setup-type OTHER
python3 journal_cli.py close 7 650 --reason T1
python3 journal_cli.py stats
python3 journal_cli.py delete 1

# Cron
python3 install_schedule.py           # install 5 cron jobs
python3 install_schedule.py --status
python3 install_schedule.py --remove
```

---

## Credentials & Git

- `credentials.py` — **gitignored, never commit**. Contains: BOT_TOKEN, CHAT_ID, SMTP_USER, SMTP_PASS, EMAIL_FROM, EMAIL_TO. `TELEGRAM_ENABLED=False`.
- `credentials.py.example` — committed as setup template.
- GitHub: https://github.com/BismoyM/swing_screener (Private)

---

## Known Data Quirks (cosmetic — not bugs)

- `INDOMIM.NS`: yfinance "possibly delisted" — IPO stock not on NSE main list yet. Safe to ignore.
- `LTIM, ZOMATO, TATAMOTORS` etc: yfinance 404 — stale symbols. Safe to ignore.
- LibreSSL urllib3 warning on macOS — not actionable.
- Plotly "keyword arguments deprecated" — use `use_container_width=True` not `width="stretch"`.
