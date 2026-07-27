# Roadmap

Planned features by version. Priority is set by trading value delivered, not complexity.

Each new feature must answer the architecture checklist in [ARCHITECTURE.md](ARCHITECTURE.md) before implementation begins.

---

## Version 4.0 — Analytics & Coaching

**Goal:** Close the feedback loop. Know not just what you traded, but whether you traded well.

### analytics.py (new module — Decision layer)

- Sharpe ratio from monthly P&L series
- Calmar ratio (annualised return / max drawdown)
- Rolling 10-trade win rate chart
- Expectancy trend over time (is the edge improving?)
- Average holding days per setup type

### coaching.py (new module — Decision layer)

- Behaviour pattern detection: overtrading after losses, undersizing after wins, ignoring stop zones
- Weekly lesson generation based on actual trade mistakes
- Pre-market coaching prompt: "Last week your pullback entries were early — wait for confirmation candle today"
- Best and worst setup advice: "Your BREAKOUT trades are 2× better than REVERSAL — stick to breakouts"

### replay.py (new module — Decision layer)

- Post-trade replay: show what happened after entry — MFE (max favourable excursion), MAE (max adverse excursion)
- Visualise how close each trade came to its stop vs. how far it ran
- "Left on the table" calculation: if you exited at T1 but price reached T2, show the missed R
- Best hold time analysis: at what DTE did your winners typically peak?

---

## Version 4.1 — Risk Evolution

**Goal:** Make the 1% risk rule dynamic and smarter.

### risk.py extensions

- Kelly criterion position sizing (fractional Kelly at 0.25× for safety)
- Volatility-adjusted sizing: reduce size when ATR is 2× its 20-day average
- Correlation-adjusted sizing: if two open trades are in the same sector, combined risk capped at 1.5%
- Consecutive loss throttle: after 3 consecutive losses, auto-reduce size by 25%

### drawdown.py extensions

- Monte Carlo simulation: given current win rate and avg R, simulate 1000 paths of the next 50 trades
- Probability of ruin at different risk percentages
- Recovery time estimate: how many trades at current expectancy to recover from current drawdown

---

## Version 4.2 — Market Intelligence

**Goal:** Know the market context before placing a single order.

### market.py (new module — Analysis layer)

- Nifty 50 sector rotation: which sectors are gaining / losing relative strength
- Breadth thrust detection: when advance/decline ratio signals a broad move
- FII/DII flow tracking: net buying/selling in cash and futures
- Options PCR (Put-Call Ratio): sentiment proxy from NSE data
- VIX regime: CALM (<13) / NORMAL (13–20) / ELEVATED (20–28) / FEAR (>28)

### regime.py extensions

- Add options data signals to the regime classifier
- Weighted signal scoring (not all 4 signals carry equal weight)

---

## Version 5.0 / 5.2 — Automation ✅ COMPLETE (July 2026)

**Goal:** Reduce daily manual steps. Fully delivered.

- `eod_report.py` — EOD MTM P&L, stop/target alerts, watchlist movers, next-day callouts
- `entry_report.py` — 9:50 AM zone check per opportunity: IN ZONE / CHASING / NOT YET / SKIP
- `automate.py` — orchestrator for 5 subcommands (screener, morning, entry, eod, weekly)
- `install_schedule.py` — idempotent cron installer with --status and --remove
- 5 active cron jobs: screener 9:00 AM, morning brief 8:30 AM, entry confirm 9:50 AM, EOD 3:40 PM, weekly review Saturday 9:00 AM
- Phase 2 Edge Intelligence: `news_sentiment.py`, `sector_rotation.py`, chart patterns, corporate events, sector ranks, email card tiering (top 10 full / rest compact)
- `journal.py` edge analytics: 4 new columns (stage, pattern_name, market_regime, sector_rank) + `get_edge_analytics()`

---

## Permanent Backlog

Features that are useful but not time-critical:

- **Portfolio correlation matrix** — show how correlated the current open trades are (from price history)
- **Screener.in data caching** — avoid scraping on every run, cache fundamentals for 7 days
- **Multi-timeframe confirmation** — add weekly chart regime check before flagging a daily setup
- **IPO listing tracker** — track actual listing gain/loss vs. GMP prediction accuracy
- **Tax lot FIFO tracking** — when a stock has multiple entries, track which lot is being exited for LTCG/STCG purposes

---

## Architecture Rule

Every feature on this roadmap must:

1. Live in its own module or extend an existing module with clear ownership
2. Not add business logic to `morning_brief.py`
3. Return structured Python objects (dicts/lists) — not formatted strings
4. Be independently runnable and testable before wiring into the morning brief

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full checklist.
