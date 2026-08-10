# NSE Swing Screener — V2 FastAPI Backend Scaffold

This is the **V2 backend** (FastAPI) scaffold for the NSE Swing Screener trading platform migration.

## Architecture

| Component | Port | Description |
|-----------|------|-------------|
| V1 Streamlit dashboard | 8501 | Original dashboard — **untouched** |
| V2 FastAPI backend | 8000 | New REST API scaffold (this directory) |

> **All business logic lives in the parent directory** (`../`). This backend is a thin wrapper that imports and exposes that logic via a clean REST API.

## Quick Start

```bash
cd backend
pip install -r requirements.txt
./start.sh
```

API docs available at: **http://localhost:8000/docs**

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Health check |
| GET | `/api/market/status` | Market open/closed status + Nifty |
| GET | `/api/market/quote/{symbol}` | Live quote for a symbol |
| GET | `/api/screener` | Swing screener opportunities |
| GET | `/api/entry` | Entry signals |
| GET | `/api/portfolio` | Portfolio summary |
| GET | `/api/portfolio/trades` | Open trades |
| GET | `/api/portfolio/capital` | Capital allocation |
| GET | `/api/portfolio/actions` | Holding actions |
| GET | `/api/paper` | Paper trades |
| GET | `/api/sectors` | Sector rankings |
| GET | `/api/sectors/leaders` | Sector leader stocks |
| GET | `/api/sectors/{sector}` | Single sector detail |
| GET | `/api/alerts` | Active alerts |
| GET | `/api/intraday` | Intraday signals |
| GET | `/api/intelligence` | Market intelligence |
| GET | `/api/system` | System health |
| WS | `/ws/market` | WebSocket market feed (stub) |

## Running Tests

```bash
cd backend
python3 -m pytest tests/ -v --tb=short
```

## Notes

- V1 (`dashboard.py` on port 8501) is completely untouched.
- Services use `try/except` everywhere — the API never crashes due to missing parent modules.
- Parent modules are loaded via `app/core/path_helper.py` which inserts the parent directory into `sys.path`.
