# Project Handoff — NSE Swing Screener Premium UI

**Date:** 2026-08-04
**Branch:** `ui/premium-redesign`
**Worktree:** `~/Documents/Personal/swing_screener_ui/`
**Production:** `~/Documents/Personal/swing_screener/` (branch `main`, untouched)
**Dashboard URL:** http://localhost:8502 (UI redesign)
**Production URL:** http://localhost:8501 (original, cron-managed)
**Tests:** 123/123 passing

---

## Session Log (2026-08-04 additions)

### What was done this session

#### 1. `ui_components.py` — built and committed (`f0c7d79`)
Extracted 17 UI helpers from `dashboard.py` into a standalone module:

| Group | Functions |
|-------|-----------|
| Formatters (pure Python) | `inr`, `pct`, `age`, `score_grade` |
| CSS mappers (pure Python) | `regime_css`, `signal_css`, `action_color` |
| HTML builders (return strings) | `badge`, `bar` |
| Streamlit renderers | `section`, `spacer`, `kpi`, `section_pill`, `signal_row`, `warn_card`, `hr_divider` |
| Plotly | `plotly_layout` |

- All 12 old `def _*` inline functions deleted from `dashboard.py`
- Top-level import added to `dashboard.py`
- All call sites updated (`_inr(` → `inr(` etc.)
- Verified: no circular imports, no business logic, syntax clean

**Verification run:**
```
python3 -c "import ui_components; print('import ok')"  → ✅ import ok
python3 -m py_compile dashboard.py                     → ✅ syntax ok
```

#### 2. `PLATFORM_V2_DESIGN.md` — fully upgraded (304 → 498 lines)
Rebuilt from scratch using verified findings from 5 repositories:
- shadcn-ui/ui (CSS token system, border opacity model, tabular-nums)
- magicuidesign/magicui (NumberTicker, BorderBeam, shimmer, marquee — all verified from source)
- aceternity/ui (glass panel, hover lift, bento grid)
- tradingview/lightweight-charts (full dark theme config, price lines, crosshair model)
- marketcalls/openalgo (LIVE/PAPER badge, service layer pattern, error taxonomy)

New sections added: TradingView dark config, LIVE/PAPER mode badge CSS, "what NOT to build" list, full animation timing table with source citations.

#### 3. Worktree isolation confirmed
```
swing_screener/      → branch: main   (production, cron-safe, UNTOUCHED)
swing_screener_ui/   → branch: ui/premium-redesign (all UI work here)
```
Same git repo, two worktrees. Production can never be affected by UI work.

---

## 1. Architecture

### Two-Worktree Isolation
```
swing_screener/        ← PRODUCTION (never touch during UI work)
  branch: main
  port:   8501
  cron:   yes — morning brief, entry, EOD, weekly, screener

swing_screener_ui/     ← UI REDESIGN worktree
  branch: ui/premium-redesign
  port:   8502
  cron:   no
```

Created with:
```bash
git worktree add ~/Documents/Personal/swing_screener_ui ui/premium-redesign
```

### Module Architecture (4 tiers — strict downward imports)
```
Presentation  →  dashboard.py, automate.py, morning_brief.py
Decision      →  decision_engine.py, plan_engine.py, entry_report.py, eod_report.py, weekly_review.py
Analysis      →  opportunity_finder.py, exit_signals.py, holdings_advisor.py, breadth.py, screener.py
Data          →  journal.py, fetch.py, regime.py, technical.py, drawdown.py, ipo.py, learning.py
```

**Key rule:** `dashboard.py` is presentation-only. Zero business logic.
All imports inside `@st.cache_data` functions to avoid circular imports.

### Config Constants (`config.py` — source of truth)
```python
CAPITAL            = 300_000   # ₹3L
RISK_PER_TRADE_PCT = 1.0       # 1% = ₹3,000 max loss
MAX_POSITIONS      = 5
MIN_SCORE          = 50
ATR_MULTIPLIER     = 1.5
```
Never hardcode these values anywhere.

---

## 2. Current Portfolio State (as of 2026-08-03)

**Journal open trades (1):**
- JLHL: ₹317.45 × 100 shares = ₹31,745. Momentum. ID=12.

**Long-term holdings (7) in `notify.HOLDINGS_META`:**
| Symbol | Qty | Entry | Allocated |
|--------|-----|-------|-----------|
| ANANTRAJ | 20 | ₹560.60 | ₹11,212 |
| AZAD | 2 | ₹2,442.95 | ₹4,886 |
| BSE | 11 | ₹3,698.91 | ₹40,688 |
| HFCL | 22 | ₹212.19 | ₹4,668 |
| PARAS | 10 | ₹1,226.80 | ₹12,268 |
| RADICO | 11 | ₹4,032.00 | ₹44,352 |
| RELIANCE | 52 | ₹1,294.15 | ₹67,296 |

**Total deployed:** ₹1,85,370 (7 holdings) + ₹31,745 (JLHL) = ₹2,17,115
**Cash:** ~₹82,885
**COALINDIA:** Exited 2026-08-03 at stop, -₹50.34. Removed from `notify.py`.

---

## 3. Dashboard File Structure

**Main file:** `dashboard.py` (4827 lines)

### Tab Layout
| TAB | Sprint | Status | Lines |
|-----|--------|--------|-------|
| 1 — Home | Sprint 1.8 | ✅ Frozen | 1343–1891 |
| 2 — Market | (original) | unchanged | 1892–2018 |
| 3 — Screener | Sprint 2 | ✅ Frozen | 2019–2483 |
| 4 — Entry | Sprint 3 | ✅ Frozen | 2484–2884 |
| 5 — Portfolio | Sprint 4 | ⚠️ Partial/broken | 2885–3397 |
| 6 — Journal | (original) | unchanged | 3398–3672 |
| 7 — IPO | (original) | unchanged | 3673–3855 |
| 8 — Paper Trading | (original) | unchanged | 3856–4729 |
| 9 — System Health | (original) | unchanged | 4730–4827 |

### Key Functions in `dashboard.py`
```python
# Cached loaders (all use @st.cache_data)
_load_market()       # ttl=300 → (market_dict, dd_dict, cap_alloc_dict)
_load_breadth()      # ttl=300 → breadth dict
_load_opportunities()# ttl=3600 → list of opportunity dicts
_load_portfolio()    # ttl=60  → open journal trades
_load_holdings()     # ttl=300 → holdings advisor actions
_load_eod()          # ttl=60  → EOD data (lazy — requires button)
_load_entry()        # ttl=120 → entry confirmation dict
_load_weekly()       # ttl=3600 → weekly stats
_load_home()         # ttl=300 → {plan, warnings, ai_summary, lesson, ...}
_load_stats()        # ttl=60  → (stats_dict, all_trades_list)
_load_mf()           # ttl=3600 → MF portfolio
_load_ipo()          # ttl=1800 → IPO data
_load_health()       # ttl=300 → health data
_load_paper_portfolio()  # paper trading state
_load_paper_analytics()  # paper analytics

# UI helpers (module-level, before tabs)
_inr(val)            # formats ₹ — handles None
_pct(val, decimals)  # formats % with sign
_badge(text, kind)   # colored pill badge
_verdict_badge(v)    # auto-colors verdict string
_age(ts_str)         # "Xm ago" / "Xh Ym ago"
_section(label)      # amber section header
_spacer(px)          # vertical gap
_kpi(col, label, value, css_class)  # KPI cell in a column

# Sprint-specific builders
_build_card_v2(opp)      # Screener card (Sprint 2)
_render_entry_tab()      # Entry tab fragment (Sprint 3, @st.fragment)
```

---

## 4. Completed Sprints

### Sprint 1 — Home (frozen, 9.2/10)
- Slim command strip (regime + nifty + vix + cash + slots + deploy + risk)
- Hero opportunity card LEFT (7/12): 96px score ring, 30-day sparkline, 5-zone journey bar, score breakdown, scan bullets, confidence progress bar
- Market breadth + positions RIGHT (5/12)
- Icon pills (🔴🟡🟢 RSI, 🔥 ADX, 📈 Vol)
- AI brief as bullets (✓/⚠)

### Sprint 2 — Screener (frozen, 9.2/10)
- 2-column dense card grid
- 2-row filter bar (min score, setup, sector, risk, sort, search / min confidence, volume, IPO age, pattern)
- Summary stats bar (showing X/total, avg score, avg R:R, avg confidence)
- Card: 54px ring, sparkline, 4-metric grid, 5-zone journey, icon pills
- Full Analysis expander: Plotly chart + targets + why/risks
- Ranking numbers (#1, #2, #3) on each card

### Sprint 3 — Entry (frozen, 9.4/10)
- Signal Hero (GO/CAUTIOUS/NO-GO) + reason pills + sizing bar
- Stats pills: READY / WAIT / WATCH / EXPIRED counts
- Entry Ready cards: always-visible, left color border, IN ZONE badge, journey strip
- Wait/Watch/Expired: collapsed 2-column grid inside expanders
- `@st.fragment` for auto-refresh without full page reload

### Design Docs (committed)
- `PLATFORM_V2_DESIGN.md` — 10 sections: color system, typography, spacing, animations, top 10 ideas
- `COMPONENT_CATALOG.md` — 15 components with Python f-string HTML templates

---

## 5. Design System

### CSS Tokens (in `dashboard.py` global CSS block ~lines 42–820)
```css
--bg-base:     #05050A;   /* main canvas */
--bg-surface:  #0D0D17;   /* cards */
--bg-elevated: #13131F;   /* modals, popovers */
--bg-sunken:   #030307;   /* table rows (add this) */
--bg-overlay:  #1A1A2E;   /* dropdowns (add this) */
--accent:        #7C6EFA;
--accent-bright: #9D90FF;
--gain:  #00D4AA;   --gain-bg:  rgba(0,212,170,.12);
--loss:  #FF4757;   --loss-bg:  rgba(255,71,87,.12);
--warn:  #FFB547;   --warn-bg:  rgba(255,181,71,.12);
--info:  #33BBFF;
--font-sans: 'Inter';
--font-mono: 'JetBrains Mono';
--text-primary: #E2E8F0; --text-secondary: #94A3B8; --text-muted: #4A5568;
--border: rgba(255,255,255,.08);
--radius-sm:6px; --radius-md:10px; --radius-lg:14px; --radius-xl:20px;
```

### CSS component classes already defined
- `.trade-card-v2`, `.tc2-*` — Screener cards
- `.ohc-journey-track`, `.ohc-j-*` — 5-zone price journey (Home + Screener)
- `.sbd-bar-track`, `.sbd-bar-fill` — score breakdown bars
- `.ec-*` — Entry tab components
- `.pf-*` — Portfolio CSS (defined, tab code partial/broken)

---

## 6. Remaining Work

### 🔴 Immediate — Phase 2 (Component Library)

**`ui_components.py` — ✅ BUILT AND COMMITTED (`f0c7d79`)**

```python
# What's live in ui_components.py (240 lines, 17 functions):
from ui_components import (
    inr, pct, age, score_grade,           # formatters
    regime_css, signal_css, action_color,  # CSS mappers
    badge, bar,                            # HTML builders
    section, spacer, kpi, section_pill,   # st renderers
    signal_row, warn_card, hr_divider,    # st renderers
    plotly_layout,                         # Plotly
)
```

**What still needs to be added to `ui_components.py` for Sprint 4:**
```
score_ring(score, size, label)        → SVG ring (already in dashboard as _score_ring)
metric_card(label, value, sub, variant, glow)
status_badge(text, override_color)
journey_bar(stop, entry, cmp, t1, t2)
alert_row(title, value, variant)
glass_panel(content_html, glow_color)
kpi_strip(cells)
sparkline(prices, width, height)
empty_state(icon, title, subtitle, cta)
ai_card(positive, warnings)
sector_bars(allocations)
skeleton(width, height, radius)
```

> Rule: add to `ui_components.py` FIRST, then consume in the tab. No inline HTML in `dashboard.py`.

### 🟡 Sprint 4 — Portfolio Command Center (blocked on ui_components.py)

Planned sections:
1. **Hero strip** — total value · today MTM · unrealised P&L · cash · heat
2. **Journal positions** — `_position_card()` per trade, journey bar, MTM
3. **Holdings grid** — 2-col `_holding_card()`, entry/CMP/unrealised
4. **Analytics sidebar** — sector allocation bars, capital map, all-time stats
5. **Intelligence panel** — weakest position, best performer, rotation candidates, stop alerts
6. **Action center** — exit review, rebalance suggestions

Lines to replace: 2885–3397 (512 lines of partial/broken code)

### 🟡 Sprint 5 — Paper Trading (after Sprint 4)
Rebuild `with tab_paper:` (lines 3856–4729) using component library.

### 🟡 Sprint 6 — AI Command Center
New tab or modal: AI summary + regime + rotation advisor + lesson + risk warnings.

### 🟢 Backend (Phase B — after UI complete)
| ID | Feature | Priority |
|----|---------|----------|
| `portfolio-risk` | Portfolio-level risk metrics | HIGH |
| `sector-count` | Max 3 stocks per sector limit | HIGH |
| `dedup` | Duplicate exposure check | HIGH |
| `let-winners` | 30/25/45 position sizing split | MEDIUM |
| `holding-engine` | Holding thesis evaluator | MEDIUM |
| `trade-status` | Trade status progression column | MEDIUM |
| `charges` | NSE charges model completion | LOW |
| `audit-log` | Structured audit log | LOW |
| `order-recon` | Order reconciliation | LOW |
| `strategy-ver` | Strategy versioning | LOW |

### 🔵 Operational (Phase C)
- `readiness` — Live readiness checklist
- `angel-dashboard` — Angel One status page
- `corp-actions` — Corporate actions framework
- `replay-mode` — Replay engine scaffold
- `weekend` — Weekend/holiday protection in scheduler

---

## 7. Known Issues / Anti-Patterns

```python
# 1. exit_signals symbol key — symbol is nested
sym = e.get("symbol")  # WRONG — always None
sym = e.get("symbol") or (e.get("trade") or {}).get("symbol", "—")  # CORRECT

# 2. get_risk_warnings() returns tuples, not dicts
w.get("message")   # CRASH — w is a tuple
severity, msg = w  # CORRECT

# 3. holdings_deployed must be passed explicitly
hd = sum(m.get("allocated",0) for m in HOLDINGS_META.values())  # 185,370
cap = get_capital_allocation(md, dd, trades, holdings_deployed=hd)

# 4. lesson keys — use body/title/application, NOT lesson/text/source

# 5. f-strings with apostrophes in HTML strings
'Tomorrow's Actions'  # SyntaxError — use &#39; or switch to double quotes

# 6. _pf() helper — define before first use (was causing NameError line 1568, FIXED)

# 7. _kpi() — now defined at line 1254 (FIXED today)

# 8. Python 3.9 constraint — no float|None union syntax, no match/case
```

---

## 8. Critical File Paths

| File | Purpose | Notes |
|------|---------|-------|
| `dashboard.py` | Main Streamlit app | 4827 lines, single file |
| `config.py` | All constants | Source of truth |
| `notify.py` | HOLDINGS_META, telegram | Contains portfolio state |
| `PLATFORM_V2_DESIGN.md` | Design system reference | Color tokens, typography, animations |
| `COMPONENT_CATALOG.md` | Component templates | 15 components, f-string HTML |
| `tests/test_dashboard.py` | 123 dashboard tests | Must all pass after every change |
| `credentials.py` | API keys/tokens | **gitignored — never commit** |

---

## 9. Run Commands

```bash
# Start UI redesign dashboard
cd ~/Documents/Personal/swing_screener_ui
python3 -m streamlit run dashboard.py --server.port 8502 --browser.gatherUsageStats false

# Run tests (must be 123 passed, 0 failed)
python3 -m pytest tests/test_dashboard.py -q

# Check syntax before running
python3 -c "import ast; ast.parse(open('dashboard.py').read()); print('OK')"

# Production reports (run from swing_screener/)
python3 automate.py morning
python3 automate.py entry
python3 automate.py eod
python3 automate.py weekly

# Journal
python3 journal_cli.py open
python3 journal_cli.py stats
python3 journal_cli.py add SYMBOL PRICE --shares N --stop SL --setup-type MOMENTUM
python3 journal_cli.py close ID EXIT_PRICE --reason T1
```

---

## 10. Constraints

1. **Python 3.9 minimum** — no `float | None` union syntax, no `match/case`
2. **Streamlit 1.50.0** — use `use_container_width=True`, not `width="stretch"`
3. **No business logic in dashboard.py** — presentation only
4. **All imports inside `@st.cache_data` functions** — prevents circular imports at module load
5. **No new trading features** — this is a UI/presentation project
6. **Production untouched** — never commit to `main` during UI work
7. **No React/Tailwind/Next.js** — raw HTML/CSS only, injected via `st.markdown(unsafe_allow_html=True)`
8. **Never mix str "—" with numeric in same DataFrame column** — causes pyarrow crash
9. **Never hardcode ₹3,00,000 / 5 / ₹3,000** — always import from `config`

---

## 11. Next Immediate Steps

```
DONE ✅  ui_components.py — 17 helpers extracted, committed
DONE ✅  PLATFORM_V2_DESIGN.md — upgraded from 5-repo research
DONE ✅  COMPONENT_CATALOG.md — 15 component templates

NEXT →  1. Extend ui_components.py with Sprint 4 components
            (score_ring, metric_card, status_badge, journey_bar,
             glass_panel, kpi_strip, sparkline, empty_state, ai_card,
             sector_bars, skeleton)
        2. Rebuild Portfolio tab (lines 2885–3397 in dashboard.py)
             using only components from ui_components.py
             NO new inline HTML/CSS
        3. Run: python3 -m pytest tests/test_dashboard.py -q → 123 passed
        4. Commit: "Sprint 4: Portfolio Command Center"
        5. Sprint 5: Paper Trading tab rebuild
        6. Sprint 6: AI Command Center tab
        7. Design consistency pass across Home / Screener / Entry
```
