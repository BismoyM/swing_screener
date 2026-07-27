# Architecture Decision Records

Every significant design or engineering decision is recorded here with its context, the alternatives considered, and the reasoning behind the choice. This document explains *why* the code is the way it is — not what it does or how it works (that is in ARCHITECTURE.md and docs/API.md).

Reading this before making a change can save hours of re-learning a constraint that was already reasoned through.

---

## ADR-001 — SQLite as the journal database

**Status:** Accepted

**Context:**
The trading journal needs to persist trade records with P&L, entry/exit dates, lessons, and analytics. Options considered: SQLite, PostgreSQL, a JSON file, CSV.

**Decision:** SQLite.

**Reasoning:**
- Single-user, single-machine tool. No concurrent writes, no network access needed.
- The database is a single file (`~/swing_screener_journal.db`) — trivial to back up, copy, or inspect directly with the SQLite CLI.
- Zero setup: no server process, no credentials, no installation beyond Python's built-in `sqlite3` module.
- `row_factory = sqlite3.Row` makes rows behave like dicts — clean to work with.

**Alternatives rejected:**
- PostgreSQL: operational overhead with no benefit for a personal tool.
- CSV: no schema enforcement, no atomic writes, hard to query.
- JSON file: same problems as CSV at scale; no indexed queries.

**Consequence:** Schema changes must be additive (ALTER TABLE ADD COLUMN only). DROP COLUMN is not safe in SQLite 3.35 and earlier. All migrations must be idempotent — see ADR-009.

---

## ADR-002 — yfinance as the market data source

**Status:** Accepted

**Context:**
Price data (OHLCV) and basic fundamentals are required for every screener run, regime calculation, benchmark comparison, and pre-trade check. Options considered: yfinance, NSE direct API, Zerodha Kite API, Upstox API, Alpha Vantage, a paid data vendor.

**Decision:** yfinance.

**Reasoning:**
- No API key, no subscription, no rate-limit registration. Zero friction to start.
- NSE tickers work via the `.NS` suffix (e.g. `AZAD.NS`).
- Provides OHLCV, basic fundamentals, calendar data, and options chain — enough for all current features.
- 400-day history is sufficient for EMA-200, regime classification, and YTD/FY benchmark calculations.

**Alternatives rejected:**
- NSE direct API: undocumented, changes without notice, requires scraping session headers.
- Broker APIs (Zerodha, Upstox): require an active brokerage account and OAuth — adds friction for a personal tool that should run without authentication.
- Paid vendors: unnecessary cost for personal use at this scale.

**Known limitation:** yfinance data quality has gaps for small-cap NSE stocks. Corporate actions (splits, bonuses) can cause price discontinuities. Fundamental data is sparse for newer listings. This is acceptable — the screener is a signal generator, not a risk system.

---

## ADR-003 — 1% risk per trade as a hard constant

**Status:** Accepted

**Context:**
Position sizing needs a rule that the platform enforces automatically. Two approaches: fixed ₹ amount per trade, or fixed % of capital per trade.

**Decision:** 1% of total capital per trade = ₹3,000 maximum loss.

**Reasoning:**
- Percentage-based sizing means position size scales with capital — as the account grows, so do positions, without manual recalibration.
- 1% is the standard institutional risk rule. At 1% risk, 10 consecutive losses still leave 90% of capital intact.
- The number ₹3,000 is concrete and memorable for a ₹3L account — it removes ambiguity at trade entry time.

**Alternative rejected:** Fixed ₹ amount (e.g. always risk ₹3,000 regardless of account size). This fails to scale and requires manual updates as capital changes.

**Consequence:** The 1% rule is encoded in `config.py RISK_PER_TRADE_PCT` and used by `risk.position_size()` and `drawdown.get_drawdown_stats()`. Changing it requires updating only `config.py` — no other code changes needed.

---

## ADR-004 — R-multiple as the primary performance metric

**Status:** Accepted (V3.1)

**Context:**
Tracking performance in absolute ₹ or % return makes different trade sizes incomparable. A ₹4,000 profit on a trade where you risked ₹500 is very different from a ₹4,000 profit where you risked ₹3,000.

**Decision:** Express all outcomes as R-multiples: `R = pnl / risk_taken`.

**Reasoning:**
- R normalises trade outcomes relative to what you risked. A +2R win always means you made 2× your risk, regardless of position size or stock price.
- Expectancy (mean R across all trades) is the single most useful edge measurement: if expectancy > 0, the system is profitable over a large sample.
- Allows comparing performance across different setups, different stocks, and different account sizes.
- Standard metric in professional trading — used by Van Tharp, Schwager, and most systematic traders.

**Consequence:** `risk_taken` must be stored at entry (before the stop is ever moved). `r_multiple` is computed at close: `pnl / risk_taken`. Trades entered before V3.1 will have `r_multiple = NULL` — the analytics gracefully skip these. See ADR-009 for how the migration handles this.

---

## ADR-005 — 60/25/15 scoring weights (technical / fundamental / market)

**Status:** Accepted

**Context:**
The screener scores stocks out of 100. The three input dimensions are technical signals, fundamental quality, and market regime. Their weights needed to be defined.

**Decision:** Technical 60%, Fundamental 25%, Market 15%.

**Reasoning:**
- Swing trading is primarily a technical discipline. Entry and exit timing — which is what determines profit in a swing trade — is driven by price action, not earnings. 60 points for technical.
- Fundamentals matter for risk management, not timing. A fundamentally strong stock is less likely to gap down on bad news and more likely to recover after a stop. 25 points for fundamentals.
- Market regime (BULL/SIDEWAYS/BEAR) is a binary filter, not a fine discriminator. 15 points shifts the score but does not dominate it.

**Alternative rejected:** Equal weighting (33/33/33). This over-weights fundamentals for a swing strategy and under-weights technical signals that directly drive entry quality.

**Consequence:** `MIN_SCORE = 50` in `config.py`. A stock that scores perfectly on technical (60) but fails fundamentals and market gets 60 — above the threshold. A stock that scores well on fundamentals but fails technical (0) is blocked. This is intentional: technical conditions must exist for an entry to be considered.

---

## ADR-006 — ATR × 1.5 as the default stop multiplier

**Status:** Accepted

**Context:**
Stops must be placed at a distance that respects the stock's natural volatility. A stock that moves ₹50 per day needs a wider stop than one that moves ₹5.

**Decision:** Default stop = `entry_price − (ATR_14 × 1.5)`.

**Reasoning:**
- ATR (Average True Range over 14 days) measures the stock's typical daily range. Placing a stop at 1.5× ATR puts it outside the normal daily noise — reducing false stop-outs while keeping risk defined.
- 1.5× is the standard for swing trading time-frames. Scalps use 1.0×; high-volatility small-caps use 2.0×.
- ATR adapts automatically: a high-ATR stock gets a wider stop and proportionally fewer shares (position size is derived from the stop distance), keeping the ₹3,000 risk constant.

**Alternative rejected:** Fixed-point stops (e.g. ₹50 below entry). These are arbitrary and don't scale across different price points or volatility regimes.

**Consequence:** `ATR_STOP_MULTIPLIER = 1.5` in `config.py`. Override per-trade by using `risk.support_stop()` when a chart shows a clearer structural level.

---

## ADR-007 — Indicators implemented from scratch (no TA-Lib)

**Status:** Accepted

**Context:**
Technical indicators (EMA, RSI, ATR, MACD, Bollinger Bands, ADX) are needed. TA-Lib is the standard C-extension library for this.

**Decision:** Implement all indicators in `technical.py` using pandas and numpy only.

**Reasoning:**
- TA-Lib requires a compiled C extension that is non-trivial to install on macOS (requires Homebrew, a manual build step, and breaks on some Python version combinations).
- The indicators needed are well-understood and short to implement correctly.
- No external dependency = no installation friction, no version conflicts, no risk of TA-Lib dropping macOS support.
- Pure pandas implementations are readable and auditable — any indicator bug can be found and fixed directly.

**Alternative rejected:** TA-Lib. Rejected specifically because of installation complexity on macOS with Apple Silicon + system Python 3.9.

**Consequence:** `technical.py` must be maintained when indicator logic needs adjustment. There is no "TA-Lib docs" to defer to — the implementation is the reference. Each function should have a docstring explaining the calculation.

---

## ADR-008 — screener.in for fundamental data (HTML scraping)

**Status:** Accepted

**Context:**
Fundamental data (ROE, ROCE, debt/equity, EPS growth, promoter holding) is needed for the 25-point fundamental score. Options: yfinance fundamentals, screener.in scraping, a paid API.

**Decision:** Scrape screener.in via `requests` + `beautifulsoup4`.

**Reasoning:**
- screener.in is the most widely used fundamental research tool in India. Its data is reliable, updated quarterly, and covers all NSE-listed stocks including small-caps where yfinance fundamentals are thin.
- The data is publicly accessible — no login required for the metrics the screener uses.
- yfinance fundamentals for Indian stocks are inconsistent, missing for many mid/small-caps, and use fiscal year definitions that sometimes differ from Indian GAAP.

**Alternative rejected:** yfinance `info` dict. Unreliable for the specific metrics (ROCE, promoter holding) that Indian swing traders use. Data is missing for many stocks in the watchlist.

**Known limitation:** HTML scraping breaks if screener.in changes its page layout. The failure mode is graceful: `screener_in.py` returns zeros for missing metrics, which reduces the fundamental score but does not crash the screener. `--fast` mode skips screener.in entirely.

---

## ADR-009 — Additive-only database migrations

**Status:** Accepted

**Context:**
The journal database accumulates real trade history over months and years. Schema changes are inevitable as features are added. The migration strategy must never destroy existing data.

**Decision:** All migrations are additive only. New columns are added with `ALTER TABLE ADD COLUMN`. Existing rows get `NULL` for new columns. `DROP COLUMN` and `DROP TABLE` are never used.

**Implementation:**
```python
def _migrate_db(conn):
    existing = {row[1] for row in conn.execute("PRAGMA table_info(trades)")}
    for col, col_type in NEW_COLUMNS:
        if col not in existing:
            conn.execute("ALTER TABLE trades ADD COLUMN " + col + " " + col_type)
    conn.commit()
```

**Reasoning:**
- A user who has 60 real trades in the database should never need to delete it to upgrade.
- NULL values for new columns on old rows are handled gracefully in analytics: `get_stats()` skips rows where `r_multiple IS NULL` when computing expectancy.
- Idempotent: running the migration 100 times on an already-migrated database has no effect.

**Consequence:** Columns are never renamed or removed — only added. If a column name was wrong, add a correctly named column and populate it. Document the deprecated column here.

---

## ADR-010 — STCG tax rate at 20% (not 15%)

**Status:** Accepted

**Context:**
Short-term capital gains (STCG) tax on equity holdings held less than 12 months needs to be estimated. The historical rate was 15%. The Finance Act 2024 changed this.

**Decision:** Use 20% flat rate for STCG estimation.

**Reasoning:**
- Finance Act 2024 raised the STCG rate from 15% to 20%, effective July 23, 2024.
- All swing trades in this system are short-term by design (typical hold: days to weeks).
- Using 15% would systematically underestimate tax liability.

**Consequence:** `_compute_stcg_tax()` in `weekly_review.py` applies a flat 20% to net STCG. The output is clearly labelled "estimate only — verify with CA before filing." The computation does not handle TDS, STT deductibility, surcharge, cess, or LTCG — these are outside the scope of this tool.

---

## ADR-011 — morning_brief.py as orchestrator with zero business logic

**Status:** Accepted (formalised V3.1)

**Context:**
As features accumulated, `morning_brief.py` grew from a small script into a coordinator for 7+ modules. The risk was that new feature logic would start being placed directly inside it, making it harder to maintain and test.

**Decision:** `morning_brief.py` is permanently an orchestrator. It may only: import modules, call their public functions, collect results, and print output. Business logic is forbidden.

**Reasoning:**
- A module with a single responsibility is independently testable. Logic embedded in an orchestrator is not.
- If `morning_brief.py` contains logic, adding a CLI tool or a second entry point means duplicating that logic. Modules eliminate duplication.
- The pattern is explicit and enforceable in code review: any PR that adds a calculation to `morning_brief.py` is automatically wrong.

**Consequence:** Every future feature must live in a module before it is wired into `morning_brief.py`. Planned modules: `analytics.py`, `replay.py`, `coaching.py`. See ROADMAP.md.

---

## ADR-012 — Python 3.9 as the minimum runtime

**Status:** Accepted

**Context:**
The project runs on a personal Mac. Python version compatibility needs to be set explicitly to avoid syntax errors from newer features.

**Decision:** Target Python 3.9. No syntax from 3.10+.

**Reasoning:**
- macOS ships with Python 3.9 as the system Python on older machines. Writing for 3.9 ensures the scripts run without requiring a version manager like pyenv.
- Two specific 3.10+ features to avoid:
  - Union type syntax: write `Optional[float]` or `float = None`, not `float | None`
  - Backslashes inside f-string expressions (disallowed in 3.9 and 3.10)

**Consequence:** Code review must catch these patterns. The `python3 -m py_compile` check will not catch all 3.9 incompatibilities (type unions are valid syntax in 3.10+ but not a parse error in 3.9 — they raise a runtime TypeError). Test on 3.9 when in doubt.

---

## ADR-013 — Setup type classification as a required trade field

**Status:** Accepted (V3.1)

**Context:**
Tracking P&L alone shows whether you are profitable. It does not show which setups are profitable. Without classification, the journal cannot answer "should I take more BREAKOUT trades and fewer REVERSAL trades?"

**Decision:** Every trade must be classified into one of: `BREAKOUT | PULLBACK | MOMENTUM | REVERSAL | MEAN_REVERSION | OTHER`.

**Reasoning:**
- Setup-level analytics (win rate, expectancy per setup type) are the most actionable insights a trader can get. They identify which setups to pursue and which to stop trading.
- Requiring classification at entry (not as an optional field) ensures the data is clean from the start.
- `OTHER` exists as an escape valve — if you cannot classify a trade, you probably should not be taking it.

**Consequence:** Old trades entered before V3.1 have `setup_type = NULL`. The analytics treat these as `UNCLASSIFIED` and exclude them from the setup breakdown table. Going forward, `--setup-type` is expected on every `journal_cli.py add` call. The field is not enforced as NOT NULL in the database schema to preserve backward compatibility with old data.

---

## ADR-015 — Pattern quality score is independent from screener score

**Status:** Accepted (V5.0)

**Context:**
Chart pattern detection (VCP, EMA Pullback, Cup & Handle, Darvas Box) was added in V5.0. The question arose whether pattern quality (a 0–100 quality score internal to the detector) should be added to the 100-point screener score.

**Decision:** Pattern quality is never added to the screener score. It is displayed as a separate block on the email card and stored in the journal, but it does not influence the score or ranking.

**Reasoning:**
- The 60/25/15 scoring model (ADR-005) is already validated. Injecting pattern quality would change the meaning of scores retrospectively, making historical comparisons invalid.
- Pattern detection depends on yfinance OHLCV data that is fetched separately and only for the top candidates — not for all 197 stocks in the universe. It cannot be part of the ranking that determines which stocks appear.
- Pattern quality is informational, not prescriptive. A VCP with 80% quality on a stock scoring 72 is still better than no pattern on a stock scoring 89. Keeping them separate lets the trader weigh both independently.

**Consequence:** `PatternResult` (the dataclass returned by all detectors) carries `quality_pct: int`, `signal_bullets: list[str]`, `entry_pivot`, and supporting pattern info. The screener email renders it in `_build_pattern_block()`. The journal stores `pattern_name` at entry for edge analytics. Neither flow touches the score.

---

## ADR-016 — Top 10 always get full cards; rank 11+ by score band

**Status:** Accepted (V5.2)

**Context:**
The screener email previously bucketed all candidates by score (90+ elite, 80–89 strong, 70–79 good, <70 watch). Each tier got a different card renderer. After Phase 2 enrichment was added (patterns, events, sentiment, sector rank), full cards became much richer and the email grew very long when many stocks scored 90+.

**Decision:** The first 10 candidates in score-descending order always get full cards (`_single_card`), regardless of their score. Rank 11 onward is split by score band: compact card for 80–89, one-liner for <80. An 90+ stock at rank 11 also gets a compact card — position takes priority over score.

**Reasoning:**
- Email length: a full card with pattern block, event banner, why/fail bullets, sentiment, and sector rank is ~40 lines of HTML. Rendering 20+ full cards produces an unreadably long email.
- Practical value: the top 10 by score are the most actionable candidates for the day. Everything beyond rank 10 is contextual — "aware of, not acting on." Compact and one-liner formats convey enough information for that purpose.
- Stability: the cutoff at 10 is constant and predictable. The previous scheme produced variable email length depending on how many stocks passed each tier.

**Consequence:** `_build_opp_cards_html()` in `notify.py` slices `candidates[:10]` for full cards and `candidates[10:]` for tier-split compact/one-liner. The score buckets for the rest slice use the same thresholds (90+, 80–89, 70–79, <70) as before. `_single_card` must never be called on a `PatternResult` with `.NAME` (class constant) — always use `.name` (dataclass field). This was the root cause of ADR-016's triggering bug, now fixed.

---

## ADR-014 — No options, futures, or intraday trading

**Status:** Accepted

**Context:**
The NSE offers equity derivatives (options and futures) and the platform could theoretically screen for these. Some swing trading strategies use options for defined-risk entries.

**Decision:** This platform is equity cash market only. No options, no futures, no intraday.

**Reasoning:**
- Project scope: this is a swing trading tool for a beginner investor building toward financial independence over 10–20 years. Options require a separate learning curve (Greeks, expiry mechanics, premium decay) that is outside that scope at this stage.
- Margin and leverage risk: futures and options magnify both gains and losses. The 1% risk rule and ₹3L capital base are calibrated for cash equities — the same framework does not translate to leveraged instruments without a redesign.
- Complexity cost: supporting derivatives would require expiry-aware journal entries, a different P&L model (premium-in vs premium-out), and separate position sizing logic. That complexity is not justified until cash equity trading is fully mastered.

**Consequence:** The screener, journal, and risk module assume equity cash positions only. `shares × price` is the deployed capital. `(entry − stop) × shares` is the risk. These formulas do not apply to options. If options are ever added, they must live in a separate module with their own journal schema extension and must not modify the existing equity flow.
