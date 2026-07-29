# CHANGELOG

## [Unreleased] — 2026-07-29

### Fixed — Critical

- **weekly_review.py**: Fixed SQL case mismatch in `_get_closed_trades()` and `_get_lessons_from_journal()` — queries used `status='closed'` (lowercase) while the database stores `'CLOSED'` (uppercase). All weekly stats (week_trades, week_pnl, best_trade, lessons, biggest_mistake) now return real data instead of empty/zero values. Affected lines: 61, 65, 116.

### Fixed — High

- **eod_report.py**: Fixed VIX ticker in `_fetch_nifty_eod()` — was fetching `^NSEBANK` (Bank Nifty index) and `INDIAVIX.NS` (invalid). Now correctly fetches `^INDIAVIX`, matching decision_engine.py and breadth.py. VIX is now populated in EOD report and dashboard Portfolio tab.

- **holdings_advisor.py**: Added `score` key to all return dicts from `get_all_holdings_actions()`. Derived from action label (ADD=85, HOLD=65, WATCH=40, REDUCE=25, EXIT WATCH=10). Dashboard Market tab "Long-Term Holdings" Score column now shows meaningful values instead of always "—".

- **decision_engine.py**: Removed stale entries from `SECTOR_MAP_LITE` — E2E, HEG, KSHINTL were sold on 2026-07-28. Map now reflects the current 8-holding portfolio (PARAS, AZAD, BSE, HFCL, RADICO, RELIANCE, ANANTRAJ, COALINDIA).

- **drawdown.py**: `CAPITAL` is now imported from `config.py` instead of being hardcoded as `300_000`. Single source of truth for capital.

- **journal.py**: Removed two inline `_CAPITAL = 300_000.0` assignments inside `get_stats()`. `_CAPITAL` is now imported from `config.CAPITAL` at module level, eliminating drift risk.

- **journal.py**: Fixed `get_stats_by_setup()` SELECT — added `pattern_snapshot` to the column list so `row['pattern_snapshot']` no longer raises `IndexError` when iterating results.

### Fixed — Medium

- **decision_engine.py**: `concentration_penalty` is now applied to `div_score` calculation (was computed but never used). Also fixed `correlation_warning` message to accurately say "Over 40% of portfolio in X sector" instead of the inaccurate "3 or more positions in X".

- **weekly_review.py**: All 5 hardcoded `300_000` values replaced with `CAPITAL` imported from `config.py`. `CAPITAL` and `MAX_POSITIONS` are now both imported at module top.

- **weekly_review.py**: Fixed stray `'` character in `format_weekly_html()` Net After Tax stat card — was rendering `+'₹X` instead of `+₹X`.

- **dashboard.py**: `_load_eod()` TTL reduced from 900s (15 min) to 60s to match the other live-data loaders (`_load_portfolio`, `_load_entry`). Prevents stale stop/target alerts during market hours.

- **dashboard.py**: Dashboard Portfolio tab "Near Stop" flag renamed to "Tight Stop" to accurately describe the static entry-based stop-distance metric (not dynamic proximity from current price, which the EOD section below provides).

- **dashboard.py**: Hardcoded `/ 5` positions capacity string replaced with `/ {MAX_POSITIONS}` using the imported config constant.

### Files Changed

| File | Changes |
|------|---------|
| `weekly_review.py` | SQL case fix (×3), CAPITAL import, 5× hardcode replace, HTML stray-quote fix |
| `eod_report.py` | VIX ticker fix |
| `holdings_advisor.py` | `score` key added, `_ACTION_SCORE` map added |
| `decision_engine.py` | SECTOR_MAP_LITE updated, concentration_penalty applied, corr_warn message fixed |
| `drawdown.py` | CAPITAL imported from config |
| `journal.py` | _CAPITAL module-level import, `get_stats_by_setup` SELECT fix |
| `dashboard.py` | _load_eod TTL, near_stop label, /5 → /MAX_POSITIONS |

### Audit Documents Added (read-only, no code impact)

- `PROJECT_ANALYSIS.md` — architecture diagram, dependency graph, data flow
- `CODE_AUDIT.md` — per-module findings with severity and line numbers
- `REPORT_PARITY.md` — email vs dashboard comparison tables
- `BUG_REPORT.md` — full bug inventory with repro steps and fixes
- `TEST_SUMMARY.md` — test coverage map and gaps
- `PERFORMANCE_REPORT.md` — bottlenecks and optimization opportunities
- `UI_REVIEW.md` — design review across all 8 dashboard tabs
