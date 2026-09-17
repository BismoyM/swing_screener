"""
intraday_entry.py — Intraday Entry Assistant Engine (Phase D)

Reads today's top N swing candidates from the scan_snapshots DB, fetches 5-minute
candles via yfinance (only those N stocks — never the full universe), computes 6
intraday confirmation signals, and emits an Intraday Confidence Score (ICS 0-100)
with a BUY NOW / WAIT / SKIP decision.

This is NOT intraday trading. It is entry-timing improvement for CNC swing trades.
No MIS, no options, no futures.

Public API
----------
    get_intraday_signals(top_n=20) -> list[dict]
    get_confidence(symbol)         -> dict | None
    run_and_save(top_n=20)         -> str  (path to JSON file written)

CLI
---
    python3 intraday_entry.py --run              # compute + write JSON
    python3 intraday_entry.py --show             # compute + print table
    python3 intraday_entry.py --symbol INDGN     # single symbol detail
"""

import json
import os
import sys
import datetime
import logging

# Force UTF-8 stdout/stderr on Windows so emoji/arrow characters in printed
# output (e.g. "\U0001f514", "\u2192") never crash under a cp1252 console or
# redirected/scheduled-task log file (see intraday_alert.py for the same fix).
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import yfinance as yf
import pandas as pd

_DIR = os.path.dirname(os.path.abspath(__file__))

logging.basicConfig(level=logging.WARNING)
log = logging.getLogger(__name__)

# ── Load configurable weights and thresholds from intraday_weights.py ─────────
try:
    sys.path.insert(0, _DIR)
    import intraday_weights as _W
    SIGNAL_POINTS = dict(_W.WEIGHTS)
    ICS_BUY       = _W.ICS_BUY_THRESHOLD
    ICS_WAIT      = _W.ICS_WAIT_THRESHOLD
    ORB_MINUTES   = _W.ORB_MINUTES
    RSI_LOW       = _W.RSI_LOW
    RSI_HIGH      = _W.RSI_HIGH
    RSI_PERIOD    = _W.RSI_PERIOD
    EMA_FAST      = _W.EMA_FAST
    EMA_SLOW      = _W.EMA_SLOW
    VOL_LOOKBACK  = _W.VOL_LOOKBACK
    VOL_MULT      = _W.VOL_MULT
    DEFAULT_TOP_N = _W.DEFAULT_TOP_N
except ImportError:
    # Fallback defaults — should not happen in normal deployment
    log.warning("intraday_weights.py not found, using built-in defaults")
    SIGNAL_POINTS = {"vwap": 25, "orb": 20, "ema_cross": 15, "macd_cross": 15, "vol_spike": 15, "rsi_zone": 10}
    ICS_BUY, ICS_WAIT = 70, 45
    ORB_MINUTES, VOL_LOOKBACK, VOL_MULT = 30, 20, 1.5
    RSI_LOW, RSI_HIGH, RSI_PERIOD = 55, 70, 14
    EMA_FAST, EMA_SLOW = 9, 20
    DEFAULT_TOP_N = 20

_TODAY            = datetime.date.today()
_SIGNALS_FILE     = os.path.join(_DIR, f"intraday_signals_{_TODAY.isoformat()}.json")
_STATE_FILE       = os.path.join(_DIR, f"intraday_state_{_TODAY.isoformat()}.json")
_TRANSITION_FILE  = os.path.join(_DIR, f"intraday_transitions_{_TODAY.isoformat()}.json")


# ── State persistence ──────────────────────────────────────────────────────────

def _load_state() -> dict:
    """
    Load today's persisted decision state per symbol.
    Returns {symbol: {"decision": str, "ics": int, "changed_at": str}} or {}.
    Gracefully returns {} on any read error so scans are never blocked.
    """
    if not os.path.exists(_STATE_FILE):
        return {}
    try:
        with open(_STATE_FILE) as f:
            data = json.load(f)
        if data.get("date") != _TODAY.isoformat():
            return {}  # stale file from a previous day
        return data.get("states", {})
    except Exception as e:
        log.warning("State load failed (stateless fallback): %s", e)
        return {}


def _save_state(states: dict) -> None:
    try:
        with open(_STATE_FILE, "w") as f:
            json.dump({"date": _TODAY.isoformat(), "states": states}, f, indent=2)
    except Exception as e:
        log.warning("State save failed: %s", e)


def _append_transition(record: dict) -> None:
    transitions = []
    if os.path.exists(_TRANSITION_FILE):
        try:
            with open(_TRANSITION_FILE) as f:
                transitions = json.load(f)
        except Exception:
            transitions = []
    transitions.append(record)
    try:
        with open(_TRANSITION_FILE, "w") as f:
            json.dump(transitions, f, indent=2)
    except Exception as e:
        log.warning("Transition append failed: %s", e)


def get_transitions(date_str: str = None) -> list[dict]:
    """
    Return the transition log for a given date (default: today).
    Each entry has: symbol, scan_time, previous_decision, current_decision, ics, reason.
    """
    ds = date_str or _TODAY.isoformat()
    path = os.path.join(_DIR, f"intraday_transitions_{ds}.json")
    if not os.path.exists(path):
        return []
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return []


def _build_reason(signals: dict, decision: str) -> str:
    """Build a human-readable reason string from active signals."""
    active = []
    label_map = {
        "vwap":       "VWAP reclaimed",
        "orb":        "ORB breakout",
        "ema_cross":  "EMA aligned (9>20)",
        "macd_cross": "MACD crossover",
        "vol_spike":  "Volume spike",
        "rsi_zone":   "RSI in momentum zone",
    }
    for key in SIGNAL_POINTS:
        if signals.get(key):
            active.append(label_map[key])
    if not active:
        return f"No signals active ({decision})"
    return " · ".join(active)


# ── Technical helpers ──────────────────────────────────────────────────────────

def _ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def _rsi(series: pd.Series, period: int = RSI_PERIOD) -> float:
    delta  = series.diff().dropna()
    gain   = delta.clip(lower=0)
    loss   = (-delta).clip(lower=0)
    avg_g  = gain.ewm(com=period - 1, adjust=False).mean()
    avg_l  = loss.ewm(com=period - 1, adjust=False).mean()
    rs     = avg_g / avg_l.replace(0, float("nan"))
    rsi    = 100 - (100 / (1 + rs))
    return float(rsi.iloc[-1]) if not rsi.empty else float("nan")


def _vwap(df: pd.DataFrame) -> float:
    typical = (df["High"] + df["Low"] + df["Close"]) / 3
    vol     = df["Volume"].replace(0, float("nan"))
    return float((typical * vol).sum() / vol.sum())


def _macd_cross_today(close: pd.Series) -> bool:
    """True if MACD crossed above signal line in the most recent bar."""
    if len(close) < 26:
        return False
    macd   = _ema(close, 12) - _ema(close, 26)
    signal = _ema(macd, 9)
    # Cross: yesterday below, today above (or equal and rising)
    if len(macd) < 2:
        return False
    return bool(macd.iloc[-2] <= signal.iloc[-2] and macd.iloc[-1] > signal.iloc[-1])


def _compute_signals(df: pd.DataFrame) -> dict:
    """Given a 5m OHLCV DataFrame for today, compute all 6 signals."""
    if df is None or df.empty or len(df) < 3:
        return {k: False for k in SIGNAL_POINTS}

    close  = df["Close"]
    latest = close.iloc[-1]

    # VWAP
    vwap_val = _vwap(df)
    vwap_ok  = bool(latest > vwap_val)

    # ORB — first ORB_MINUTES rows = opening range
    orb_rows  = df.iloc[:max(1, ORB_MINUTES // 5)]
    orb_high  = float(orb_rows["High"].max())
    orb_ok    = bool(latest > orb_high)

    # EMA cross
    ema_fast_val = float(_ema(close, EMA_FAST).iloc[-1])
    ema_slow_val = float(_ema(close, EMA_SLOW).iloc[-1])
    ema_ok       = bool(ema_fast_val > ema_slow_val)

    # MACD cross
    macd_ok = _macd_cross_today(close)

    # RSI
    rsi_val = _rsi(close)
    rsi_ok  = bool(RSI_LOW <= rsi_val <= RSI_HIGH)

    # Volume spike
    vol       = df["Volume"]
    avg_vol   = float(vol.iloc[-VOL_LOOKBACK - 1: -1].mean()) if len(vol) > VOL_LOOKBACK else float(vol.mean())
    cur_vol   = float(vol.iloc[-1])
    vol_ok    = bool(avg_vol > 0 and cur_vol >= VOL_MULT * avg_vol)

    return {
        "vwap":       vwap_ok,
        "orb":        orb_ok,
        "ema_cross":  ema_ok,
        "macd_cross": macd_ok,
        "rsi_zone":   rsi_ok,
        "vol_spike":  vol_ok,
        "_vwap_level": round(vwap_val, 2),
        "_orb_high":   round(orb_high, 2),
        "_rsi":        round(rsi_val, 2) if not pd.isna(rsi_val) else None,
        "_price":      round(float(latest), 2),
    }


def _ics(signals: dict) -> int:
    total = 0
    for key, pts in SIGNAL_POINTS.items():
        if signals.get(key):
            total += pts
    return total


def _decision(ics: int) -> str:
    if ics >= ICS_BUY:
        return "BUY NOW"
    if ics >= ICS_WAIT:
        return "WAIT"
    return "SKIP"


# ── Intraday stop / target levels ───────────────────────────────────────────────
# The swing candidate carries POSITIONAL stop/target (often 15-25% wide, and by
# the time the intraday assistant runs the live price may already sit ABOVE the
# swing target). Surfacing those on the intraday page produced nonsensical rows —
# a "BUY NOW" with the target printed BELOW the live price and a swing-wide stop.
# For the Intraday Entry Assistant we instead derive INTRADAY-scaled levels from
# the live session: the stop rides just under the nearest intraday support (VWAP,
# or the ORB high once price has broken above it), clamped to a sane intraday risk
# band; the target is a fixed R-multiple projection above the live price. This
# guarantees the invariant  stop < price < target  for a long entry.
_INTRA_STOP_BUFFER  = 0.001   # place stop 0.1% below the support pivot
_INTRA_MIN_RISK_PCT = 0.004   # floor intraday risk at 0.4% of price
_INTRA_MAX_RISK_PCT = 0.025   # cap intraday risk at 2.5% of price
_INTRA_TARGET_RR    = 1.5     # target = price + 1.5 x risk


def _intraday_levels(price, vwap_level=None, orb_high=None):
    """Intraday stop/target for a long, derived from live intraday levels.

    Returns (stop, target) rounded to 2dp, or (None, None) when price is unknown
    (no bars). Always satisfies stop < price < target with an intraday-scaled
    risk band, so the swing levels' target-below-price artefact cannot occur."""
    try:
        price = float(price)
    except (TypeError, ValueError):
        return None, None
    if price <= 0:
        return None, None

    # nearest intraday support strictly below price (VWAP / ORB high as support)
    supports = [float(lvl) for lvl in (vwap_level, orb_high)
                if lvl is not None and 0 < float(lvl) < price]
    raw_stop = (max(supports) * (1 - _INTRA_STOP_BUFFER)) if supports \
        else price * (1 - _INTRA_MAX_RISK_PCT)

    # clamp the risk to an intraday band so the stop is never swing-wide/too tight
    risk = max(price * _INTRA_MIN_RISK_PCT,
               min(price - raw_stop, price * _INTRA_MAX_RISK_PCT))

    stop   = round(price - risk, 2)
    target = round(price + _INTRA_TARGET_RR * risk, 2)
    return stop, target


# ── Data fetch ─────────────────────────────────────────────────────────────────

def _fetch_5m(symbols: list[str]) -> dict[str, pd.DataFrame]:
    """Fetch 5m bars for today for the given NSE symbols. Returns {symbol: df}."""
    tickers = [f"{s}.NS" for s in symbols]
    result  = {}

    try:
        raw = yf.download(
            tickers,
            period="1d",
            interval="5m",
            group_by="ticker",
            auto_adjust=True,
            progress=False,
            threads=True,
        )
    except Exception as e:
        log.warning("yfinance 5m download failed: %s", e)
        return result

    if raw is None or raw.empty:
        return result

    for sym, ticker in zip(symbols, tickers):
        try:
            if len(tickers) == 1:
                df = raw.copy()
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
            else:
                df = raw[ticker].copy() if ticker in raw.columns.get_level_values(0) else pd.DataFrame()

            if df is None or df.empty:
                continue

            df = df.dropna(subset=["Close", "Volume"])
            # Keep only today's bars
            if hasattr(df.index, "date"):
                df = df[df.index.date == _TODAY]

            if not df.empty:
                result[sym] = df
        except Exception as e:
            log.debug("Could not extract %s: %s", sym, e)

    return result


# ── Top candidates from DB ─────────────────────────────────────────────────────

def _get_candidates(top_n: int = 20) -> list[dict]:
    """Return top N candidates from today's snapshot DB scan."""
    try:
        sys.path.insert(0, _DIR)
        from opportunity_finder import get_top_opportunities_from_snapshot
        opps = get_top_opportunities_from_snapshot(n=top_n)
        return opps or []
    except Exception as e:
        log.warning("Could not read snapshot DB: %s", e)
        return []


# ── Public API ─────────────────────────────────────────────────────────────────

def get_intraday_signals(top_n: int = 20) -> list[dict]:
    """
    Compute intraday signals for today's top N swing candidates.

    Returns a list of dicts, sorted by ICS descending:
        symbol, score_swing, ics, decision,
        signals (vwap/orb/ema_cross/macd_cross/rsi_zone/vol_spike),
        price, vwap_level, orb_high, rsi, updated_at
    """
    candidates = _get_candidates(top_n)
    if not candidates:
        return []

    # Market hours gate — only compute intraday signals during NSE session
    try:
        from market_status import get_market_status
        ms = get_market_status()
        if ms.get("status") not in ("LIVE", "PRE-MARKET", "AFTER-MARKET"):
            return []
    except Exception:
        pass  # if market_status unavailable, allow through

    symbols  = [c["symbol"] for c in candidates]

    # Prefer Angel One (real-time) over yfinance (15-min delayed), but fall back
    # PER SYMBOL. Angel returns a flaky partial subset each call, so an
    # all-or-nothing fallback would leave the names Angel missed with no candles
    # (their ICS forced to 0 — they could never qualify, even on a strong day).
    # Fetch yfinance only for the symbols Angel didn't return, then merge, so
    # every candidate is actually scored.
    def _has_bars(df) -> bool:
        try:
            return df is not None and len(df) > 0
        except Exception:
            return df is not None

    bars: dict = {}
    try:
        from intraday_angel_candles import fetch_5m_angel, is_angel_available
        if is_angel_available():
            bars = {s: df for s, df in (fetch_5m_angel(symbols) or {}).items()
                    if _has_bars(df)}
    except Exception:
        bars = {}

    angel_n = len(bars)
    missing = [s for s in symbols if s not in bars]
    if missing:
        for s, df in (_fetch_5m(missing) or {}).items():
            if _has_bars(df):
                bars[s] = df
    yf_n = len(bars) - angel_n

    if angel_n and yf_n:
        data_source = "angel+yfinance"
    elif angel_n:
        data_source = "angel"
    else:
        data_source = "yfinance"

    now_str  = datetime.datetime.now().isoformat(timespec="seconds")
    results  = []

    for cand in candidates:
        sym     = cand["symbol"]
        df      = bars.get(sym)
        signals = _compute_signals(df)

        ics  = _ics(signals)
        dec  = _decision(ics)

        pub_signals = {k: signals[k] for k in SIGNAL_POINTS}

        # INTRADAY-scaled stop/target from the live session (see _intraday_levels).
        # Fall back to the swing levels only when we have no live price (no bars).
        i_stop, i_target = _intraday_levels(
            signals.get("_price"), signals.get("_vwap_level"), signals.get("_orb_high"))

        results.append({
            "symbol":      sym,
            "score_swing": cand.get("score", 0),
            "ics":         ics,
            "decision":    dec,
            "signals":     pub_signals,
            "price":       signals.get("_price"),
            "vwap_level":  signals.get("_vwap_level"),
            "orb_high":    signals.get("_orb_high"),
            "rsi":         signals.get("_rsi"),
            "updated_at":  now_str,
            "data_source": data_source,
            # extra context from snapshot
            "setup_type":  cand.get("setup_type"),
            "sector":      cand.get("sector"),
            # intraday levels (what the Intraday Assistant surfaces)
            "stop":            i_stop if i_stop is not None else cand.get("stop"),
            "target_1":        i_target if i_target is not None else cand.get("target_1"),
            # positional levels kept for reference / swing follow-through
            "swing_stop":      cand.get("stop"),
            "swing_target_1":  cand.get("target_1"),
        })

    results.sort(key=lambda x: x["ics"], reverse=True)
    return results


def get_confidence(symbol: str):
    """
    Return the ICS dict for a single symbol from today's saved JSON file.
    Returns None if the file does not exist or the symbol is not in it.
    """
    if not os.path.exists(_SIGNALS_FILE):
        return None
    try:
        with open(_SIGNALS_FILE) as f:
            data = json.load(f)
        for item in data.get("candidates", []):
            if item.get("symbol", "").upper() == symbol.upper():
                return item
    except Exception:
        pass
    return None


def run_and_save(top_n: int = 20) -> tuple:
    """
    Compute intraday signals, apply state transition tracking, and write JSON.

    Returns (signals_path, transitions) where transitions is the list of
    candidates whose decision changed this scan — these are the only ones
    that should trigger notifications.
    """
    now_str   = datetime.datetime.now().isoformat(timespec="seconds")
    signals   = get_intraday_signals(top_n)
    prev_state = _load_state()
    new_state  = {}
    changed    = []  # candidates whose decision changed this scan

    for cand in signals:
        sym  = cand["symbol"]
        dec  = cand["decision"]
        ics  = cand["ics"]
        prev = prev_state.get(sym, {})
        prev_dec = prev.get("decision")  # None if first scan today

        changed_now = (prev_dec is not None) and (prev_dec != dec)
        first_seen  = prev_dec is None

        # Enrich candidate record with state fields
        cand["previous_decision"] = prev_dec
        cand["decision_changed"]  = changed_now
        cand["change_time"]       = now_str if (changed_now or first_seen) else prev.get("changed_at", now_str)
        cand["scan_time"]         = now_str
        cand["reason"]            = _build_reason(cand.get("signals", {}), dec)

        # Update persisted state
        new_state[sym] = {
            "decision":   dec,
            "ics":        ics,
            "changed_at": cand["change_time"],
        }

        # Log transition if decision actually changed (not first scan)
        if changed_now:
            transition = {
                "symbol":              sym,
                "scan_time":           now_str,
                "previous_decision":   prev_dec,
                "current_decision":    dec,
                "ics":                 ics,
                "reason":              cand["reason"],
            }
            _append_transition(transition)
            changed.append(cand)

    _save_state(new_state)

    payload = {
        "generated_at":    now_str,
        "market_date":     _TODAY.isoformat(),
        "top_n":           top_n,
        "changed_count":   len(changed),
        "candidates":      signals,
    }
    with open(_SIGNALS_FILE, "w") as f:
        json.dump(payload, f, indent=2)

    return _SIGNALS_FILE, changed


# ── CLI ────────────────────────────────────────────────────────────────────────

def _print_table(signals: list[dict]) -> None:
    buy   = [s for s in signals if s["decision"] == "BUY NOW"]
    wait  = [s for s in signals if s["decision"] == "WAIT"]
    skip  = [s for s in signals if s["decision"] == "SKIP"]

    print(f"\n⚡ INTRADAY ENTRY ASSISTANT — {_TODAY.isoformat()}")
    print(f"   BUY NOW: {len(buy)}   WAIT: {len(wait)}   SKIP: {len(skip)}")
    print()

    header = f"{'Symbol':<14} {'Swing':>5} {'ICS':>4} {'Decision':<9}  VWAP  ORB  EMA MACD  RSI  Vol  Price"
    print(header)
    print("─" * len(header))

    def _tick(v):
        return "✓" if v else "✗"

    for s in signals:
        sig = s["signals"]
        dec = s["decision"]
        icon = {"BUY NOW": "🟢", "WAIT": "🟡", "SKIP": "🔴"}.get(dec, "")
        price = f"₹{s['price']:,.2f}" if s["price"] else "—"
        print(
            f"{s['symbol']:<14} {s['score_swing']:>5} {s['ics']:>4} {icon}{dec:<8}  "
            f"{_tick(sig['vwap'])}     {_tick(sig['orb'])}    {_tick(sig['ema_cross'])}    "
            f"{_tick(sig['macd_cross'])}    {_tick(sig['rsi_zone'])}    {_tick(sig['vol_spike'])}  {price}"
        )
    print()


def _print_symbol(signals: list[dict], symbol: str) -> None:
    sym = symbol.upper()
    match = next((s for s in signals if s["symbol"] == sym), None)
    if not match:
        print(f"Symbol {sym} not in today's shortlist.")
        return
    sig = match["signals"]
    print(f"\n⚡ {sym} — Intraday Entry Detail")
    print(f"  Decision:   {match['decision']}  (ICS {match['ics']}/100)")
    print(f"  Swing Score:{match['score_swing']}")
    print(f"  Price:      ₹{match['price']:,.2f}" if match["price"] else "  Price: —")
    print(f"  VWAP:       ₹{match['vwap_level']:,.2f}" if match["vwap_level"] else "  VWAP: —")
    print(f"  ORB High:   ₹{match['orb_high']:,.2f}" if match["orb_high"] else "  ORB High: —")
    print(f"  RSI (5m):   {match['rsi']}" if match["rsi"] else "  RSI: —")
    print()
    for key, pts in SIGNAL_POINTS.items():
        status = "✓" if sig.get(key) else "✗"
        earned = pts if sig.get(key) else 0
        print(f"  {status} {key:<12} +{earned}/{pts}")
    print()


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Intraday Entry Assistant")
    parser.add_argument("--run",    action="store_true", help="Compute signals and save JSON")
    parser.add_argument("--show",   action="store_true", help="Compute and print table")
    parser.add_argument("--symbol", metavar="SYM",       help="Show detail for a single symbol")
    parser.add_argument("--n",      type=int, default=DEFAULT_TOP_N, help=f"Top N candidates (default {DEFAULT_TOP_N})")
    args = parser.parse_args()

    if args.run:
        path, changed = run_and_save(args.n)
        print(f"Saved: {path}")
        if changed:
            print(f"\n🔔 {len(changed)} state change(s) this scan:")
            for c in changed:
                print(f"  {c['symbol']}: {c['previous_decision']} → {c['decision']}  (ICS {c['ics']})")
        else:
            print("  No state changes this scan.")
        with open(path) as f:
            data = json.load(f)
        _print_table(data["candidates"])
    elif args.show or args.symbol:
        signals = get_intraday_signals(args.n)
        if args.symbol:
            _print_symbol(signals, args.symbol)
        else:
            _print_table(signals)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
