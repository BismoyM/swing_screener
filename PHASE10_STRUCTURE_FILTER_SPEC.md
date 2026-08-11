# Phase 10 — VIVEK Structure Filter Isolation
*Created: 2026-08-11 | Status: SPEC ONLY — no code changes*

---

## 1. Paper Runner Execution Audit

Before trusting any paper results, the following mechanics are verified:

### 1.1 Entry timing — is it N+1?

**Question:** Does the runner execute on the same bar that generated the signal?

**Finding: YES, N+1 is respected.**

- Cron runs at **10:00 IST daily** (weekdays only)
- Signal is derived from **closed daily bars only** — today's incomplete bar is
  stripped before `get_vivek_state()` runs:
  ```python
  candles = candles[candles["date"].astype(str) < today_str]
  ```
- Therefore: signal fires on **day N** (last closed candle) → execution at
  **day N+1** via live LTP at 10:00 IST
- **No look-ahead on the entry bar. ✓**

### 1.2 Risk calculation — full chain

| Step | Formula | Example |
|---|---|---|
| Signal fires on | Last closed daily bar | Day N close |
| Entry price | Live LTP at 10:00 IST day N+1 | ₹100.00 |
| Exec price (paper_engine) | entry × (1 + 0.001 slippage) | ₹100.10 |
| Stop loss | VEQ_SMA40 last value (closed bars) | ₹94.00 |
| Risk per share | exec_price − stop = 100.10 − 94.00 | ₹6.10 |
| Position size | int(₹3,00,000 × 0.01 / 6.10) | 491 shares |
| Max risk amount | 491 × ₹6.10 | ₹2,995 ≈ 1% capital |
| Target 1 (2R) | entry + 2 × risk_per_share (pre-slippage) | ₹112.00 |
| Target 2 (3R) | entry + 3 × risk_per_share (pre-slippage) | ₹118.00 |
| Commission | ₹20 flat per order (buy + sell = ₹40 round trip) | ₹40 |

> Note: `risk_per_share` used for T1/T2 calc is `entry_price − stop` (pre-slippage),
> not `exec_price − stop`. This slightly overstates 2R price by 0.1%.
> Not material but worth noting for precise analysis.

### 1.3 What happens at T1/T2?

**Critical gap — documented, not yet fixed.**

- T1 and T2 prices are **stored** in `swing_paper_trading.db` positions table
- `t1_hit` and `t2_hit` flags exist in the schema
- **However: `vivek_paper_runner.py` does NOT auto-trigger partial close at T1**
- Positions only close when Vivek fires: `CLOSE` / `SELL` / `EXIT_CONSERVATIVE` /
  `EXIT_AGGRESSIVE`
- `partial_close_position()` exists in `paper_engine.py` but is not called

**Implication:** The paper results will show full-position exits only. A trade
that hits T1 but then retraces to the stop will show a full loss, not a
partial-profit + reduced-position outcome. This **understates** P&L vs Vivek's
documented "sell half at T1, trail rest to T2" practice.

**Decision: document and defer.** Fixing T1 partial close changes the execution
model and must be done as a separate isolated change before comparing results.

### 1.4 Exit mechanics

| Vivek signal | Paper action |
|---|---|
| `CLOSE` | `close_position(id, ltp, "vivek_CLOSE")` |
| `SELL` | `close_position(id, ltp, "vivek_SELL")` |
| `EXIT_CONSERVATIVE` | `close_position(id, ltp, "vivek_EXIT_CONS")` — price < EMA20 |
| `EXIT_AGGRESSIVE` | `close_position(id, ltp, "vivek_EXIT_AGG")` — price < SMA40 |
| Stop loss breach | NOT auto-detected — Vivek signal required |

> Gap: Hard stop (price < stop_loss) is not auto-triggered. Paper engine stores
> stop_loss but vivek_paper_runner does not check it between signal bars.
> If price gaps below SMA40 overnight, EXIT_AGGRESSIVE will fire next scan.
> Effective worst case: 1-bar delay on stop execution.

---

## 2. CORRECTED VIVEK vs OLD VIVEK — Implementation Labels

These are **not the same strategy.** Results must never be mixed.

| Dimension | OLD VIVEK | CORRECTED VIVEK |
|---|---|---|
| Crossover semantics | `>=` / `<=` (touch fires) | `>` / `<` (strict Pine cross) |
| CONFIRMED_BUY | Same-bar J1+J2 alignment OK | J1 must precede J2 on a prior bar |
| Entry signal | Plain BUY OR CONFIRMED_BUY | CONFIRMED_BUY only |
| Candle history | 90 calendar days | 220 calendar days |
| Min bars required | 40 (hard minimum) | 60 (reliability minimum) |
| Risk per trade | 2% of capital | 1% of capital |
| Max concurrent | unlimited | 3 positions |

Any backtest number generated before `commit b613250` (2026-08-11) belongs
to **OLD VIVEK**. Any number generated after belongs to **CORRECTED VIVEK**.

These cannot be compared directly. The CORRECTED VIVEK will fire fewer
CONFIRMED_BUY signals (stricter J1→J2 sequence), and on different symbols
(60-bar minimum excludes some names the old version included).

---

## 3. Phase 10 Design — Structure Filter Isolation

### 3.1 Research question

> Does restricting VIVEK entries to stocks in a monthly uptrend + intact
> weekly swing low materially improve out-of-sample performance?
> And if so: why? Which trades are removed, and are they genuine losers?

### 3.2 What the comparator experiment showed (preliminary)

From `VIVEK_STRATEGY_ANALYSIS.md`, running `strategy_comparator.py` on 20 symbols:

| Filter state | Trades (180d) | Win rate | PF | Max DD | Net P&L |
|---|---|---|---|---|---|
| No structure filter | 38 | 36.8% | 0.99 | ₹−18,930 | ₹−698 |
| Structure proxy ON | 11 | 54.5% | 1.92 | ₹−8,255 | ₹+10,233 |

**This must not be treated as validated evidence.** Required before trusting it:

- [ ] What exact monthly condition was used in the comparator?
- [ ] What exact weekly condition was used?
- [ ] Was the filter available before the entry bar (no future leak)?
- [ ] What historical period? Was it used to discover the filter?
- [ ] How many trades were removed?
- [ ] Of removed trades: how many were losers vs winners?
- [ ] Does it hold on a genuinely unseen symbol set?
- [ ] Does it hold across different market regimes (2020 crash, 2022 bear)?

### 3.3 What Phase 10 must NOT do

- **Must not** implement the filter in `vivek_paper_runner.py` until validated
- **Must not** run on the same historical data already used to discover the filter
- **Must not** change the VIVEK entry/exit logic at all
- **Must not** mix OLD VIVEK and CORRECTED VIVEK results

### 3.4 Phase 10 architecture

```
Phase 10 is a RESEARCH MODULE only — no paper engine involvement.

              SAME SYMBOL UNIVERSE
                       │
           ┌───────────┴───────────┐
           │                       │
    CORRECTED VIVEK          CORRECTED VIVEK
      (baseline)              + STRUCTURE FILTER
           │                       │
    Same entry logic         Same entry logic
    Same exit logic          Same exit logic
    Same sizing              Same sizing
    Same slippage            Same slippage
           │                       │
           └───────────┬───────────┘
                       │
              COMPARISON REPORT
```

### 3.5 Required output per comparison run

For each configuration:

```
Total trades
Win rate
Profit factor
Expectancy per trade (₹)
Net P&L
Max drawdown
Avg winner (₹ and %)
Avg loser (₹ and %)
Avg holding days
Max concurrent positions
```

For the filter specifically — trade audit table:

```
Symbol | Entry date | Signal | Filter result | Kept/Removed | Outcome | P&L
```

Aggregate from that table:
```
Removed trades:         N
  of which losers:      X  (X% of removed)
  of which winners:     Y  (Y% of removed)
  Loss avoided:         ₹Z
  Profit forgone:       ₹W
  Net benefit of filter: ₹(Z-W)
```

### 3.6 Filter candidates to test (one at a time, not combined)

| Filter | Proxy | Implementation |
|---|---|---|
| F1: Monthly uptrend | Close > SMA200 on weekly chart | Use weekly OHLCV, check close > SMA200 at entry date |
| F2: Weekly swing low intact | Lowest low of last 10 weekly bars > prior 10-bar low | Use weekly OHLCV |
| F3: Combined F1+F2 | Both | Only after F1 and F2 individually pass |

Test order: F1 alone → F2 alone → F1+F2 combined.

Do not test F1+F2+anything else. Isolate each variable.

### 3.7 Contamination rule

The historical window used to generate `VIVEK_STRATEGY_ANALYSIS.md` comparator
numbers **is the discovery window.** It cannot be used as the test window.

Phase 10 must use a genuinely new forward period or a clearly pre-defined
held-out window that was never examined.

Recommended approach:
- IS window: 2021-01-01 to 2024-12-31 (4 years, parameter discovery allowed)
- OOS window: 2025-01-01 to present (never used for filter discovery)

### 3.8 Build order when approved

1. `phase10_structure_filter.py` — standalone research module, no paper_engine
2. `tests/test_phase10_structure_filter.py` — at minimum 10 tests
3. Run baseline CORRECTED VIVEK on OOS window → record numbers
4. Run CORRECTED VIVEK + F1 on same OOS window → record numbers
5. Run CORRECTED VIVEK + F2 on same OOS window
6. Run CORRECTED VIVEK + F1+F2 on same OOS window
7. Write `PHASE10_RESULTS.md` with full comparison table + trade audit
8. Decision gate: only if OOS PF improvement is ≥ 1.3× baseline AND
   removed-trades analysis shows genuine losers (not cherry-picked winners)
   → proceed to `phase11_paper_with_structure.py`

### 3.9 What we do NOT build in Phase 10

- ❌ Do not modify `vivek_paper_runner.py`
- ❌ Do not modify `strategy/vivek_equity_tool.py`
- ❌ Do not add the filter to the dashboard
- ❌ Do not add the filter to the morning email
- ❌ Do not combine with OUR strategy or CONFLUENCE layer

---

## 4. Current Architecture State (2026-08-11)

```
MARKET DATA
     │
     ▼
VIVEK V1 (CORRECTED)
     │
CONFIRMED_BUY (J1 prior, strict cross)
     │
VIVEK PAPER RUNNER
  - 1% risk rule
  - 220-day candles, 60-bar min
  - 3 max concurrent positions
  - Closed bars only (no live-bar contamination)
  - Cron: 10:00 IST weekdays
     │
     ▼
swing_paper_trading.db → Dashboard (Paper tab)

Separately:
OUR V1 → SHADOW ONLY → phase9.db

Morning email:
  CONFLUENCE (both fired) → surfaces first
  VIVEK ONLY
  OUR ONLY
```

### Known gaps (deferred, not blocking)

| Gap | Severity | Deferred to |
|---|---|---|
| T1 partial close not auto-triggered | Medium — understates P&L | Phase 11 or later |
| Hard stop not auto-checked between bars | Low — next signal catches it | Phase 11 |
| Structure filter not applied | Research gap | Phase 10 |
| OUR strategy not in paper engine | By design (shadow only) | Pending Phase 10 results |
| `phase7_strategy_championship.py` broken (missing `phase4_fair_comparison`) | Low (reports only) | Backlog |

---

## 5. Decision Gate for Phase 11

Phase 11 (adding structure filter to paper runner) should only be started when:

1. Phase 10 OOS results show PF improvement ≥ 1.3× baseline on unseen data
2. Removed-trade audit confirms majority of removed trades were genuine losers
3. The filter does not remove more than 30% of winning trades
4. The same historical period has NOT been used for filter discovery
5. At least 30 trades in the OOS window (statistical floor)

Until all 5 conditions are met, the paper runner runs with **CORRECTED VIVEK
baseline only** — no structure filter.

---

*This document is the authoritative spec for Phase 10.*
*No code changes happen until explicitly instructed.*
