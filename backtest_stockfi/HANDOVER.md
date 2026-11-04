# Handover — NIFTY 500 5-min Intraday Strategy Backtesting

**Last updated:** 2026-09-18
**Owner of record:** picked up from the Stock.fi backtest engagement.
**One-line status:** Three structurally different intraday entry concepts (~37 configs)
were tested rigorously on NIFTY 500 5-min data. **All fail after real costs.** The wall is
the *timeframe*, not the entry. Recommended pivot: swing/positional, or harden the live engine.

---

## 1. Objective (what was asked)

1. Backtest the "Stock.fi 5-min intraday momentum strategy" over ~6 months on NIFTY 500,
   long+short, using Angel One data; compare to the live intraday engine. ✅ done.
2. Then: make it profitable / reach ≥70% win rate. ✅ investigated exhaustively — **not achievable**.
3. Then: build a *new* intraday strategy (Opening-Range Breakout). ✅ built + tested — **also fails**.

---

## 2. Bottom-line findings

| Experiment | Scope | Best result | Verdict |
|---|---|---|---|
| **Stock.fi baseline** (momentum break→retest→confirm) | 22,703 trades, full 6mo, 500 stocks | PF 0.92, win 45.1%, **−₹17.8L** | Negative edge |
| **v2 "max-profit" filters** (time/regime/vol/trail) | 11,167 trades | PF 0.91, win 45.1%, **−₹923k** | Filters = fewer zero-edge trades |
| **≥70% win-rate search** (23 configs, mom+mean-rev, IS+OOS) | 0/23 profitable | ≥70%-win configs PF 0.22–0.63 | High win% ⇒ worse PF; unprofitable |
| **ORB breakout** (14 configs, full 499, in-sample) | 0/14 profitable | PF 0.78–0.86 | Same cost wall |

**Why they all fail — the cost wall.** Every concept clusters at **PF ~0.78–0.92**. On a 5-min
hold, STT + brokerage + slippage ≈ 8–12% drag — exactly the gap between PF ~0.9 and 1.0. No
entry *timing* closes that gap. NIFTY 500 5-min intraday is **negative-sum after realistic charges.**

**Win-rate vs profit is mechanically inverse** (proven IS+OOS): tightening targets to raise win
rate shrinks each win below the cost of a loss. A ≥70% win rate is achievable but *always* loses
money. Do not chase it — and note another AI/tool hits the same math, or ships in-sample noise.

Key OOS confirmations (last 3 months, unseen): mrD_scalp_t0.2 78.3% win / PF 0.50 / −₹16.4L;
mrB_t0.25 74.2% / 0.27 / −₹40.4L. Best-PF configs are the *low* win-rate ones (mrE_align_deep
36.9% win / PF 0.88) — still losing.

---

## 3. Environment (REQUIRED for every run)

- **Working dir:** `/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi`
- **Python:** `/root/Bismoy_new/bismoy/swing_screener/venv/bin/python3`
- **HOME override (mandatory):** all trading paths resolve via `~`; you MUST run with
  `HOME=/root/Bismoy_new/bismoy`. Without it, data/config paths break.
- Do **not**: create symlinks in `/root`, move loose scripts, or leave trading files in `/root/`.
- `swing_broker_tokens.json` is **sensitive** — never print/echo it.

Example invocation:
```bash
cd /root/Bismoy_new/bismoy/swing_screener/backtest_stockfi
HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 <script> ...
```

---

## 4. File inventory (what's here and why)

| File | Purpose | Keep? |
|---|---|---|
| `fetch_5m.py` | Angel SmartAPI 5-min puller (resumable, throttled) | ✅ tool |
| `stockfi_backtest.py` | Baseline engine + indicators + cost model + report. **Source of truth** for `_prep`, `_nifty_bias`, `calculate_intraday_charges`, sizing consts — reused everywhere | ✅ core |
| `stockfi_lab.py` | Parametrized lab: momentum + mean-reversion families, IS/OOS splits, `simulate()`, config grid, `load_data()` | ✅ tool |
| `orb_lab.py` | Opening-Range Breakout lab (reuses stockfi infra), IS/OOS, config grid | ✅ tool |
| `summary.json` | Baseline aggregate result | ✅ record |
| `trades.csv` | Baseline per-trade log (3.3M) | ✅ record |
| `orb_is.json` | ORB in-sample result set (14 configs) | ✅ record |
| `cache_5m/` | 501 pickles of 5-min bars (~9,300 bars/symbol) + `__NIFTY50__.pkl` (214M) | ✅ data |
| `logs/` | fetch logs | ✅ |

Deleted along the way (scratch + dead experiments): `stockfi_backtest_v2.py`,
`analyze_variants.py`, `trades_v2.csv`, `summary_v2.json`, all `lab_is/lab_oos_*.json`,
`orb_is.log`, `__pycache__/`, fetch scratch logs.

---

## 5. Key technical facts / gotchas

- **Data period:** 2026-03-18 → 2026-09-18 (~6 months). Splits (in `stockfi_lab.SPLITS`):
  `is` = 03-18→06-18, `oos` = 06-18→09-19, `full`.
- **Sizing / R:** `RISK_PER_TRADE = 2000` (1% of ₹2L), `MAX_POS_VALUE = 5×capital` (MIS ~5×).
  So ₹ P&L ≈ ₹2,000 × total-R. Always report R on *actual* rupee risk (shares × risk/share).
- **Cost model:** `intraday_paper_engine.calculate_intraday_charges(entry, exit, shares)["total"]`.
- **Index has ZERO volume** (Angel index candles) → VWAP is NaN. `_nifty_bias()` substitutes a
  session **TWAP** anchor. Stocks have real volume → real VWAP.
- **Angel getCandleData FIVE_MINUTE** ~90-day/request cap → chunk ~61-day windows; rate-limits on
  bursts → 1.5s spacing + backoff. Full 500-name pull ≈ 1h50m. **Throttle** — shared live session.
- **Validation discipline:** search on `is`, verify survivors on `oos`. Never fish in OOS for a
  config that failed IS (that's the overfitting trap the split prevents).

---

## 6. How to reproduce

```bash
cd /root/Bismoy_new/bismoy/swing_screener/backtest_stockfi
H="HOME=/root/Bismoy_new/bismoy"; PY=/root/Bismoy_new/bismoy/swing_screener/venv/bin/python3

# Baseline (writes trades.csv + summary.json + printed report)
env $H $PY stockfi_backtest.py

# Win-rate / mom+mean-rev lab — 23 configs, in-sample, all symbols
env $H $PY stockfi_lab.py --split is --stride 1 --out lab_is.json
# verify a survivor set out-of-sample
env $H $PY stockfi_lab.py --split oos --stride 1 --indices 18,4,0,17 --out lab_oos.json

# ORB lab — 14 configs, in-sample, all symbols
env $H $PY orb_lab.py --split is --stride 1 --out orb_is.json
# (--stride N subsamples symbols for a fast smoke test, e.g. --stride 25)
```
All three reproduce the same conclusion: no config with net > 0.

---

## 7. Recommended next steps (ranked)

1. **Swing / positional strategy (highest expected value).** Days-to-weeks holds → a single move
   is 3–10%+, so fixed costs amortize instead of dominating. This is where an edge can survive.
   Needs a *new* data fetch (daily and/or 60-min candles); then validate on the **same IS/OOS
   discipline**. The lab pattern in `stockfi_lab.py` (config grid + `load_data` + `evaluate` +
   split) ports directly to a swing timeframe.
2. **Harden the existing live intraday engine.** It's already marginally positive (≈ PF 1.06 on a
   thin sample). Improving sizing/filters there likely beats any new intraday entry, at less risk.
3. **Do NOT** keep tuning 5-min intraday entries or chase a ≥70% win rate. Three concepts × ~37
   configs already prove the cost wall. More of the same = re-confirming a known negative.

---

## 8. Open questions for whoever picks this up

- Is there budget/appetite to fetch daily + 60-min history for a swing backtest? (main new work)
- Should the live engine's current logic be shared so it can be hardened rather than replaced?
- Any constraint on holding overnight (margin, gap risk) that would rule out swing?
