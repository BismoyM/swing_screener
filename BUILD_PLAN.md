# BUILD PLAN — NSE Swing Screener Premium UI

**Branch:** `ui/premium-redesign`
**Worktree:** `~/Documents/Personal/swing_screener_ui/`
**Updated:** 2026-08-04

---

## Current Status Snapshot

| # | Tab | Lines | Sprint | Status |
|---|-----|-------|--------|--------|
| 1 | Home | 547 | 1.8 | ✅ Frozen |
| 2 | Market | 129 | — | ⚪ Original (skip for now) |
| 3 | Screener | 858 | 2 | ✅ Frozen |
| 4 | Entry | 8 (dispatcher) | 3 | ✅ Frozen |
| 5 | Portfolio | 513 | — | 🔴 Needs rebuild |
| 6 | Journal | 275 | — | 🟡 Needs upgrade |
| 7 | IPO | 168 | — | 🟡 Needs upgrade |
| 8 | Paper Trading | 874 | — | 🔴 Needs rebuild |
| 9 | System Health | 95 | — | 🟢 Passable (low priority) |

**Infrastructure:**

| Item | Status |
|------|--------|
| `ui_components.py` (17 functions) | ✅ Built |
| `PLATFORM_V2_DESIGN.md` (498 lines) | ✅ Research-verified |
| `COMPONENT_CATALOG.md` (15 components) | ✅ Documented |
| CSS token system in `dashboard.py` | ✅ Live |
| Python 3.9 constraint | Must be respected throughout |

---

## The Rule (applies to every sprint below)

```
Every new UI pattern → ui_components.py FIRST
                     → consumed by tab SECOND
                     → zero new inline HTML/CSS in dashboard.py
```

---

## Sprint 4 — Portfolio Command Center
**Target:** Rebuild `with tab_portfolio:` (lines 2820–3333, 513 lines)
**Blocker:** Extend `ui_components.py` first (see Phase 0 below)

### Phase 0 — Extend `ui_components.py` (prerequisite, ~1 session)

Add these functions to `ui_components.py` before writing any Portfolio HTML:

| Function | Description | Source in COMPONENT_CATALOG.md |
|----------|-------------|--------------------------------|
| `score_ring(score, size, label)` | SVG progress ring (0–100) | Component 1 |
| `metric_card(label, value, sub, variant, glow)` | Single KPI with variant colouring | Component 2 |
| `section_header(title, count, action)` | Thin all-caps divider + badge + action link | Component 3 |
| `status_badge(text, override_color)` | Auto-coloured pill (BULL/GO/EXIT/HOLD…) | Component 4 |
| `journey_bar(stop, entry, cmp, t1, t2)` | 5-zone price progress bar | Component 5 |
| `alert_row(title, value, variant)` | Left-bordered intelligence alert | Component 6 |
| `glass_panel(content_html, glow_color)` | Frosted-glass hero container | Component 7 |
| `kpi_strip(cells)` | Horizontal N-cell metric row | Component 9 |
| `sparkline(prices, width, height)` | Tiny SVG line chart | Component 10 |
| `empty_state(icon, title, subtitle, cta)` | Zero-data placeholder | Component 11 |
| `ai_card(positive, warnings)` | AI bullet insight panel | Component 12 |
| `sector_bars(allocations)` | Horizontal sector allocation bars | Component 13 |
| `skeleton(width, height, radius)` | Shimmer loading placeholder | Component 15 |

All templates are already written in `COMPONENT_CATALOG.md` — copy, adapt to our token names, add to `ui_components.py`.

**Verification after Phase 0:**
```bash
python3 -c "import ui_components; print('ok')"
python3 -m py_compile dashboard.py
```

---

### Phase 1 — Portfolio layout sections

**Data sources already loaded at tab top:**
```python
_pf_trades        = _load_portfolio()      # journal open trades
_pf_holdings_adv  = _load_holdings()      # holdings advisor actions
_pf_eod           = session_state eod     # end-of-day data (optional)
_pf_market, _pf_dd, _pf_cap_alloc = _load_market()
```

**Section 1 — Hero Strip** (glass panel, full width)
```
┌─────────────────────────────────────────────────────────┐
│  Portfolio Value   Today MTM   Unrealised P&L   Cash    │  ← kpi_strip()
│  ₹2,17,115        +₹1,240     +₹8,450         ₹82,885  │
│  ▓▓▓▓▓▓▓▓▓▓▓▓▓░░░  Capital deployment bar (72.4%)      │
└─────────────────────────────────────────────────────────┘
```
- Use `glass_panel()` wrapper + `kpi_strip()` inside
- Capital bar: green (deployed) + grey (cash) stacked horizontal bar
- Glow color driven by MTM sign: `--shadow-gain` or `--shadow-loss`

**Section 2 — Journal Positions** (open trades from `_load_portfolio()`)
```
For each trade:
  position_card(trade, eod_data)
    ├─ Symbol · Setup type · Days held
    ├─ Entry / CMP / MTM % (metric_card variant)
    ├─ journey_bar(stop, entry, cmp, t1, t2)
    └─ status_badge(verdict)
```
- If no trades: `empty_state("📭", "No open trades", "All cash deployed in holdings", "")`

**Section 3 — Holdings Grid** (2-column, from `HOLDINGS_META` + `_load_holdings()`)
```
For each holding:
  holding_card(symbol, meta, advisor_action)
    ├─ Symbol · Qty · Entry price
    ├─ Unrealised % (coloured by sign)
    ├─ status_badge(action)  ← ADD / HOLD / WATCH / EXIT
    └─ alert_row if EXIT
```

**Section 4 — Right sidebar** (`st.columns([2, 1])`)
```
Left (2/3):  Positions + Holdings (sections 2–3)
Right (1/3): Intelligence panel
  ├─ section_header("Intelligence")
  ├─ alert_row("Best performer", symbol + pct, "gain")
  ├─ alert_row("Weakest", symbol + pct, "loss")
  ├─ alert_row("Near stop", symbol, "warn")  if near_stop
  ├─ spacer()
  ├─ section_header("Allocation")
  ├─ sector_bars(sector_allocations)
  └─ Capital map: Holdings % / Journal % / Cash %
```

**Section 5 — All-time Stats** (collapsible expander)
```
st.expander("Performance Stats")
  kpi_strip([
    ("Win Rate",    f"{wr:.0f}%",    ""),
    ("Total P&L",   inr(total_pnl), ""),
    ("Avg R",       f"{ar:.2f}R",   ""),
    ("Max DD",      pct(dd_pct),    ""),
    ("Trades",      str(n_trades),  ""),
  ])
```

---

## Sprint 5 — Paper Trading Rebuild
**Target:** Rebuild `with tab_paper:` (lines 3776–4650, 874 lines)
**After:** Sprint 4 complete

Current state: complex, working, but no visual polish. Uses raw `st.columns`, `st.metric`, `st.dataframe`.

**Sections to build:**

**Section 1 — Mode Control Bar** (keep `@st.fragment` wrapper — DO NOT TOUCH broker_safety imports)
```
[Kill Switch]  [Mode: PAPER🟢]  [Daily Risk Bar: ▓▓▓░ 42%]  [Refresh] [Signal] [Rebalance] [Pause]
```
- Keep all button callbacks exactly as-is
- Only change: wrap the display HTML with our component tokens
- `mode_badge()` from design system (LIVE=red pulse, PAPER=grey, SEMI_AUTO=amber)

**Section 2 — Paper Portfolio Hero**
```
glass_panel(
  kpi_strip([Capital, Cash, P&L, Win Rate, Trades Today])
)
```

**Section 3 — Open Positions Table**
```
For each paper position:
  position_card(trade, paper_eod)
    ├─ Symbol · Qty · Entry
    ├─ CMP · MTM · % change
    └─ journey_bar(stop, entry, cmp, t1, t2)
```

**Section 4 — Paper Signals** (entry candidates)
```
For each signal:
  trade_card(signal)  ← same component as Screener tab
```

**Section 5 — Paper Analytics** (expander)
```
kpi_strip([Win Rate, Profit Factor, Avg R, Max DD, Total P&L])
Monthly P&L bar chart (Plotly, plotly_layout())
Setup breakdown table
```

---

## Sprint 6 — Journal Upgrade
**Target:** Upgrade `with tab_journal:` (lines 3333–3608, 275 lines)
**After:** Sprint 5 complete

Current: functional but raw. Uses `_animated_stat_hero()` iframe + `st.dataframe`.

**Changes:**
1. Replace `_animated_stat_hero()` iframe with `kpi_strip()` (simpler, no iframe jank)
2. Replace `st.dataframe` trade table with styled HTML table (mono font, coloured P&L)
3. Add `empty_state()` for zero-trades case
4. Monthly P&L: keep Plotly bar chart, apply `plotly_layout()`
5. Setup breakdown: `sector_bars()` reused as setup bars

---

## Sprint 7 — IPO Upgrade
**Target:** Upgrade `with tab_ipo:` (lines 3608–3776, 168 lines)
**After:** Sprint 6 complete

Current: functional 2-column card grid. Already uses `section_pill()`.

**Changes:**
1. Replace inline `_ipo_cards()` HTML with standardised card using component tokens
2. Replace `_action_color()` local def with imported `action_color()` from `ui_components.py`
3. Add `empty_state()` for no IPOs case
4. Add `skeleton()` placeholders during load

---

## Sprint 8 — Design Consistency Pass
**Target:** All 9 tabs use the same token vocabulary
**After:** Sprints 4–7 complete

Audit checklist per tab:
- [ ] All section headers use `section()` from `ui_components.py`
- [ ] All spacers use `spacer()` from `ui_components.py`
- [ ] All KPI cells use `kpi()` from `ui_components.py`
- [ ] No hardcoded hex colours outside `ui_components.py`
- [ ] All Plotly charts use `plotly_layout()`
- [ ] All signal rows use `signal_row()` from `ui_components.py`
- [ ] All warn boxes use `warn_card()` from `ui_components.py`
- [ ] All HR separators use `hr_divider()` from `ui_components.py`
- [ ] `tabular-nums` on all price/number spans
- [ ] `font-family: var(--font-mono)` on all data values

---

## Phase B — Backend Enhancements
**Start:** After all UI sprints frozen

| ID | Feature | File | Priority | Description |
|----|---------|------|----------|-------------|
| `portfolio-risk` | Portfolio-level risk metrics | `decision_engine.py` | HIGH | Heat (COOL/WARM/HOT), open risk %, correlation |
| `sector-count` | Max 3 stocks per sector | `opportunity_finder.py` | HIGH | Reject 4th stock in same sector |
| `dedup` | Duplicate exposure check | `opportunity_finder.py` | HIGH | Block same-sector + similar-momentum combos |
| `let-winners` | 30/25/45 position sizing | `risk.py` | MEDIUM | Differentiate sizing by conviction tier |
| `holding-engine` | Holding thesis evaluator | `holdings_advisor.py` | MEDIUM | Score deterioration → EXIT signal |
| `trade-status` | Trade status progression | `journal.py` | MEDIUM | OPEN → WATCHING → PARTIAL → CLOSED |
| `charges` | NSE charges completion | `charges.py` | LOW | STT, brokerage, GST, SEBI, stamp |
| `audit-log` | Structured audit log | new module | LOW | Every signal + decision logged to SQLite |
| `order-recon` | Order reconciliation | new module | LOW | Match broker fills vs journal |
| `cache-version` | Cache version validation | `universe.py`, `config.py` | MUST FIX | Accept stale data silently — bug |

---

## Phase C — Operational
**Start:** After Phase B

| ID | Feature | Description |
|----|---------|-------------|
| `readiness` | Live readiness checklist | Morning checklist: regime, cash, broker auth, kill-switch |
| `angel-dashboard` | Angel One status | Live API health, margin, position sync |
| `corp-actions` | Corporate actions | Dividend, split, bonus alerts for holdings |
| `replay-mode` | Replay engine | Replay historical signals day-by-day |
| `weekend` | Holiday protection | Cron jobs skip NSE holidays automatically |

---

## Known Bugs (do not reintroduce)

```python
# 1. exit_signals — symbol is nested
e.get("symbol")                                         # always None
(e.get("trade") or {}).get("symbol", "—")              # correct

# 2. get_risk_warnings() returns tuples, not dicts
w.get("message")                                        # CRASH
severity, msg = w[0], w[1]                              # correct

# 3. holdings_deployed must be passed explicitly
hd = sum(m.get("allocated",0) for m in HOLDINGS_META.values())
get_capital_allocation(md, dd, trades, holdings_deployed=hd) # correct

# 4. lesson keys
lesson.get("lesson")   # always None
lesson.get("body")     # correct

# 5. plan_engine keys
plan.get("action_items")  # None — doesn't exist
plan.get("overall_action")  # correct

# 6. DataFrames — never mix str "—" with float in same column
{"Price": val or "—"}    # pyarrow crash
{"Price": val or None}   # correct

# 7. Python 3.9 — no union syntax
def fn(val: float | None)  # SyntaxError on 3.9
def fn(val)                # correct (or use Optional[float])
```

---

## Sprint Execution Protocol

For every sprint:

```bash
# 1. Before starting
git status   # must be clean
git log --oneline -3

# 2. Extend ui_components.py if needed
# Add new functions — no business logic, no session_state

# 3. Rebuild the tab
# Use only components from ui_components.py
# Keep all loader calls (_load_*) exactly as-is
# Keep all data keys exactly as-is

# 4. Verify
python3 -m py_compile dashboard.py                          # syntax
python3 -c "import ui_components; print('ok')"              # imports
python3 -m pytest tests/test_dashboard.py -q                # 123 passed

# 5. Commit
git add ui_components.py dashboard.py
git commit -m "Sprint N: <tab name> — <one-line description>"
```

---

## Constraints (never break these)

| Constraint | Detail |
|-----------|--------|
| Python 3.9 | No `X \| Y` union syntax, no `match/case` |
| Streamlit 1.50 | `use_container_width=True`, never `width="stretch"` |
| No business logic in `dashboard.py` | Presentation only |
| All `@st.cache_data` imports inside function body | Circular import guard |
| Never touch `swing_screener/` (production) | UI work stays in `swing_screener_ui/` |
| Never commit to `main` | Always `ui/premium-redesign` |
| Config constants from `config.py` | Never hardcode ₹3,00,000 / 5 / ₹3,000 |
| No React / Tailwind / npm | Raw HTML/CSS via `st.markdown()` only |
