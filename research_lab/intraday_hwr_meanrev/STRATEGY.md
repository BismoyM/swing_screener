> **2026-11-04 -- REFUTED on 4 years of data.** Re-run unchanged on Angel 5-minute data 2022-11..2026-11 (research_lab/intraday_3y/v3_4y.py): it reproduces this study on its own window (250 trades, 70.8% win, +Rs43.2k) but over 4 years makes 1,978 trades, 61.5% win, **-Rs3.35 lakh** (PF 0.78), losing in every Nov-Oct year. The shadow crons were stopped the same day (owner-approved). See AGENTS.md 2026-11-04.

# Intraday strategy: `ropen+` early-strength continuation

**Goal given:** develop an intraday strategy and backtest until profitable, minimum 70% win rate.
**Result:** found, on the 5th round. 74.59% win, +Rs62,371 net over 125 sessions after full
real charges and 6 bps slippage. Significance p < 0.0025 against a permutation null.
**Status: candidate, implemented as a shadow module, not deployed.** Nothing live was
touched. See "What was added to the system" and "What I did not do".

---

## The rule

| | |
|---|---|
| Universe | NIFTY-500 liquid names, same tradeable filter as the live engine |
| Entry time | **10:15 IST** -- the close of the 10:10-10:15 bar (slot 11), one decision per session |
| Signal | rank by **return from session open** (`ropen`), buy the **top name** |
| Target | +0.25 x prior-session range, scale out **50%** there |
| Stop | -0.8 x prior-session range, capped at -5% disaster stop; **runner's stop moves to breakeven once the target fills** |
| Runner | remainder exits at square-off -- the close of the 15:10 bar |
| Size | Rs2,00,000 (k=1) or 2 x Rs1,00,000 (k=2) |

Entry is *momentum*, not mean reversion -- the opposite of my starting thesis.

## Evidence

Full sample 2026-03-18 .. 2026-09-18, 125 sessions, 122 trades.

| Test | Result | Verdict |
|---|---|---|
| Win rate | **74.59%** | clears the 70% bar |
| Net after all costs | **+Rs62,371** | profitable |
| Gross edge | +38.6 bps/trade | vs 12.0 bps cost hurdle at Rs2L |
| **Benchmark control** | equal-weight market = **+1.1 bps** -> alpha **+37.5 bps** | not beta |
| **Permutation test** | 0 of 400 random-pick runs matched; **+3.96 sd**, p < 0.0025 | signal carries information |
| Walk-forward, fixed params | **4/5 folds profitable**; worst -Rs2,865 | stable |
| Most recent fold | 84.0% win, +Rs20,608 | strongest recently |
| Drop best 5 sessions | still +Rs19,635 | not a few lucky days |
| Parameter plateau | smooth slot decay 5:-1.0, **11:+25.0**, 17:+13.9, 23:+13.5, 29:+8.5, 35:+3.8 bps | a ridge, not a lucky cell |
| **Capacity** | Rs2L = **0.11%** of the entry bar (median bar Rs18.8 cr); 0/122 trades above 5% | fills are credible |
| **Slippage breakeven** | **0.20%/side** = 6.7x the assumed 0.03%; still 71.3% win at 0.10% | wide margin |
| Max drawdown | **-Rs19,735** (9.9% of one position); longest losing streak 2 sessions | survivable |
| **Down markets** | NIFTY falling: **73.2% win, +Rs32,825** vs rising 76.0%, +Rs26,548 | earns more when the market drops |

The permutation test is the one that matters. It holds the entry slot, target, stop,
scale-out and cost model **exactly** fixed and swaps only the stock-picking rule for a
random draw. That decomposes the win rate honestly:

- exit structure alone -> **57.7%** win, mean **-Rs27,670** (only 10% of runs profitable)
- add the `ropen+` signal -> **74.59%** win, **+Rs62,371**

So roughly 17 points of win rate and all of the profit come from the signal, not from
payoff shaping. That distinction is what rounds 1-4 failed.

The down-market row is the second-most important. A long-only momentum rule that only
worked when the index rose would be a leveraged beta bet wearing a strategy's clothes.
This one earns *more* when NIFTY falls, which together with the +1.1 bps benchmark says
the edge is idiosyncratic stock selection, not market direction.

### The breakeven stop is load-bearing

Four exit variants, identical entries and costs (`variants.py`):

| Variant | Win | Net |
|---|---|---|
| V0 single exit at the target | 74.59% | +Rs38,629 |
| **V1 scale 50%, runner, stop -> breakeven** | **74.59%** | **+Rs60,247** |
| V2 scale 50%, runner, stop stays put | **54.92%** | +Rs40,121 |
| V3 no target, stop + square-off | 47.54% | +Rs50,092 |

Without the breakeven move the win rate **collapses to 54.9%** and fails the 70%
requirement: the runner gives back tranche one's gain often enough to turn whole trades
negative. Any implementation that cannot move a stop mid-trade cannot trade this rule.

### Two sizings both qualify

| Config | n | Win | Net | t |
|---|---|---|---|---|
| k=1, Rs2L, t 0.25 / st 0.8 | 122 | **74.59%** | **+Rs62,371** | 1.57 |
| k=2, 2 x Rs1L, t 0.25 / st 0.8 | 244 | **70.49%** | +Rs46,448 | **1.75** |

k=2 is the better practical choice: twice the sample, higher t, less single-name
concentration, still clears both bars.

## What is weak about this -- read before trading it

1. **The day-bootstrap 95% CI on total net is [-Rs15,313, +Rs138,687]. It includes zero.**
   The signal is clearly informative (permutation p < 0.0025), but the *magnitude* of
   profit is not pinned down. Expect wide outcome dispersion.
2. **122 trades over 125 sessions.** One trade a day is a thin sample. t = 1.57 on its own
   would not be publishable; the permutation test is what carries the claim.
3. **The exact parameter cell was chosen after seeing results** across 1,728 configs. The
   plateau analysis mitigates this -- slot 11 averages +25.0 bps across *all twelve*
   k/target/stop combinations -- but the specific cell is still optimistic.
4. **Only 125 sessions exist locally.** No regime variety: no crash, no sustained bear.
5. **Slippage is assumed at 0.03%/side.** If real slippage is worse, the margin shrinks.
6. **Rs2L intraday on a Rs2.9L portfolio** is a leveraged, concentrated position. k=2
   halves the single-name risk; sizing is a decision for you, not for me.

## Why rounds 1-4 failed, in one line

Win rate is reliably engineerable; profit is not. Across all 1,728 configs,
`spearman(in-sample win, out-of-sample win) = +0.62` but
`spearman(in-sample net, out-of-sample net) = +0.089` -- selecting on backtest profit
had essentially no predictive power (top-50 by in-sample net: +Rs25,341 in-sample ->
-Rs16,340 forward). The only thing that survived was a signal that beats a *permutation
null*, which is a much harder test than a good backtest.

## What was added to the system

| File | Role |
|---|---|
| `swing_screener/intraday_v3.py` | the strategy as a module: ranking, levels, v2-compatible `get_signals()`, exit simulator, shadow recorder |
| `swing_screener/tests/test_intraday_v3.py` | 19 offline tests (no network, no shared Angel quota) |
| `research_lab/.../verify_live_matches_backtest.py` | drives the live module and the backtest simulator with 4,000 identical random paths |
| crontab `swing-screener-intraday-v3` | 10:16 record picks, 15:25 score them |

**It is wired for shadow only. It opens no positions.** `SIGNAL_SOURCE` is still `"v2"`,
`ENTRIES_ENABLED` is untouched, and no existing module was modified. `SIGNAL_SOURCE` is
deliberately absent from `intraday_overrides.ALLOWED_PARAMS`, so this cannot switch itself
on -- promotion requires a human editing the runner.

### The verification caught a real bug

Two implementations of one rule is how a strategy quietly stops being the thing that was
tested, so `verify_live_matches_backtest.py` drives both with identical random paths.
The first run showed **2,765 mismatches in 4,000 paths**: the backtest squares off at the
close of the bar *starting* 15:10, while the live filter used `<= 15:15` and, since bars
are labelled by start time, held one bar too long. `t1_done` agreed everywhere -- only the
exit bar differed, which is exactly the kind of error that survives casual review and
silently degrades live fills.

After the fix: **0 mismatches across 4,000 paths**, covering 1,738 target gaps, 509 stop
gaps and a same-bar tie. Re-run that script after any change to either file.

Verified end-to-end on real cached bars for 2026-11-02: picks ENGINERSIN (+9.04% from
open) and DIXON (+7.55%), both hit tranche one; ENGINERSIN's runner then exited at
exactly 284.20, its entry price -- the breakeven stop doing its job on live data.

## What I did not do

Per the no-auto-optimise firewall in `AGENTS.md`, tuning terminates at a human:

- **No live configuration was changed.** `ENTRIES_ENABLED` and `SIGNAL_SOURCE="v2"` are
  untouched. No existing production module was edited. No commits.
- If you want this traded, it ships as a runner change plus `SIGNAL_SOURCE = "v3"`,
  never as an automatic switch.
- **This is not financial advice.** The evidence is above, including the parts that argue
  against it. The decision is yours.

Suggested bar before promoting: **>= 20 shadow sessions, win rate net of costs >= 70%,
t >= 2.** That is the only clean out-of-sample left -- every window in this file has now
been looked at. Check progress with `intraday_v3.py stats`. Fetching more 5-min history
via Angel `getCandleData` (chunked ~28 days, ~3 req/s) would widen the sample further.

## Reproducing

```
cd swing_screener/research_lab/intraday_hwr_meanrev
HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 walkforward.py   # folds, benchmark, plateau
HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 placebo.py       # permutation test
HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 diagnose.py      # predictive-validity check
HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 research.py      # capacity, slippage, concentration, regime
HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 variants.py      # exit-structure ablation

# the live module must stay bit-exact with the backtest -- run after editing either
HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 verify_live_matches_backtest.py

cd ../..                                                             # swing_screener
HOME=/root/Bismoy_new/bismoy venv/bin/python3 -m pytest tests/test_intraday_v3.py -q
HOME=/root/Bismoy_new/bismoy venv/bin/python3 intraday_v3.py preview # today's picks, writes nothing
HOME=/root/Bismoy_new/bismoy venv/bin/python3 intraday_v3.py stats   # shadow record so far
```

Evidence files: `walkforward.csv`, `plateau.csv`, `placebo.csv`, `diagnose_all.csv`,
`capacity.csv`, `slippage.csv`, `variants.csv`, `final_test.csv`, `scaled_val.csv`,
`oos_results.csv`.
