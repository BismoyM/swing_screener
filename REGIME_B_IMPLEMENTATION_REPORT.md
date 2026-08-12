# REGIME_B_IMPLEMENTATION_REPORT

**Date:** 2026-08-12  
**Decision basis:** REGIME_EXIT_IMPACT_REPORT.md (18-month study)  
**Authorized by:** Human review after impact study

---

## 1. Exact code path changed

**File:** `paper_risk.py` — function `check_exit_conditions()`

**Section:** "Market Regime deterioration" block (~line 532)

---

## 2. Before / After

### BEFORE (Variant A — production until 2026-08-12)

```python
if market_regime == "BEAR" and not t1_hit:
    unrealised_pct = ...
    if unrealised_pct <= 0:
        exits.append({
            "type":   "REGIME",       # ← force-closes all shares
            "shares": shares_open,    # ← full position closed
            ...
        })
    else:
        exits.append({"type": "REGIME_WATCH", "shares": 0, ...})
```

Effect: any position with `unrealised_pct <= 0` during a BEAR regime day was
immediately force-closed, regardless of whether its stop had been hit.

### AFTER (Variant B — 2026-08-12 onwards)

```python
if market_regime == "BEAR":
    unrealised_pct = ...
    exits.append({
        "type":   "REGIME_WATCH",   # ← advisory only, no close
        "shares": 0,                # ← zero shares closed
        ...
    })
```

Effect: BEAR regime is recorded as a watch signal. No force-close.
Positions continue to be managed by their own stop/target/trailing logic.

---

## 3. What is unchanged

| Behaviour | Status |
|---|---|
| BEAR threshold `score <= -1` | **UNCHANGED** |
| BULL threshold `score >= 3` | **UNCHANGED** |
| Regime scoring formula (s1/s2/s3/s4) | **UNCHANGED** |
| New entry blocked when BEAR (`validate_entry` Rule 4) | **UNCHANGED** — BEAR still blocks all new longs |
| Stop-loss exit | **UNCHANGED** |
| T1 / T2 / T3 target exits | **UNCHANGED** |
| Trailing-stop logic | **UNCHANGED** |
| TIME exit (max 60 days) | **UNCHANGED** |
| VIVEK, OUR, Confluence, Phase 9 | **UNCHANGED** |
| Position sizing, risk parameters | **UNCHANGED** |
| Broker / live trading | **UNCHANGED** |

---

## 4. Evidence from impact study

| Metric | Value |
|---|---|
| Historical REGIME force-closes (18 months) | 6 |
| Force-close helped (avoided deeper loss) | 1 |
| Force-close hurt (cut off recovery) | 2 |
| NEUTRAL (negligible difference) | 3 |
| Net P&L difference vs riding to stop | −₹3,580 in favour of NOT force-closing |
| Today's trigger | Nifty -0.45% below EMA200, RSI 62.3 → score -1 → BEAR |

---

## 5. Tests added

**File:** `tests/test_regime_exit_impact.py` (7 new tests appended)

| Test | Verifies |
|---|---|
| `test_bear_regime_does_not_force_close_existing_position` | No REGIME exit in BEAR |
| `test_bear_regime_emits_regime_watch_not_force_close` | REGIME_WATCH emitted, shares=0 |
| `test_bear_regime_watch_profitable_position` | Watch fires even when position is +ve |
| `test_stop_still_exits_in_bear_regime` | Stop-loss still works normally |
| `test_target1_still_exits_in_bear_regime` | T1 still works normally |
| `test_bull_sideways_unchanged` | No REGIME/REGIME_WATCH in BULL or SIDEWAYS |
| `test_validate_entry_still_blocks_new_entry_in_bear` | New entries still blocked |

---

## 6. Regression result

```
tests/test_regime_exit_impact.py   16 passed  (9 prior + 7 new)
tests/                            331 passed  (0 failures, 0 regressions)
```

---

## 7. Explicit confirmations

✅ **BEAR still blocks NEW entries** — `validate_entry()` Rule 4 unchanged:
   `market_regime == "BEAR" and rules.get("max_positions", 0) == 0 → return False`

✅ **BEAR no longer force-closes EXISTING positions** — `check_exit_conditions()`
   now emits only `REGIME_WATCH` (shares=0) regardless of unrealised P&L.

✅ **Existing positions exit normally via stop/target/trailing** — all other exit
   logic in `check_exit_conditions()` is intact and runs first.

---

## 8. Frozen

This change is now frozen. The BEAR threshold remains `score <= -1`.
Do not change the threshold until a separate study with a new authorization.
