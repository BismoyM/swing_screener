# INCIDENT REPORT — HOME Dashboard Not Loading

**Severity:** P1 (production dashboard unusable)
**Date:** 2026-08-09
**Component:** `dashboard.py` (Streamlit swing‑trading dashboard)
**Status:** ✅ RESOLVED — home renders; 212/212 tests pass; slow tabs isolated

---

## 1. Summary

The HOME dashboard showed a *"Loading home dashboard…"* spinner that never
resolved. Root cause was a **blocking full‑universe scan** (and a compounding
nested‑cache deadlock) that stalled Streamlit's single script‑runner thread, so
the page never finished rendering. Because Streamlit executes **every** `with
tab_*:` block on every run, one blocking tab froze the whole app.

After the fixes the app runs end‑to‑end with **0 exceptions** (validated via
`streamlit.testing.v1.AppTest`), home cold‑loads in **~10s**, and all slow /
network‑heavy tabs are isolated behind lazy‑load gates so they can never block
the initial render.

---

## 2. Root Cause

Two independent problems combined to hang the render pipeline:

1. **Full 2000‑symbol universe scan on the Entry tab.**
   `_load_entry()` passed `_load_opportunities() or None` to
   `get_entry_confirmation(opportunities=None)`. Inside `entry_report.py`, a
   `None` opportunities argument triggered `get_top_opportunities(n=None, …)` —
   a live scan of the entire NSE universe (~2000 symbols). On a cold render this
   never completed in a reasonable time and blocked the script thread.

2. **Nested `@st.cache_data` deadlock.**
   `_load_home()` (cached, ttl=300) internally called
   `_load_exit_signals_fresh()` (also cached, ttl=60). Streamlit's cache layer
   uses internal locks; a cached function calling another cached function can
   deadlock, hanging the page. The same nested pattern existed in `_load_entry`.

Compounding factors (slow, ran on **every** cold render because Streamlit
executes all tab blocks):
- **Intel tab** ran a 220+ symbol sector scan with no `@st.cache_data`.
- **IPO tab** scraped IPO data (~35s).
- **Mutual‑Fund tab** fetched NAVs from `mfapi.in` (frequent network timeouts).

---

## 3. Timeline

| Time | Event |
|------|-------|
| — | Home spinner never resolves; incident declared P1. |
| T0 | Triage: `git status`, module import test (all imports OK, <1s). |
| T1 | Per‑function timing: confirmed individual functions fast (3–10s); the hang was the full‑universe scan + nested‑cache deadlock on the render thread. |
| T2 | Core fixes committed (`fcefb3f`): Entry/Home use snapshot reader + direct calls (no nested cache); `_load_home` parallelised with per‑future 45s timeouts. |
| T3 | Tab audit: found IPO (~35s) and MF (mfapi.in timeouts) as remaining cold‑render blockers; EOD already button‑gated. |
| T4 | Added lazy‑load gates to IPO and MF tabs (same pattern as Intel). |
| T5 | Validation: AppTest full render → 0 exceptions, 631 markdown blocks; 212/212 pytest pass. |

---

## 4. Files Changed

| File | Change |
|------|--------|
| `entry_report.py` | Removed the `get_top_opportunities(n=None)` full‑scan fallback from the dashboard path; `raw_opps = []` when no opportunities are supplied. Full scan is now CLI‑only. |
| `dashboard.py` — `_load_entry()` | Calls `get_top_opportunities_from_snapshot()` (pure snapshot reader — **never** scans) directly; passes an empty list, never `None`; TTL 60s→120s. Avoids nested‑cache deadlock. |
| `dashboard.py` — `_load_home()` | Calls `run_exit_signals()` directly (breaks nested‑cache lock chain); parallelises **all** slow calls in one `ThreadPoolExecutor` with a `_safe()` wrapper that applies a **45s per‑future timeout** and returns a safe default on failure; TTL 60s→300s. |
| `dashboard.py` — Intel tab | Lazy‑loads behind a "▶ Load Market Intelligence" button (prevents a 220+ symbol scan on every rerender). |
| `dashboard.py` — IPO tab | **New:** lazy‑loads behind a "▶ Load IPO Data" button (IPO scrape ~35s no longer blocks cold render). |
| `dashboard.py` — MF tab | **New:** lazy‑loads behind a "▶ Load Mutual Fund Data" button (mfapi.in NAV fetch / timeouts no longer block cold render). |
| `dashboard.py` — paper loaders | Restored/raised TTLs to match scheduler cadence: `_load_paper_signals` 60s→300s, `_load_paper_analytics` 60s→300s. |
| `sector_engine.py` — `get_cached_results()` | Never blocks the caller: fresh cache → fast path; stale/empty → kick off a non‑blocking background refresh and return current (possibly `[]`) results. |
| `tab_market_intel.py` — `_load_sector_results()` | Added `@st.cache_data(ttl=60)` polling wrapper over `sector_engine`'s own 20‑min cache. |

**Cold‑render loaders that remain ungated** (all fast / bounded): `_load_home`
(~10s, timeout‑protected), `_load_market` (~3s), `_load_breadth` (~4s),
`_load_holdings` (~5s), `_load_entry` (~7s, snapshot‑only). EOD is already
button‑gated via `eod_loaded` session state.

---

## 5. Tests Run

| Test | Result |
|------|--------|
| Module import smoke (26 modules) | ✅ all import, total <1s |
| Per‑function timing (market/exit/entry/paper/sector) | ✅ all <20s in isolation |
| `_load_home` full body (cold) | ✅ ~10s |
| `streamlit.testing.v1.AppTest` full‑script render | ✅ **0 exceptions**, 631 markdown blocks |
| `pytest tests/test_dashboard.py` | ✅ **123 passed** |
| `pytest tests/` (full suite) | ✅ **212 passed** |
| Data integrity (journal / paper / config / market status) | ✅ 4 open journal trades; config CAPITAL=300000, MAX_POS=5, RISK=1.0; market status WEEKEND |

---

## 6. Status of Each Fix

| # | Fix | Status |
|---|-----|--------|
| 1 | Remove full‑universe scan from Entry tab (`entry_report.py` + `_load_entry`) | ✅ Verified (snapshot‑only reader, no scan path) |
| 2 | Break nested `@st.cache_data` deadlock in `_load_home` / `_load_entry` | ✅ Verified (direct calls; AppTest 0 exceptions) |
| 3 | Parallelise `_load_home` with 45s per‑future timeouts | ✅ Verified (non‑blocking; safe defaults) |
| 4 | Intel tab lazy‑load gate | ✅ Verified |
| 5 | IPO tab lazy‑load gate | ✅ Verified (this incident) |
| 6 | MF tab lazy‑load gate | ✅ Verified (this incident) |
| 7 | `sector_engine.get_cached_results()` non‑blocking | ✅ Verified (returns immediately) |
| 8 | Cache TTLs aligned to scheduler cadence | ✅ Verified |

---

## 7. Verification Checklist

- [x] Home loads (~10s cold; instant from cache)
- [x] Entry tab loads — no full scan
- [x] Intel tab loads via button
- [x] IPO tab loads via button (no 35s cold block)
- [x] MF tab loads via button (no mfapi.in timeout block)
- [x] No tab blocks the home render on subsequent rerenders (all loaders cached)
- [x] All 212 pytest tests pass
- [x] No import errors / no syntax errors
- [x] Full AppTest render → 0 exceptions

---

## 8. Follow‑ups / Recommendations

- Consider a shared "first‑paint" pattern: render the HOME tab body before the
  heavy tabs so first paint is guaranteed sub‑second even on the coldest start.
- `mfapi.in` is flaky — add a short per‑request timeout + retry budget inside
  `mf_tracker.get_mf_portfolio()` so even the gated load fails fast.
- Install `watchdog` in the venv to silence the Streamlit performance notice.
