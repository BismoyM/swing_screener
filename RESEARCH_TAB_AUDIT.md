# RESEARCH_TAB_AUDIT.md
# Phase 11 — Phase 0 Audit
# Generated: 2026-08-12

---

## 1. DASHBOARD.PY ANCHOR

| Item | Value |
|---|---|
| Tab label | `"Research"` |
| Tab variable | `tab_research` |
| Label defined | line 1456 |
| Variable unpacked | line 1464 |
| Block start | line 5897 |
| Block end | line 6097 (before TAB 15 — Strategy Center) |
| Total lines | ~200 lines |

---

## 2. WHAT THE CURRENT RESEARCH TAB ACTUALLY DOES

The current Research tab is a **symbol browser for `strategy.vivek_equity_tool`**.

It does:
- Paginates over WATCHLIST (20 symbols per page)
- For each symbol: calls `get_vivek_state(df)` to get EMA10, EMA20, SMA40, ATR40, Trend, Signal
- Shows an expander per symbol with the indicator strip + recent non-HOLD signals table
- Provides a text filter and a signal filter (All / BUY / Golden Cross / SELL / Close)
- Has a single warning banner at the top

It does **NOT** do:
- Show OUR strategy signals
- Show Confluence comparison
- Show any Phase 5–10 research progression
- Show Phase 8 genuine OOS results
- Show Phase 10 SMA200 results
- Show Phase 9 forward paper trading status
- Explain the two-strategy architecture
- Distinguish VIVEK (primary) from OUR (research/shadow)

---

## 3. DATA SOURCES USED BY THE CURRENT RESEARCH TAB

| Source | Used? | Call |
|---|---|---|
| `strategy.vivek_equity_tool.get_vivek_state()` | ✅ YES | Per-symbol indicator state |
| `strategy.vivek_equity_tool.generate_vivek_signals()` | ✅ YES | Per-symbol signal history table |
| `get_candles(sym, interval="1d", days=60/200)` | ✅ YES | OHLCV for vivek_equity_tool |
| `market_data.is_market_open()` | ✅ YES | To drop live candle |
| OUR strategy / `opportunity_finder.py` | ❌ NONE | |
| Confluence | ❌ NONE | |
| `phase9.db` | ❌ NONE | |
| Phase 5 edge trigger results | ❌ NONE | |
| Phase 6 exit isolation results | ❌ NONE | |
| Phase 7 championship results | ❌ NONE | |
| Phase 8 OOS results | ❌ NONE | |
| Phase 10 SMA200 report | ❌ NONE | |
| Paper trading DB | ❌ NONE | |

---

## 4. DATA SOURCE STATUS FOR EACH REQUIRED SECTION

### Phase 8 — Genuine OOS
- `PHASE8_OOS_VALIDATION_REPORT.md` → **DOES NOT EXIST**
- `phase7_strategy_championship.py` → **BROKEN** (`ModuleNotFoundError: phase4_fair_comparison`)
- The numbers in the spec (VIVEK: 141 trades, PF 2.19, Net P&L ₹367,600; OUR: 381 trades, PF 1.36, Net P&L ₹217,006) **cannot be traced to any committed file in the repo**
- Per Phase 3 data integrity rules: must show `"Data unavailable"` — do NOT hard-code unverified numbers

### Phase 10 — SMA200 OOS
- `PHASE10_SMA200_OOS_REPORT.md` → **EXISTS and is canonical** (run date 2026-08-11)
- Verified numbers:

| Metric | VIVEK BASELINE | VIVEK+SMA200 |
|---|---|---|
| Period | 2025-01-01 → 2026-08-11 | same |
| Trade count | 250 | 63 |
| Win rate | 38.8% | 41.3% |
| Profit factor | 1.64 | 1.96 |
| Expectancy | ₹1,441 | ₹2,319 |
| Net P&L | ₹360,216 | ₹146,123 |
| Max drawdown | ₹-70,987 | ₹-38,183 |
- Decision: **OOS INCONCLUSIVE** (explicitly stated in report)
- SMA200 is NOT enabled in VIVEK paper trading (confirmed: paper runner unmodified)

### Phase 9 — Forward Paper
- `phase9.db` → **EXISTS** (SQLite, read-only access safe)
- Current state: 0 VIVEK open/pending positions, 1 OUR shadow signal (ABDL, score 66, HOLD), 1 run_log row
- **Already shown in Strategy Center tab (tab 15)**
- Research tab must not duplicate this but may reference it for context

### Phase 5 — Edge Trigger
- `phase5_edge_trigger.py` → **DOES NOT EXIST** as standalone file (referenced by phase7 which is broken)
- No report file exists

### Phase 6 — Exit Isolation
- `phase6_exit_isolation.py` → **DOES NOT EXIST** (was referenced in previous session as pending run)
- No report file exists

### Phase 7 — Strategy Championship
- `phase7_strategy_championship.py` → **EXISTS but BROKEN** (imports missing `phase4_fair_comparison`)
- No report file (`PHASE7_REPORT.md`) exists

### OUR Signals
- `strategies/our_strategy.py` → EXISTS
- `opportunity_finder.py` → EXISTS and is the live OUR signal generator
- `phase9.db.p9_our_shadow` → EXISTS and contains OUR shadow signals

### VIVEK Signals
- `strategy/vivek_equity_tool.py` → EXISTS (what Research tab currently shows)
- `vivek_paper_runner.py` → EXISTS (paper trading runner)
- `phase9.db.p9_vivek_positions` → EXISTS (Phase 9 paper positions)

### Confluence
- No `confluence_service.py` or `confluence.py` found in root or strategies/
- Confluence is computed ad-hoc in `strategy_center_ui.py` (tab 15) by comparing vivek_syms ∩ our_syms
- No standalone module

---

## 5. STALE / INCORRECT TERMINOLOGY FOUND

| Location | Line (in tab block) | Issue |
|---|---|---|
| Warning banner text | +14 | "Do not act on these signals until **backtest comparison is complete**" — implies comparison is pending; it has been done (Phase 7/10) |
| Signal filter label | +42 | `"BUY / Golden Cross"` — conflates VEQ plain BUY with CONFIRMED_BUY; plain BUY is NOT a paper trade trigger |
| Warning banner | +5 | "Research Strategy" (singular) — doesn't clarify this is VIVEK; reader can't tell if it's OUR or VIVEK |
| No mention anywhere | — | No distinction between VIVEK (primary, paper) vs OUR (shadow, no positions) |
| No mention anywhere | — | Confluence never mentioned |
| No mention anywhere | — | SMA200 never mentioned as research-only |

**Stale claims from the spec list — status in current tab:**

| Claim | Present? |
|---|---|
| "three strategies" | NOT PRESENT |
| "OUR strategy / VIVEK strategy / Confluence strategy" | NOT PRESENT (no multi-strategy framing at all) |
| "SMA200 validated" | NOT PRESENT |
| "SMA200 production" | NOT PRESENT |
| "OUR and VIVEK equally actionable" | NOT PRESENT |
| BUY where source is research/shadow | ✅ PRESENT — filter label "BUY / Golden Cross" is VEQ BUY, not CONFIRMED_BUY |
| Old Phase 7 OOS claims | NOT PRESENT (nothing shown) |
| Outdated PF/P&L numbers | NOT PRESENT (no numbers shown) |

---

## 6. PROPOSED UI CHANGES

The Research tab needs to be **completely rebuilt** within the same `with tab_research:` block. The current implementation is a symbol browser — useful but misnamed and missing all research context.

### Proposed structure for the rebuilt tab:

```
Section A — Strategy Status Card
  VIVEK PRIMARY / PAPER | OUR RESEARCH / SHADOW | CONFLUENCE COMPARISON | SMA200 RESEARCH

Section B — Live Paper Status (reads phase9.db, read-only)
  VIVEK paper: N open, M closed, Realized P&L ₹X
  [Already in Strategy Center — show summary only + link to Strategy Center tab]

Section C — Historical Validation
  Phase 8 — Genuine OOS:
    VIVEK: Data unavailable (PHASE8_OOS_VALIDATION_REPORT.md not present)
    OUR: Data unavailable (same)
  Phase 10 — SMA200 (reads PHASE10_SMA200_OOS_REPORT.md):
    VIVEK BASELINE: 250 trades, PF 1.64, Net P&L ₹360,216
    VIVEK+SMA200: 63 trades, PF 1.96, Net P&L ₹146,123
    Verdict: OOS INCONCLUSIVE — SMA200 NOT in production

Section D — Research Progression Timeline
  Phase 5 → Phase 6 → Phase 7 → Phase 8 → Phase 9 → Phase 10
  Each shows: status (BROKEN / DATA UNAVAILABLE / ONGOING / INCONCLUSIVE)

Section E — Strategy Comparison Table
  OUR vs VIVEK: Role / Entry / Paper / OOS / Current status

Section F — Confluence Explanation
  AGREE / VIVEK ONLY / OUR ONLY / NO SIGNAL
  "Confluence does NOT generate trades"

Section G — VIVEK Signal Browser (current implementation, kept)
  Same paginated symbol browser, BUT:
  - Fix filter label: "CONFIRMED_BUY" instead of "BUY"
  - Or retitle: "VIVEK Indicator Browser — Research View"
```

---

## 7. FILES THAT WOULD BE MODIFIED

| File | What changes |
|---|---|
| `dashboard.py` | Replace `with tab_research:` block (lines 5897–6097) with import of new module |
| `research_tab_ui.py` | **NEW FILE** — all Research tab rendering logic (per ADR-011) |
| `tests/test_research_tab_ui.py` | **NEW FILE** — 14 minimum tests |

---

## 8. FILES EXPLICITLY PROTECTED FROM MODIFICATION

Per Phase 11 safety rules — must not touch:

- `opportunity_finder.py`
- `strategy/vivek_equity_tool.py`
- `vivek_paper_runner.py`
- `paper_engine.py`
- `phase9_paper_trading.py`
- `phase10_sma200_oos.py`
- `phase7_strategy_championship.py`
- `backtest.py`
- `strategies/our_strategy.py`
- `strategies/vivek_strategy.py`
- All other dashboard tabs (tabs 1–13, 15)

---

## 9. REGRESSION BASELINE

**Current passing tests: 295**

All 295 must remain green after implementation. New tests must pass on top.

---

## 10. KEY DESIGN DECISIONS FOR AUTHORIZATION

Before proceeding to Phase 1, the following decisions need confirmation:

**D1 — Phase 8 numbers:** No `PHASE8_OOS_VALIDATION_REPORT.md` exists. The numbers in the spec (141/381 trades, PF 2.19/1.36) are not traceable. Show as `"Data unavailable"` unless user can provide/generate the report.

**D2 — Phase 9 duplication:** Forward paper data is already in Strategy Center (tab 15). Research tab will show a summary card only (not duplicate the full UI). Confirm?

**D3 — VIVEK signal browser:** Keep the current symbol browser in Section G (useful tool) but relabel "BUY / Golden Cross" as "CONFIRMED_BUY" to avoid confusing VEQ plain BUY with the paper trigger. Confirm?

**D4 — Phase 10 report parsing:** Read `PHASE10_SMA200_OOS_REPORT.md` at runtime (parse MD table) or hard-code the canonical numbers from the verified report? Hard-coding is simpler and more reliable since the report won't change.

---

## PHASE 0 COMPLETE — AWAITING AUTHORIZATION
