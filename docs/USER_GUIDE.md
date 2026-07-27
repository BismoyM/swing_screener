# User Guide

A complete reference for every command in the NSE Swing Screener.

---

## Daily Workflow

### Before market opens (8:45–9:10 AM)

```bash
python3 morning_brief.py
```

This is your single command each morning. It shows:

1. **Capital health** — drawdown status and the maximum risk allowed per trade today
2. **Exit signals** — EXIT NOW / WATCH / HOLD for every open trade
3. **Open positions** — all active trades with risk summary
4. **Journal summary** — total P&L, win rate, profit factor at a glance
5. **Today's rules** — sizing constraints based on drawdown level

Read Section 1 first. If it says `DO NOT ENTER NEW TRADES`, stop there.

### Before entering a new trade

```bash
python3 pretrade_check.py SYMBOL
# Example:
python3 pretrade_check.py AZAD
```

This runs a 6-point go/no-go checklist:
1. Market regime (BULL required for full sizing)
2. Portfolio slot available (max 5 positions)
3. Drawdown level (trades blocked if drawdown > 10%)
4. Earnings proximity (blocked or warned if earnings within 10 days)
5. Sector concentration (warned if 2+ trades in same sector)
6. Correlation to existing positions

All 6 must pass (or warn, not fail) before entering.

### After entering a trade

```bash
python3 journal_cli.py add SYMBOL ENTRY_PRICE --stop STOP_PRICE --shares N \
  --setup-type BREAKOUT \
  --t1 TARGET1 --t2 TARGET2 \
  --sector SECTOR \
  --notes "Brief setup description"
```

Example:
```bash
python3 journal_cli.py add AZAD 1838 --stop 1782 --shares 15 \
  --setup-type BREAKOUT \
  --t1 1920 --t2 2010 \
  --sector Defence \
  --notes "Weekly resistance breakout, volume 2.3x"
```

Setup types: `BREAKOUT | PULLBACK | MOMENTUM | REVERSAL | MEAN_REVERSION | OTHER`

### After closing a trade

```bash
python3 journal_cli.py close TRADE_ID EXIT_PRICE --reason REASON --lesson "Lesson text"
```

Example:
```bash
python3 journal_cli.py close 3 1920 --reason T1 --lesson "Should have held to T2, trail worked better"
```

Exit reasons: `T1 | T2 | T3 | STOP | MANUAL`

The close command prints:
- Entry → Exit price
- P&L in ₹ and %
- R-multiple (e.g. `+1.8R`) — how many units of risk you captured

---

## Screener

### Full universe scan

```bash
python3 main.py
```

Scans all 300+ stocks in `config.py SECTOR_MAP`. Takes 3–5 minutes.

### Sector scan

```bash
python3 main.py --sector defence
python3 main.py --sector pharma
python3 main.py --sector banking
python3 main.py --sector it
```

Sector names match the keys in `SECTOR_MAP` in `config.py` (case-insensitive).

### Fast mode (skip fundamentals)

```bash
python3 main.py --fast
python3 main.py --sector defence --fast
```

Skips screener.in scraping. Runs in ~30 seconds. Use when you want a quick technical scan.

### Top 3 live opportunities

```bash
python3 opportunity_finder.py
```

Scans a curated 50-stock universe in parallel. Shows the 3 highest-scoring swing setups with entry zone, stop, targets, and risk/reward. Updates live.

---

## Journal

### See all open trades

```bash
python3 journal_cli.py open
```

Shows: ID, symbol, entry price, stop, shares, ₹ at risk, entry date, notes.

### Trade history (last 20 trades)

```bash
python3 journal_cli.py history
python3 journal_cli.py history -n 50   # show 50 trades
```

Shows: ID, symbol, entry, exit, shares, P&L ₹, P&L %, R-multiple, setup type.

### Statistics and analytics

```bash
python3 journal_cli.py stats
```

Shows:
- **Core P&L**: win rate, total P&L, avg win/loss, profit factor, best/worst trade
- **R-Multiple Edge**: expectancy R, avg win R, avg loss R
- **Streaks & Drawdown**: current streak, max win/loss streak, max drawdown %
- **Monthly P&L**: bar chart of the last 6 months
- **Setup Performance**: per-setup type win rate and expectancy

### Delete a trade

```bash
python3 journal_cli.py delete TRADE_ID
```

Prompts for confirmation. No undo.

---

## Screens and Reviews

### Exit signals (standalone)

```bash
python3 exit_signals.py
```

Shows EXIT NOW / WATCH / HOLD for every open trade. Same as what `morning_brief.py` shows in Section 2, but runnable any time during the day.

### Drawdown tracker (standalone)

```bash
python3 drawdown.py
```

Shows current drawdown level from peak equity, and whether size should be reduced.

### Weekly review (Saturday / Sunday only)

```bash
python3 weekly_review.py
```

Shows:
- This week's P&L as ₹ and % of ₹3L
- Nifty 50 benchmark: Nifty close, week alpha, FY alpha
- All-time performance: win rate, expectancy R, streaks, max drawdown
- Setup performance breakdown with best and worst setup
- Journal lessons from all closed trades
- Indian STCG tax estimate for the current FY
- Plan for next week (from your open notes, if any)

### Holdings advisor

```bash
python3 holdings_advisor.py
```

Generates ADD / HOLD / WATCH / REDUCE / EXIT labels for every stock in your long-term portfolio (configured in `notify.py HOLDINGS`).

### IPO tracker

```bash
python3 ipo.py
```

Shows current IPOs with GMP, estimated listing gain, and Apply/Avoid verdict.

---

## Backtest

```bash
python3 backtest.py
```

Replays historical bars for the EMA crossover + RSI zone signal. Shows how often the signal led to a gain of N% within K bars. Use to validate or tune `config.py` thresholds.

---

## Configuration

All tuneable values live in `config.py`. The most commonly adjusted:

```python
CAPITAL            = 300_000   # ₹ total capital
RISK_PER_TRADE_PCT = 1.0       # % per trade
MAX_POSITIONS      = 5         # concurrent positions
MIN_SCORE          = 50        # screener minimum to qualify
```

**To add a stock to the screener:**
Find its sector in `SECTOR_MAP` and add the NSE ticker. The `WATCHLIST` is auto-generated from `SECTOR_MAP` — do not edit `WATCHLIST` directly.

**To add a stock to your personal always-tracked list:**
Add it to `MY_WATCHLIST` in `config.py`.

---

## Automated Reports

5 reports are delivered to your email every trading day by cron.

### Install the schedule

```bash
python3 install_schedule.py           # install / update all 5 jobs
python3 install_schedule.py --status  # show what's installed
python3 install_schedule.py --remove  # uninstall all jobs
```

### Trigger any report manually

```bash
python3 automate.py screener   # 9:00 AM screener email (197 stocks, full detail)
python3 automate.py morning    # 8:30 AM morning brief
python3 automate.py entry      # 9:50 AM entry zone check
python3 automate.py eod        # 3:40 PM EOD review
python3 automate.py weekly     # Saturday weekly summary
```

### Report schedule

| Time | Report | What it covers |
|---|---|---|
| 8:30 AM Mon–Fri | Morning Brief | Drawdown, exits, open positions, sizing |
| 9:00 AM Mon–Fri | NSE Screener | All 197 stocks scored, top 10 full cards + rest compact |
| 9:50 AM Mon–Fri | Entry Confirmation | IN ZONE / CHASING / NOT YET / SKIP per opportunity + GO/CAUTIOUS/NO_GO overall signal |
| 3:40 PM Mon–Fri | EOD Review | MTM P&L, stop/target alerts, watchlist movers, next-day callouts |
| 9:00 AM Saturday | Weekly Review | Benchmark alpha, STCG tax estimate, setup breakdown, lessons |

### Screener email features (v5.2)

The 9:00 AM screener email includes:

- **Top 10 full cards** — pattern block, event banner, key levels, why/fail bullets, news sentiment, sector rank
- **Rank 11–89 compact cards** — header, event banner, key levels, sentiment (score 80–89)
- **Rank 11+ one-liners** — all key numbers in a single row (score <80)
- **Sector Rotation table** — 8 Nifty sector indices with 1M and 3M momentum
- **Corporate event banners** — CRITICAL (≤2 days) or WARN (≤7 days) for earnings/dividends
- **News sentiment** — Positive / Neutral / Negative per candidate (Google News RSS)
- **Sector rank badge** — "IT 2/8" shows where this stock ranks in its sector
- **Holdings overlap warning** — if a candidate sector matches your current holdings

## Notifications

`notify.py` sends the screener results via Email (Gmail SMTP). Credentials are stored in `notify.py`.

To send a test screener email:
```bash
python3 notify.py
```

Output logs to `~/swing_screener_cron.log` when run via cron.
