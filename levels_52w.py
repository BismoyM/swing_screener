"""52-week high/low proximity screen.

Read-only. This module observes; it decides nothing. It does not touch VIVEK,
OUR, Conviction V2, the entry engine, scoring, or the self-learning engine, and
nothing here may become an entry signal.

Where the data comes from, and why it matters
---------------------------------------------
The obvious implementation -- download prices and take a 252-bar max -- is the
one to avoid. Four modules in this repo already do exactly that
(sector_leaders, sector_engine, sector_rotation, research_tools), each with
`close.tail(252).max()`: a *Close*-based high, where technical.py uses the
intraday *High*. Those two disagree for any stock that spiked and closed off
its top. A fifth variant would be a fifth answer to "what is the 52-week high".

So the range is computed in exactly one place -- technical.add_52w_range() --
and prices come from fetch.get_ohlcv(), the declared canonical accessor
("All callers should use get_ohlcv() ... never yfinance directly"). At 450 days
that request is served from the same ohlcv_cache pickle the daily screener
already populates, so this is a read of existing data rather than a new
download path.

Why not the scan snapshot
-------------------------
scan_snapshots is the platform's snapshot layer, but it cannot answer this
question: it stores no 52-week columns, its scanner only fetches 90 days (a
52-week range is not computable from it), and it keeps only rows scoring at or
above MIN_SCORE. That last point matters most for the low screen -- a stock at
its 52-week low is precisely what the score filter drops, so a low list built
from the snapshot would come back near-empty and look like "no stocks are near
their lows" rather than "this source cannot see them".

Architecture tier: ANALYSIS. Reads fetch + technical + universe. Writes nothing.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ── Proximity thresholds — the single place these are defined ───────────────
AT_PCT = 1.0      # within 1% of the extreme  -> "AT"
NEAR_PCT = 3.0    # within 3% of the extreme  -> "NEAR"

# A 52-week window needs a year of trading days. Anything shorter produces a
# "52-week high" that is really a few-month high, which is worse than no answer.
MIN_HISTORY_BARS = 252

# Descriptive only. A volume surge next to a 52-week extreme is a thing worth
# looking at; it is not a reason to trade and must never be read as one.
VOLUME_SURGE_RATIO = 1.5

# Partial-session detection lives in technical.py beside the Vol_Ratio it
# interprets, so this module and news_picks share one definition rather than
# each carrying its own copy of the threshold.
from technical import PARTIAL_SESSION_MAX_RATIO  # noqa: E402  (re-exported)

BAND_AT_HIGH = "AT_HIGH"
BAND_NEAR_HIGH = "NEAR_HIGH"
BAND_AT_LOW = "AT_LOW"
BAND_NEAR_LOW = "NEAR_LOW"


def _finite(value: Any) -> Optional[float]:
    """float(value) when it is a real, finite number -- else None.

    Guards the whole module against NaN and inf leaking into comparisons,
    where they would silently answer False and drop rows without explanation."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return f


def ist_date(stamp: Any) -> Optional[str]:
    """The IST calendar date of a bar, as YYYY-MM-DD.

    The price cache stamps the same trading session two different ways
    depending on which feed served the symbol: tz-naive '2026-09-04 00:00'
    (already IST) from one, tz-aware '2026-09-03 18:30+00:00' (UTC) from the
    other. Those are the same session. Reading the date off the raw timestamp
    therefore reports a whole feed as a day behind and flags hundreds of
    perfectly current symbols as stale -- a data-health badge that lies in the
    alarming direction. Everything here compares IST dates only."""
    if stamp is None:
        return None
    try:
        if getattr(stamp, "tzinfo", None) is not None:
            from ist import IST
            stamp = stamp.astimezone(IST)
        return stamp.strftime("%Y-%m-%d")
    except Exception:
        try:
            return str(stamp)[:10]
        except Exception:
            return None


def classify_high(pct_from_high: Optional[float],
                  at_pct: float = AT_PCT,
                  near_pct: float = NEAR_PCT) -> Optional[str]:
    """Band a stock by its distance below the 52-week high.

    pct_from_high is technical.py's Pct_from_52H: zero at the high and negative
    below it. Boundaries are inclusive, so exactly -1.0% is AT and exactly
    -3.0% is NEAR; a stock above its 52-week high (a fresh high, positive) is
    AT rather than excluded."""
    p = _finite(pct_from_high)
    if p is None:
        return None
    distance = -p          # 0 at the high, growing as it falls away
    if distance < 0:
        distance = 0.0     # printed a new high today
    if distance <= at_pct:
        return BAND_AT_HIGH
    if distance <= near_pct:
        return BAND_NEAR_HIGH
    return None


def classify_low(pct_from_low: Optional[float],
                 at_pct: float = AT_PCT,
                 near_pct: float = NEAR_PCT) -> Optional[str]:
    """Band a stock by its distance above the 52-week low.

    pct_from_low is Pct_from_52L: zero at the low and positive above it."""
    p = _finite(pct_from_low)
    if p is None:
        return None
    distance = p
    if distance < 0:
        distance = 0.0     # printed a new low today
    if distance <= at_pct:
        return BAND_AT_LOW
    if distance <= near_pct:
        return BAND_NEAR_LOW
    return None


def _row_from_df(symbol: str, df) -> Optional[Dict[str, Any]]:
    """Last-bar 52-week facts for one symbol, or None if not answerable."""
    if df is None or len(df) < MIN_HISTORY_BARS:
        return None
    try:
        from technical import add_52w_range, add_volume
        work = add_52w_range(df.copy())
        if "Vol_Ratio" not in work.columns:
            work = add_volume(work)
        last = work.iloc[-1]
    except Exception as exc:
        logger.debug("52w compute failed for %s: %s", symbol, exc)
        return None

    close = _finite(last.get("Close"))
    high52 = _finite(last.get("High52W"))
    low52 = _finite(last.get("Low52W"))
    if close is None or high52 is None or low52 is None:
        return None
    if high52 <= 0 or low52 <= 0 or high52 < low52:
        return None

    try:
        data_ts = ist_date(work.index[-1])
    except Exception:
        data_ts = None

    # Both candidates are carried so scan() can pick once, for the whole
    # universe, after it knows whether the final session had finished.
    prev_vol_ratio = None
    prev_ts = None
    if len(work) >= 2:
        prev_vol_ratio = _finite(work.iloc[-2].get("Vol_Ratio"))
        try:
            prev_ts = ist_date(work.index[-2])
        except Exception:
            prev_ts = None

    return {
        "symbol": symbol,
        "close": close,
        "high_52w": high52,
        "low_52w": low52,
        "pct_from_high": _finite(last.get("Pct_from_52H")),
        "pct_from_low": _finite(last.get("Pct_from_52L")),
        "range_pos": _finite(last.get("Range52_Pos")),
        "vol_ratio": _finite(last.get("Vol_Ratio")),
        "prev_vol_ratio": prev_vol_ratio,
        "prev_timestamp": prev_ts,
        "volume": _finite(last.get("Volume")),
        "bars": int(len(work)),
        "data_timestamp": data_ts,
    }


def _decorate(row: Dict[str, Any], band: str,
              session_partial: bool = False,
              corpus_timestamp: Optional[str] = None,
              df=None,
              state_cache: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Attach the band, the descriptive flag, and read-only external state."""
    out = dict(row)
    out["band"] = band
    near_high = band in (BAND_AT_HIGH, BAND_NEAR_HIGH)

    # On a part-day bar the volume count is unfinished, so read conviction from
    # the last session that actually closed and say which one that was.
    if session_partial and row.get("prev_vol_ratio") is not None:
        vr = row.get("prev_vol_ratio")
        out["vol_ratio"] = vr
        out["vol_asof"] = row.get("prev_timestamp")
    else:
        vr = row.get("vol_ratio")
        out["vol_asof"] = row.get("data_timestamp")

    surge = vr is not None and vr >= VOLUME_SURGE_RATIO
    out["volume_surge"] = surge
    # Descriptive label only -- deliberately not named "signal", and never
    # consumed by any entry path.
    if surge:
        out["note"] = "Potential breakout" if near_high else "Potential breakdown"
    else:
        out["note"] = ""

    # A symbol whose own last candle predates the rest of the universe is
    # flagged rather than quietly listed beside fresher rows.
    ts = row.get("data_timestamp")
    out["stale"] = bool(corpus_timestamp and ts and ts < corpus_timestamp)

    out["company"] = _company_name(row["symbol"])

    # VIVEK/OUR are OBSERVED here, never computed and never used to include,
    # exclude, rank or score a row. A symbol appearing in both the high and low
    # tables is looked up once.
    symbol = row["symbol"]
    if state_cache is not None and symbol in state_cache:
        state = state_cache[symbol]
    else:
        state = {"vivek_state": _vivek_state(symbol, df)}
        our = _our_state(symbol, df)
        state["our_state"] = our["state"]
        state["our_score"] = our["score"]
        if state_cache is not None:
            state_cache[symbol] = state
    out.update(state)
    return out


_names_cache: Optional[Dict[str, str]] = None


def _company_name(symbol: str) -> str:
    global _names_cache
    if _names_cache is None:
        _names_cache = {}
        try:
            import csv
            with open("EQUITY_L.csv", newline="") as f:
                for r in csv.DictReader(f):
                    sym = (r.get("SYMBOL") or "").strip().upper()
                    if sym:
                        _names_cache[sym] = (r.get("NAME OF COMPANY") or "").strip()
        except Exception:
            pass
    return _names_cache.get((symbol or "").upper(), "")


def _vivek_state(symbol: str, df=None) -> str:
    """Read-only VIVEK lookup via the canonical strategy adapter.

    The adapter is given the frame this module already holds, so no second
    price download happens. Absent tooling is reported as blank -- never
    guessed at, and never computed here.

    (Earlier this imported a top-level `vivek_equity_tool` and passed it a
    symbol. That module lives at `strategy.vivek_equity_tool` and takes a
    DataFrame, so the import failed and the bare except turned every lookup
    into a blank cell -- a column that silently reported nothing rather than
    reporting that it could not answer.)
    """
    try:
        from strategies.vivek_strategy import get_vivek_signal
        sig = get_vivek_signal(symbol, df)
        return str(getattr(sig, "signal", "") or "")
    except Exception as exc:                                      # noqa: BLE001
        logger.debug("VIVEK state unavailable for %s: %s", symbol, exc)
        return ""


def _our_state(symbol: str, df=None) -> Dict[str, Any]:
    """Read-only OUR lookup via the canonical strategy adapter.

    Returns {'state': str, 'score': Optional[float]}. Same contract as VIVEK:
    observed, never computed here, never allowed to gate anything.
    """
    try:
        from strategies.our_strategy import get_our_signal
        sig = get_our_signal(symbol, df)
        return {"state": str(getattr(sig, "signal", "") or ""),
                "score": _finite(getattr(sig, "score", None))}
    except Exception as exc:                                      # noqa: BLE001
        logger.debug("OUR state unavailable for %s: %s", symbol, exc)
        return {"state": "", "score": None}


def scan(symbols: Optional[List[str]] = None,
         price_data: Optional[Dict[str, Any]] = None,
         at_pct: float = AT_PCT,
         near_pct: float = NEAR_PCT,
         days: int = 450) -> Dict[str, Any]:
    """Screen the universe for stocks at or near their 52-week extremes.

    price_data lets a caller (or a test) supply {symbol: DataFrame} directly;
    otherwise prices come from the canonical accessor, which at 450 days is
    served from the cache the daily screener already fills.

    Always returns a dict -- on failure the tables are empty and 'error'
    explains why, so the UI can show a data-health state instead of an empty
    table that looks like a real answer."""
    result: Dict[str, Any] = {
        "highs": [], "lows": [],
        "at_pct": at_pct, "near_pct": near_pct,
        "scanned": 0, "eligible": 0, "skipped_short_history": 0,
        "data_timestamp": None, "source": None, "error": None,
        "session_partial": False, "volume_asof": None, "stale_symbols": 0,
    }

    if price_data is None:
        try:
            from fetch import get_ohlcv
            if symbols is None:
                from universe import get_universe
                symbols = get_universe()
            price_data = get_ohlcv(list(symbols), days=days) or {}
            result["source"] = "fetch.get_ohlcv(days=%d)" % days
        except Exception as exc:
            logger.warning("52w scan could not load prices: %s", exc)
            result["error"] = "%s: %s" % (type(exc).__name__, exc)
            return result
    else:
        result["source"] = "caller-supplied"

    stamps = []
    rows = []
    for symbol, df in sorted(price_data.items()):
        result["scanned"] += 1
        row = _row_from_df(symbol, df)
        if row is None:
            result["skipped_short_history"] += 1
            continue
        result["eligible"] += 1
        rows.append(row)
        if row.get("data_timestamp"):
            stamps.append(row["data_timestamp"])

    if stamps:
        result["data_timestamp"] = max(stamps)

    # Ask the universe whether the final session had closed before trusting its
    # volume. One stock with thin volume is a quiet stock; the median stock
    # showing a fraction of its normal day means the session is still running.
    from technical import is_partial_session
    result["session_partial"] = is_partial_session(
        price_data[r["symbol"]] for r in rows)

    corpus_ts = result["data_timestamp"]
    state_cache: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        if corpus_ts and row.get("data_timestamp") and row["data_timestamp"] < corpus_ts:
            result["stale_symbols"] += 1
        df_for_state = price_data.get(row["symbol"])
        band_hi = classify_high(row.get("pct_from_high"), at_pct, near_pct)
        if band_hi:
            result["highs"].append(
                _decorate(row, band_hi, result["session_partial"], corpus_ts,
                          df_for_state, state_cache))
        band_lo = classify_low(row.get("pct_from_low"), at_pct, near_pct)
        if band_lo:
            result["lows"].append(
                _decorate(row, band_lo, result["session_partial"], corpus_ts,
                          df_for_state, state_cache))

    vol_dates = [r["vol_asof"] for r in result["highs"] + result["lows"] if r.get("vol_asof")]
    if vol_dates:
        result["volume_asof"] = max(vol_dates)

    # Closest to the extreme first.
    result["highs"].sort(key=lambda r: -(r.get("pct_from_high") or -999))
    result["lows"].sort(key=lambda r: (r.get("pct_from_low") if r.get("pct_from_low") is not None else 999))

    return result
