"""
smc.py -- Smart Money Concepts (SMC / ICT) market-structure engine.

STATUS: SELF-CONTAINED, ADDITIVE, READ-ONLY PROTOTYPE.
Nothing in the application imports this module. It computes *context/confluence*
only -- Break of Structure (BOS), Change of Character (CHoCH), Order Blocks (OB),
Fair Value Gaps (FVG), liquidity pools (equal highs/lows) and liquidity sweeps --
from OHLC candles. It deliberately does NOT touch Discovery / Conviction / VIVEK /
OUR scoring, the outcome engine, journalling, or either dashboard.

Design note (parity): if this is later surfaced, both the Streamlit dashboard and
the JS live_bridge can call the SAME helper (positions_smc / smc_context) so the
two dashboards show identical SMC context -- the same source-of-truth pattern used
by eod_report.open_positions_mtm().

Public API
----------
    analyze(symbol, interval="1d", days=180) -> dict   # full SMC read for one symbol
    smc_context(symbols, interval, days)     -> {symbol: dict}
    positions_smc(interval, days)            -> {symbol: dict}   # open journal positions

All outputs are plain, JSON-serialisable dicts.

Honest limitations
------------------
* Auto-detected zones are *approximate*; a discretionary trader's hand-drawn OB/FVG
  will differ. Treat this as confluence, never as a standalone signal.
* Fractal swings confirm K bars late, so the latest structure can lag by K bars.
* Power-of-3 phase labelling and Inducement (IDM) are intentionally NOT auto-labelled
  here -- they are too subjective to compute reliably.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

try:
    import numpy as np
    import pandas as pd
except Exception:  # pragma: no cover - environment without scientific stack
    np = None  # type: ignore
    pd = None  # type: ignore


# --------------------------------------------------------------------------- #
# Tunables
# --------------------------------------------------------------------------- #
SWING_K = 2          # fractal strength: a swing needs K higher/lower bars each side
MIN_BARS = 40        # minimum candles required to say anything meaningful
EQ_TOL_PCT = 0.25    # equal-high/low tolerance as % of price (also floored by ATR)
SWEEP_LOOKBACK = 12  # bars to look back for a recent liquidity sweep
FVG_LOOKBACK = 60    # bars to scan for fair-value gaps
OB_SEARCH = 12       # bars back from a break to locate the order-block candle
NEAR_PCT = 6.0       # only OB / FVG / liquidity within this % of price count as "near"


# --------------------------------------------------------------------------- #
# Low-level helpers
# --------------------------------------------------------------------------- #
def _col(df, name: str):
    """Return a column irrespective of capitalisation (Open/open/OPEN...)."""
    for cand in (name, name.title(), name.lower(), name.upper()):
        if cand in df.columns:
            return df[cand]
    raise KeyError(name)


def _atr(high, low, close, n: int = 14) -> float:
    if len(high) < 2:
        return float("nan")
    tr = np.maximum(
        high[1:] - low[1:],
        np.maximum(np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])),
    )
    if len(tr) == 0:
        return float("nan")
    n = min(n, len(tr))
    return float(np.mean(tr[-n:]))


def _fractal_idx(arr, k: int, is_high: bool) -> List[int]:
    """Indices of fractal swing highs (or lows) with K bars of confirmation each side."""
    out: List[int] = []
    n = len(arr)
    for i in range(k, n - k):
        seg = arr[i - k : i + k + 1]
        if is_high:
            if arr[i] == seg.max() and int(seg.argmax()) == k:
                out.append(i)
        else:
            if arr[i] == seg.min() and int(seg.argmin()) == k:
                out.append(i)
    return out


def _pivots(high, low, k: int):
    """Alternating H/L pivot sequence; consecutive same-kind pivots keep the extreme."""
    hs = [(i, "H", float(high[i])) for i in _fractal_idx(high, k, True)]
    ls = [(i, "L", float(low[i])) for i in _fractal_idx(low, k, False)]
    piv = sorted(hs + ls, key=lambda x: x[0])
    merged: List[list] = []
    for p in piv:
        if merged and merged[-1][1] == p[1]:
            if p[1] == "H" and p[2] >= merged[-1][2]:
                merged[-1] = list(p)
            elif p[1] == "L" and p[2] <= merged[-1][2]:
                merged[-1] = list(p)
        else:
            merged.append(list(p))
    return [tuple(m) for m in merged]


def _trend_from_pivots(piv) -> str:
    highs = [p for p in piv if p[1] == "H"]
    lows = [p for p in piv if p[1] == "L"]
    if len(highs) < 2 or len(lows) < 2:
        return "Range"
    hh = highs[-1][2] > highs[-2][2]
    hl = lows[-1][2] > lows[-2][2]
    lh = highs[-1][2] < highs[-2][2]
    ll = lows[-1][2] < lows[-2][2]
    if hh and hl:
        return "Bullish"
    if lh and ll:
        return "Bearish"
    return "Range"


def _events(o, h, l, c, k: int):
    """
    Detect structure breaks from the swing-pivot sequence:
        a higher-high pivot breaks the prior swing high -> bullish BOS
            (or CHoCH if the prevailing bias was bearish)
        a lower-low pivot breaks the prior swing low     -> bearish BOS / CHoCH
    The event bar is the FIRST bar whose CLOSE actually took out the broken level
    (more precise than the pivot bar for "bars_ago" and order-block location).
    Returns (events, final_bias). Latest event = current structure signal.
    """
    piv = _pivots(h, l, k)
    events: List[dict] = []
    bias: Optional[str] = None
    lh: Optional[float] = None  # last swing-high price / index
    lh_i: Optional[int] = None
    ll: Optional[float] = None  # last swing-low price / index
    ll_i: Optional[int] = None

    for idx, kind, price in piv:
        if kind == "H":
            if lh is not None and price > lh:
                bidx = idx
                for b in range((lh_i or 0) + 1, idx + 1):
                    if c[b] > lh:
                        bidx = b
                        break
                ev = "CHoCH" if bias == "bear" else "BOS"
                events.append({"idx": int(bidx), "dir": "bull", "type": ev, "level": float(lh)})
                bias = "bull"
            lh, lh_i = price, idx
        else:
            if ll is not None and price < ll:
                bidx = idx
                for b in range((ll_i or 0) + 1, idx + 1):
                    if c[b] < ll:
                        bidx = b
                        break
                ev = "CHoCH" if bias == "bull" else "BOS"
                events.append({"idx": int(bidx), "dir": "bear", "type": ev, "level": float(ll)})
                bias = "bear"
            ll, ll_i = price, idx

    return events, bias


def _ob_from_event(o, h, l, c, event: dict, side: str) -> Optional[dict]:
    """The order block = last opposite-colour candle before the impulsive break."""
    i0 = event["idx"]
    for i in range(i0 - 1, max(-1, i0 - OB_SEARCH - 1), -1):
        if i < 0:
            break
        if side == "bull" and c[i] < o[i]:
            return {"kind": "demand", "low": round(float(l[i]), 2), "high": round(float(h[i]), 2), "idx": int(i)}
        if side == "bear" and c[i] > o[i]:
            return {"kind": "supply", "low": round(float(l[i]), 2), "high": round(float(h[i]), 2), "idx": int(i)}
    return None


def _order_blocks(o, h, l, c, events, price: float) -> dict:
    demand = supply = None
    n = len(c)
    bull = [e for e in events if e["dir"] == "bull"]
    bear = [e for e in events if e["dir"] == "bear"]
    if bull:
        ob = _ob_from_event(o, h, l, c, bull[-1], "bull")
        if ob:
            mid = (ob["low"] + ob["high"]) / 2 or price
            ob["mitigated"] = bool(np.min(l[ob["idx"] + 1 :]) <= ob["high"]) if ob["idx"] + 1 < n else False
            ob["dist_pct"] = round((price / mid - 1) * 100, 2)
            demand = ob
    if bear:
        ob = _ob_from_event(o, h, l, c, bear[-1], "bear")
        if ob:
            mid = (ob["low"] + ob["high"]) / 2 or price
            ob["mitigated"] = bool(np.max(h[ob["idx"] + 1 :]) >= ob["low"]) if ob["idx"] + 1 < n else False
            ob["dist_pct"] = round((price / mid - 1) * 100, 2)
            supply = ob
    return {"demand": demand, "supply": supply}


def _fvgs(h, l, price: float) -> List[dict]:
    """Three-candle imbalances; keep unfilled gaps near the current price."""
    out: List[dict] = []
    n = len(h)
    start = max(1, n - FVG_LOOKBACK)
    for i in range(start, n - 1):
        if h[i - 1] < l[i + 1]:  # bullish FVG
            lo, hi = float(h[i - 1]), float(l[i + 1])
            filled = bool(np.min(l[i + 1 :]) <= lo)
            out.append({"type": "bull", "low": round(lo, 2), "high": round(hi, 2), "idx": int(i), "filled": filled})
        if l[i - 1] > h[i + 1]:  # bearish FVG
            lo, hi = float(h[i + 1]), float(l[i - 1])
            filled = bool(np.max(h[i + 1 :]) >= hi)
            out.append({"type": "bear", "low": round(lo, 2), "high": round(hi, 2), "idx": int(i), "filled": filled})
    near = [g for g in out if not g["filled"] and abs(((g["low"] + g["high"]) / 2) / price - 1) * 100 <= NEAR_PCT]
    return near[-4:]


def _liquidity(h, l, k: int, price: float, atr: float) -> dict:
    fh = _fractal_idx(h, k, True)
    fl = _fractal_idx(l, k, False)
    highs = sorted({round(float(h[i]), 2) for i in fh})
    lows = sorted({round(float(l[i]), 2) for i in fl})
    tol = max(price * EQ_TOL_PCT / 100, 0.15 * atr if atr == atr else 0.0)

    def eq(levels: List[float]) -> bool:
        for a in range(len(levels)):
            for b in range(a + 1, len(levels)):
                if abs(levels[a] - levels[b]) <= tol:
                    return True
        return False

    buy_side = [x for x in highs if x > price][:3]     # resting liquidity above price
    sell_side = [x for x in lows if x < price][-3:]    # resting liquidity below price
    return {
        "buy_side": buy_side,
        "sell_side": sell_side,
        "equal_highs": eq(highs),
        "equal_lows": eq(lows),
    }


def _sweep(h, l, c, k: int) -> Optional[dict]:
    """Most recent liquidity sweep: wick pierces a prior swing then close rejects back."""
    fh = _fractal_idx(h, k, True)
    fl = _fractal_idx(l, k, False)
    n = len(c)
    res: Optional[dict] = None
    for i in range(max(k, n - SWEEP_LOOKBACK), n):
        prior_h = [float(h[j]) for j in fh if j < i and j + k <= i - 1]
        prior_l = [float(l[j]) for j in fl if j < i and j + k <= i - 1]
        if prior_h:
            lvl = prior_h[-1]
            if h[i] > lvl and c[i] < lvl:
                res = {"type": "bearish", "level": round(lvl, 2), "idx": int(i), "bars_ago": int(n - 1 - i)}
        if prior_l:
            lvl = prior_l[-1]
            if l[i] < lvl and c[i] > lvl:
                res = {"type": "bullish", "level": round(lvl, 2), "idx": int(i), "bars_ago": int(n - 1 - i)}
    return res


def _summarize(o: dict) -> str:
    bits = [f"{o['trend']} structure"]
    s = o.get("structure")
    if s:
        side = "bullish" if s["direction"] == "bull" else "bearish"
        bits.append(f"{side} {s['type']} {s['bars_ago']}b ago @ {s['level']}")
    sw = o.get("sweep")
    if sw:
        bits.append(f"{sw['type']} sweep of {sw['level']} ({sw['bars_ago']}b ago)")
    ob = o.get("order_blocks", {})
    d = ob.get("demand")
    if d and not d.get("mitigated"):
        bits.append(f"unmitigated demand OB {d['low']}-{d['high']} ({d['dist_pct']}% away)")
    sup = ob.get("supply")
    if sup and not sup.get("mitigated"):
        bits.append(f"supply OB {sup['low']}-{sup['high']}")
    fresh = [g for g in o.get("fvg", []) if not g["filled"]]
    if fresh:
        bits.append(f"{len(fresh)} open FVG")
    liq = o.get("liquidity", {})
    if liq.get("equal_highs"):
        bits.append("equal highs (buy-side liq)")
    if liq.get("equal_lows"):
        bits.append("equal lows (sell-side liq)")
    return "; ".join(bits)


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def analyze(symbol: str, interval: str = "1d", days: int = 180) -> Dict[str, Any]:
    """Full SMC structural read for one symbol. Never raises; returns {'error': ...} on failure."""
    if pd is None or np is None:
        return {"symbol": symbol, "error": "numpy/pandas unavailable"}
    try:
        import market_data
        df = market_data.get_candles(symbol, interval=interval, days=days)
    except Exception as e:  # pragma: no cover - network/provider issues
        return {"symbol": symbol.upper(), "error": f"fetch failed: {e}"}
    if df is None or len(df) < MIN_BARS:
        return {"symbol": symbol.upper(), "error": "insufficient data", "bars": 0 if df is None else int(len(df))}

    try:
        o = _col(df, "Open").to_numpy(dtype=float)
        h = _col(df, "High").to_numpy(dtype=float)
        l = _col(df, "Low").to_numpy(dtype=float)
        c = _col(df, "Close").to_numpy(dtype=float)
    except Exception as e:
        return {"symbol": symbol.upper(), "error": f"bad OHLC columns: {e}"}

    price = float(c[-1])
    atr = _atr(h, l, c)
    piv = _pivots(h, l, SWING_K)
    trend = _trend_from_pivots(piv)
    events, _bias = _events(o, h, l, c, SWING_K)
    n = len(c)

    structure = None
    if events:
        e = events[-1]
        structure = {
            "type": e["type"],
            "direction": e["dir"],
            "level": round(float(e["level"]), 2),
            "bars_ago": int(n - 1 - e["idx"]),
        }

    out: Dict[str, Any] = {
        "symbol": symbol.upper(),
        "interval": interval,
        "bars": int(n),
        "last_close": round(price, 2),
        "atr": round(atr, 2) if atr == atr else None,
        "trend": trend,
        "structure": structure,
        "order_blocks": _order_blocks(o, h, l, c, events, price),
        "fvg": _fvgs(h, l, price),
        "liquidity": _liquidity(h, l, SWING_K, price, atr),
        "sweep": _sweep(h, l, c, SWING_K),
    }
    out["summary"] = _summarize(out)
    return out


def smc_context(symbols, interval: str = "1d", days: int = 180) -> Dict[str, Any]:
    """Batch SMC read for a list of symbols -> {SYMBOL: analyze(...)}."""
    result: Dict[str, Any] = {}
    for s in symbols:
        if not s:
            continue
        result[str(s).upper()] = analyze(str(s), interval=interval, days=days)
    return result


def positions_smc(interval: str = "1d", days: int = 180) -> Dict[str, Any]:
    """SMC read for every currently-open journal position (source-of-truth parity helper)."""
    try:
        import journal
        syms = sorted({t.get("symbol") for t in journal.get_open_trades() if t.get("symbol")})
    except Exception as e:  # pragma: no cover
        return {"error": f"journal unavailable: {e}"}
    return smc_context(syms, interval=interval, days=days)


# --------------------------------------------------------------------------- #
# CLI demo (safe: read-only). Usage:
#     python smc.py               # SMC read on open journal positions
#     python smc.py RELIANCE TCS  # SMC read on given symbols
# --------------------------------------------------------------------------- #
if __name__ == "__main__":  # pragma: no cover
    import json
    import sys

    args = [a for a in sys.argv[1:] if a]
    if args:
        syms = args
    else:
        try:
            import journal
            syms = sorted({t.get("symbol") for t in journal.get_open_trades() if t.get("symbol")})
        except Exception:
            syms = []
    if not syms:
        syms = ["RELIANCE"]

    print("SMC structural read (daily candles) -- context only, not a signal\n")
    for s in syms:
        r = analyze(s)
        print("=" * 70)
        print(s.upper())
        if r.get("error"):
            print("   error:", r["error"])
            continue
        print("   trend:", r["trend"], "| close:", r["last_close"], "| bars:", r["bars"])
        print("  ", r["summary"])
        # full JSON for the first symbol so the shape is visible
        if s == syms[0]:
            print("   --- full JSON ---")
            print(json.dumps(r, indent=2, default=float))
