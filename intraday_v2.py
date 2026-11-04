"""
intraday_v2.py -- "Selective strength" intraday strategy (LONG ONLY). Replaces the ICS /
VIVEK-family signals (intraday_entry.get_intraday_signals) in intraday_paper_runner.py.

History: v2 started 2026-11-03 as "early strength" (top 3 by RS at 10:15, every day). A fresh
backtest on data it had never seen lost money (2026-09-19..11-02: -Rs4,520, PF 0.91;
research_lab/intraday_early_strength/fresh_oos), so it was replaced the same day by this far
more selective version (research_lab/intraday2_selective_strength, pre-registered in
prereg.json, config locked in lock.json before the fresh data was loaded).

Rules (locked config t1030_rs4_rv3_k2_atr3_up):
  * universe: prior close > Rs100 and median 5-min turnover >= Rs50 lakh over the prior 10
    sessions (built pre-market by build_universe)
  * one decision at 10:30, on the close of the 10:25 bar. Only if NIFTY is up since its prior
    close. RS = return since the prior session's last 5-min close minus NIFTY's, >= 4%. RVOL =
    09:15-10:25 volume / its average over the last 10 sessions (sessions with >= 8 of the 15
    bars, >= 5 such sessions), >= 3. Guards: |gap| < 20%, day return < 18%, decision bar H > L
  * buy the top 2 by RS (1 if only one qualifies) at 10:30. Rs1.98L split equally (cash
    permitting). Stop = entry x (1 - 3 x ATR%), never more than 5% below. ATR% = mean
    (High-Low)/Close of the last 14 completed 5-min bars. No target, no ratchet; exit 15:15

Evidence (engine charges + 0.03%/side slippage):
  IS    2026-03-18..09-17 (Angel): 92 trades, PF 1.63, net +Rs43.3k (+Rs37.6k at 0.06%/side),
        gross 59 bps/trade -- costs (~14 bps) are not the binding constraint here
  FRESH 2026-09-21..11-02 (Yahoo, run once on the locked config): 18 trades, PF 2.26,
        net +Rs14.2k, gross 104 bps/trade
  Passed: look-ahead audit (0 mismatches on truncated data), 5-min-late entry still positive,
  22/22 parameter perturbations positive, RVOL agrees across Angel/Yahoo on 99% of name-days.
Caveats from the skeptic review -- treat as an EXPERIMENT, not a proven edge:
  * small and concentrated: fresh t = 1.32 over 11 trade days; dropping the best 4 fresh
    trades (7 IS trades) erases the profit
  * the NIFTY-up gate is not independent evidence. In IS it did not matter (ungated: 172
    trades, +Rs81.3k), and on the fresh window the parent rule's already-seen losses sat on
    NIFTY-down days, so the fresh window was partly reused. Ungated fresh: +Rs2.8k (t 0.16).
    That is why every decision -- including the would-have picks on gate-closed days -- is
    appended to DECISIONS_LOG, so the forward test can judge the gate on new data
Forward test: `intraday_v2.py report` -- >= 120 sessions and per-day t >= 2 after 0.06%/side.

Live differences from the backtest (small): fills at the live LTP just after 10:30 (backtest:
the 10:30 bar open) plus 0.06% round-trip slippage booked on entry; today's bars come from one
Yahoo bulk call (the fresh test used the same source), quotes from Angel.

Contract with the runner: see get_signals().
"""
from __future__ import annotations

import glob
import logging
import os
from datetime import datetime, time, timedelta
from typing import Dict, List, Optional

import pandas as pd

logger = logging.getLogger(__name__)

HERE = os.path.dirname(os.path.abspath(__file__))
UNIVERSE_DIR = os.path.join(HERE, "backtest_stockfi", "cache_5m")   # NIFTY 500 list
DAILY_CACHE_GLOB = os.path.join(HERE, "ohlcv_cache", "ohlcv_450d_1d_*.pkl")

USE_RATCHET = False
SETUP_PREFIX = "V2"
SETUP_TYPE = "V2:selective_strength"

DECISION_WINDOW = (time(10, 30), time(10, 35))   # the 10:30 run only; no late retry
DEC_BAR = time(10, 25)          # decide on the close of the 10:25-10:30 bar
TOP_K = 2
RS_MIN = 0.04                   # return since prior close minus NIFTY's, at the decision bar
RVOL_MIN = 3.0                  # 09:15-10:30 volume vs its 10-session average for the same window
RVOL_LOOKBACK = 10
RVOL_MIN_SESS = 5
RVOL_MIN_BARS = 8               # a history session counts only if >= 8 of the 15 bars traded
MARKET_GATE = True              # trade only when NIFTY is up since its prior close
DECISIONS_LOG = os.path.expanduser("~/intraday_v2_decisions.jsonl")
MIN_PRICE = 100.0
MIN_MEDIAN_VALUE = 37.5e7       # Rs 37.5 cr/day
MAX_DAY_RET = 0.18
MAX_GAP = 0.20
ATR_BARS = 14
ATR_MULT = 3.0
MAX_STOP_FRAC = 0.05
NIFTY_TOKEN = "99926000"
QUOTE_BATCH = 50


# ── universe ─────────────────────────────────────────────────────────────────

def nifty500_symbols() -> List[str]:
    return sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(UNIVERSE_DIR, "*.pkl"))
                  if not os.path.basename(p).startswith("__"))


MIN_MEDIAN_5M_VALUE = 50e5      # Rs 50 lakh median 5-min turnover (the backtest's filter)
TURNOVER_SESSIONS = 10


def turnover_universe(bars: Dict[str, pd.DataFrame], asof) -> List[str]:
    """The backtest's exact liquidity filter: prior-session close > Rs100 and median
    5-min turnover (close x volume over every 09:15-15:25 bar of the prior 10 sessions,
    at least 3 sessions) >= Rs50 lakh. bars: IST-indexed 5-min frames; asof: the
    trading date being decided (only sessions strictly before it are used)."""
    asof = pd.Timestamp(asof).normalize()
    out = []
    for s, df in bars.items():
        prev = df[df.index.normalize() < asof]
        prev = prev[(prev.index.time >= time(9, 15)) & (prev.index.time <= time(15, 25))]
        sessions = sorted(set(prev.index.normalize()))[-TURNOVER_SESSIONS:]
        if len(sessions) < 3:
            continue
        win = prev[prev.index.normalize().isin(sessions)]
        if float(win["Close"].iloc[-1]) <= MIN_PRICE:
            continue
        if float((win["Close"] * win["Volume"]).median()) >= MIN_MEDIAN_5M_VALUE:
            out.append(s)
    return sorted(out)


def liquid_universe(daily: Optional[Dict[str, pd.DataFrame]] = None) -> List[str]:
    """Legacy (early strength research), NOT used live -- there is no fallback universe.
    Daily traded value proxy; it admits a noticeably different set of names than the
    backtest's filter and lost out of sample."""
    if daily is None:
        files = sorted(glob.glob(DAILY_CACHE_GLOB))
        if not files:
            return []
        daily = pd.read_pickle(files[-1])
    out = []
    for s in nifty500_symbols():
        df = daily.get(s)
        if df is None or len(df) < 12:
            continue
        value = (df["Close"] * df["Volume"]).iloc[-10:]
        if float(df["Close"].iloc[-1]) > MIN_PRICE and float(value.median()) >= MIN_MEDIAN_VALUE:
            out.append(s)
    return out


# ── live data (Angel) ────────────────────────────────────────────────────────

def fetch_quotes(symbols: List[str]) -> Dict[str, Dict[str, float]]:
    """Batched FULL quotes: {symbol: {ltp, open, prev_close}}; '__NIFTY__' for the index."""
    from market_data import _AngelDataProvider as A
    from angel_instruments import get_symbol_token
    if not A._connect():
        return {}
    by_token = {}
    for s in symbols:
        t = get_symbol_token(s)
        if t:
            by_token[str(t)] = s
    by_token[NIFTY_TOKEN] = "__NIFTY__"
    import time as _time
    tokens = list(by_token)
    out: Dict[str, Dict[str, float]] = {}
    for i in range(0, len(tokens), QUOTE_BATCH):
        resp = None
        for attempt in range(3):                       # throttle + retry (getMarketData ~1/s)
            try:
                resp = A._smart.getMarketData("FULL", {"NSE": tokens[i:i + QUOTE_BATCH]})
                break
            except Exception as exc:
                logger.warning("getMarketData failed (attempt %d): %s", attempt + 1, exc)
                _time.sleep(2.0)
        for row in ((resp or {}).get("data") or {}).get("fetched") or []:
            sym = by_token.get(str(row.get("symbolToken")))
            try:
                out[sym] = {"ltp": float(row["ltp"]), "open": float(row["open"]),
                            "prev_close": float(row["close"]),
                            "high": float(row.get("high") or 0), "low": float(row.get("low") or 0),
                            "upper_circuit": float(row.get("upperCircuit") or 0)}
            except (KeyError, TypeError, ValueError):
                continue
        _time.sleep(1.1)
    return out


YAHOO_NIFTY = "^NSEI"


def yahoo_5m(symbols: List[str], period: str = "1mo") -> Dict[str, pd.DataFrame]:
    """Bulk 5-min bars from Yahoo (naive IST). One call for hundreds of symbols, and it does
    not touch Angel's candle quota. NSE symbols take '.NS'; '__NIFTY__' maps to ^NSEI.
    Measured 2026-11-03: same universe as the Angel-built one on 229/233 names, near
    real-time bars; prior closes match for the median name (5% differ by > 0.5%)."""
    import warnings
    import yfinance as yf
    tick = {("^NSEI" if s == "__NIFTY__" else s + ".NS"): s for s in symbols}
    if not tick:
        return {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        raw = yf.download(list(tick), interval="5m", period=period, group_by="ticker",
                          threads=True, progress=False, auto_adjust=False)
    out = {}
    for t, s in tick.items():
        try:
            df = raw[t] if len(tick) > 1 else raw
        except KeyError:
            continue
        df = df.dropna(subset=["Close"])
        if df.empty:
            continue
        df = df[["Open", "High", "Low", "Close", "Volume"]].astype(float)
        idx = df.index
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
        out[s] = df.set_axis(idx)
    return out


def fetch_5m(symbols: List[str]) -> Dict[str, pd.DataFrame]:
    """Legacy (early strength re-scoring), not used by the live decision. Last sessions of
    5-min bars per symbol (naive IST), fetched one at a time with rate-limit backoff (the
    bulk helper silently drops throttled symbols), Yahoo for the rest."""
    out = {}
    for s in symbols:
        df = _fetch_history_5m(s, days=7, backoff=(2,))   # fast-fail: the clock is running
        if df is not None and not df.empty:
            out[s] = df
    missing = [s for s in symbols if s not in out]
    if missing:
        logger.info("intraday_v2: %d symbol(s) from Yahoo (Angel throttled): %s", len(missing), missing)
        try:
            out.update(yahoo_5m(missing, period="5d"))
        except Exception as exc:
            logger.warning("intraday_v2: Yahoo fallback failed: %s", exc)
    return out


# ── signal logic (pure, testable) ────────────────────────────────────────────

def rank_candidates(quotes: Dict[str, Dict[str, float]], exclude=(),
                    prev_close: Optional[Dict[str, float]] = None) -> List[Dict]:
    """Legacy early-strength ranking (research_lab/intraday_early_strength/fresh_oos uses it),
    not used by the live decision. prev_close: the previous session's last 5-min close per
    symbol (and '__NIFTY__'); falls back to the quote's official close when absent."""
    prev_close = prev_close or {}
    nifty = quotes.get("__NIFTY__")
    n_pc = prev_close.get("__NIFTY__") or (nifty or {}).get("prev_close")
    if not nifty or not n_pc:
        return []
    n_ret = nifty["ltp"] / n_pc - 1
    rows = []
    for s, q in quotes.items():
        if s == "__NIFTY__" or s in exclude:
            continue
        pc, ltp, op = prev_close.get(s) or q.get("prev_close"), q.get("ltp"), q.get("open")
        uc = q.get("upper_circuit") or 0
        if uc and ltp and ltp >= uc * 0.999:
            continue                                   # locked at the upper circuit: unfillable
        if q.get("high") and q.get("high") == q.get("low") == ltp:
            continue                                   # no range all day: frozen / locked
        if not pc or not ltp or pc <= MIN_PRICE:
            continue
        ret = ltp / pc - 1
        if ret >= MAX_DAY_RET or (op and abs(op / pc - 1) >= MAX_GAP):
            continue
        score = ret - n_ret
        if score > 0:
            rows.append({"symbol": s, "ltp": ltp, "ret": ret, "score": score})
    rows.sort(key=lambda r: -r["score"])
    return rows


def atr_pct(bars: pd.DataFrame, now: datetime) -> Optional[float]:
    """Mean (High-Low)/Close of the last ATR_BARS completed 5-min bars before `now`."""
    done = bars[bars.index + timedelta(minutes=5) <= now]
    done = done[done["Close"] > 0].tail(ATR_BARS)
    if len(done) < ATR_BARS:
        return None
    return float(((done["High"] - done["Low"]) / done["Close"]).mean())


def stop_for(entry: float, atrp: float) -> float:
    return round(max(entry * (1 - ATR_MULT * atrp), entry * (1 - MAX_STOP_FRAC)), 2)


def _window_mask(df: pd.DataFrame) -> pd.Series:
    t = df.index.time
    return pd.Series((t >= time(9, 15)) & (t <= DEC_BAR), index=df.index)


def rvol_base(bars: Dict[str, pd.DataFrame], sessions: List[pd.Timestamp]) -> Dict[str, float]:
    """10-session average of each symbol's cumulative 09:15..10:25 volume (the backtest's
    RVOL denominator). `sessions` = the last RVOL_LOOKBACK trading days before today; a
    session counts only if the symbol traded >= RVOL_MIN_BARS of the 15 bars; at least
    RVOL_MIN_SESS counted sessions are required."""
    sessions = set(pd.Timestamp(d).normalize() for d in sessions)
    out = {}
    for s, df in bars.items():
        w = df[_window_mask(df).values]
        w = w[w.index.normalize().isin(sessions)]
        if w.empty:
            continue
        g = w.groupby(w.index.normalize())
        n, vol = g["Close"].count(), g["Volume"].sum()
        vol = vol[n >= RVOL_MIN_BARS]
        if len(vol) >= RVOL_MIN_SESS and vol.mean() > 0:
            out[s] = float(vol.mean())
    return out


def day_features(df: pd.DataFrame, day, prev_close: Optional[float],
                 base: Optional[float]) -> Optional[Dict[str, float]]:
    """Decision-bar features for one symbol from today's 5-min bars (naive IST)."""
    day = pd.Timestamp(day).normalize()
    today = df[df.index.normalize() == day]
    dec = today[today.index.time == DEC_BAR]
    first = today[today.index.time == time(9, 15)]
    if dec.empty or first.empty or not prev_close:
        return None
    w = today[_window_mask(today).values]
    c, o0 = float(dec["Close"].iloc[0]), float(first["Open"].iloc[0])
    return {"close": c, "open": o0, "high": float(dec["High"].iloc[0]), "low": float(dec["Low"].iloc[0]),
            "ret": c / prev_close - 1, "gap": o0 / prev_close - 1, "prev_close": prev_close,
            "rvol": (float(w["Volume"].sum()) / base) if base else None}


def select(features: Dict[str, Dict], n_ret: float) -> List[Dict]:
    """The locked rule: RS >= 4% vs NIFTY, RVOL >= 3, |gap| < 20%, day return < 18%,
    decision bar traded, prior close > Rs100; ranked by RS. (The NIFTY-up gate is applied
    by the caller so the would-have picks on down days can be logged.)"""
    rows = []
    for s, f in features.items():
        if f is None or f["rvol"] is None:
            continue
        rs = f["ret"] - n_ret
        if (f["prev_close"] > MIN_PRICE and abs(f["gap"]) < MAX_GAP and f["ret"] < MAX_DAY_RET
                and f["high"] > f["low"] and rs >= RS_MIN and f["rvol"] >= RVOL_MIN):
            rows.append({"symbol": s, "rs": rs, "ret": f["ret"], "rvol": f["rvol"], "close": f["close"]})
    rows.sort(key=lambda r: -r["rs"])
    return rows


def _in_window(now: datetime) -> bool:
    return now.weekday() < 5 and DECISION_WINDOW[0] <= now.time() < DECISION_WINDOW[1]


def _decided_today(now: datetime) -> bool:
    """True once any V2 position has been opened today -- one decision per day."""
    try:
        import sqlite3
        import intraday_paper_engine as eng
        con = sqlite3.connect(eng.DB_PATH)
        n = con.execute("SELECT COUNT(*) FROM id_positions WHERE setup_type LIKE 'V2%' "
                        "AND entry_date = ?", (now.date().isoformat(),)).fetchone()[0]
        con.close()
        return n > 0
    except Exception:
        return False


UNIVERSE_FILE = os.path.expanduser("~/intraday_v2_universe.json")


FETCH_SPACING_S = 1.3         # Angel historical candles are strictly rate-limited and shared
FETCH_BACKOFF_S = (5, 15, 30)
MIN_FETCH_COVERAGE = 0.85     # below this, do not save a universe (fall back + warn instead)


def _fetch_history_5m(symbol: str, days: int = 21, token: Optional[str] = None,
                      backoff=None) -> Optional[pd.DataFrame]:
    """One symbol's 5-min history, retrying on Angel's rate-limit response. IST index."""
    import time as _time
    from market_data import _AngelDataProvider as A
    from angel_instruments import get_symbol_token
    token = token or get_symbol_token(symbol)
    if not token:
        return None
    end = datetime.now()
    params = {"exchange": "NSE", "symboltoken": token, "interval": "FIVE_MINUTE",
              "fromdate": (end - timedelta(days=days)).strftime("%Y-%m-%d 09:15"),
              "todate": end.strftime("%Y-%m-%d 15:30")}
    for wait in (0,) + tuple(FETCH_BACKOFF_S if backoff is None else backoff):
        if wait:
            _time.sleep(wait)
        try:
            resp = A._smart.getCandleData(params)
        except Exception as exc:          # SmartAPI raises on the plain-text rate-limit body
            if "access rate" in str(exc).lower():
                continue
            logger.debug("candles %s: %s", symbol, exc)
            return None
        rows = (resp or {}).get("data") or []
        if not rows:
            if "access rate" in str((resp or {}).get("message", "")).lower():
                continue
            return None
        df = pd.DataFrame(rows, columns=["datetime", "Open", "High", "Low", "Close", "Volume"])
        idx = pd.to_datetime(df.pop("datetime"), utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
        df.index = pd.DatetimeIndex(idx)
        return df.astype(float).sort_index()
    logger.warning("candles %s: still rate-limited after retries", symbol)
    return None


BUILD_TIMEBOX_S = 25 * 60       # each attempt stops in time for the next cron attempt
BARS_CACHE = os.path.expanduser("~/intraday_v2_bars.pkl")   # one rolling file, overwritten daily


def build_universe(today=None, timebox_s: float = BUILD_TIMEBOX_S) -> List[str]:
    """Pre-market job (cron 08:20 / 08:50 / 09:20 / 09:45). Resumable: symbols already
    fetched today are kept in a per-day pickle, so each attempt only fetches what is still
    missing (Angel's candle API rate-limits hard and its quota is shared). Saves today's
    universe once coverage >= MIN_FETCH_COVERAGE; a partial build is never saved, so the
    day trades nothing rather than trading a shrunken universe."""
    import fcntl
    import json
    import time as _time
    from market_data import _AngelDataProvider as A
    today = pd.Timestamp(today or datetime.now().date()).normalize()
    if load_universe(today.date()) is not None:
        logger.info("intraday_v2 universe: already built for %s", today.date())
        return load_universe(today.date())["symbols"]
    lock = open(LOCK_FILE + ".build", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        logger.info("intraday_v2 universe: another build is running")
        lock.close()
        return []
    try:
        cache_path = BARS_CACHE
        cached = pd.read_pickle(cache_path) if os.path.exists(cache_path) else {}
        bars = cached.get("bars", {}) if cached.get("date") == today.date().isoformat() else {}
        syms = nifty500_symbols()
        # Primary: one Yahoo bulk call (no Angel candle quota). Angel fills any gaps below.
        try:
            ybars = yahoo_5m([x for x in syms + ["__NIFTY__"] if x not in bars], period="1mo")
            ybars = {k: v[v.index.normalize() < today] for k, v in ybars.items()}   # prior sessions only
            bars.update({k: v for k, v in ybars.items() if not v.empty})
            pd.to_pickle({"date": today.date().isoformat(), "bars": bars}, cache_path)
            logger.info("intraday_v2 universe: Yahoo returned %d symbols", len(ybars))
        except Exception as exc:
            logger.warning("intraday_v2 universe: Yahoo bulk failed (%s) -- using Angel only", exc)
        if not A._connect():
            logger.error("intraday_v2 universe: Angel session unavailable")
            return []
        started, fresh = _time.time(), 0
        for s in [x for x in syms + ["__NIFTY__"] if x not in bars]:
            if _time.time() - started > timebox_s:
                logger.warning("intraday_v2 universe: time box reached, resuming next attempt")
                break
            df = (_fetch_history_5m("NIFTY50", token=NIFTY_TOKEN) if s == "__NIFTY__"
                  else _fetch_history_5m(s))
            if df is not None and not df.empty:
                bars[s] = df
                fresh += 1
                if fresh % 25 == 0:
                    pd.to_pickle({"date": today.date().isoformat(), "bars": bars}, cache_path)
            _time.sleep(FETCH_SPACING_S)
        pd.to_pickle({"date": today.date().isoformat(), "bars": bars}, cache_path)
        stock_bars = {k: v for k, v in bars.items() if k != "__NIFTY__"}
        coverage = len(stock_bars) / max(len(syms), 1)
        logger.info("intraday_v2 universe: %d/%d symbols fetched (%.0f%%), NIFTY %s",
                    len(stock_bars), len(syms), coverage * 100, "ok" if "__NIFTY__" in bars else "missing")
        if coverage < MIN_FETCH_COVERAGE or "__NIFTY__" not in bars:
            logger.warning("intraday_v2 universe: not complete yet -- NOT saved")
            return []
        uni = turnover_universe(stock_bars, today)
        prev_close = {k: last_close_before(v, today) for k, v in bars.items()}
        prev_close = {k: v for k, v in prev_close.items() if v}
        nidx = bars["__NIFTY__"].index.normalize()
        sessions = sorted(set(nidx[nidx < today]))[-RVOL_LOOKBACK:]
        base = rvol_base({k: stock_bars[k] for k in uni}, sessions)
        with open(UNIVERSE_FILE, "w") as fh:
            json.dump({"date": today.date().isoformat(), "fetched": len(stock_bars),
                       "requested": len(syms), "symbols": uni, "prev_close": prev_close,
                       "rvol_base": base}, fh)
        logger.info("intraday_v2 universe: %d names saved", len(uni))
        return uni
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def last_close_before(df: pd.DataFrame, day) -> Optional[float]:
    """Close of the last 5-min bar of the session before `day` (the backtest's prior close)."""
    prev = df[df.index.normalize() < pd.Timestamp(day).normalize()]
    return float(prev["Close"].iloc[-1]) if not prev.empty else None


def load_universe(today) -> Optional[Dict]:
    """Today's {symbols, prev_close, rvol_base} from the pre-market build, or None if
    missing, stale, built from a partial fetch, or lacking the RVOL baseline."""
    import json
    try:
        with open(UNIVERSE_FILE) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if data.get("date") != pd.Timestamp(today).date().isoformat() or not data.get("symbols"):
        return None
    if data.get("fetched", 0) < MIN_FETCH_COVERAGE * max(data.get("requested", 1), 1):
        return None                      # written from a partial fetch: never trade on it
    if not data.get("rvol_base"):
        return None                      # no RVOL baseline (older build): rebuild before trading
    return {"symbols": list(data["symbols"]), "prev_close": data.get("prev_close") or {},
            "rvol_base": data.get("rvol_base") or {}}


STATE_FILE = os.path.expanduser("~/intraday_v2_state.json")
LOCK_FILE = os.path.expanduser("~/intraday_v2.lock")


def _read_state() -> Dict:
    import json
    try:
        with open(STATE_FILE) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _write_state(day, status: str, symbols=()) -> None:
    import json
    with open(STATE_FILE, "w") as fh:
        json.dump({"date": day.isoformat(), "status": status, "symbols": list(symbols),
                   "at": datetime.now().isoformat(timespec="seconds")}, fh)


def get_signals(now: Optional[datetime] = None, dry_run: bool = False) -> List[Dict]:
    """One decision per day, inside DECISION_WINDOW (the runner's 10:30 run; a run that
    errored may be retried only inside the same window). A lock keeps two overlapping runs
    from deciding at once. Returns BUY NOW signals: {symbol, decision, price, stop, target
    (None), setup_type, rank, decided_at, entry_reason}."""
    import fcntl
    now = now or datetime.now()
    if not _in_window(now) or _decided_today(now):
        return []
    st = _read_state()
    if st.get("date") == now.date().isoformat() and st.get("status") in ("signals", "none"):
        return []
    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        logger.info("intraday_v2: another run is deciding -- skipping")
        return []
    try:
        sigs = _decide(now, record=not dry_run)
        if not dry_run:
            _write_state(now.date(), "signals" if sigs else "none", [x["symbol"] for x in sigs])
        return sigs
    except Exception:
        if not dry_run:
            _write_state(now.date(), "error")
        raise
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


TODAY_FETCH_TRIES = 4
TODAY_FETCH_WAIT_S = 12


def fetch_today(symbols: List[str], now: datetime) -> Dict[str, pd.DataFrame]:
    """Today's 5-min bars for the universe + NIFTY from one Yahoo bulk call. Retried (up to
    TODAY_FETCH_TRIES) until the 10:25 bar is there for NIFTY and >= 90% of names AND NIFTY's
    next bar has started, i.e. the 10:25 bar is closed (Yahoo serves the forming bar too).
    If the next bar never shows, proceeds on the 10:25 bars it has, with a warning."""
    import time as _time
    day = pd.Timestamp(now.date())
    after = (datetime.combine(day.date(), DEC_BAR) + timedelta(minutes=5)).time()

    def has(df, t) -> bool:
        return df is not None and ((df.index.normalize() == day) & (df.index.time >= t)).any()

    got: Dict[str, pd.DataFrame] = {}
    ready = 0
    for attempt in range(TODAY_FETCH_TRIES):
        got = yahoo_5m(list(symbols) + ["__NIFTY__"], period="1d")
        ready = sum(1 for s in symbols if has(got.get(s), DEC_BAR))
        enough = has(got.get("__NIFTY__"), DEC_BAR) and ready >= 0.9 * len(symbols)
        if enough and has(got.get("__NIFTY__"), after):
            return got
        if attempt < TODAY_FETCH_TRIES - 1:
            logger.info("intraday_v2: 10:25 bar not closed yet (%d/%d names) -- retry %d",
                        ready, len(symbols), attempt + 1)
            _time.sleep(TODAY_FETCH_WAIT_S)
    if has(got.get("__NIFTY__"), DEC_BAR) and ready >= 0.9 * len(symbols):
        logger.warning("intraday_v2: NIFTY's 10:30 bar not published -- deciding on the latest 10:25 bars")
        return got
    raise RuntimeError("today's 10:25 bars not available (%d/%d names)" % (ready, len(symbols)))


def _log_decision(record: Dict) -> None:
    import json
    try:
        with open(DECISIONS_LOG, "a") as fh:
            fh.write(json.dumps(record) + "\n")
    except OSError:
        pass


def _evaluate(now: datetime) -> Optional[Dict]:
    """The selection at the 10:25 bar close (shared by the live decision and `preview`):
    NIFTY's return, the gate, and the qualifying names best RS first. None = no universe."""
    uni = load_universe(now.date())
    if uni is None:
        return None
    universe, prev_close, base = uni["symbols"], uni["prev_close"], uni["rvol_base"]
    day = pd.Timestamp(now.date())
    today = fetch_today(universe, now)
    nifty = day_features(today["__NIFTY__"], day, prev_close.get("__NIFTY__"), None)
    if nifty is None:
        raise RuntimeError("no NIFTY decision bar")
    n_ret = nifty["ret"]
    feats = {s: day_features(today[s], day, prev_close.get(s), base.get(s))
             for s in universe if s in today}
    return {"day": day, "n_ret": n_ret, "gate_ok": (n_ret > 0) or not MARKET_GATE,
            "qualifying": select(feats, n_ret), "today": today, "universe": len(universe),
            "with_features": sum(1 for f in feats.values() if f)}


def _decision_time(now: datetime) -> datetime:
    """ATR is measured on the bars completed by the decision (through the 10:25 bar), also
    when `preview` runs later in the day."""
    return datetime.combine(now.date(), DECISION_WINDOW[0])


def _decide(now: datetime, record: bool = True) -> List[Dict]:
    ev = _evaluate(now)
    if ev is None:
        logger.error("intraday_v2: today's universe missing (pre-market build failed?) -- NO TRADE today")
        return []
    n_ret, qualifying, gate_ok, today = ev["n_ret"], ev["qualifying"], ev["gate_ok"], ev["today"]
    if record:
        _log_decision({"date": ev["day"].date().isoformat(), "at": datetime.now().isoformat(timespec="seconds"),
                       "nifty_ret": round(n_ret, 5), "gate_ok": gate_ok, "universe": ev["universe"],
                       "with_features": ev["with_features"],
                       "qualifying": [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in q.items()}
                                      for q in qualifying[:10]]})
    if not gate_ok:
        logger.info("intraday_v2: NIFTY %+.2f%% at 10:30 -- gate closed, no trade (%d would-have picks logged)",
                    n_ret * 100, len(qualifying))
        return []
    picks = qualifying[:TOP_K]
    if not picks:
        return []
    quotes = fetch_quotes([p["symbol"] for p in picks])
    signals = []
    for p in picks:
        sym = p["symbol"]
        q = quotes.get(sym) or {}
        ltp = q.get("ltp") or p["close"]
        if q.get("upper_circuit") and ltp >= q["upper_circuit"] * 0.999:
            logger.info("intraday_v2: skip %s (upper circuit)", sym)
            continue
        a = atr_pct(today[sym], _decision_time(now))
        if a is None or a <= 0:
            logger.info("intraday_v2: skip %s (no ATR)", sym)
            continue
        signals.append({
            "symbol": sym, "decision": "BUY NOW", "price": ltp, "stop": stop_for(ltp, a),
            "target": None, "setup_type": SETUP_TYPE, "rank": len(signals),
            "decided_at": datetime.now().strftime("%H:%M:%S"),
            "entry_reason": (f"Selective strength 10:30: RS {p['rs']:+.2%} vs NIFTY ({n_ret:+.2%}), "
                             f"RVOL {p['rvol']:.1f}x, ATR {a:.2%}"),
        })
    return signals


def preview(now: Optional[datetime] = None) -> Dict:
    """What today's 10:30 decision sees -- read-only: no state, no decision log, no quotes,
    no orders. Stops are indicative (on the 10:25 close; live uses the 10:30 LTP)."""
    now = now or datetime.now()
    ev = _evaluate(now)
    if ev is None:
        return {"error": "no valid universe for today -- run: intraday_v2.py build_universe"}
    picks = []
    for p in ev["qualifying"][:TOP_K] if ev["gate_ok"] else []:
        a = atr_pct(ev["today"][p["symbol"]], _decision_time(now))
        picks.append({**p, "atr_pct": a, "stop_on_close": stop_for(p["close"], a) if a else None})
    return {"date": ev["day"].date().isoformat(), "nifty_ret": ev["n_ret"], "gate_ok": ev["gate_ok"],
            "universe": ev["universe"], "with_features": ev["with_features"],
            "qualifying": ev["qualifying"][:10], "would_buy": picks}


FORWARD_MIN_SESSIONS = 120
FORWARD_MIN_T = 2.0
EXTRA_SLIPPAGE_SIDE = 0.0003    # paper fills already carry 0.03%/side; judge at 0.06%/side


def forward_report() -> Dict:
    """Scorecard for the forward test agreed after the skeptic review: >= 120 sessions and a
    per-day t-stat >= 2 after an extra 0.03%/side (0.06%/side in total)."""
    import sqlite3
    import math
    import intraday_paper_engine as eng
    con = sqlite3.connect(eng.DB_PATH)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(
        "SELECT entry_date, entry_price, exit_price, shares, net_pnl FROM id_positions "
        "WHERE setup_type LIKE 'V2%' AND status = 'CLOSED'")]
    con.close()
    for r in rows:
        r["net_haircut"] = (r["net_pnl"] or 0.0) - EXTRA_SLIPPAGE_SIDE * r["shares"] * (
            (r["entry_price"] or 0.0) + (r["exit_price"] or 0.0))
    days: Dict[str, float] = {}
    for r in rows:
        days[r["entry_date"]] = days.get(r["entry_date"], 0.0) + r["net_haircut"]
    vals = list(days.values())
    n = len(vals)
    mean = sum(vals) / n if n else 0.0
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
    t = mean / (sd / math.sqrt(n)) if sd > 0 else 0.0
    wins, losses = sum(v for v in (r["net_haircut"] for r in rows) if v > 0), \
        -sum(v for v in (r["net_haircut"] for r in rows) if v < 0)
    verdict = ("PASS" if n >= FORWARD_MIN_SESSIONS and t >= FORWARD_MIN_T else
               "FAIL" if n >= FORWARD_MIN_SESSIONS else "COLLECTING")
    return {"sessions": n, "trades": len(rows), "net_after_0.06pct": round(sum(vals), 0),
            "pf": round(wins / losses, 2) if losses else None, "per_day_t": round(t, 2),
            "verdict": verdict, "needs": f">= {FORWARD_MIN_SESSIONS} sessions and t >= {FORWARD_MIN_T}"}


def main():
    import argparse
    import json
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [INTRADAY_V2] %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build_universe", "preview", "report"])
    a = ap.parse_args()
    if a.cmd == "build_universe":
        print(f"{len(build_universe())} names saved to {UNIVERSE_FILE}")
    elif a.cmd == "report":
        print(json.dumps(forward_report(), indent=1))
    else:   # what today's 10:30 decision sees (after 10:30 only; read-only)
        print(json.dumps(preview(), indent=1, default=str))


if __name__ == "__main__":
    main()
