"""
NSE AI Trading Terminal — API Layer.

DEMO_MODE is enabled by default. In production, replace the demo_data.* calls
with adapters to real business logic (opportunity_finder, regime, capital,
portfolio_db, journal_db, paper_engine, health, exit_signals, research agent).

MongoDB is OPTIONAL here — the demo backend runs with zero external services.
Set MONGO_URL (and install `motor`) only if you want to persist watchlists /
sign-off logs later.
"""
from __future__ import annotations
import os
import logging
import threading
import sys
from pathlib import Path
from typing import Optional

import asyncio
import json as _json
from fastapi import FastAPI, APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

import demo_data as dd
import live_bridge as live
import levels52w_feed

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

DEMO_MODE = os.environ.get("DEMO_MODE", "true").lower() == "true"


def _json_safe(obj):
    """Recursively replace non-finite floats (NaN/Inf) with None so the payload is
    always JSON-serialisable. FastAPI/Starlette encode with allow_nan=False and a
    single stray inf (e.g. profit_factor when there are no losses yet) 500s the whole
    endpoint. Sanitising centrally protects every route from that class of failure."""
    import math
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


def _live_or_sync(live_fn, fallback_fn):
    """Serve real, dynamic data from the swing_screener platform when available;
    fall back to the baked real-snapshot data on any failure so the API never breaks."""
    try:
        return _json_safe(live_fn())
    except Exception as exc:  # noqa: BLE001 — any live failure must degrade gracefully
        logger.info("live data unavailable (%s) — serving baked snapshot", exc)
        return _json_safe(fallback_fn())


async def _live_or(live_fn, fallback_fn):
    """Await the snapshot without freezing every other request.

    live_bridge reaches the platform through blocking subprocess.run calls with
    timeouts of 45s (and 90s for the price refresh). Called straight from an
    `async def` handler, one slow refresh owns the event loop for that whole
    window: the health probe times out, the self-healer concludes the backend is
    dead, and the UI looks down while the process is merely busy. Handing the
    blocking call to a worker thread keeps the loop free to answer everything
    else while the refresh runs."""
    return await asyncio.to_thread(_live_or_sync, live_fn, fallback_fn)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="NSE AI Trading Terminal API")
api_router = APIRouter(prefix="/api")

# ── Optional Mongo (lazy, non-fatal) ────────────────────────────────
client = None
db = None
_mongo_url = os.environ.get("MONGO_URL")
if _mongo_url:
    try:
        from motor.motor_asyncio import AsyncIOMotorClient
        client = AsyncIOMotorClient(_mongo_url)
        db = client[os.environ.get("DB_NAME", "nse_terminal")]
        logger.info("Mongo client configured.")
    except Exception as exc:  # pragma: no cover
        logger.warning("Mongo disabled (%s). Continuing without persistence.", exc)


@api_router.get("/")
async def root():
    return {
        "service": "NSE AI Trading Terminal",
        "demo_mode": DEMO_MODE,
        "message": "Frontend should treat 'DEMO DATA' as simulated.",
    }


@api_router.get("/config")
async def config():
    try:
        status = await asyncio.to_thread(live.status)
        live_on = bool(status.get("live_enabled"))
    except Exception:  # noqa: BLE001
        live_on = False
    return {
        "demo_mode": DEMO_MODE,
        "live_enabled": live_on,
        "data_source": "live" if live_on else "snapshot",
        "version": "v1.0.0",
    }


@api_router.get("/home")
async def home():
    return await _live_or(live.get_home, dd.get_home)


@api_router.get("/market")
async def market():
    return await _live_or(live.get_market, dd.get_market)


@api_router.get("/screener")
async def screener(
    min_score: int = 0,
    setup: Optional[str] = None,
    sector: Optional[str] = None,
    signal: Optional[str] = None,
):
    data = await _live_or(live.get_screener, dd.get_screener)
    results = data["results"]
    if min_score:
        results = [r for r in results if r["score"] >= min_score]
    if setup and setup != "ALL":
        results = [r for r in results if r["setup"] == setup]
    if sector:
        results = [r for r in results if r["sector"].lower() == sector.lower()]
    if signal and signal != "ALL":
        results = [r for r in results if r["signal"] == signal]
    data["results"] = results
    data["filtered_count"] = len(results)
    return data


@api_router.get("/stock/{symbol}")
async def stock(symbol: str):
    sym = symbol.upper()
    # 1) real per-stock workspace — today's snapshot OR on-demand live scoring
    try:
        return live.get_stock(sym)
    except LookupError:
        # bridge healthy, but no market data could be obtained for this symbol
        # (invalid/delisted ticker, or provider temporarily unavailable) →
        # honest state, never a fabricated workspace.
        return {
            "error": (
                f"No market data available for {sym}. It may be an invalid or "
                "delisted ticker, or the data provider is temporarily "
                "unavailable (markets closed / throttled) — try again shortly."
            ),
            "not_in_snapshot": True,
            "symbol": sym,
        }
    except Exception as exc:  # bridge unavailable → dev/demo fallback
        logger.info("live stock lookup unavailable for %s (%s)", sym, exc)
    # 2) fallback: demo universe (only when the live bridge itself is down)
    data = dd.get_stock(sym)
    if "error" in data:
        raise HTTPException(status_code=404, detail=data["error"])
    return data


@api_router.get("/portfolio")
async def portfolio():
    return await _live_or(live.get_portfolio, dd.get_portfolio)


@api_router.get("/live-status")
async def live_status():
    return live.status()


@api_router.get("/paper-trading")
async def paper_overview():
    return await _live_or(live.get_paper, dd.get_paper_overview)


@api_router.get("/paper-trading/positions")
async def paper_positions():
    return await _live_or(
        lambda: {"positions": live.get_paper().get("open_positions") or []},
        lambda: {"positions": dd.get_paper_positions()},
    )


@api_router.get("/paper-trading/signals")
async def paper_signals():
    return await _live_or(
        lambda: {"signals": live.get_paper_signals()},
        lambda: {"signals": dd.get_paper_signals()},
    )


@api_router.get("/paper-trading/options")
async def paper_options():
    return await _live_or(live.get_paper_options, dd.get_paper_options)


@api_router.get("/paper-trading/p5")
async def paper_p5():
    # ai_assisted: true -- P5 portfolio (momentum + condor), read-only
    return await _live_or(live.get_p5, lambda: {"source": "unavailable"})


@api_router.get("/self-learning/agents")
async def self_learning_agents():
    return await _live_or(live.get_selflearn_agents, dd.get_selflearn_agents)


@api_router.get("/self-learning/research")
async def self_learning_research():
    return await _live_or(live.get_research_audit, dd.get_research_audit)


@api_router.get("/killswitch")
async def killswitch():
    import killswitch_state as kss
    platform = None
    try:
        platform = live.get_killswitch()
    except Exception as exc:  # noqa: BLE001
        logger.info("kill-switch platform status unavailable (%s)", exc)
    return kss.get_state(platform)


@api_router.post("/killswitch/toggle")
async def killswitch_toggle(payload: Optional[dict] = None):
    import killswitch_state as kss
    payload = payload or {}
    platform = None
    try:
        platform = live.get_killswitch()
    except Exception:  # noqa: BLE001
        pass
    if "active" in payload:
        active = bool(payload["active"])
    else:
        active = not bool(kss.get_state(platform).get("active"))
    kss.set_state(active, payload.get("reason", ""))
    return kss.get_state(platform)


@api_router.get("/alerts")
async def alerts():
    return await _live_or(live.get_alerts, dd.get_alerts)


@api_router.get("/system-health")
async def system_health():
    return await _live_or(live.get_system_health, dd.get_system_health)


@api_router.get("/journal")
async def journal():
    return await _live_or(live.get_journal, dd.get_journal)


@api_router.get("/entry")
async def entry():
    return await _live_or(live.get_entry_live, dd.get_entry)


@api_router.get("/tax")
async def tax():
    return await _live_or(live.get_tax, dd.get_tax)


@api_router.get("/todays-movers")
async def todays_movers():
    return await _live_or(live.get_movers_live, dd.get_todays_movers)


@api_router.get("/mf")
async def mutual_funds():
    return dd.get_mf()


@api_router.get("/intel")
async def intel():
    return await _live_or(live.get_intel_live, dd.get_intel)


@api_router.get("/radar")
async def radar():
    return dd.get_radar()


@api_router.get("/radar/validation")
async def radar_validation():
    return dd.get_radar_validation()


@api_router.get("/levels-52w")
async def levels_52w():
    """52-week highs/lows. A full scan is ~3s, so it runs in a worker thread to
    keep the event loop free (see _live_or). There is deliberately no demo
    fallback: the feed reports failures in its own 'error' field with empty
    tables, and fabricated 52-week extremes would be indistinguishable from
    real ones."""
    return await asyncio.to_thread(levels52w_feed.get_levels_52w)


@api_router.get("/strategy-center")
async def strategy_center():
    return await _live_or(live.get_strategy_live, dd.get_strategy)


@api_router.get("/intraday")
async def intraday():
    return await _live_or(live.get_intraday_live, dd.get_intraday)


@api_router.get("/ipo")
async def ipo():
    return await _live_or(live.get_ipo_live, dd.get_ipo)


@api_router.get("/research-agent/profiles")
async def research_agent_profiles():
    return await _live_or(live.get_research_agent, dd.get_research_agent)


@api_router.get("/research-agent/signoffs")
async def research_agent_signoffs():
    return dd.get_research_signoffs()


@api_router.post("/research-agent/signoff")
async def research_agent_signoff(payload: dict):
    symbol = (payload or {}).get("symbol", "")
    decision = (payload or {}).get("decision", "")
    note = (payload or {}).get("note", "")
    try:
        return dd.save_research_signoff(symbol, decision, note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ── Live price WebSocket + Angel One real-time bridge ────────────────
#
# Architecture:
#   Angel One SmartWebSocketV2 (background thread)
#     → tick → asyncio.Queue (thread-safe bridge)
#       → _tick_broadcast_loop (drains queue every 250ms)
#         → all connected browser WebSocket clients
#
# Fallback: if Angel One WS is down, _snapshot_broadcast_loop sends the
# file-based price cache every 5 s so the UI never goes fully dark.

_ws_price_clients: dict = {}       # id(ws) → WebSocket
_tick_queue: asyncio.Queue = None  # filled by Angel WS thread, drained by asyncio loop
_angel_loop = None                  # the running asyncio event loop (set at startup)

# ── SS_DIR — swing_screener project root (same resolution as live_bridge) ──
_SS_DIR = getattr(live, "SS_DIR", None)
if _SS_DIR and str(_SS_DIR) not in sys.path:
    sys.path.insert(0, str(_SS_DIR))


class _AngelTickerBridge:
    """
    Connects to Angel One SmartWebSocketV2 in a daemon thread.
    Each LTP tick is forwarded to the asyncio event loop via call_soon_threadsafe.
    Auto-reconnects on close.
    """

    def __init__(self):
        self._token_sym: dict = {}   # token_str → symbol

    def start(self, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue) -> None:
        self._loop  = loop
        self._queue = queue
        threading.Thread(target=self._run_with_retry, daemon=True, name="angel-ticker").start()

    def _run_with_retry(self) -> None:
        import time
        attempt = 0
        while True:
            try:
                attempt += 1
                self._connect()
            except Exception as exc:
                logger.warning("Angel ticker error (attempt %d): %s", attempt, exc)
            time.sleep(min(30, 5 * attempt))  # back-off before reconnect

    def _connect(self) -> None:
        if not _SS_DIR:
            return

        import warnings
        warnings.filterwarnings("ignore")
        import credentials as cr
        import pyotp
        from SmartApi import SmartConnect
        from SmartApi.smartWebSocketV2 import SmartWebSocketV2
        from angel_instruments import get_symbol_token, get_instrument_info

        totp   = pyotp.TOTP(cr.ANGEL_TOTP_KEY).now()
        smart  = SmartConnect(api_key=cr.ANGEL_API_KEY)
        sess   = smart.generateSession(cr.ANGEL_CLIENT_ID, cr.ANGEL_PASSWORD, totp)

        if not (sess.get("status") and sess.get("data")):
            raise RuntimeError("Angel One login failed")

        jwt_tok  = sess["data"]["jwtToken"]
        feed_tok = sess["data"]["feedToken"]
        logger.info("Angel One WS login OK")

        # ── symbols to subscribe ────────────────────────────────────
        self._token_sym.clear()
        symbols = []
        try:
            from notify import HOLDINGS_META
            symbols += list(HOLDINGS_META.keys())
        except Exception:
            pass
        try:
            import journal
            for t in (journal.get_open_trades() or []):
                s = (t.get("symbol") or "").upper()
                if s and s not in symbols:
                    symbols.append(s)
        except Exception:
            pass
        try:
            paper = live.get_paper()
            for p in (paper.get("open_positions") or []):
                s = (p.get("symbol") or "").upper()
                if s and s not in symbols:
                    symbols.append(s)
        except Exception:
            pass

        token_list = []
        for sym in symbols:
            tok = get_symbol_token(sym)
            if tok:
                self._token_sym[tok] = sym
                token_list.append(tok)

        if not token_list:
            raise RuntimeError("No Angel One tokens resolved")

        logger.info("Angel One WS: subscribing %d symbols → %s…", len(token_list), symbols[:4])

        # ── WebSocket callbacks ────────────────────────────────────
        sws = SmartWebSocketV2(jwt_tok, cr.ANGEL_API_KEY, cr.ANGEL_CLIENT_ID, feed_tok)

        def _on_open(wsapp):
            sws.subscribe("nse_eq", 1, [{"exchangeType": 1, "tokens": token_list}])
            logger.info("Angel One WS subscribed")
            # Fetch initial LTP for any symbol not already in the REST prices cache
            try:
                cached = set(live.get_live_prices().get("prices", {}).keys())
                missing = [sym for sym in self._token_sym.values() if sym not in cached]
                for sym in missing:
                    tok = [t for t, s in self._token_sym.items() if s == sym]
                    if not tok:
                        continue
                    try:
                        # Use the real Angel trading symbol (e.g. GANESHBE-BE for
                        # trade-to-trade names), not a hardcoded -EQ suffix.
                        info = get_instrument_info(sym)
                        trading_sym = (info or {}).get("symbol") or (sym + "-EQ")
                        r = smart.ltpData("NSE", trading_sym, tok[0])
                        ltp = float((r.get("data") or {}).get("ltp", 0))
                        if ltp > 0:
                            self._loop.call_soon_threadsafe(
                                self._queue.put_nowait, {"s": sym, "p": ltp}
                            )
                            logger.info("Initial LTP for %s: %.2f", sym, ltp)
                    except Exception:
                        pass
            except Exception:
                pass

        def _on_data(wsapp, msg):
            try:
                if isinstance(msg, str):
                    msg = _json.loads(msg)
                tok = str(msg.get("token") or "")
                if not tok:
                    return
                ltp = float(msg.get("last_traded_price", 0)) / 100
                if ltp <= 0:
                    return
                sym = self._token_sym.get(tok)
                if not sym:
                    return
                self._loop.call_soon_threadsafe(
                    self._queue.put_nowait, {"s": sym, "p": ltp}
                )
            except Exception:
                pass

        def _on_error(wsapp, err):
            logger.warning("Angel WS error: %s", err)

        def _on_close(wsapp):
            logger.info("Angel WS closed — will reconnect")

        sws.on_open  = _on_open
        sws.on_data  = _on_data
        sws.on_error = _on_error
        sws.on_close = _on_close
        sws.connect()   # blocks until closed/error — retry loop above handles reconnect


_angel_ticker = _AngelTickerBridge()


@app.websocket("/ws/prices")
async def ws_prices(websocket: WebSocket):
    await websocket.accept()
    wid = id(websocket)
    _ws_price_clients[wid] = websocket
    try:
        # Send current REST snapshot immediately so the UI isn't blank on connect
        await _push_snapshot(websocket)
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=25.0)
            except asyncio.TimeoutError:
                await websocket.send_text('{"type":"ping"}')
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        _ws_price_clients.pop(wid, None)


async def _push_snapshot(ws: WebSocket) -> None:
    """Send the file-based price cache snapshot once (on connect or as fallback)."""
    try:
        loop = asyncio.get_running_loop()
        data = await loop.run_in_executor(None, live.get_live_prices)
        payload = _json.dumps({
            "type": "prices",
            "prices": _json_safe(data.get("prices", {})),
            "indices": _json_safe(data.get("indices", {})),
            "ts": data.get("as_of", ""),
        })
        await ws.send_text(payload)
    except Exception as exc:
        logger.debug("snapshot push failed: %s", exc)


async def _broadcast_payload(payload: str) -> None:
    dead = []
    for wid, ws in list(_ws_price_clients.items()):
        try:
            await ws.send_text(payload)
        except Exception:
            dead.append(wid)
    for wid in dead:
        _ws_price_clients.pop(wid, None)


@app.on_event("startup")
async def _start_price_broadcaster():
    global _tick_queue, _angel_loop
    _tick_queue  = asyncio.Queue()
    _angel_loop  = asyncio.get_running_loop()
    # Start Angel One WS (background thread → asyncio queue)
    if _SS_DIR:
        _angel_ticker.start(_angel_loop, _tick_queue)
    # Async loops that serve browser clients
    asyncio.create_task(_tick_broadcast_loop())      # real-time: drains Angel WS queue
    asyncio.create_task(_snapshot_broadcast_loop())  # fallback: REST cache every 5 s
    # Pre-warm modules with a slow cold-import (e.g. weekly_review pulls in journal/
    # pandas) in the background so the FIRST real user request isn't the one paying
    # that cost — avoids the tax page (or similar) looking "stuck" right after a restart.
    asyncio.create_task(asyncio.to_thread(_warmup_modules))


def _warmup_modules():
    for mod in ("weekly_review", "journal", "opportunity_finder"):
        try:
            __import__(mod)
        except Exception:
            pass
    # Pre-populate the shared "_raw" cache (home/journal/market/portfolio/paper-
    # trading/etc. all key off this one _collect() subprocess result) so the
    # first wave of page loads after a restart hits a warm cache instead of each
    # spawning its own duplicate collector subprocess (cache-stampede — was
    # making nearly every tab time out right after a restart).
    try:
        live.get_home()
    except Exception:
        pass


async def _tick_broadcast_loop():
    """Drain tick queue 4×/s and fan out to all browser WS clients."""
    while True:
        await asyncio.sleep(0.25)
        if _tick_queue is None or _tick_queue.empty() or not _ws_price_clients:
            continue
        latest: dict = {}
        while not _tick_queue.empty():
            try:
                t = _tick_queue.get_nowait()
                latest[t["s"]] = t["p"]
            except asyncio.QueueEmpty:
                break
        if not latest:
            continue
        await _broadcast_payload(_json.dumps({"type": "prices", "prices": latest}))


async def _snapshot_broadcast_loop():
    """Send full REST-cache snapshot every 5 s as a fallback / for newly joined clients."""
    while True:
        await asyncio.sleep(5)
        if not _ws_price_clients:
            continue
        loop = asyncio.get_running_loop()
        try:
            data = await loop.run_in_executor(None, live.get_live_prices)
            prices  = _json_safe(data.get("prices", {}))
            indices = _json_safe(data.get("indices", {}))
            if not prices and not indices:
                continue
            payload = _json.dumps({
                "type": "prices",
                "prices": prices,
                "indices": indices,
                "ts": data.get("as_of", ""),
            })
            await _broadcast_payload(payload)
        except Exception:
            pass


app.include_router(api_router)
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("shutdown")
async def shutdown_db_client():
    if client is not None:
        client.close()


# ── Optional single-service mode: serve the built frontend from FastAPI ──────
# When a compiled frontend (Vite `dist/`) is present, serve it from "/" so the
# whole dashboard is reachable from ONE origin — no CORS, a single deploy. The
# API stays authoritative because `api_router` is already registered above; only
# non-/api paths fall through to the SPA shell. This block is completely inert
# when no build is found (the normal local-dev setup, where the frontend runs
# separately on :3000), so it never affects development.
def _resolve_frontend_dist() -> Optional[str]:
    candidates = [
        os.environ.get("FRONTEND_DIST"),
        str(ROOT_DIR / "static"),
        str(ROOT_DIR.parent / "frontend" / "dist"),
    ]
    for c in candidates:
        if c and os.path.isdir(c) and os.path.isfile(os.path.join(c, "index.html")):
            return c
    return None


_FRONTEND_DIST = _resolve_frontend_dist()
if _FRONTEND_DIST:
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import FileResponse

    _INDEX_HTML = os.path.join(_FRONTEND_DIST, "index.html")
    _ASSETS_DIR = os.path.join(_FRONTEND_DIST, "assets")
    if os.path.isdir(_ASSETS_DIR):
        app.mount("/assets", StaticFiles(directory=_ASSETS_DIR), name="assets")

    @app.get("/", include_in_schema=False)
    async def _spa_root():
        return FileResponse(_INDEX_HTML)

    @app.get("/{full_path:path}", include_in_schema=False)
    async def _spa_catchall(full_path: str):
        # Unknown /api/* paths must stay honest JSON 404s, never the SPA shell.
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = os.path.join(_FRONTEND_DIST, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        # Any other path is a client-side route → serve the SPA entrypoint.
        return FileResponse(_INDEX_HTML)

    logger.info("Serving frontend from %s (single-service mode).", _FRONTEND_DIST)
