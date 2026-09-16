"""
options_oi_scanner.py — Support/Resistance x Option-OI confluence scanner.

ANALYSIS TIER. Implements the published Vivek Singh (SEBI RA) options
automation methodology:

    1. Start with the F&O stock universe.
    2. For each stock, identify important support & resistance levels around CMP.
    3. Compare those levels with option Open Interest — find the strikes
       carrying the highest OI.
    4. Look for a MATCH: a support level at/near a high PUT-OI strike, or a
       resistance level at/near a high CALL-OI strike -> add to the watchlist.
    5. Monitor OI changes on watchlisted names.
    6. When OI changes significantly, trigger further analysis and check
       confirmation conditions: price action, volume, and delta.

Why the confluence matters: a high Put-OI strike is where option writers have
committed capital to defend the downside, so it tends to ACT as support. A
high Call-OI strike is where writers have capped the upside, so it tends to
act as resistance. When such a strike coincides with a technical level derived
independently from price, the level carries two unrelated forms of evidence.

This module only produces observations and watchlist candidates. It places no
orders and mutates no live trading configuration.

Public API
    fno_universe(kind='stock')                  -> list[str]
    find_levels(symbol, df=None)                -> dict
    oi_walls(underlying, expiry=None, ...)      -> dict
    scan_symbol(symbol, ...)                    -> dict | None
    scan(symbols=None, limit=..., ...)          -> list[dict]
    snapshot_oi(underlying, ...)                -> int rows written
    oi_changes(underlying, expiry, ...)         -> list[dict]
    monitor(underlyings, ...)                   -> list[dict]
"""
from __future__ import annotations

import logging
import os
import sqlite3
from datetime import datetime
from typing import Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

OI_DB_PATH = os.path.expanduser("~/options_oi_history.db")

# A level and a strike "match" when they are within this % of spot.
# Tightened 2026-09-10 from 1.0 -> 0.3: the 1.0% band admitted weak-confluence
# entries where the OI wall and the technical resistance were far apart (e.g. the
# FINNIFTY bear put spread entered at 0.728% gap and rallied against us, -18% to
# -34%). Winning trades entered at ~0.08-0.11% gap; 0.3% keeps those while
# rejecting mushy signals.
CONFLUENCE_TOL_PCT = 0.3
# A strike is a "wall" only if its OI is this multiple of the chain median.
WALL_RATIO = 1.5
# OI change (%) on a watchlisted strike that triggers further analysis.
SIGNIFICANT_OI_CHANGE_PCT = 20.0
# How many strikes each side of ATM to inspect for walls.
CHAIN_WIDTH = 10
# Swing-pivot fractal half-width (bars each side).
PIVOT_K = 3
# Levels further than this % from spot are irrelevant for near-term trading.
LEVEL_BAND_PCT = 12.0

BULLISH, BEARISH = "BULLISH", "BEARISH"

_DB_INITIALIZED = False


# ── OI history store ───────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(OI_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db() -> None:
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS oi_snapshots (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                ts          TEXT NOT NULL,
                snap_date   TEXT NOT NULL,
                underlying  TEXT NOT NULL,
                expiry      TEXT NOT NULL,
                strike      REAL NOT NULL,
                option_type TEXT NOT NULL,
                oi          REAL,
                volume      REAL,
                ltp         REAL,
                spot        REAL
            )
            """
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_oi_lookup ON oi_snapshots"
            "(underlying, expiry, strike, option_type, ts)"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_oi_ts ON oi_snapshots(ts)"
        )
        conn.commit()
    finally:
        conn.close()


def ensure_db() -> None:
    global _DB_INITIALIZED
    if not _DB_INITIALIZED:
        _init_db()
        _DB_INITIALIZED = True


# ── universe ───────────────────────────────────────────────────────────────

def fno_universe(kind: str = "stock") -> List[str]:
    """
    Underlyings that currently trade in the F&O segment.
    kind: 'stock' (default, per the strategy doc), 'index', or None for both.
    """
    import options_chain as oc
    return oc.get_underlyings(kind)


# ── technical support / resistance ─────────────────────────────────────────

def _swing_levels(highs: Sequence[float], lows: Sequence[float],
                  k: int = PIVOT_K) -> Dict[str, List[float]]:
    """Fractal swing highs/lows: a bar higher (lower) than k bars either side."""
    res, sup = [], []
    n = min(len(highs), len(lows))
    for i in range(k, n - k):
        window_h = highs[i - k:i + k + 1]
        window_l = lows[i - k:i + k + 1]
        if highs[i] == max(window_h) and highs[i] > 0:
            res.append(float(highs[i]))
        if lows[i] == min(window_l) and lows[i] > 0:
            sup.append(float(lows[i]))
    return {"resistance": res, "support": sup}


def _cluster(levels: Sequence[float], tol_pct: float = 0.75) -> List[Dict]:
    """
    Merge levels within tol_pct of each other. Touch count is real evidence:
    a level tested repeatedly is stronger than one touched once.
    """
    out: List[Dict] = []
    for lvl in sorted(levels):
        if out and abs(lvl - out[-1]["level"]) / max(out[-1]["level"], 1e-9) * 100.0 <= tol_pct:
            grp = out[-1]
            grp["touches"] += 1
            grp["_sum"] += lvl
            grp["level"] = round(grp["_sum"] / grp["touches"], 2)
        else:
            out.append({"level": round(lvl, 2), "touches": 1, "_sum": lvl})
    for grp in out:
        grp.pop("_sum", None)
    return out


def find_levels(symbol: str, df=None, spot: Optional[float] = None,
                days: int = 200) -> Dict:
    """
    Important support/resistance levels around CMP.

    Combines fractal swing pivots (clustered, with touch counts) and the
    previous session's floor pivots. Returns levels within LEVEL_BAND_PCT of
    spot, nearest first.
    """
    if df is None:
        try:
            import options_chain as oc
            df = oc.get_underlying_candles(symbol, days=days)
        except Exception as exc:  # pragma: no cover - network
            logger.debug("candles failed for %s: %s", symbol, exc)
            return {"symbol": symbol, "spot": spot, "support": [],
                    "resistance": [], "error": "no candles"}

    if df is None or len(df) < (PIVOT_K * 2 + 2):
        return {"symbol": symbol, "spot": spot, "support": [],
                "resistance": [], "error": "insufficient history"}

    highs = [float(x) for x in df["High"].tolist()]
    lows = [float(x) for x in df["Low"].tolist()]
    closes = [float(x) for x in df["Close"].tolist()]
    if spot is None:
        spot = closes[-1]

    swings = _swing_levels(highs, lows)
    sup = _cluster(swings["support"])
    res = _cluster(swings["resistance"])

    # Previous session floor pivots add intraday-relevant levels.
    try:
        from pivot_levels import calculate_floor_pivots
        piv = calculate_floor_pivots(highs[-2], lows[-2], closes[-2])
        for key in ("S1", "S2", "S3"):
            sup.append({"level": piv[key], "touches": 1, "source": "pivot"})
        for key in ("R1", "R2", "R3"):
            res.append({"level": piv[key], "touches": 1, "source": "pivot"})
    except Exception:
        pass

    band = spot * LEVEL_BAND_PCT / 100.0

    def _near(items, below: bool):
        out = []
        for it in items:
            lvl = it["level"]
            if abs(lvl - spot) > band:
                continue
            if below and lvl > spot:
                continue
            if not below and lvl < spot:
                continue
            it = dict(it)
            it.setdefault("source", "swing")
            it["dist_pct"] = round((lvl - spot) / spot * 100.0, 2)
            out.append(it)
        return sorted(out, key=lambda d: abs(d["dist_pct"]))

    return {
        "symbol": symbol,
        "spot": round(spot, 2),
        "support": _near(sup, below=True),
        "resistance": _near(res, below=False),
    }


# ── option-chain OI walls ──────────────────────────────────────────────────

def _median(vals: Sequence[float]) -> float:
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return 0.0
    mid = len(vals) // 2
    if len(vals) % 2:
        return float(vals[mid])
    return float((vals[mid - 1] + vals[mid]) / 2.0)


def oi_walls(underlying: str, expiry: Optional[str] = None,
             width: int = CHAIN_WIDTH, chain: Optional[Dict] = None) -> Dict:
    """
    Highest-OI Call and Put strikes for an underlying.

    Returns call_wall / put_wall dicts (strike, oi, ratio vs chain median),
    the full per-strike OI series, and PCR. ``ratio`` below WALL_RATIO means
    the OI is not concentrated enough to be treated as a wall.
    """
    import options_chain as oc
    if chain is None:
        chain = oc.build_chain(underlying, expiry=expiry, width=width,
                               with_quotes=True)
    rows = chain.get("rows") or []
    if not rows:
        return {"underlying": underlying, "expiry": chain.get("expiry"),
                "spot": chain.get("spot"), "call_wall": None, "put_wall": None,
                "strikes": [], "pcr": None, "error": "empty chain"}

    strikes = []
    for row in rows:
        ce, pe = row.get("CE") or {}, row.get("PE") or {}
        cq = ce.get("quote") or {}
        pq = pe.get("quote") or {}
        strikes.append({
            "strike": row["strike"],
            "call_oi": float(cq.get("oi") or 0.0),
            "put_oi": float(pq.get("oi") or 0.0),
            "call_ltp": cq.get("ltp"),
            "put_ltp": pq.get("ltp"),
            "call_volume": float(cq.get("volume") or 0.0),
            "put_volume": float(pq.get("volume") or 0.0),
        })

    call_med = _median([s["call_oi"] for s in strikes if s["call_oi"] > 0])
    put_med = _median([s["put_oi"] for s in strikes if s["put_oi"] > 0])

    call_top = max(strikes, key=lambda s: s["call_oi"]) if strikes else None
    put_top = max(strikes, key=lambda s: s["put_oi"]) if strikes else None

    def _wall(top, median_oi, key):
        if not top or top[key] <= 0:
            return None
        ratio = (top[key] / median_oi) if median_oi else 0.0
        return {
            "strike": top["strike"],
            "oi": top[key],
            "ratio": round(ratio, 2),
            "is_wall": ratio >= WALL_RATIO,
        }

    total_call = sum(s["call_oi"] for s in strikes)
    total_put = sum(s["put_oi"] for s in strikes)

    return {
        "underlying": (underlying or "").upper(),
        "expiry": chain.get("expiry"),
        "spot": chain.get("spot"),
        "atm": chain.get("atm"),
        "call_wall": _wall(call_top, call_med, "call_oi"),
        "put_wall": _wall(put_top, put_med, "put_oi"),
        "strikes": strikes,
        "total_call_oi": total_call,
        "total_put_oi": total_put,
        "pcr": round(total_put / total_call, 3) if total_call else None,
    }


# ── confluence scan ────────────────────────────────────────────────────────

def _match(level: float, strike: float, spot: float,
           tol_pct: float = CONFLUENCE_TOL_PCT) -> Optional[float]:
    """Distance in % of spot if level and strike coincide, else None."""
    if not spot:
        return None
    gap_pct = abs(level - strike) / spot * 100.0
    return round(gap_pct, 3) if gap_pct <= tol_pct else None


def scan_symbol(symbol: str, expiry: Optional[str] = None,
                width: int = CHAIN_WIDTH, tol_pct: float = CONFLUENCE_TOL_PCT,
                df=None, min_days_to_expiry: int = 1) -> Optional[Dict]:
    """
    Run the full confluence check for one underlying.

    Returns an observation dict (always, when data is available) with
    ``matches`` describing every support/put-OI or resistance/call-OI
    coincidence found, and ``watchlist`` True when at least one real wall
    matched a real level.
    """
    import options_chain as oc

    if expiry is None:
        expiry = oc.nearest_expiry(symbol, min_days=min_days_to_expiry)
    if not expiry:
        return {"symbol": (symbol or "").upper(), "watchlist": False,
                "matches": [], "error": "no expiry"}

    spot = oc.get_spot(symbol)
    if not spot:
        return {"symbol": (symbol or "").upper(), "expiry": expiry,
                "watchlist": False, "matches": [], "error": "no spot price"}

    chain = oc.build_chain(symbol, expiry=expiry, width=width,
                           with_quotes=True, spot=spot)
    if not chain.get("quotes_available"):
        # No premiums/OI means no OI analysis is possible. Say so explicitly
        # rather than reporting "no confluence found", which would be a lie.
        return {"symbol": (symbol or "").upper(), "expiry": expiry,
                "spot": round(spot, 2), "watchlist": False, "matches": [],
                "error": "option quotes unavailable (broker throttled/expired)"}

    walls = oi_walls(symbol, expiry=expiry, width=width, chain=chain)
    levels = find_levels(symbol, df=df, spot=spot)

    matches: List[Dict] = []

    put_wall = walls.get("put_wall")
    if put_wall:
        for lvl in levels.get("support", []):
            gap = _match(lvl["level"], put_wall["strike"], spot, tol_pct)
            if gap is not None:
                matches.append({
                    "kind": "SUPPORT_PUT_OI",
                    "bias": BULLISH,
                    "level": lvl["level"],
                    "level_source": lvl.get("source", "swing"),
                    "touches": lvl.get("touches", 1),
                    "strike": put_wall["strike"],
                    "oi": put_wall["oi"],
                    "oi_ratio": put_wall["ratio"],
                    "is_wall": put_wall["is_wall"],
                    "gap_pct": gap,
                    "dist_from_spot_pct": lvl.get("dist_pct"),
                })

    call_wall = walls.get("call_wall")
    if call_wall:
        for lvl in levels.get("resistance", []):
            gap = _match(lvl["level"], call_wall["strike"], spot, tol_pct)
            if gap is not None:
                matches.append({
                    "kind": "RESISTANCE_CALL_OI",
                    "bias": BEARISH,
                    "level": lvl["level"],
                    "level_source": lvl.get("source", "swing"),
                    "touches": lvl.get("touches", 1),
                    "strike": call_wall["strike"],
                    "oi": call_wall["oi"],
                    "oi_ratio": call_wall["ratio"],
                    "is_wall": call_wall["is_wall"],
                    "gap_pct": gap,
                    "dist_from_spot_pct": lvl.get("dist_pct"),
                })

    # Only a genuine wall (concentrated OI) counts for the watchlist.
    real = [m for m in matches if m["is_wall"]]
    real.sort(key=lambda m: (m["gap_pct"], -m["oi_ratio"]))

    return {
        "symbol": (symbol or "").upper(),
        "expiry": expiry,
        "spot": round(spot, 2),
        "atm": walls.get("atm"),
        "pcr": walls.get("pcr"),
        "call_wall": call_wall,
        "put_wall": put_wall,
        "support": levels.get("support", [])[:5],
        "resistance": levels.get("resistance", [])[:5],
        "matches": matches,
        "watchlist": bool(real),
        "top_match": real[0] if real else None,
        "bias": real[0]["bias"] if real else None,
        "scanned_at": datetime.now().isoformat(timespec="seconds"),
    }


def scan(symbols: Optional[Sequence[str]] = None, limit: int = 40,
         kind: str = "stock", expiry: Optional[str] = None,
         width: int = CHAIN_WIDTH, tol_pct: float = CONFLUENCE_TOL_PCT,
         watchlist_only: bool = True,
         snapshot: bool = False) -> List[Dict]:
    """
    Scan the F&O universe for S/R x OI confluence.

    Each symbol costs ~2 broker calls, so ``limit`` keeps a full-universe run
    bounded. Returns watchlist candidates sorted by confluence quality.
    """
    if symbols is None:
        symbols = fno_universe(kind)[:limit]
    else:
        symbols = list(symbols)[:limit]

    out: List[Dict] = []
    for sym in symbols:
        try:
            obs = scan_symbol(sym, expiry=expiry, width=width, tol_pct=tol_pct)
        except Exception as exc:  # pragma: no cover - network variance
            logger.debug("scan failed for %s: %s", sym, exc)
            continue
        if not obs:
            continue
        if snapshot and not obs.get("error"):
            try:
                snapshot_oi(sym, expiry=obs.get("expiry"), width=width)
            except Exception:
                pass
        if watchlist_only and not obs.get("watchlist"):
            continue
        out.append(obs)

    out.sort(key=lambda o: (
        0 if o.get("watchlist") else 1,
        (o.get("top_match") or {}).get("gap_pct", 99),
        -((o.get("top_match") or {}).get("oi_ratio", 0)),
    ))
    return out


# ── OI change monitoring ───────────────────────────────────────────────────

def snapshot_oi(underlying: str, expiry: Optional[str] = None,
                width: int = CHAIN_WIDTH, chain: Optional[Dict] = None) -> int:
    """Persist the current per-strike OI so changes can be measured later."""
    ensure_db()
    import options_chain as oc

    if chain is None:
        expiry = expiry or oc.nearest_expiry(underlying, min_days=0)
        if not expiry:
            return 0
        chain = oc.build_chain(underlying, expiry=expiry, width=width,
                               with_quotes=True)
    expiry = chain.get("expiry")
    spot = chain.get("spot")
    rows = chain.get("rows") or []
    if not rows or not expiry:
        return 0

    now = datetime.now()
    ts = now.isoformat(timespec="seconds")
    snap_date = now.date().isoformat()

    payload = []
    for row in rows:
        for ot in ("CE", "PE"):
            leg = row.get(ot) or {}
            q = leg.get("quote") or {}
            if not q:
                continue
            payload.append((
                ts, snap_date, (underlying or "").upper(), expiry,
                row["strike"], ot,
                float(q.get("oi") or 0.0), float(q.get("volume") or 0.0),
                q.get("ltp"), spot,
            ))
    if not payload:
        return 0

    conn = _connect()
    try:
        conn.executemany(
            "INSERT INTO oi_snapshots (ts, snap_date, underlying, expiry, "
            "strike, option_type, oi, volume, ltp, spot) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            payload,
        )
        conn.commit()
    finally:
        conn.close()
    return len(payload)


def oi_changes(underlying: str, expiry: Optional[str] = None,
               min_change_pct: float = SIGNIFICANT_OI_CHANGE_PCT) -> List[Dict]:
    """
    Compare the two most recent OI snapshots and report significant moves.

    Rising Call OI  -> writers building resistance (bearish pressure).
    Falling Call OI -> short covering above (bullish).
    Rising Put OI   -> writers defending support (bullish pressure).
    Falling Put OI  -> support being abandoned (bearish).
    """
    ensure_db()
    conn = _connect()
    try:
        params: List = [(underlying or "").upper()]
        where = "underlying = ?"
        if expiry:
            where += " AND expiry = ?"
            params.append(expiry)
        stamps = [
            r["ts"] for r in conn.execute(
                f"SELECT DISTINCT ts FROM oi_snapshots WHERE {where} "
                f"ORDER BY ts DESC LIMIT 2", params
            ).fetchall()
        ]
        if len(stamps) < 2:
            return []
        latest, prev = stamps[0], stamps[1]

        def _load(ts):
            rows = conn.execute(
                f"SELECT strike, option_type, oi, volume, ltp, spot "
                f"FROM oi_snapshots WHERE {where} AND ts = ?", params + [ts]
            ).fetchall()
            return {(r["strike"], r["option_type"]): dict(r) for r in rows}

        cur_map, prev_map = _load(latest), _load(prev)
    finally:
        conn.close()

    out: List[Dict] = []
    for key, cur in cur_map.items():
        old = prev_map.get(key)
        if not old:
            continue
        old_oi = float(old.get("oi") or 0.0)
        new_oi = float(cur.get("oi") or 0.0)
        if old_oi <= 0:
            continue
        change_pct = (new_oi - old_oi) / old_oi * 100.0
        if abs(change_pct) < min_change_pct:
            continue

        strike, ot = key
        rising = change_pct > 0
        if ot == "CE":
            signal = "RESISTANCE_BUILDING" if rising else "RESISTANCE_UNWINDING"
            bias = BEARISH if rising else BULLISH
        else:
            signal = "SUPPORT_BUILDING" if rising else "SUPPORT_UNWINDING"
            bias = BULLISH if rising else BEARISH

        out.append({
            "underlying": (underlying or "").upper(),
            "expiry": expiry,
            "strike": strike,
            "option_type": ot,
            "prev_oi": old_oi,
            "oi": new_oi,
            "oi_change": round(new_oi - old_oi, 2),
            "oi_change_pct": round(change_pct, 2),
            "ltp": cur.get("ltp"),
            "prev_ltp": old.get("ltp"),
            "spot": cur.get("spot"),
            "signal": signal,
            "bias": bias,
            "from_ts": prev,
            "to_ts": latest,
        })

    out.sort(key=lambda d: -abs(d["oi_change_pct"]))
    return out


def confirmations(underlying: str, change: Dict, df=None) -> Dict:
    """
    Step 6 of the strategy: when OI moves significantly, check the other
    confirmation conditions — price action, volume, and delta.

    Returns each check plus an ``agree`` count so the caller can require
    multiple independent confirmations before acting.
    """
    import options_chain as oc

    result: Dict = {"price_action": None, "volume": None, "delta": None,
                    "agree": 0, "checks": 0}

    if df is None:
        try:
            import options_chain as oc
            df = oc.get_underlying_candles(underlying, days=60)
        except Exception:  # pragma: no cover - network
            df = None

    bias = change.get("bias")

    if df is not None and len(df) >= 21:
        closes = [float(x) for x in df["Close"].tolist()]
        vols = [float(x) for x in df["Volume"].tolist()]

        ret = (closes[-1] - closes[-2]) / closes[-2] * 100.0 if closes[-2] else 0.0
        pa_bull = ret > 0
        result["price_action"] = {
            "last_return_pct": round(ret, 2),
            "direction": BULLISH if pa_bull else BEARISH,
            "agrees": (pa_bull and bias == BULLISH) or (not pa_bull and bias == BEARISH),
        }
        result["checks"] += 1
        if result["price_action"]["agrees"]:
            result["agree"] += 1

        avg_vol = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else 0.0
        ratio = (vols[-1] / avg_vol) if avg_vol else 0.0
        result["volume"] = {
            "last_volume": vols[-1],
            "avg_volume_20": round(avg_vol, 2),
            "ratio": round(ratio, 2),
            # Conviction needs participation: OI shifts on thin volume are noise.
            "agrees": ratio >= 1.2,
        }
        result["checks"] += 1
        if result["volume"]["agrees"]:
            result["agree"] += 1

    strike = change.get("strike")
    ot = change.get("option_type")
    spot = change.get("spot")
    expiry = change.get("expiry")
    ltp = change.get("ltp")
    if all(v is not None for v in (strike, ot, spot, expiry, ltp)) and ltp:
        contract = {"strike": strike, "option_type": ot, "expiry": expiry}
        try:
            greeks = oc.enrich_greeks(contract, float(ltp), float(spot))
            delta = greeks.get("delta")
            result["delta"] = {
                "delta": delta,
                "iv": greeks.get("iv"),
                "days_to_expiry": greeks.get("days_to_expiry"),
                # |delta| in 0.25-0.65 = meaningful directional sensitivity
                # without paying for deep ITM or lottery-ticket OTM.
                "agrees": delta is not None and 0.25 <= abs(delta) <= 0.65,
            }
            result["checks"] += 1
            if result["delta"]["agrees"]:
                result["agree"] += 1
        except Exception:
            pass

    result["confirmed"] = result["checks"] > 0 and result["agree"] >= 2
    return result


def monitor(underlyings: Sequence[str], expiry: Optional[str] = None,
            min_change_pct: float = SIGNIFICANT_OI_CHANGE_PCT,
            with_confirmations: bool = True,
            take_snapshot: bool = True) -> List[Dict]:
    """
    Steps 5-6 for a watchlist: snapshot OI, detect significant changes, and
    (optionally) run the confirmation checks on each trigger.
    """
    triggers: List[Dict] = []
    for sym in underlyings:
        try:
            if take_snapshot:
                snapshot_oi(sym, expiry=expiry)
            changes = oi_changes(sym, expiry=expiry,
                                 min_change_pct=min_change_pct)
        except Exception as exc:  # pragma: no cover - network variance
            logger.debug("monitor failed for %s: %s", sym, exc)
            continue
        for ch in changes:
            if with_confirmations:
                ch["confirmation"] = confirmations(sym, ch)
            triggers.append(ch)
    triggers.sort(key=lambda d: -abs(d.get("oi_change_pct", 0)))
    return triggers


if __name__ == "__main__":  # pragma: no cover - manual probe
    import argparse

    ap = argparse.ArgumentParser(description="S/R x Option-OI confluence scanner")
    ap.add_argument("--symbols", nargs="*", help="explicit symbols")
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--kind", default="stock", choices=["stock", "index"])
    ap.add_argument("--all", action="store_true", help="show non-matches too")
    ap.add_argument("--snapshot", action="store_true", help="persist OI")
    ap.add_argument("--monitor", action="store_true", help="OI change triggers")
    args = ap.parse_args()

    if args.monitor:
        syms = args.symbols or fno_universe(args.kind)[:args.limit]
        for t in monitor(syms):
            conf = t.get("confirmation") or {}
            print(f"{t['underlying']:12} {t['strike']:>9,.1f}{t['option_type']} "
                  f"OI {t['oi_change_pct']:+7.1f}%  {t['signal']:22} "
                  f"{t['bias']:8} confirmed={conf.get('confirmed')}")
    else:
        results = scan(symbols=args.symbols, limit=args.limit, kind=args.kind,
                       watchlist_only=not args.all, snapshot=args.snapshot)
        print(f"{len(results)} result(s)\n")
        for r in results:
            if r.get("error"):
                print(f"{r['symbol']:12} -- {r['error']}")
                continue
            tm = r.get("top_match")
            print(f"{r['symbol']:12} spot={r['spot']:>10,.2f} pcr={r['pcr']}")
            if tm:
                print(f"   MATCH {tm['kind']:22} {tm['bias']:8} "
                      f"level={tm['level']:,.2f} strike={tm['strike']:,.1f} "
                      f"gap={tm['gap_pct']}% oi_ratio={tm['oi_ratio']}x")
            cw, pw = r.get("call_wall"), r.get("put_wall")
            if cw:
                print(f"   call wall {cw['strike']:>10,.1f} oi={cw['oi']:>12,.0f} "
                      f"({cw['ratio']}x)")
            if pw:
                print(f"   put  wall {pw['strike']:>10,.1f} oi={pw['oi']:>12,.0f} "
                      f"({pw['ratio']}x)")
