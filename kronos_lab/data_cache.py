"""
data_cache.py — historical OHLCV loader + cache for the Kronos backtest.

For the *backtest* we need several years of split/dividend-adjusted daily bars, so we
pull directly from yfinance (auto_adjust=True) — exactly the source the owner's
``nse_next_day_predict.py`` already uses — and cache to disk under ``kronos_lab/data/``.
This keeps the heavy broker stack (smartapi/kiteconnect/…) out of the torch venv and
makes the experiment fully reproducible.

NOTE on the data contract: the live/production path would feed Kronos via
``fetch.get_ohlcv`` (Angel One → yfinance, corp-action adjusted + cached). The forecast
wrapper consumes that exact OHLCV format. We bypass it here only for long-history,
dependency-light, reproducible backtesting. Set ``use_fetch=True`` to route through the
real ``fetch.get_ohlcv`` instead.

Universe presets mirror ``nse_next_day_predict.py`` (Nifty 50 / 100) so results line up
with how the owner runs Kronos (``--index 100``).
"""

import os
import pickle
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_DATA_DIR = os.path.join(_THIS_DIR, "data")
os.makedirs(_DATA_DIR, exist_ok=True)

BENCHMARK = "^NSEI"

# ── Universe (mirrors nse_next_day_predict.py) ────────────────────────────────

NIFTY50 = [
    "ADANIPORTS", "ADANIENT", "ASIANPAINT", "AXISBANK", "BAJAJ-AUTO",
    "BAJAJFINSV", "BAJFINANCE", "BHARTIARTL", "BPCL", "BRITANNIA",
    "CIPLA", "COALINDIA", "DIVISLAB", "DRREDDY", "EICHERMOT",
    "GRASIM", "HCLTECH", "HDFCBANK", "HDFCLIFE", "HEROMOTOCO",
    "HINDALCO", "HINDUNILVR", "ICICIBANK", "INDUSINDBK", "INFY",
    "ITC", "JSWSTEEL", "KOTAKBANK", "LT", "LTIM",
    "M&M", "MARUTI", "NESTLEIND", "NTPC", "ONGC",
    "POWERGRID", "RELIANCE", "SBILIFE", "SBIN", "SHRIRAMFIN",
    "SUNPHARMA", "TATACONSUM", "TATAMOTORS", "TATASTEEL", "TCS",
    "TECHM", "TITAN", "TRENT", "ULTRACEMCO", "WIPRO",
]

NIFTY100_EXTRA = [
    "ABB", "ADANIGREEN", "AMBUJACEM", "APOLLOHOSP", "APLAPOLLO",
    "AUBANK", "BANDHANBNK", "BEL", "BERGEPAINT", "BOSCHLTD",
    "CANBK", "CHOLAFIN", "COLPAL", "DMART", "DELHIVERY",
    "GAIL", "GODREJCP", "GODREJPROP", "HAL", "HAVELLS",
    "HINDPETRO", "INDIGO", "IOC", "IRCTC", "KALYANKJIL",
    "LUPIN", "MANKIND", "MAXHEALTH", "MOTHERSON", "MUTHOOTFIN",
    "NAUKRI", "NMDC", "NYKAA", "OFSS", "PFC",
    "PIDILITIND", "PIIND", "POLYCAB", "PRESTIGE", "RECLTD",
    "SBICARD", "SIEMENS", "SRF", "TATAPOWER", "TATATECH",
    "TORNTPHARM", "TVSMOTOR", "UPL", "VEDL", "ZOMATO", "ZYDUSLIFE",
]

UNIVERSE = {
    "50": sorted(set(NIFTY50)),
    "100": sorted(set(NIFTY50 + NIFTY100_EXTRA)),
}


def universe(index: str = "100") -> List[str]:
    return UNIVERSE[str(index)]


# ── yfinance history ──────────────────────────────────────────────────────────

def _yf_symbol(sym: str) -> str:
    return sym if sym.startswith("^") else "%s.NS" % sym


def _normalise(df: pd.DataFrame) -> Optional[pd.DataFrame]:
    if df is None or df.empty:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.droplevel(1)
    df = df.rename(columns={
        "Open": "Open", "High": "High", "Low": "Low",
        "Close": "Close", "Adj Close": "Close", "Volume": "Volume",
    })
    keep = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]
    df = df[keep].dropna()
    if df.empty:
        return None
    idx = pd.to_datetime(df.index)
    try:
        idx = idx.tz_localize(None)
    except (TypeError, AttributeError):
        pass
    df.index = idx
    return df


def _fetch_yf(symbols: List[str], start: str, end: str) -> Dict[str, pd.DataFrame]:
    import yfinance as yf
    out: Dict[str, pd.DataFrame] = {}
    tickers = [_yf_symbol(s) for s in symbols]
    try:
        raw = yf.download(tickers, start=start, end=end, interval="1d",
                          auto_adjust=True, progress=False, group_by="ticker",
                          threads=True)
    except Exception:
        raw = None
    if raw is not None and isinstance(raw.columns, pd.MultiIndex):
        for sym, tk in zip(symbols, tickers):
            if tk in raw.columns.get_level_values(0):
                sub = raw[tk].copy()
                nd = _normalise(sub)
                if nd is not None and len(nd) >= 60:
                    out[sym] = nd
    # per-symbol fallback for any missing
    missing = [s for s in symbols if s not in out]
    import yfinance as yf2
    for sym in missing:
        try:
            sub = yf2.Ticker(_yf_symbol(sym)).history(
                start=start, end=end, interval="1d", auto_adjust=True)
            nd = _normalise(sub)
            if nd is not None and len(nd) >= 60:
                out[sym] = nd
        except Exception:
            continue
    return out


def _fetch_via_fetch_module(symbols: List[str], start: str, end: str) -> Dict[str, pd.DataFrame]:
    """Route through the live fetch.get_ohlcv (Angel→yfinance). Best-effort."""
    from fetch import get_ohlcv
    days = (pd.Timestamp(end) - pd.Timestamp(start)).days + 5
    data = get_ohlcv(symbols, days=days)
    out = {}
    for sym, df in (data or {}).items():
        nd = _normalise(df)
        if nd is not None:
            out[sym] = nd[nd.index >= pd.Timestamp(start)]
    return out


# ── Cache ─────────────────────────────────────────────────────────────────────

def _cache_path(index: str, start: str, end: str, source: str) -> str:
    name = "ohlcv_%s_%s_%s_%s.pkl" % (index, start, end, source)
    return os.path.join(_DATA_DIR, name)


def load_universe(
    index: str = "100",
    start: str = "2021-01-01",
    end: Optional[str] = None,
    refresh: bool = False,
    use_fetch: bool = False,
    symbols: Optional[List[str]] = None,
) -> Tuple[Dict[str, pd.DataFrame], pd.DataFrame]:
    """Load (cached) OHLCV for the universe + the Nifty benchmark.

    Returns (data, benchmark_df) where data maps symbol -> Open/High/Low/Close/Volume
    frame (DatetimeIndex), and benchmark_df is the Nifty 50 index over the same window.
    """
    if end is None:
        end = datetime.today().strftime("%Y-%m-%d")
    syms = symbols if symbols is not None else universe(index)
    source = "fetch" if use_fetch else "yf"
    path = _cache_path("custom" if symbols is not None else index, start, end, source)

    if os.path.exists(path) and not refresh:
        with open(path, "rb") as fh:
            blob = pickle.load(fh)
        return blob["data"], blob["benchmark"]

    if use_fetch:
        try:
            data = _fetch_via_fetch_module(syms, start, end)
        except Exception:
            data = _fetch_yf(syms, start, end)
    else:
        data = _fetch_yf(syms, start, end)

    bench_map = _fetch_yf([BENCHMARK], start, end)
    benchmark = bench_map.get(BENCHMARK, pd.DataFrame())

    with open(path, "wb") as fh:
        pickle.dump({"data": data, "benchmark": benchmark,
                     "meta": {"index": index, "start": start, "end": end,
                              "source": source, "n": len(data)}}, fh)
    return data, benchmark


# ── Regime labelling (fixed rule; per historical date) ────────────────────────

def regime_series(benchmark: pd.DataFrame) -> pd.Series:
    """Per-date BULL/SIDEWAYS/BEAR label from the Nifty benchmark (fixed a-priori rule).

    BULL     : close > EMA50 > EMA200  (uptrend)
    BEAR     : close < EMA200 and 20d return < -2%
    SIDEWAYS : otherwise
    Uses only trailing data, so it is point-in-time at each date.
    """
    if benchmark is None or benchmark.empty:
        return pd.Series(dtype=object)
    c = benchmark["Close"].astype(float)
    ema50 = c.ewm(span=50, adjust=False).mean()
    ema200 = c.ewm(span=200, adjust=False).mean()
    ret20 = c.pct_change(20) * 100.0
    labels = pd.Series("SIDEWAYS", index=c.index, dtype=object)
    labels[(c > ema50) & (ema50 > ema200)] = "BULL"
    labels[(c < ema200) & (ret20 < -2.0)] = "BEAR"
    return labels


def regime_asof(regimes: pd.Series, date: pd.Timestamp) -> str:
    """Regime label as of `date` (last label at or before the date)."""
    if regimes is None or regimes.empty:
        return "UNKNOWN"
    sub = regimes[regimes.index <= pd.Timestamp(date)]
    if sub.empty:
        return "UNKNOWN"
    return str(sub.iloc[-1])


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Prefetch + cache OHLCV for the Kronos backtest")
    ap.add_argument("--index", default="100", choices=["50", "100"])
    ap.add_argument("--start", default="2021-01-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--use-fetch", action="store_true")
    a = ap.parse_args()
    data, bench = load_universe(a.index, a.start, a.end, refresh=a.refresh, use_fetch=a.use_fetch)
    print("Loaded %d symbols; benchmark rows=%d" % (len(data), len(bench)))
    if data:
        any_sym = next(iter(data))
        print("Sample %s: %d bars %s -> %s" % (
            any_sym, len(data[any_sym]),
            data[any_sym].index[0].date(), data[any_sym].index[-1].date()))
    if not bench.empty:
        reg = regime_series(bench)
        print("Regime counts:", reg.value_counts().to_dict())
