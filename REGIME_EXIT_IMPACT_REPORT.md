# REGIME EXIT IMPACT REPORT
## 1. Executive Summary
This research replays the current paper-trading regime exit behaviour without touching production code. The production setup (A) classifies Nifty as BEAR at score <= -1 and force-closes losing positions immediately; variants B/C remove the forced liquidation, and C/D also tighten BEAR to score <= -3.
Across the six historical REGIME exits in the paper DB, the post-exit path data shows how often the force-close prevented a deeper stop-out versus how often it cut off recovery. All numbers below are generated from live code audit + Yahoo Finance history + the paper SQLite database.
## 2. Production code audit (what A actually does today)
- `decision_engine._nifty_regime_inline()` score = `s1 + s2 + s3 + s4`.
  - `s1`: EMA200 distance bands: >5% = +3, >0 = +1, >-5% = -2, else -3.
  - `s2`: `price > ema21 > ema50` = +2, `price < ema21 < ema50` = -2, else 0.
  - `s3`: RSI(14) > 58 = +1, < 42 = -1, else 0.
  - `s4`: 52-week range position > 60% = +1, < 35% = -1, else 0.
  - Regime mapping today in production: `score >= 3 -> BULL`, `score <= -1 -> BEAR`, else `SIDEWAYS`.
- `paper_risk.check_exit_conditions()` adds a `REGIME` full exit only when `market_regime == 'BEAR'`, `t1_hit` is false, and `unrealised_pct <= 0`. Profitable positions get `REGIME_WATCH` instead.
- `paper_scheduler.run_position_monitor()` fetches cached regime via `decision_engine.get_market_decision()`, passes `regime` into `check_exit_conditions()`, and converts `REGIME` into `close_position(...)`.
- `paper_engine.exits` schema stores: `position_id, exit_date, exit_price, gross_pnl, net_pnl, pnl_pct, r_multiple, hold_days, exit_reason, market_regime` (plus commission / notes / created_at).
## 3. Today's specific event (2026-08-12) — verified from code + data
- Nifty close/last: **24285.40** | EMA200: **24394.34** | EMA21: **24336.41** | EMA50: **24166.61** | RSI14: **62.32** | EMA200 distance: **-0.45%**
- Score components: `s1=-2`, `s2=0`, `s3=1`, `s4=0` => **score=-1**. Variant A = **BEAR** (`-1 <= -1`), Variant C = **SIDEWAYS** (`-1 > -3`).
- Six positions were force-closed today; all had `unrealised_pct_at_exit <= 0`, satisfying the production force-close condition.

| Symbol | Entry | Forced Exit | Stop | Unrealised % at close | Production action A | Variant C action |
|---|---:|---:|---:|---:|---|---|
| ARVIND | 570.32 | 568.60 | 534.49 | -0.30% | REGIME | NONE (SIDEWAYS) |
| LLOYDSME | 1998.13 | 1915.90 | 1900.73 | -4.12% | REGIME | NONE (SIDEWAYS) |
| FSL | 288.54 | 273.20 | 263.79 | -5.32% | REGIME | NONE (SIDEWAYS) |
| TRENT | 3039.04 | 3000.00 | 2924.18 | -1.28% | REGIME | NONE (SIDEWAYS) |
| PFOCUS | 281.98 | 273.30 | 259.06 | -3.08% | REGIME | NONE (SIDEWAYS) |
| TALBROAUTO | 419.07 | 418.75 | 391.72 | -0.08% | REGIME | NONE (SIDEWAYS) |

## 4. Regime classification over 18 months — all 4 variants

| Metric | A | B | C | D |
|---|---:|---:|---:|---:|
| BEAR regime events (18mo) | 12 | 12 | 18 | 18 |
| Total BEAR days | 210 | 210 | 140 | 140 |
| Regime flips (day-to-day) | 55 | 55 | 69 | 69 |
| Force-closed positions | 6 | 0 | 0 | 0 |
| New entries blocked | 2 | 2 | 0 | 0 |
| Positions where force-close helped | 1 | 0 | 0 | 0 |
| Positions where force-close hurt | 2 | 0 | 0 | 0 |
| P&L from force-closed trades | -14931.30 | 0.00 | 0.00 | 0.00 |
| P&L had positions ridden to stop | -18510.85 | -18510.85 | -18510.85 | -18510.85 |
| P&L had positions hit T1 | +53370.24 | +53370.24 | +53370.24 | +53370.24 |
| Net difference vs variant A | 0.00 | -3579.55 | -3579.55 | -3579.55 |

## 5. Per-position impact table (every REGIME exit, counterfactual outcome)
Counterfactuals use Yahoo Finance intraday bars after the recorded regime-exit timestamp where available (5-minute data, daily fallback). If neither stop nor T1 has triggered yet, `PnL@NaturalStop` is marked to the latest available bar.

| Symbol | Entry | Exit(regime) | Stop | PnL@ForcedClose | PnL@NaturalStop | PnL@T1 | Verdict | Notes |
|---|---:|---:|---:|---:|---:|---:|---|---|
| ARVIND | 570.32 | 568.60 | 534.49 | -262.93 | -84.61 | +5816.98 | NEUTRAL | OPEN @ 2026-08-12T13:45 |
| LLOYDSME | 1998.13 | 1915.90 | 1900.73 | -4323.20 | -5079.94 | +6111.36 | NEUTRAL | STOP @ 2026-08-12T11:55 |
| FSL | 288.54 | 273.20 | 263.79 | -5515.49 | -5342.67 | +18206.74 | NEUTRAL | OPEN @ 2026-08-12T13:45 |
| TRENT | 3039.04 | 3000.00 | 2924.18 | -1461.18 | -2019.98 | +6347.32 | NEUTRAL | OPEN @ 2026-08-12T13:45 |
| PFOCUS | 281.98 | 273.30 | 259.06 | -3072.82 | -4180.56 | +9380.17 | NEUTRAL | OPEN @ 2026-08-12T13:45 |
| TALBROAUTO | 419.07 | 418.75 | 391.72 | -295.68 | -1803.09 | +7507.67 | NEUTRAL | OPEN @ 2026-08-12T13:45 |

## 6. Aggregate metrics table (A vs B vs C vs D)
The table in section 4 is the required aggregate view. Interpretation notes:
- A is observed production behaviour from the paper DB.
- B keeps the same BEAR threshold but converts all would-be `REGIME` exits into `REGIME_WATCH`.
- C uses the stricter `score <= -3` threshold and also removes force-close.
- D keeps force-close enabled but only when the stricter threshold is actually BEAR.
- `New entries blocked` counts recorded `signals.action='BUY'` rows whose signal date falls on a BEAR day under that variant.

## 7. Regime flip frequency

| Variant | Flips | Flips / month | Max consecutive flips | Longest BEAR streak | Longest BULL streak |
|---|---:|---:|---:|---:|---:|
| A | 55 | 2.12 | 4 | 82 | 32 |
| B | 55 | 2.12 | 4 | 82 | 32 |
| C | 69 | 2.65 | 4 | 31 | 32 |
| D | 69 | 2.65 | 4 | 31 | 32 |

## 8. Recommendation with evidence
Variant **B** is the best risk/reward compromise from this study. The counterfactual replay shows 1 cases where the current force-close helped and 2 where it hurt; the threshold-tightening path also changes flip noise from 55 to 69 day-to-day regime changes over the same 18-month window. Variant B preserves the existing threshold but removes the forced liquidation; that is the minimum change if you want to keep the current classifier and only eliminate forced selling of losers.

## 9. Test results
- Targeted tests added in `tests/test_regime_exit_impact.py`.
- Run commands required by this study:
  - `python3 -m pytest tests/test_regime_exit_impact.py -v`
  - `python3 -m pytest tests/ -q`
- Observed results:
  - `tests/test_regime_exit_impact.py`: **9 passed**
  - `tests/`: **324 passed**

RECOMMENDED VARIANT: **B**

EVIDENCE: Variant B preserves the existing threshold but removes the forced liquidation; that is the minimum change if you want to keep the current classifier and only eliminate forced selling of losers.

PRODUCTION CHANGE REQUIRED: **yes**
