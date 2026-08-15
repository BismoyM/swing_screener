# Multibagger Pipeline — Implementation Report

> **Scope:** wire the approved end-to-end product pipeline, build the only
> missing stage (Portfolio Filter), keep Conviction V2 frozen, and make Angel
> One the canonical price provider via the existing market-data abstraction.
> Research / watchlist only — **not** connected to any broker order placement.

_Status date: 2026-08-15 · branch `feature/multibagger-radar`_

Commits this workstream:
- `5e69a1f` — Stage 1 authenticated deep-enrich + honest DIAGNOSTIC backtest framing
- `f1240ed` — Angel-canonical price plumbing + provenance (market_data / backtest)
- `3368749` — end-to-end pipeline orchestrator + Portfolio Filter (Stage 3) + tests
- point-in-time Stage-1 validation — `screener_in` history + `backtest_pit.py` + `pit_fetch.py` + this report (this commit)

---

## The pipeline

```
        ~1,500 liquid NSE/BSE stocks           (universe.get_universe)
                     |
                     v
   STAGE 1  DISCOVERY FUNNEL                    discovery_funnel.py
   (automated fundamental gates)               -> discovery_queue.json
                     |   50–100 candidates
                     v
   STAGE 2  CONVICTION V2   [FROZEN]            services/multibagger_service.py
   (6-pillar radar score, human-in-loop)       + research/ package
                     |   TOP 10 by conviction
                     v
   STAGE 3  PORTFOLIO FILTER  [NEW]             portfolio_filter.py
   (exposure / sector / liquidity / capital)
                     |   TOP 5–7
                     v
   SIMPLE OUTPUT                                multibagger_pipeline.py
   SYMBOL · THEME · ONE-LINE THESIS · CONVICTION · MAIN RISK
```

Human-effort funnel this realises:
`1,500 → machine` · `50–100 → machine` · `20–30 → AI-assisted research` ·
`10 → conviction` · `5–7 → final shortlist`.

The orchestrator (`multibagger_pipeline.py`) only *sequences* the stages and
renders the simple output. It contains **no scoring logic** of its own.

---

## Stage 1 — Discovery Funnel

**Status: BUILT (committed earlier) · point-in-time validation COMPLETE.**

- `discovery_funnel.py` filters the liquid universe through size/quality/signal
  gates and persists a ranked `discovery_queue.json` (currently **113**
  deep-enriched candidates with real 5-year CAGR + red-flag Gate 6).
- Fundamentals come from **screener.in** (per-company annual tables), prices via
  the market-data abstraction.

### Point-in-time validation (the honest test)

`backtest_pit.py` rebuilds funnel membership from Screener.in annual history
**sliced to fiscal years with label year ≤ the formation year** (mirroring the
funnel's own thresholds, imported directly from `discovery_funnel` — **no
tuning**). This removes the dominant look-ahead in the old contaminated
backtest. Full history for all **1,119** universe names is cached in
`data/imports/pit_history.json` (built by `pit_fetch.py`, resumable).

**Result — the edge largely does NOT survive point-in-time membership.**

2-year forward ≥2× hit-rate — PIT-quality basket vs naive size-band control:

| Formation year | coverage | PIT-quality ≥2× | control ≥2× | **edge** |
|---|--:|--:|--:|--:|
| 2021 | 833/1119 | 41% | 38% | **+3.5 pp** |
| 2022 | 871/1119 | 36% | 35% | **+1.1 pp** |
| 2023 | 901/1119 | 43% | 40% | **+3.3 pp** |
| 2024 | 923/1119 |  7% |  7% | **−0.1 pp** |

The old **look-ahead-contaminated** figure was ~**+5 to +12 pp**. Point-in-time
it collapses to **+1 to +3.5 pp** (≈0 in 2024). To-date returns tell the same
story (+1.6 to +2.5 pp). The funnel adds, at best, a **small selection tilt** —
not the decisive edge the contaminated run implied.

**Freeze decision:** thresholds were **not** tuned to the validation window; the
result is frozen and reported as-is. Full detail (2-year + to-date + coverage +
provenance) in `MULTIBAGGER_PIT_BACKTEST_REPORT.md` (gitignored — contains data).

**Verdict:** Stage 1 is an **unproven research funnel**. It is valuable as a
*manageability* filter (≈1,500 → ~100 names) feeding human/AI research, but it
must **not** be presented as a validated multibagger edge. Remaining confounds:
restatements, survivorship (today's listed universe), missing historical PE, and
partial early-year coverage.

---

## Stage 2 — Conviction V2  (FROZEN — not modified)

**Status: EXISTING · used as-is.**

- Entry point: `services.multibagger_service.get_radar_candidates(universe, n)`
  → builds a `CompanyRadarProfile` per candidate via `build_company_profile()`
  and returns the TOP-N by `multibagger_radar_score` (descending).
- Scoring lives in the `research/` package (`radar_scorer`,
  `transformation_engine`, `earnings_engine`, `valuation_engine`) — **six
  pillars**: business transformation 30 %, earnings inflection 20 %, runway
  proxy 15 %, market attention 15 %, valuation 10 %, risk (inverted) 10 % →
  `multibagger_radar_score` (0–100) + `radar_classification`.
- Data sources (read-only): `fetch.get_fundamentals` (yfinance),
  `yf.Ticker.financials/cashflow` (multi-year trends), `market_data.get_candles`
  (Angel-canonical technicals), `opportunity_finder.score_single` (OUR),
  `strategy.vivek_equity_tool.get_vivek_state` (VIVEK).

**Nothing in Stage 2 was changed** — no pillar, weight, threshold, checklist,
tiny-base/PE logic, TS/RR/SQ/FQ, or classification. The pipeline calls it
unchanged.

---

## Stage 3 — Portfolio Filter  (NEW)

**Status: BUILT + TESTED.** File: `portfolio_filter.py`.

`filter_portfolio(profiles, …)` turns the conviction-ranked TOP 10 into a
portfolio-sensible TOP 5–7. It is a deterministic re-ranker / pruner:

| Consideration        | Rule |
|----------------------|------|
| Conviction ranking   | Primary order — taken **as-is** from Stage 2 (`multibagger_radar_score` desc). |
| Existing exposure     | Names already held (`notify.HOLDINGS`) are dropped from the shortlist and surfaced separately. |
| Sector concentration  | ≤ `config.MAX_STOCKS_PER_SECTOR` (=2) names per sector in the shortlist; overflow → waitlist. Existing sector exposure is annotated. |
| Liquidity             | Market-cap floor (₹300 Cr) as a defensive backstop (Stage 1 already liquidity-filters). |
| Position limits / capital | `config.MAX_POSITIONS` / `config.CAPITAL` + deployed capital (`HOLDINGS_META`) → free slots + cash available, shown as **context**. |
| Risk                  | Tie-break only (lower `score_risk` first) — **never** rewrites the score. |

**Hard guarantee:** the filter never mutates the Conviction V2 score. It only
reads `multibagger_radar_score` (+ `score_risk` for tie-breaks). Pure, no
network I/O. Unit-tested to prove the score is untouched.

---

## Simple output

`multibagger_pipeline.py` renders exactly five user-facing fields per name — the
heavy scoring / evidence stays behind the scenes on the profile object:

```
SYMBOL · THEME · ONE-LINE THESIS · CONVICTION (score/100 + class) · MAIN RISK
```

Run it:

```bash
python multibagger_pipeline.py --discovery-n 100 --top 10 --min 5 --max 7
python multibagger_pipeline.py --json                 # machine-readable
```

The header shows book context (positions held, free slots, cash) and a standing
reminder: **research / watchlist only — not connected to any broker order.**

---

## Final data flow & provenance

| Field group | Provider (in priority order) | Notes |
|-------------|------------------------------|-------|
| **Prices / returns / technicals** | **Angel One** → OHLCV cache → Marketstack → **yfinance** | Via the existing `market_data` abstraction (`get_candles` / `get_candles_with_source`). Angel canonical **by construction**. Observed in the PIT run: yfinance 943, Angel 167, none 11. |
| **Market cap (backtest "now")** | screener.in snapshot → yfinance `fast_info` | Provenance recorded per run. |
| **Fundamentals — Stage 1** | **screener.in** | Per-company annual tables (no Angel — Angel has no fundamentals). |
| **Fundamentals — Stage 2** | yfinance (`fetch.get_fundamentals`, `financials`, `cashflow`) | Existing Conviction V2 source; unchanged. |
| **Holdings / exposure** | `notify.HOLDINGS` / `HOLDINGS_META` | Existing holdings infrastructure. |

`market_data.get_candles_with_source()` returns the actual provider label so the
backtest and pipeline can record where each price series came from. The backtest
report now carries a **Data provenance** section.

### Angel One status (req #9 finding)

Angel is wired as the **canonical** price source. Two blockers had made its
candle feed inactive:

1. `angel_instruments._build_symbol_map` read `tradingsymbol`, but the Angel
   scrip-master field is `symbol` → only 1 symbol mapped → tokens never resolved.
2. Even with a valid token, `getCandleData` returned `AG8001 "Invalid Token"`
   (expired session JWT).

**Update:** candidate fixes for **both** are now in the working tree (parallel
work — currently **uncommitted** and **not** part of this workstream's commits):
`symbol`-based instrument mapping, plus an `AG8001`/`AB8050` handler that clears
the token to force re-login. During the PIT run Angel already served **167**
price series (yfinance 943, none 11) — i.e. Angel is now **partially active**.
These fixes live in fenced areas (app-wide market-data / live broker auth —
req #5), so this workstream neither commits nor fully certifies them. The
pipeline routes through the abstraction and **auto-upgrades to Angel** as its
coverage improves — no pipeline change needed.

---

## Tests

- **Baseline:** 407 passed (pre-existing suite).
- **New (this workstream): 9 tests**, network-free:
  - `tests/test_portfolio_filter.py` — held-exclusion, liquidity floor, sector
    cap, 5–7 size band, **score-never-mutated**, empty input.
  - `tests/test_multibagger_pipeline.py` — simple-row mapping, orchestration
    (Conviction V2 monkeypatched), empty-discovery handling.
- **Live end-to-end:** ran the pipeline on the real 113-name discovery queue —
  Stage 2 built real Conviction V2 profiles and Stage 3 produced a clean TOP 7.
- **Full-suite regression (final): `416 passed`** (407 baseline + 9 new). The
  Stage-1 `screener_in.py` history change is non-breaking.

---

## Known limitations

1. **Angel candles only partially active.** Candidate fixes for both blockers
   (instrument-master field + `AG8001` re-login) are in-flight in parallel work
   (uncommitted); the PIT run already saw Angel serve 167 series with yfinance as
   the majority fallback. Not certified by this workstream.
2. **Conviction V2 uses yfinance fundamentals**, which are weak/malformed for
   some NSE micro-caps — a few names fail inside `build_company_profile`
   (`cannot convert the series to float`) and are skipped. Pre-existing **frozen**
   Stage-2 behaviour; not modified here. Lowers yield on thin-data tickers.
3. **Stage 1's edge is small and unproven** (see Stage 1): point-in-time, the ≥2×
   edge is only **+1 to +3.5 pp** (≈0 in 2024), far below the contaminated
   +5–12 pp. Confounds: restatements, survivorship, missing historical PE, partial
   early coverage. Use the funnel as a *manageability* filter, not a proven edge.
4. **Book currently over-committed** (8 holdings vs `MAX_POSITIONS`=5) → the
   filter reports 0 free slots and flags the shortlist as watchlist-only. This is
   honest, expected behaviour, not a bug.
5. **No execution wiring** — by design. The output is a research shortlist only.
