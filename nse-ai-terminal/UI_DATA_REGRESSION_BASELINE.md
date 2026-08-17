# UI Data Regression — Baseline

## Git State (Phase 0)
- **Branch:** `ui/premium-redesign` (master/main untouched — per instruction)
- **Baseline HEAD:** `d0907b3`
- **Dirty files at start of this pass:** backend/live_bridge.py, backend/server.py, backend/demo_data.py, backend/killswitch_state.py (new), and the frontend pages/components listed in UI_FIXES_APPLIED.md.
- No `reset`/`checkout` performed. `swing_screener` repo and its databases were never written to.

## Environment
| Item | Value |
|---|---|
| Frontend | React + Vite 5.4.21, dev server on `:3000` (auto-reload) |
| Backend | FastAPI + uvicorn on `:8001` (detached, no `--reload` → manual restart after backend edits) |
| API base URL | `http://localhost:8001/api` (`VITE_BACKEND_URL`) |
| Source of truth | `swing_screener` Streamlit app + Python business logic (READ-ONLY) |
| Live adapter | `backend/live_bridge.py` — runs the `swing_screener` venv as a subprocess collector, prints JSON after `<<<NSE_JSON>>>`, caches 300 s |
| `NSE_LIVE` | `1` (live enabled) |
| Config endpoint | `/api/config` → `{demo_mode:true, live_enabled:true, data_source:"live"}` |

## Databases (READ-ONLY, in `$HOME`, not the repo)
- `~/swing_paper_trading.db` (paper engine, PAPER_CAPITAL = 1,000,000)
- `~/swing_screener_journal.db` (journal / portfolio trades)
- `swing_screener/data/research_profiles/*.json` (10 real transformation-thesis profiles)

## Demo Mode Status
- `demo_mode:true` **and** `live_enabled:true`. The server prefers live (`_live_or(live, demo)`); demo values are used only as a fallback and have been made **truthful** (mirror the platform snapshot) so a fallback never shows contradictory financial data.
- Global watermark on every screen: `LIVE SWING_SCREENER DATA · READ-ONLY MIRROR`.

## Data Snapshot Context (as of validation)
- Market session: **WEEKEND** (Sun 16 Aug 2026), data age ≈ `1d 20h`, last close `2026-08-14 15:30`, source Angel One.
- NIFTY 24,366 (−0.24%), India VIX 11.31.
