# Vivek Strategy — Structure Filter Audit
*Run date: 2026-08-11 | CORRECTED VIVEK implementation (commit b613250)*
*RESEARCH ONLY — not connected to live or paper trading*

---

## 1. Structure Filter — Exactly What Is Implemented

**Question asked:** What conditions constitute the current structure filter?

| Question | Answer |
|---|---|
| Condition | `Close > SMA200` (daily 200-period simple moving average) |
| Monthly trend structure (higher highs/lows)? | ❌ NOT implemented |
| Weekly swing-low integrity? | ❌ NOT implemented |
| Multi-timeframe? | ❌ No — uses the same daily chart as all other indicators |
| Applied at signal bar or earlier? | At signal bar (index `i` in the trade loop) |
| Future information leak? | ✅ None — `rolling(200).mean()` uses only bars 0..i |
| In `vivek_paper_runner.py`? | ❌ NOT in the paper runner |
| In `phase9.db` / live paper system? | ❌ NOT in any live system |
| Where it IS implemented? | `strategy_comparator.py` only (research tool) |

### Exact implementation (strategy_comparator.py line 299–302)

```python
df['Structure_OK'] = df['Close'] > df['Close'].rolling(200).mean()
```

Evaluated at the signal bar. Entry is at next bar's open — the filter does
not see the entry bar's price. No future information.

### What it is NOT

The Vivek webinar describes a richer structure requirement:
- Monthly chart: stock in uptrend (higher highs, higher lows)
- Weekly chart: prior swing low not broken

What is implemented is a **single-timeframe daily SMA200 proxy**. It captures
a rough approximation of "stock above long-term average" but does not verify
swing-structure integrity on higher timeframes.

**This is documented as a proxy, not a full implementation of Vivek's filter.**

---

## 2. Implemented vs Validated — Explicit Statement

| Label | Status |
|---|---|
| ✅ IMPLEMENTED | `Close > SMA200` gate exists in `strategy_comparator.py` |
| ✅ NO FUTURE LEAK | Confirmed by rolling(200) mechanics |
| ⏳ IN-SAMPLE ONLY | All numbers below are on the same 20-symbol alphabet slice used throughout development |
| ❌ NOT VALIDATED | No out-of-sample test on genuinely unseen symbols or unseen time period |
| ❌ NOT IN PAPER RUNNER | `vivek_paper_runner.py` runs without the filter |

---

## 3. Comparator Results — Full Before/After Table

Implementation: **CORRECTED VIVEK** (commit b613250, 2026-08-11)
Symbols: WATCHLIST[:20] (alphabetical, not quality-filtered)
Position size: ₹50,000 fixed | Slippage: 0.1% per side | TxnCost: ₹20/side
Entry: next-day open after signal | Exit: next-day open after exit signal

### 3.1 All windows

| Window | Filter | Trades | Win rate | PF | Expectancy | Net P&L | Max DD | Avg hold |
|---|---|---|---|---|---|---|---|---|
| 30d | OFF | 4 | 50.0% | 0.24 | ₹−946 | ₹−3,783 | ₹−4,988 | 20.0d |
| 30d | ON | 1 | 100.0% | ∞ | ₹68 | ₹68 | ₹0 | 25.0d |
| 60d | OFF | 16 | 62.5% | 3.67 | ₹2,174 | ₹34,789 | ₹−5,185 | 35.3d |
| 60d | ON | 9 | 66.7% | 3.80 | ₹1,753 | ₹15,774 | ₹−5,185 | 37.3d |
| 90d | OFF | 20 | 55.0% | 2.45 | ₹1,483 | ₹29,665 | ₹−8,255 | 32.2d |
| 90d | ON | 11 | 54.5% | 1.92 | ₹930 | ₹10,233 | ₹−8,255 | 33.5d |
| 180d | OFF | 40 | — | — | — | ₹6,631 | — | — |
| 180d | ON | 11 | 63.6% | 2.02 | ₹994 | ₹10,233 | ₹−8,255 | 33.7d |

### 3.2 Critical observations

**The filter does NOT consistently improve net P&L across windows:**

- **30d:** Filter ON: ₹68 vs Filter OFF: ₹−3,783 → filter wins (but 1 trade, meaningless)
- **60d:** Filter ON: ₹15,774 vs Filter OFF: ₹34,789 → **filter LOSES by ₹19,015**
- **90d:** Filter ON: ₹10,233 vs Filter OFF: ₹29,665 → **filter LOSES by ₹19,432**
- **180d:** Filter ON: ₹10,233 vs Filter OFF: ₹6,631 → filter wins by ₹3,602

The PF is higher with the filter in some windows, but absolute P&L is lower
because the filter reduces trade count dramatically (44–75% reduction).
Higher PF + fewer trades ≠ better outcome.

---

## 4. Removed Trade Audit (180-day window)

This is the definitive test of whether the filter removes genuine losers.

```
Filter OFF:  40 trades,  net P&L = ₹6,631
Filter ON:   11 trades,  net P&L = ₹10,233
Removed:     29 trades
```

### Breakdown of 29 removed trades

| Category | Count | Net P&L |
|---|---|---|
| Losers removed (loss avoided) | 19 | −₹48,169 |
| Winners removed (profit foregone) | 10 | +₹44,567 |
| **Net benefit of filter** | 29 | **−₹3,602** |

The filter removed 19 losers (₹48,169 loss avoided) but also removed 10 winners
(₹44,567 profit foregone). **Net benefit: only ₹3,602 across 29 trades.**

### Full removed trade list (sorted worst to best)

| Symbol | Entry date | P&L | Outcome | Hold |
|---|---|---|---|---|
| ACI | 2026-03-24 | ₹−5,786 | LOSS | 52d |
| ABLBL | 2026-04-16 | ₹−4,465 | LOSS | 47d |
| AADHARHFC | 2026-03-18 | ₹−3,792 | LOSS | 6d |
| AARTIPHARM | 2026-04-16 | ₹−3,758 | LOSS | 43d |
| ABREL | 2026-04-13 | ₹−3,389 | LOSS | 36d |
| AARTIIND | 2026-03-13 | ₹−2,906 | LOSS | 12d |
| ACI | 2026-07-17 | ₹−2,841 | LOSS | 21d |
| ABFRL | 2026-04-21 | ₹−2,825 | LOSS | 45d |
| ACE | 2026-04-15 | ₹−2,574 | LOSS | 50d |
| 3MINDIA | 2026-04-29 | ₹−2,430 | LOSS | 15d |
| ACC | 2026-07-07 | ₹−2,401 | LOSS | 35d |
| AADHARHFC | 2026-04-16 | ₹−2,381 | LOSS | 33d |
| ABFRL | 2026-08-05 | ₹−2,148 | LOSS | 6d |
| ACC | 2026-05-29 | ₹−1,951 | LOSS | 5d |
| 63MOONS | 2026-04-17 | ₹−1,409 | LOSS | 41d |
| ABBOTINDIA | 2026-03-06 | ₹−1,368 | LOSS | 13d |
| ABBOTINDIA | 2026-05-08 | ₹−878 | LOSS | 31d |
| AAVAS | 2026-04-16 | ₹−603 | LOSS | 47d |
| 360ONE | 2026-04-17 | ₹−265 | LOSS | 76d |
| AARTIIND | 2026-04-21 | ₹226 | WIN | 48d |
| AARTIDRUGS | 2026-04-17 | ₹723 | WIN | 63d |
| ABBOTINDIA | 2026-07-14 | ₹1,137 | WIN | 28d |
| ABCAPITAL | 2026-04-13 | ₹2,063 | WIN | 60d |
| 20MICRONS | 2026-04-17 | ₹2,112 | WIN | 115d |
| ABREL | 2026-06-29 | ₹2,368 | WIN | 43d |
| AARTIDRUGS | 2026-07-06 | ₹6,607 | WIN | 36d |
| ACE | 2026-06-16 | ₹7,080 | WIN | 56d |
| ABDL | 2026-04-15 | ₹10,671 | WIN | 113d |
| AARTIPHARM | 2026-06-25 | ₹11,580 | WIN | 47d |

### What the removed trade list reveals

**Regime pattern:** The majority of losers removed are from the March–May 2026
window (stocks below SMA200 during the April 2026 correction). The majority
of winners removed are from the June–August 2026 recovery.

This creates a systematic pattern: the SMA200 filter blocks entries during
corrections → misses both the capitulation losers AND the recovery winners.
The recovery winners (ABDL +₹10,671, AARTIPHARM +₹11,580, ACE +₹7,080) are
large, which is why the filter's net P&L benefit is only ₹3,602 despite
blocking 19 losers.

**This is a regime-dependency risk.** In a trending-up market (all stocks
above SMA200), the filter adds nothing. In a V-shaped correction-and-recovery,
the filter removes losers from the correction but also large winners from the
recovery. The net effect is modest.

---

## 5. Answering the Original Questions

### What exact monthly condition was used?
No monthly condition. The filter is daily SMA200 only.

### What exact weekly condition was used?
None. Single-timeframe daily only.

### Was the filter available before the entry? No future leak?
✅ Confirmed. `rolling(200).mean()` at bar `i` uses only bars 0..i.

### What historical period was used?
The 180d window is approximately 2026-02-11 to 2026-08-11. This overlaps with
the same symbols and period used throughout development (discovery window).

### Was the period already used to discover the filter?
**Almost certainly yes.** This is the same WATCHLIST[:20] alphabetical slice
used in all prior analysis. These numbers are IN-SAMPLE.

### How many trades were removed? Winners vs losers?
29 removed: 10 winners (₹44,567), 19 losers (₹48,169). Net: −₹3,602 benefit.

### Did improvement come from removing catastrophic losers?
Partially. The largest loss removed was ₹−5,786. But the largest winner
removed was ₹+11,580. No catastrophic single-trade blocker.

### Does it work on genuinely unseen data?
**Unknown. Not yet tested.** Required before any claim of validation.

### Does it work across different market regimes?
**Unknown.** The current sample is one regime (April 2026 correction into
August 2026 recovery). The filter appears regime-dependent.

---

## 6. Verdict

### ✅ IMPLEMENTED
`Close > SMA200` gate exists in `strategy_comparator.py` with no future leak.

### ❌ NOT VALIDATED
The in-sample evidence is weak:
- Net P&L benefit: only ₹3,602 across 29 removed trades
- PF improves in some windows but reduces absolute P&L in 60d and 90d
- Winners removed are large (₹11,580, ₹10,671, ₹7,080) — filter likely
  regime-dependent
- Same discovery window = cannot separate IS from OOS
- 11 trades in the kept set = statistically too small for reliable claims

### What this changes about Phase 10

The Phase 10 spec remains intact. The OOS test (2025-01-01 to present,
genuinely unseen symbols) is required before any claim of validation.

**Do not add the SMA200 gate to `vivek_paper_runner.py`.**

The `VIVEK_STRATEGY_ANALYSIS.md` PF 1.92 vs 0.99 finding and the
`VIVEK_STRATEGY_VALIDATION.md` "RESOLVED" status both describe an
IMPLEMENTATION, not a VALIDATED improvement. The documentation should
distinguish these labels.

---

## 7. FutureWarning to Fix (minor, not urgent)

The CORRECTED VIVEK implementation emits a pandas FutureWarning on every call:

```
strategy/vivek_equity_tool.py:215: FutureWarning: Downcasting object dtype
arrays on .fillna, .ffill, .bfill is deprecated
```

Fix: add `.infer_objects(copy=False)` after `.fillna(False)` at line 215.
Does not affect results — cosmetic only.

---

*This document supersedes the "RESOLVED" label in VIVEK_STRATEGY_VALIDATION.md Section 14.*
*Structure filter status: IMPLEMENTED (strategy_comparator.py only), NOT VALIDATED.*
