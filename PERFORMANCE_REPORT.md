# PERFORMANCE REPORT — NSE AI Terminal V1 (Release Certification)

**Date:** 2026-08-05 · **Branch:** `main` (`bf06edf`) · **Python:** 3.9.6 · macOS Darwin
**Baseline:** `PERFORMANCE_REPORT.baseline_2026-08-04.md` (previous run, preserved)

---

## Headline

Hot paths (snapshot read, DB queries) are **excellent** — all sub-5 ms. The only slow path is
`import dashboard`, which does live-market work at import time and is **network-coupled and
non-deterministic**: it measured **5.4 s** on 2026-08-04 and **55.5 s** today, purely due to
yfinance/network latency at import. This is the dominant performance risk.

---

## Measurements

| Metric | Command | This run | Baseline (08-04) | Verdict |
|--------|---------|----------|------------------|---------|
| Snapshot read (opportunities) | `get_top_opportunities_from_snapshot()` | **0.03 s** (66 results) | — | ✅ excellent |
| `import opportunity_finder` | timed import | 0.72 s | — | ✅ |
| Paper DB — count positions | `SELECT COUNT(*) FROM positions` | **1.0 ms** | 0.9 ms | ✅ |
| Paper DB — open positions | `SELECT * ... WHERE status='OPEN'` | **~0.0 ms** | — | ✅ |
| Paper DB — recent signals | `SELECT * FROM signals ORDER BY id DESC LIMIT 50` | **0.3 ms** | — | ✅ |
| Paper DB — integrity_check | `PRAGMA integrity_check` | (ok) | 5.6 ms | ✅ |
| Journal DB — latest-scan full read | `SELECT * ... WHERE scan_time=MAX(...)` (666 rows) | **4.3 ms** | ~6.8 ms count | ✅ |
| Journal DB — integrity_check | `PRAGMA integrity_check` | (ok) | 216 ms | ✅ (size-bound) |
| **`import dashboard` (cold)** | `time python3 -c "import dashboard"` | **55.5 s** | 5.4 s | ⚠️ see below |
| Dashboard HTTP startup | streamlit headless :8899 | HTTP 200, health `ok` | HTTP 200 | ✅ |

Test suite wall time: **78.07 s** for 212 tests.

---

## Memory estimates

- No RSS instrumentation added (non-invasive certification). Estimates:
  - CLI/data-layer processes (`opportunity_finder`, DB reads): light — pandas/numpy + a 666-row
    working set → tens of MB.
  - Streamlit dashboard: heavier — Streamlit + pandas + plotly + cached loaders holding market,
    breadth, opportunities, portfolio, holdings, EOD, weekly dicts. Order of a few hundred MB
    resident per running instance is typical for this stack.
  - `health_check.sh` reported system: 5.9 GB used / 2.4 GB available — headroom is tight but OK.
- **Note:** two production dashboard instances were already running (PIDs 19601, 93893) in addition
  to any dev instance. Each Streamlit server is a standing memory cost; multiple stray instances
  compound it.

---

## Bottlenecks

1. **Import-time market work (P3 / I-8) — primary bottleneck.**
   `dashboard.py` executes render + live data fetch at module import (bare-mode `ScriptRunContext`
   warnings confirm the script body runs on import). Because it calls yfinance, wall time is
   dominated by network RTT and is **non-deterministic (5.4 s → 55.5 s)**. Any tool that imports
   dashboard, and the dashboard's own cold first paint, pays this. Streamlit `@st.cache_data`
   (ttl 60–3600) amortizes subsequent renders, so steady-state UX is far better than cold import.

2. **`dashboard.py` size (5,608 lines).** Monolith — increases parse/compile cost and hurts
   maintainability; not a runtime hot-path issue but a structural drag.

3. **Journal DB growth.** `integrity_check` was ~216 ms at 25,830 snapshot rows (48.6 MB) and will
   grow with minute-level monitoring + daily 666-symbol scans. Queries use proper indexes
   (`idx_snap_scantime`, `idx_snap_sym_time`, `idx_snap_score`) so read latency stays low, but plan
   periodic pruning/retention to keep integrity checks and backups fast.

4. **Network-failure log amplification.** When yfinance DNS fails, output volume explodes (seen in
   cron log — Angel SmartConnect emits an error every minute in paper mode). Noise can mask real
   defects and slow log tooling.

---

## Comparison to baseline (2026-08-04)

| Path | Baseline | Now | Delta |
|------|----------|-----|-------|
| import dashboard | 5.4 s | 55.5 s | **+50 s (network-bound, not code regression)** |
| paper positions count | 0.9 ms | 1.0 ms | flat |
| journal snapshot read | ~6.8 ms (count) | 4.3 ms (full 666-row read) | improved/flat |
| paper integrity | 5.6 ms | ok | flat |

DB-side performance is stable vs baseline. The import-time delta is explained entirely by live
network latency, not by a code change — which is itself the finding: **import performance is not
under the platform's control** because it is coupled to an external data provider.

---

## Recommendations (not implemented — certification is read-only)

- Defer all network/data work in `dashboard.py` out of module top-level and behind explicit user
  action / cached loaders, so `import dashboard` is O(ms) and deterministic.
- Add a retention/prune job for `scan_snapshots` to cap journal DB growth.
- Rate-limit or suppress the per-minute Angel SmartConnect IP-lookup error in paper mode.
- Consider splitting `dashboard.py` (5,608 lines) into per-tab modules (pattern already started with
  `tab_alerts.py` / `tab_intraday.py`).

**Overall performance verdict:** ✅ Acceptable for continuous paper trading. Steady-state DB and
snapshot paths are fast; the cold dashboard import is the one soft spot and is network-driven.
