# REAL_DATA_BUGS.md
**Real-data QA — bug / mismatch / observation inventory**
**Date:** 2026-08-16 · **App:** master (Python + Streamlit)

Severity: **P0** dangerous/incorrect financial data · **P1** major workflow broken ·
**P2** important functionality incorrect · **P3** minor / housekeeping.

## Summary
**P0: 0 · P1: 0 · P2: 0 · P3: 4** — no correctness or safety defects found on
master. No demo-data leak. No hardcoded financial data. All items below are
housekeeping / environment / process; none block release.

---

### ✅ CLARIFICATION (NOT a bug) — Universe coverage: "all stocks are there"
- **ID:** U0 · **Feature:** Screener universe
- **Question raised:** "all the stocks should be there in universe" (E2E history)
- **Finding:** The scan universe `config.WATCHLIST` = **1,152 symbols** (1,132
  liquid `universe_cache.json` + 20 IPO extras), built from the **2,387**-row
  NSE EQ master. **E2E Networks IS present** in the master, the universe, and
  today's snapshot (scored, close ₹666.75). The scanner iterates the **full
  1,152**; the snapshot persists only names scoring **≥ MIN_SCORE (40)** — hence
  **592 rows** (min score in snapshot = exactly 40, 0 rows below). So **592 =
  qualifying opportunities, NOT a coverage cap.** Historically 1,084 distinct
  symbols have qualified.
- **Excluded from the 2,387 master (by design):** non-`EQ` series (SME/BE),
  ETFs/bonds/REITs/trusts (keyword exclusion), listings < 12 months, and
  illiquid names (turnover/volume filter in `universe.py`).
- **Status:** **Working as intended.** All *liquid, tradeable* NSE stocks are in
  the universe. See "Optional enhancements" if you want to widen further.

---

### B1 (P3) — Paper/research tests are not DB-isolated
- **Feature:** Test infrastructure / Paper engine
- **Expected:** Tests write to a temp DB.
- **Actual:** `test_vivek_paper_runner.py`, `test_research_agent.py`,
  `test_multibagger_radar.py`, `test_intel_validation.py` write to the **real**
  `~/swing_paper_trading.db` (no `conftest.py` isolation exists). Observed as a
  benign mark-to-market update (cash unchanged ₹577,619.86; total
  ₹979,989.46 → ₹980,284.73, +₹295; **no spurious trades**).
- **Root cause:** `paper_engine.DB_PATH` is read at call time; no autouse fixture
  redirects it during tests.
- **Fix (report-first — owned by the concurrent session):** add autouse
  `conftest.py` monkeypatching `paper_engine.DB_PATH` to a `tmp_path` DB.
- **Severity:** P3 (process; no data loss). A consistent backup exists:
  `~/swing_paper_trading.db.bak_20260816_115328`.

### B2 (P3) — Angel token validity is calendar-day-coarse (stale-token AG8001)
- **Feature:** Market-data auth (`broker_auth.TokenManager` / `market_data`)
- **Expected:** A reused token is valid until Angel actually expires it.
- **Actual:** `get()` treats a token as valid for the whole calendar day
  (`date == today`). Angel invalidates the JWT sooner (daily cutoff / new login
  elsewhere / single-session) → reuse returns **AG8001 Invalid Token**.
- **Mitigation already present:** on AG8001 the code invalidates + re-logs-in via
  **TOTP** on the next call (self-heals). Verified fixed this session
  (fresh login OK, `get_ltp(RELIANCE)=₹1310`). Token is **prices-only** → no
  trade impact.
- **Optional:** verify-on-reuse (cheap profile call) or a 09:00 weekday warm-up.
- **Severity:** P3.

### B3 (P3 / observation) — Weekend live historical-candle fetch returns 0 bars
- **Feature:** `market_data.get_candles_with_source`
- **Actual:** Ad-hoc live candle fetch returned 0 bars for RELIANCE/HDFCBANK/
  TATAMOTORS this session (Angel historical empty on weekend + yfinance
  throttling → `source=none`). Also caused one Radar name (TATAMOTORS) to land
  in **INSUFFICIENT_DATA** this run.
- **Why non-fatal:** the UI/screener serve the **EOD snapshot** (scanned today,
  592 names, fresh); live candles recover on trading days / via cache fallback.
- **Severity:** P3 (transient data availability; not a correctness bug).

### B4 (P3 / housekeeping) — Snapshot/cache DB at 607 MB
- **Feature:** System health
- **Actual:** `db_size` health check WARNs at **607.81 MB** — "consider archiving
  old snapshots." Non-critical.
- **Fix:** archive/prune old `scan_snapshots` rows.
- **Severity:** P3.

---

## Optional enhancements (require your go-ahead — not defects)
1. **Widen the universe further:** relax `universe.py` liquidity / 12-month /
   series filters to include SME/illiquid names (⚠️ illiquid stocks are hard to
   swing-trade safely — recommend keeping the liquidity gate).
2. **daily_engine discovery breadth:** the `daily_engine` orchestrator defaults
   to **NIFTY100** discovery (100 names) — narrower than the 1,152 screener
   universe. Use `--index 500` or `--symbols <SYM>` to widen; or switch its
   default discovery source to `config.WATCHLIST` for full parity with the
   screener.
3. **Persist full-universe scores (< 40 too):** currently only score ≥ 40 is
   saved. If you want every scanned stock visible, lower/remove the snapshot
   write threshold (increases DB size).
