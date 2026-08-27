# ─────────────────────────────────────────────────────────────
# market_data.py — Unified Market Data Layer (Angel One primary)
#
# Single access point for ALL price and OHLCV data in the platform.
#
# Data provider priority (automatic, no code change needed):
#   1. Angel One SmartAPI  — real-time LTP + historical candles
#   2. Yahoo Finance       — fallback when Angel One is unavailable
#
# To enable Angel One, fill in credentials.py:
#   ANGEL_API_KEY, ANGEL_CLIENT_ID, ANGEL_PASSWORD, ANGEL_TOTP_KEY
#
# Nothing else changes — all calling code stays the same.
#
# Architecture tier: DATA (no business logic, no UI)
#
# Public API:
#   get_ltp(symbol)                      → float | None
#   get_ltp_bulk(symbols)                → dict {symbol: price}
#   get_candles(symbol, interval, days)  → pd.DataFrame  OHLCV
#   get_ohlcv_bulk(symbols, days)        → dict {symbol: DataFrame}
#   get_nifty()                          → dict {price, change, pct, source}
#   get_vix()                            → float | None
#   get_data_source()                    → "angel" | "yfinance"
#   is_market_open()                     → bool
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import json
import logging
import os
import ssl
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

__all__ = [
    "get_ltp",
    "get_ltp_bulk",
    "get_candles",
    "get_ohlcv_bulk",
    "get_nifty",
    "get_vix",
    "get_data_source",
    "is_market_open",
    "MarketDataProvider",
]

# ── Angel One interval mapping ─────────────────────────────────────────────────
_ANGEL_INTERVAL: Dict[str, str] = {
    "1m":  "ONE_MINUTE",
    "5m":  "FIVE_MINUTE",
    "15m": "FIFTEEN_MINUTE",
    "30m": "THIRTY_MINUTE",
    "1h":  "ONE_HOUR",
    "1d":  "ONE_DAY",
}

# ── Market Hours ───────────────────────────────────────────────────────────────

NSE_OPEN_H,  NSE_OPEN_M  = 9, 15
NSE_CLOSE_H, NSE_CLOSE_M = 15, 30

NSE_HOLIDAYS_2026 = {
    "2026-01-26", "2026-02-19", "2026-03-01", "2026-03-25", "2026-04-02",
    "2026-04-10", "2026-04-14", "2026-05-01", "2026-06-19", "2026-08-15",
    "2026-09-05", "2026-10-02", "2026-10-27", "2026-10-28", "2026-11-05",
    "2026-12-25",
}


def is_market_open() -> bool:
    """Return True if NSE is currently trading (Mon–Fri 9:15–15:30, non-holiday)."""
    now = datetime.now()
    if now.weekday() >= 5:
        return False
    if date.today().isoformat() in NSE_HOLIDAYS_2026:
        return False
    t = (now.hour, now.minute)
    return (NSE_OPEN_H, NSE_OPEN_M) <= t <= (NSE_CLOSE_H, NSE_CLOSE_M)


def is_market_day(d: date = None) -> bool:
    """Return True if the given date (default today) is a trading day."""
    d = d or date.today()
    if d.weekday() >= 5:
        return False
    return d.isoformat() not in NSE_HOLIDAYS_2026


# ── Angel One Data Provider ────────────────────────────────────────────────────

class _AngelDataProvider:
    """
    Real-time data via Angel One SmartAPI.
    Automatically initialised if ANGEL credentials are present in credentials.py.
    Falls back gracefully if not configured or if login fails.
    """

    _smart = None
    _jwt   = None
    _ok    = False   # True once a successful login has occurred this session

    @classmethod
    def _connect(cls) -> bool:
        """Lazy login — called on first price request. Returns True if ready."""
        if cls._ok and cls._smart is not None:
            return True

        try:
            from SmartApi import SmartConnect
            import pyotp
            import credentials as cr
            from broker_auth import TokenManager

            api_key   = getattr(cr, "ANGEL_API_KEY",   "")
            client_id = getattr(cr, "ANGEL_CLIENT_ID", "")
            password  = getattr(cr, "ANGEL_PASSWORD",  "")
            totp_key  = getattr(cr, "ANGEL_TOTP_KEY",  "")

            if not all([api_key, client_id, password]):
                return False   # credentials not configured

            tm  = TokenManager()
            jwt = tm.get("angel")

            if jwt:
                # Reuse today's token (strip "Bearer " prefix if stored with it)
                smart = SmartConnect(api_key=api_key)
                smart.setAccessToken(jwt.replace("Bearer ", "").strip())
                cls._smart = smart
                cls._jwt   = jwt
                cls._ok    = True
                return True

            # Auto-login with TOTP
            totp  = pyotp.TOTP(totp_key).now() if totp_key else ""
            smart = SmartConnect(api_key=api_key)
            session = smart.generateSession(client_id, password, totp)

            if session.get("status") and session.get("data"):
                jwt = session["data"]["jwtToken"]
                refresh = session["data"].get("refreshToken", "")
                tm.save("angel", access_token=jwt, refresh_token=refresh)
                cls._smart = smart
                cls._jwt   = jwt
                cls._ok    = True
                logger.info("Angel One connected for market data")
                return True

            logger.warning("Angel One login failed: %s", session.get("message"))
            return False

        except Exception as e:
            logger.debug("Angel One not available: %s", e)
            return False

    @classmethod
    def _invalidate_token(cls) -> None:
        """Clear stale token so _connect() performs fresh TOTP login next call."""
        cls._ok    = False
        cls._jwt   = None
        cls._smart = None
        try:
            import json as _json
            TOKEN_FILE = os.path.expanduser("~/swing_broker_tokens.json")
            if os.path.exists(TOKEN_FILE):
                with open(TOKEN_FILE) as _f:
                    _data = _json.load(_f)
                _data.pop("angel", None)
                with open(TOKEN_FILE, "w") as _f:
                    _json.dump(_data, _f, indent=2)
        except Exception:
            pass

    @classmethod
    def health(cls, probe: bool = True, probe_symbol: str = "RELIANCE") -> str:
        """Return the Angel data-source health: HEALTHY / EXPIRED / UNAVAILABLE.

        UNAVAILABLE — SmartApi not installed, or credentials not configured.
        EXPIRED     — configured, but a fresh connect/login is failing, or a live
                      probe is rejected (stale token that cannot be refreshed).
        HEALTHY     — connected; with probe=True a live data probe also succeeded.

        The probe reuses get_ltp(), which self-invalidates an expired token, so a
        HEALTHY result means the very next price/candle call will use fresh Angel
        data. Never raises.
        """
        try:
            from SmartApi import SmartConnect  # noqa: F401
        except Exception:
            return ANGEL_UNAVAILABLE
        if not _angel_credentials_configured():
            return ANGEL_UNAVAILABLE
        try:
            if not cls._connect():
                return ANGEL_EXPIRED
            if not probe:
                return ANGEL_HEALTHY
            price = cls.get_ltp(probe_symbol)
            if price is None and not cls._ok:
                # The probe hit an expired token and self-invalidated it. If the
                # credentials can still refresh (fresh TOTP login), do so and
                # re-probe — a recoverable stale token is HEALTHY, not EXPIRED.
                if cls._connect():
                    price = cls.get_ltp(probe_symbol)
            return ANGEL_HEALTHY if price is not None else ANGEL_EXPIRED
        except Exception:
            return ANGEL_EXPIRED

    @classmethod
    def get_ltp(cls, symbol: str) -> Optional[float]:
        """Fetch live price for one NSE equity symbol."""
        if not cls._connect():
            return None
        try:
            from angel_instruments import get_symbol_token
            token = get_symbol_token(symbol)
            if not token:
                return None
            resp = cls._smart.ltpData("NSE", symbol, token)
            if resp and resp.get("status"):
                return float(resp["data"]["ltp"])
            # Token expired mid-session — clear and force fresh login
            if resp and resp.get("errorCode") in ("AG8001", "AB8050"):
                logger.info("Angel One token expired — will re-login on next request")
                cls._invalidate_token()
        except Exception as e:
            logger.debug("Angel LTP failed for %s: %s", symbol, e)
            cls._ok = False
        return None

    @classmethod
    def get_ltp_bulk(cls, symbols: List[str]) -> Dict[str, float]:
        """Fetch live prices for multiple symbols. Returns {symbol: price}."""
        if not cls._connect():
            return {}

        result: Dict[str, float] = {}
        try:
            from angel_instruments import get_symbol_token
            for sym in symbols:
                token = get_symbol_token(sym)
                if not token:
                    continue
                try:
                    resp = cls._smart.ltpData("NSE", sym, token)
                    if resp and resp.get("status"):
                        result[sym] = float(resp["data"]["ltp"])
                    elif resp and resp.get("errorCode") in ("AG8001", "AB8050"):
                        cls._invalidate_token()
                        break  # stop bulk fetch, re-login on next call
                    time.sleep(0.05)   # 50ms between calls — Angel rate limit
                except Exception:
                    pass
        except Exception as e:
            logger.debug("Angel bulk LTP failed: %s", e)

        return result

    @classmethod
    def get_nifty(cls) -> Optional[Dict]:
        """Get Nifty 50 index data."""
        if not cls._connect():
            return None
        try:
            # Nifty 50 token is "99926000" on NSE
            resp = cls._smart.ltpData("NSE", "Nifty 50", "99926000")
            if resp and resp.get("status"):
                ltp = float(resp["data"]["ltp"])
                return {"price": ltp, "change": None, "pct": None, "source": "angel"}
            if resp and resp.get("errorCode") in ("AG8001", "AB8050"):
                cls._invalidate_token()
        except Exception as e:
            logger.debug("Angel Nifty failed: %s", e)
        return None

    @classmethod
    def get_candles(
        cls,
        symbol: str,
        interval: str = "1d",
        days: int = 200,
    ) -> "Optional[pd.DataFrame]":
        """
        Fetch historical OHLCV candles from Angel One SmartAPI.

        Args:
            symbol:   NSE symbol, e.g. "RELIANCE"
            interval: standard interval string "1d", "1h", "15m", "5m", "1m"
            days:     calendar days of history to fetch

        Returns:
            DataFrame[Open, High, Low, Close, Volume] indexed by datetime,
            or None on failure.
        """
        if not cls._connect():
            return None

        angel_interval = _ANGEL_INTERVAL.get(interval)
        if not angel_interval:
            logger.debug("Angel candles: unsupported interval %s", interval)
            return None

        try:
            import pandas as pd
            from angel_instruments import get_symbol_token

            token = get_symbol_token(symbol)
            if not token:
                logger.debug("Angel candles: no token for %s", symbol)
                return None

            end_dt   = datetime.now()
            start_dt = end_dt - timedelta(days=days)
            fromdate = start_dt.strftime("%Y-%m-%d 09:15")
            todate   = end_dt.strftime("%Y-%m-%d 15:30")

            params = {
                "exchange":    "NSE",
                "symboltoken": token,
                "interval":    angel_interval,
                "fromdate":    fromdate,
                "todate":      todate,
            }
            resp = cls._smart.getCandleData(params)

            if not resp or not resp.get("status"):
                if resp and resp.get("errorCode") in ("AG8001", "AB8050"):
                    logger.info("Angel One token expired (candles) — clearing for re-login")
                    cls._invalidate_token()
                else:
                    logger.debug("Angel candles: bad response for %s: %s",
                                 symbol, (resp or {}).get("message"))
                return None

            rows = resp.get("data") or []
            if not rows:
                return None

            df = pd.DataFrame(rows, columns=["datetime", "Open", "High", "Low", "Close", "Volume"])
            df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
            df = df.set_index("datetime").sort_index()
            for col in ["Open", "High", "Low", "Close", "Volume"]:
                df[col] = pd.to_numeric(df[col], errors="coerce")
            df = df.dropna(subset=["Close", "Open"])
            return df if not df.empty else None

        except Exception as e:
            logger.debug("Angel candles failed for %s: %s", symbol, e)
            cls._ok = False   # force re-connect next time
            return None

    @classmethod
    def get_ohlcv_bulk(
        cls,
        symbols: List[str],
        days: int = 200,
        interval: str = "1d",
        max_workers: int = 4,
    ) -> "Dict[str, pd.DataFrame]":
        """
        Fetch historical OHLCV for multiple symbols via Angel One (threaded).
        Falls back to an empty dict if Angel One is not available.

        Uses 4 workers with 100ms spacing to respect Angel One rate limits
        (~3 requests/second per connection).
        """
        if not cls._connect():
            return {}

        result: Dict[str, "pd.DataFrame"] = {}

        def _fetch_one(sym: str):
            df = cls.get_candles(sym, interval=interval, days=days)
            time.sleep(0.1)   # 100ms — stay within Angel One rate limit
            return sym, df

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(_fetch_one, s): s for s in symbols}
            for fut in as_completed(futures):
                sym, df = fut.result()
                if df is not None and not df.empty:
                    result[sym] = df

        return result


# ── Yahoo Finance Data Provider ────────────────────────────────────────────────

class _YFinanceProvider:
    """
    Yahoo Finance fallback — ~1-minute delayed for NSE.
    Uses the v8 REST API directly (no yfinance library required).
    """

    _SSL_CTX = None

    @classmethod
    def _ssl_ctx(cls):
        if cls._SSL_CTX is None:
            try:
                import certifi
                ctx = ssl.create_default_context(cafile=certifi.where())
            except ImportError:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            cls._SSL_CTX = ctx
        return cls._SSL_CTX

    @classmethod
    def _fetch_json(cls, url: str) -> Optional[dict]:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, context=cls._ssl_ctx(), timeout=8) as resp:
                return json.loads(resp.read())
        except Exception:
            return None

    @classmethod
    def get_ltp(cls, symbol: str) -> Optional[float]:
        """Fetch latest price using yfinance v8 chart endpoint."""
        # 1-min interval gives most recent bar close (~1 min delay)
        url = (
            f"https://query2.finance.yahoo.com/v8/finance/chart/{symbol}.NS"
            f"?interval=1m&range=1d"
        )
        data = cls._fetch_json(url)
        if not data:
            return None
        try:
            # regularMarketPrice is the latest traded price
            price = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
            return float(price) if price else None
        except Exception:
            return None

    @classmethod
    def get_ltp_bulk(cls, symbols: List[str]) -> Dict[str, float]:
        """Fetch prices for multiple symbols via Yahoo Finance v8 chart endpoint.

        The v7/quote batch endpoint now returns 401. Fall back to individual v8
        chart calls in a small thread pool for acceptable throughput.
        """
        from concurrent.futures import ThreadPoolExecutor, as_completed

        def _fetch_one(sym):
            price = cls.get_ltp(sym)
            return sym, price

        result: Dict[str, float] = {}
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(_fetch_one, s): s for s in symbols}
            for fut in as_completed(futures):
                sym, price = fut.result()
                if price is not None:
                    result[sym] = price
        return result

    @classmethod
    def get_ltp_ticker(cls, ticker: str) -> Optional[float]:
        """Latest price for a FULL Yahoo ticker incl. exchange suffix (.NS/.BO).

        Unlike get_ltp() (which hardcodes .NS), this uses the ticker verbatim so
        BSE (.BO) names resolve correctly.
        """
        url = (
            f"https://query2.finance.yahoo.com/v8/finance/chart/{ticker}"
            f"?interval=1m&range=1d"
        )
        data = cls._fetch_json(url)
        if not data:
            return None
        try:
            price = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
            return float(price) if price else None
        except Exception:
            return None

    @classmethod
    def get_ltp_tickers(cls, tickers: List[str]) -> Dict[str, float]:
        """Exchange-aware bulk LTP keyed by full ticker (.NS/.BO), thread-pooled."""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        result: Dict[str, float] = {}
        if not tickers:
            return result
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(cls.get_ltp_ticker, t): t for t in tickers}
            for fut in as_completed(futures):
                t = futures[fut]
                try:
                    price = fut.result()
                except Exception:
                    price = None
                if price is not None:
                    result[t] = price
        return result

    @classmethod
    def get_nifty(cls) -> Optional[Dict]:
        """Get Nifty 50 index price from Yahoo Finance."""
        url = (
            "https://query2.finance.yahoo.com/v8/finance/chart/%5ENSEI"
            "?interval=1m&range=1d"
        )
        data = cls._fetch_json(url)
        if not data:
            return None
        try:
            meta   = data["chart"]["result"][0]["meta"]
            price  = float(meta["regularMarketPrice"])
            prev   = float(meta.get("previousClose", price))
            change = round(price - prev, 2)
            pct    = round(change / prev * 100, 2) if prev else 0
            return {"price": price, "change": change, "pct": pct, "source": "yfinance"}
        except Exception:
            return None

    @classmethod
    def get_vix(cls) -> Optional[float]:
        """Get India VIX from Yahoo Finance (^INDIAVIX)."""
        url = (
            "https://query2.finance.yahoo.com/v8/finance/chart/%5EINDIAVIX"
            "?interval=1d&range=5d"
        )
        data = cls._fetch_json(url)
        if not data:
            return None
        try:
            return float(data["chart"]["result"][0]["meta"]["regularMarketPrice"])
        except Exception:
            return None


# ── Public Facade ──────────────────────────────────────────────────────────────

def get_data_source() -> str:
    """
    Return which data provider is active.
    'angel'    → Angel One real-time (< 1 second)
    'yfinance' → Yahoo Finance fallback (~1 min delay)
    """
    if _AngelDataProvider._connect():
        return "angel"
    return "yfinance"


# ── Data-source health ─────────────────────────────────────────────────────────
# Health states surfaced to the pipeline / UI so price- and conviction-dependent
# fields can be marked STALE instead of silently trusting an expired Angel token.
ANGEL_HEALTHY = "HEALTHY"          # authenticated; a live probe returned data
ANGEL_EXPIRED = "EXPIRED"          # configured, but token invalid / login failing
ANGEL_UNAVAILABLE = "UNAVAILABLE"  # not configured / SmartApi missing


def _angel_credentials_configured() -> bool:
    """True when the mandatory Angel credentials are present (values not logged)."""
    try:
        import credentials as cr
        return all([
            getattr(cr, "ANGEL_API_KEY", ""),
            getattr(cr, "ANGEL_CLIENT_ID", ""),
            getattr(cr, "ANGEL_PASSWORD", ""),
        ])
    except Exception:
        return False


def angel_health(probe: bool = True) -> str:
    """Angel data-source health: HEALTHY / EXPIRED / UNAVAILABLE.

    Pass probe=False for a cheap check (connect/credentials only, no network
    fetch); probe=True additionally confirms a live price came back.
    """
    return _AngelDataProvider.health(probe=probe)


def data_health(probe: bool = True) -> Dict[str, object]:
    """Structured market-data health for the pipeline / outcome engine / UI.

    Returns::

        {
          "angel":        "HEALTHY" | "EXPIRED" | "UNAVAILABLE",
          "price_source": "angel" | "yfinance",
          "price_stale":  bool,   # True unless Angel is HEALTHY — price/candle,
                                  # momentum-attention and Kronos pillars are then
                                  # degraded (yfinance prices / no intraday path)
          "checked_at":   ISO-8601 timestamp,
        }

    Callers MUST NOT treat price_stale=True data as fresh; surface it and mark
    conviction/price-dependent fields accordingly.
    """
    status = angel_health(probe=probe)
    healthy = status == ANGEL_HEALTHY
    return {
        "angel": status,
        "price_source": "angel" if healthy else "yfinance",
        "price_stale": not healthy,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }


def get_ltp(symbol: str) -> Optional[float]:
    """
    Fetch the latest traded price for an NSE equity symbol.

    Tries Angel One first (real-time), falls back to Yahoo Finance.

    Args:
        symbol: NSE symbol without suffix, e.g. "RELIANCE", "INFY"

    Returns:
        Latest price as float, or None if unavailable.
    """
    price = _AngelDataProvider.get_ltp(symbol)
    if price is not None:
        return price
    return _YFinanceProvider.get_ltp(symbol)


def get_ltp_bulk(symbols: List[str]) -> Dict[str, float]:
    """
    Fetch latest prices for a list of symbols efficiently.
    Uses batch API where available.

    Returns:
        {symbol: price} — missing symbols are absent from the dict.
    """
    result = _AngelDataProvider.get_ltp_bulk(symbols)
    if result:
        return result
    return _YFinanceProvider.get_ltp_bulk(symbols)


def get_ltp_by_ticker(tickers: List[str]) -> Dict[str, float]:
    """
    Exchange-aware live prices keyed by FULL Yahoo ticker (e.g. 'RELIANCE.NS',
    'OIVL.BO').

    Unlike get_ltp_bulk() — which takes bare symbols and assumes NSE on both the
    Angel and Yahoo paths — this respects the .NS/.BO suffix, so BSE alerts
    refresh correctly instead of silently keeping a stale move.

    NSE (.NS) tickers try Angel One first (real-time); BSE (.BO) and any Angel
    misses fall back to Yahoo. Returns {ticker: price}; missing tickers absent.
    """
    tickers = [t for t in dict.fromkeys(tickers) if t]  # de-dupe, drop blanks
    result: Dict[str, float] = {}

    # Fast path: Angel One for NSE symbols (real-time quotes)
    nse = [t for t in tickers if t.endswith(".NS")]
    if nse:
        try:
            angel = _AngelDataProvider.get_ltp_bulk([t[:-3] for t in nse])
        except Exception:
            angel = {}
        for sym, price in (angel or {}).items():
            result[sym + ".NS"] = price

    # Yahoo fallback for BSE (.BO) + any NSE ticker Angel missed
    missing = [t for t in tickers if t not in result]
    if missing:
        result.update(_YFinanceProvider.get_ltp_tickers(missing))

    return result


def get_nifty() -> Dict:
    """
    Get Nifty 50 live data.

    Returns:
        {price: float, change: float, pct: float, source: str}
        Falls back to zeros on complete failure.
    """
    data = _AngelDataProvider.get_nifty()
    if data:
        return data
    data = _YFinanceProvider.get_nifty()
    if data:
        return data
    return {"price": 0.0, "change": 0.0, "pct": 0.0, "source": "unavailable"}


def get_vix() -> Optional[float]:
    """Get India VIX. Returns None if unavailable."""
    return _YFinanceProvider.get_vix()


def get_candles(
    symbol: str,
    interval: str = "1d",
    days: int = 200,
) -> "Optional[pd.DataFrame]":
    """
    Fetch OHLCV candle data for an NSE equity symbol.

    Priority: Angel One SmartAPI → Yahoo Finance (yfinance) fallback.

    Args:
        symbol:   NSE symbol e.g. "RELIANCE"
        interval: "1d", "1h", "15m", "5m", "1m"
        days:     calendar days of history

    Returns:
        DataFrame[Open, High, Low, Close, Volume], or None on failure.
    """
    df, _source = get_candles_with_source(symbol, interval=interval, days=days)
    return df


def get_candles_with_source(
    symbol: str,
    interval: str = "1d",
    days: int = 200,
) -> "tuple":
    """
    Identical priority/behaviour to get_candles(), but also returns which
    provider supplied the data — for backtest/report provenance labelling.

    Returns (DataFrame|None, source) where source is one of:
        'angel' | 'ohlcv_cache' | 'marketstack' | 'yfinance' | 'none'.

    This does NOT change get_candles() behaviour; get_candles() delegates here
    and drops the source label.
    """
    # 1. Try Angel One (real-time, accurate)
    df = _AngelDataProvider.get_candles(symbol, interval=interval, days=days)
    if df is not None and not df.empty:
        return df, "angel"

    # 2. Try existing OHLCV cache (today's bulk download)
    try:
        import ohlcv_cache
        cached, _ = ohlcv_cache.load([symbol], days=days, interval=interval)
        if symbol in cached and not cached[symbol].empty:
            return cached[symbol], "ohlcv_cache"
    except Exception:
        pass

    # 3. Try Marketstack (NSE XNSE exchange fallback)
    if interval == "1d":
        try:
            from marketstack_client import get_ohlcv_fallback as _ms_ohlcv
            df_ms = _ms_ohlcv(symbol, days=days)
            if df_ms is not None and not df_ms.empty:
                return df_ms, "marketstack"
        except Exception:
            pass

    # 4. Fallback: yfinance
    df = _yfinance_candles(symbol, interval=interval, days=days)
    return (df, "yfinance") if (df is not None and not df.empty) else (None, "none")


def _yfinance_candles(
    symbol: str,
    interval: str = "1d",
    days: int = 200,
) -> "Optional[pd.DataFrame]":
    """Yahoo Finance OHLCV — used only when Angel One is unavailable."""
    try:
        import yfinance as yf
        import pandas as pd
        end   = date.today()
        start = end - timedelta(days=days)
        ticker = symbol if symbol.startswith("^") else f"{symbol}.NS"
        df = yf.download(
            ticker,
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),
            interval=interval,
            progress=False,
            auto_adjust=True,
        )
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    except Exception as e:
        logger.warning("yfinance candles failed for %s: %s", symbol, e)
        return None


def get_ohlcv_bulk(
    symbols: List[str],
    days: int = 380,
    interval: str = "1d",
) -> "Dict[str, pd.DataFrame]":
    """
    Fetch historical OHLCV for multiple symbols.

    Priority:
      1. Disk cache  — same IST calendar day, zero network requests
      2. Angel One SmartAPI (threaded, ~4 workers)
         — used when credentials are configured
      3. yfinance batch download (with exponential back-off on rate limit)
         — one request for all missing symbols
      4. Stale cache — serve from today's partial cache when batch fails
         — prevents cascading into per-symbol sequential requests

    Args:
        symbols:  list of NSE symbols without .NS suffix
        days:     calendar days of history (default 380 = ~15 months)
        interval: candle interval, default "1d"

    Returns:
        {symbol: DataFrame[Open,High,Low,Close,Volume]}
        Missing / permanently unavailable symbols are absent from the dict.
    """
    import ohlcv_cache as _oc

    # 0. Skip permanently invalid symbols
    invalid = _oc.get_invalid_symbols()
    if invalid:
        active = [s for s in symbols if s not in invalid]
        if len(active) < len(symbols):
            logger.info(
                "Skipping %d permanently invalid symbol(s): %s…",
                len(symbols) - len(active),
                list(invalid.keys())[:5],
            )
    else:
        active = list(symbols)

    # 1. Check today's disk cache
    cached, missing = _oc.load(active, days, interval)
    if not missing:
        logger.info("OHLCV fully served from disk cache: %d symbols", len(cached))
        return cached

    # 2. Try Angel One for uncached symbols
    angel_result = _AngelDataProvider.get_ohlcv_bulk(missing, days=days, interval=interval)
    if angel_result:
        logger.info("OHLCV bulk via Angel One: %d/%d missing", len(angel_result), len(missing))
        remaining = [s for s in missing if s not in angel_result]
        if remaining:
            yf_fill = _yfinance_bulk_with_retry(remaining, days=days, interval=interval)
            angel_result.update(yf_fill)
        _oc.save(angel_result, days, interval)
        result = {**cached, **angel_result}
        logger.info(
            "OHLCV bulk: %d cache + %d Angel One/yf = %d total",
            len(cached), len(angel_result), len(result),
        )
        return result

    # 3. Angel One not configured — yfinance batch with back-off
    logger.info("OHLCV bulk via yfinance with retry (Angel One unavailable)")
    yf_result = _yfinance_bulk_with_retry(missing, days=days, interval=interval)
    if yf_result:
        _oc.save(yf_result, days, interval)
        result = {**cached, **yf_result}
        logger.info(
            "OHLCV bulk: %d cache + %d yfinance = %d total",
            len(cached), len(yf_result), len(result),
        )
        return result

    # 4. Batch failed — serve stale cache to prevent sequential per-symbol fallback
    if cached:
        logger.warning(
            "yfinance batch failed for %d symbols; serving %d from stale/partial cache "
            "— scanner will have partial data",
            len(missing), len(cached),
        )
        return cached

    logger.error(
        "OHLCV bulk: no data available (%d requested, batch failed, no cache)",
        len(active),
    )
    return {}


def _yfinance_bulk(
    symbols: List[str],
    days: int = 380,
    interval: str = "1d",
) -> "Dict[str, pd.DataFrame]":
    """yfinance batch download for a list of NSE symbols."""
    try:
        import yfinance as yf
        import pandas as pd
        end   = date.today()
        start = end - timedelta(days=days)

        # Separate index symbols (^NSEI etc.) from equity symbols
        index_syms  = [s for s in symbols if s.startswith("^")]
        equity_syms = [s for s in symbols if not s.startswith("^")]

        result: Dict[str, pd.DataFrame] = {}

        def _process_raw(raw, tickers_ns, original_syms):
            single = len(tickers_ns) == 1
            for ticker, orig in zip(tickers_ns, original_syms):
                try:
                    if single:
                        df = raw.copy()
                    else:
                        df = raw[ticker].copy()
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = df.columns.get_level_values(0)
                    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
                    if not df.empty:
                        result[orig] = df
                except Exception:
                    pass

        if equity_syms:
            tickers_ns = [f"{s}.NS" for s in equity_syms]
            raw = yf.download(
                tickers_ns,
                start=start.isoformat(),
                end=(end + timedelta(days=1)).isoformat(),
                interval=interval,
                progress=False,
                auto_adjust=True,
                group_by="ticker",
                threads=True,
            )
            if raw is not None and not raw.empty:
                _process_raw(raw, tickers_ns, equity_syms)

        for sym in index_syms:
            try:
                raw = yf.download(
                    sym,
                    start=start.isoformat(),
                    end=(end + timedelta(days=1)).isoformat(),
                    interval=interval,
                    progress=False,
                    auto_adjust=True,
                )
                if raw is not None and not raw.empty:
                    if isinstance(raw.columns, pd.MultiIndex):
                        raw.columns = raw.columns.get_level_values(0)
                    df = raw[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
                    if not df.empty:
                        result[sym] = df
            except Exception:
                pass

        return result
    except Exception as e:
        _is_rl = (
            "YFRateLimitError" in type(e).__name__
            or "Too Many Requests" in str(e)
            or "Rate limited" in str(e)
        )
        if _is_rl:
            raise
        logger.warning("yfinance bulk failed: %s", e)
        return {}


def _yfinance_bulk_with_retry(
    symbols: List[str],
    days: int = 380,
    interval: str = "1d",
    max_retries: int = 3,
) -> "Dict[str, pd.DataFrame]":
    """Wrap _yfinance_bulk with exponential back-off on YFRateLimitError."""
    delays = [30, 60, 120]
    for attempt in range(max_retries):
        try:
            return _yfinance_bulk(symbols, days=days, interval=interval)
        except Exception as exc:
            _is_rl = (
                "YFRateLimitError" in type(exc).__name__
                or "Too Many Requests" in str(exc)
                or "Rate limited" in str(exc)
            )
            if _is_rl and attempt < max_retries - 1:
                delay = delays[attempt]
                logger.warning(
                    "yfinance rate-limited; retrying in %ds (attempt %d/%d)",
                    delay, attempt + 1, max_retries,
                )
                time.sleep(delay)
            else:
                logger.error(
                    "yfinance bulk failed after %d attempt(s): %s",
                    attempt + 1, exc,
                )
                return {}
    return {}


# ── MarketDataProvider class (for backwards compat) ────────────────────────────

class MarketDataProvider:
    """
    Stateless facade — all methods are classmethods delegating to module functions.
    Kept for any code that imports MarketDataProvider directly.
    """

    @staticmethod
    def get_ltp(symbol: str) -> Optional[float]:
        return get_ltp(symbol)

    @staticmethod
    def get_ltp_bulk(symbols: List[str]) -> Dict[str, float]:
        return get_ltp_bulk(symbols)

    @staticmethod
    def get_candles(symbol: str, interval: str = "1d", days: int = 200):
        return get_candles(symbol, interval=interval, days=days)

    @staticmethod
    def get_ohlcv_bulk(symbols: List[str], days: int = 380, interval: str = "1d"):
        return get_ohlcv_bulk(symbols, days=days, interval=interval)

    @staticmethod
    def get_nifty() -> Dict:
        return get_nifty()

    @staticmethod
    def get_vix() -> Optional[float]:
        return get_vix()

    @staticmethod
    def source() -> str:
        return get_data_source()

    @staticmethod
    def health(probe: bool = True) -> Dict[str, object]:
        return data_health(probe=probe)


# ── CLI diagnostic ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"

    if cmd == "status":
        src = get_data_source()
        print(f"Data source : {src.upper()}")
        print(f"Angel health: {angel_health()}")
        print(f"Market open : {'YES' if is_market_open() else 'NO'}")

        nifty = get_nifty()
        print(f"Nifty 50    : ₹{nifty['price']:,.2f}  {nifty['pct']:+.2f}%  [{nifty['source']}]")

        vix = get_vix()
        print(f"India VIX   : {vix:.2f}" if vix else "India VIX   : unavailable")

    elif cmd == "price":
        symbol = sys.argv[2] if len(sys.argv) > 2 else "RELIANCE"
        price  = get_ltp(symbol)
        src    = get_data_source()
        if price:
            print(f"{symbol}: ₹{price:,.2f}  [{src}]")
        else:
            print(f"{symbol}: price unavailable")

    elif cmd == "bulk":
        symbols = sys.argv[2:] if len(sys.argv) > 2 else ["RELIANCE", "INFY", "TCS"]
        prices  = get_ltp_bulk(symbols)
        for sym, px in prices.items():
            print(f"  {sym:<15} ₹{px:,.2f}")
        missing = [s for s in symbols if s not in prices]
        if missing:
            print(f"  Missing: {missing}")

    else:
        print("Usage: python3 market_data.py [status|price SYMBOL|bulk SYM1 SYM2...]")
