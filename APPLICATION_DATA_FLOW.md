# APPLICATION_DATA_FLOW.md
**Real-data QA — application architecture & data-flow map**
**Date:** 2026-08-16 · **App under test:** master = **Python + Streamlit**

---

## Architecture reality (verified)

```
                     ANGEL ONE SmartAPI (prices, read-only token)
                          │  ── fallback ──▶ ohlcv_cache ▶ marketstack ▶ yfinance
                          ▼
                     market_data.py   get_candles_with_source() / get_ltp() / get_nifty()
                          │                (multi-source, auto-fallback, provenance)
                          ▼
     screener scan  ─▶  data/ SNAPSHOT (snapshot.py)   ◀── EOD/scan cron (automate.py)
                          │   scan_time, symbol_count=592, freshness flag, score v5 / ind v3
                          ▼
        ┌─────────────────┼───────────────────────────┬────────────────────┐
        ▼                 ▼                           ▼                    ▼
 opportunity_finder   research/ (Radar)        journal.py           paper_engine.py
 get_top_opportuni-   radar_scorer (6 pillars) get_open_trades()    ~/swing_paper_trading.db
 ties_from_snapshot   services.multibagger_    get_stats()          (portfolio/positions/
        │             service.get_radar_             │               orders/signals/snapshots)
        │             candidates()                   │                    │
        │             + data/disclosures/<SYM>       │                    │
        │             + multibagger_research_agent   │                    │
        │             (LLM/NIM, evidence-gated)      │                    │
        └─────────────────┴───────────────┬──────────┴────────────────────┘
                                           ▼
                              Streamlit UI  (dashboard.py, dashboard/app.py, tab_*.py)
                              ports 8501 / 8055 / 8502  (HTTP 200)
                                           │
                              (optional) Python data-bridge  «<<<NSE_JSON>>>»
                                           ▼
                              ui/premium-redesign  (separate worktree — other session)
```

## Source-of-truth hierarchy (as implemented)
`Python business logic + DB/snapshot`  ▶  `Streamlit display`  ▶  *(React = paused, N/A)*
The Streamlit layer reads computed values directly from the Python modules /
DBs; **no separate frontend recomputation** on master.

## Authoritative stores
| Store | Path | Contents | Freshness (now) |
|-------|------|----------|-----------------|
| EOD snapshot | `data/` via `snapshot.py` | 592-symbol scan, scores | **Fresh** (today 16:26) |
| Journal (real portfolio) | `journal.py` DB | 4 open + 9 closed trades | live |
| Paper trading | `~/swing_paper_trading.db` | 5 pos / 22 ord / 2807 sig / 10 snap | Fri EOD snapshot |
| Radar disclosures | `data/disclosures/<SYMBOL>/` | first-party concall/IP excerpts | per-company |
| Research profiles | `data/research_profiles/*.json` | 10 TS-scored profiles | persisted |
| Discovery queue | `discovery_queue.json` | Stage-1 ranked universe | persisted |
| Broker tokens | `~/swing_broker_tokens.json` | Angel JWT (daily, prices-only) | refreshed today |

## Market-data fetch path (multi-source, verified)
`get_candles_with_source()` → **angel → ohlcv_cache → marketstack → yfinance → none**.
On `AG8001` (expired token) it invalidates + re-logs-in via TOTP on the next call.
The **displayed** screener/Radar data is served from the **snapshot**, not
ad-hoc live candles (important on weekends/holidays).
