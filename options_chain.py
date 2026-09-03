"""
options_chain.py — NSE F&O options contract master, live quotes and greeks.

DATA TIER. Owns no trading logic and no strategy opinions: it just answers
"what contracts exist?", "what are they trading at?" and "what are the greeks?".

Data source is the Angel One scrip master (same file angel_instruments.py uses
for equity) filtered to the NFO segment, plus Angel's ltpData / getMarketData
endpoints for live premium + open interest. NSE's public option-chain API is
NOT used — it returns 404 for server-side callers.

Angel quirks handled here:
  * ``strike``    in the master is paise x100      -> 2225000.0  means 22250.0
  * ``tick_size`` in the master is paise x100      -> 5.0        means 0.05
  * ``expiry``    is "08SEP2026"                   -> normalised to "2026-09-08"

Public API
    refresh_contracts(force=False) -> int
    get_underlyings(kind=None)     -> list[str]
    get_expiries(underlying)       -> list[str]   (ISO, ascending, future only)
    nearest_expiry(underlying, min_days=0) -> str | None
    get_strikes(underlying, expiry)-> list[float]
    strike_step(underlying, expiry)-> float | None
    atm_strike(underlying, spot, expiry=None) -> float | None
    find_contract(underlying, expiry, strike, option_type) -> dict | None
    get_spot(underlying)           -> float | None
    get_quote(contract)            -> dict | None
    get_quotes(contracts)          -> dict[token, dict]
    build_chain(underlying, expiry=None, width=5, with_quotes=True) -> dict
    bs_price(S, K, T, r, sigma, option_type)  -> float
    bs_greeks(S, K, T, r, sigma, option_type) -> dict
    implied_vol(price, S, K, T, r, option_type) -> float | None
    years_to_expiry(expiry_iso)    -> float
"""
from __future__ import annotations

import glob
import json
import logging
import math
import os
import threading
import time
import urllib.request
from datetime import date, datetime
from typing import Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

SCRIP_MASTER_URL = (
    "https://margincalculator.angelbroking.com/OpenAPI_File/files/"
    "OpenAPIScripMaster.json"
)

CACHE_DIR = os.path.expanduser("~")
CACHE_PREFIX = "angel_nfo_options_"

# Angel index tokens on the NSE segment (spot values for index underlyings).
INDEX_SPOT_TOKENS = {
    "NIFTY":      ("Nifty 50",           "99926000"),
    "BANKNIFTY":  ("Nifty Bank",         "99926009"),
    "FINNIFTY":   ("Nifty Fin Service",  "99926037"),
    "MIDCPNIFTY": ("NIFTY MID SELECT",   "99926074"),
    "NIFTYNXT50": ("Nifty Next 50",      "99926013"),
}

# Fallback spot source when the Angel session is throttled or expired.
# Option PREMIUMS have no such fallback (Angel is the only NFO quote source),
# but spot is available from Yahoo, which keeps level/greek maths alive.
INDEX_YF_TICKERS = {
    "NIFTY":      "^NSEI",
    "BANKNIFTY":  "^NSEBANK",
    "FINNIFTY":   "NIFTY_FIN_SERVICE.NS",
    "MIDCPNIFTY": "^NSEMDCP50",
}

OPTION_TYPES = ("CE", "PE")
INDEX_ITYPE = "OPTIDX"
STOCK_ITYPE = "OPTSTK"

# Angel caps a single getMarketData call; keep batches conservative.
_QUOTE_BATCH = 45

# Angel enforces a hard per-second quota and answers violations with HTTP 403
# ("Access denied because of exceeding access rate"). A scanner that loops over
# many underlyings trips this instantly and can then be penalised for a while,
# so every broker call is serialised behind a minimum gap and retried with
# generous backoff. getMarketData is the tightest endpoint at ~1 req/sec.
_MIN_CALL_GAP = 1.05
_RETRY_ATTEMPTS = 4
_RETRY_BACKOFF = 2.0
_RETRY_BASE_SLEEP = 2.0
_rate_lock = threading.Lock()
_last_call = [0.0]

# Risk-free rate used for greeks when the caller does not supply one.
DEFAULT_RATE = 0.065

_contracts: List[Dict] = []
_loaded = False


# ── contract master ────────────────────────────────────────────────────────

def _cache_path(day: Optional[date] = None) -> str:
    day = day or date.today()
    return os.path.join(CACHE_DIR, f"{CACHE_PREFIX}{day.isoformat()}.json")


def _clean_old_caches() -> None:
    keep = _cache_path()
    for path in glob.glob(os.path.join(CACHE_DIR, f"{CACHE_PREFIX}*.json")):
        if path != keep:
            try:
                os.remove(path)
            except OSError:
                pass


def _parse_expiry(raw: str) -> Optional[date]:
    """'08SEP2026' -> date(2026, 9, 8). Returns None when unparseable."""
    if not raw:
        return None
    try:
        return datetime.strptime(raw.strip().upper(), "%d%b%Y").date()
    except ValueError:
        return None


def _option_type_of(symbol: str) -> Optional[str]:
    sym = (symbol or "").upper()
    if sym.endswith("CE"):
        return "CE"
    if sym.endswith("PE"):
        return "PE"
    return None


def _normalise(item: Dict) -> Optional[Dict]:
    """Convert one raw Angel NFO row into our contract dict, or None if unusable."""
    itype = item.get("instrumenttype", "")
    if itype not in (INDEX_ITYPE, STOCK_ITYPE):
        return None

    symbol = (item.get("symbol") or "").strip()
    opt_type = _option_type_of(symbol)
    if not opt_type:
        return None

    exp = _parse_expiry(item.get("expiry", ""))
    if exp is None:
        return None

    try:
        strike = float(item.get("strike", 0) or 0) / 100.0
    except (TypeError, ValueError):
        return None
    if strike <= 0:
        return None

    try:
        lot = int(float(item.get("lotsize", 0) or 0))
    except (TypeError, ValueError):
        lot = 0
    if lot <= 0:
        return None

    try:
        tick = float(item.get("tick_size", 5) or 5) / 100.0
    except (TypeError, ValueError):
        tick = 0.05

    return {
        "tradingsymbol": symbol,
        "token": str(item.get("token", "")),
        "underlying": (item.get("name") or "").strip().upper(),
        "expiry": exp.isoformat(),
        "strike": strike,
        "option_type": opt_type,
        "lot_size": lot,
        "tick_size": tick or 0.05,
        "instrument_type": itype,
        "is_index": itype == INDEX_ITYPE,
    }


def _download_master() -> List[Dict]:
    req = urllib.request.Request(
        SCRIP_MASTER_URL, headers={"User-Agent": "swing-screener-options/1.0"}
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read())
    if not isinstance(data, list):
        raise ValueError("Unexpected scrip master format")
    return data


def refresh_contracts(force: bool = False) -> int:
    """
    Ensure the NFO options contract cache for today exists. Returns contract count.
    Downloads the full Angel master (~40 MB) at most once per calendar day.
    """
    global _contracts, _loaded

    path = _cache_path()
    if not force and os.path.exists(path):
        try:
            with open(path, "r") as fh:
                _contracts = json.load(fh)
            _loaded = True
            return len(_contracts)
        except (OSError, ValueError):
            pass  # corrupt cache -> re-download

    raw = _download_master()
    contracts = []
    for item in raw:
        if item.get("exch_seg") != "NFO":
            continue
        norm = _normalise(item)
        if norm:
            contracts.append(norm)

    _contracts = contracts
    _loaded = True
    try:
        with open(path, "w") as fh:
            json.dump(contracts, fh)
        _clean_old_caches()
    except OSError:
        pass
    logger.info("NFO options cached: %d contracts", len(contracts))
    return len(contracts)


def _ensure_loaded() -> None:
    if not _loaded or not _contracts:
        refresh_contracts()


def load_contracts_from(data: Sequence[Dict]) -> int:
    """Inject a contract list directly (used by tests to avoid any network)."""
    global _contracts, _loaded
    _contracts = list(data)
    _loaded = True
    return len(_contracts)


def _future_only(rows: Sequence[Dict], today: Optional[date] = None) -> List[Dict]:
    today = today or date.today()
    out = []
    for r in rows:
        exp = r.get("expiry")
        try:
            if exp and date.fromisoformat(exp) >= today:
                out.append(r)
        except ValueError:
            continue
    return out


def get_underlyings(kind: Optional[str] = None) -> List[str]:
    """
    All underlyings that currently have live option contracts.
    kind: 'index' | 'stock' | None (both).
    """
    _ensure_loaded()
    rows = _future_only(_contracts)
    if kind == "index":
        rows = [r for r in rows if r.get("is_index")]
    elif kind == "stock":
        rows = [r for r in rows if not r.get("is_index")]
    return sorted({r["underlying"] for r in rows if r.get("underlying")})


def get_expiries(underlying: str) -> List[str]:
    """Future expiries (ISO) for an underlying, ascending."""
    _ensure_loaded()
    u = (underlying or "").upper()
    rows = _future_only([r for r in _contracts if r.get("underlying") == u])
    return sorted({r["expiry"] for r in rows})


def nearest_expiry(underlying: str, min_days: int = 0) -> Optional[str]:
    """
    First expiry at least ``min_days`` away. min_days=1 skips today's expiry,
    which matters on expiry day when premiums are pure gamma.
    """
    today = date.today()
    for exp in get_expiries(underlying):
        try:
            if (date.fromisoformat(exp) - today).days >= min_days:
                return exp
        except ValueError:
            continue
    return None


def get_strikes(underlying: str, expiry: str) -> List[float]:
    _ensure_loaded()
    u = (underlying or "").upper()
    return sorted({
        r["strike"] for r in _contracts
        if r.get("underlying") == u and r.get("expiry") == expiry
    })


def strike_step(underlying: str, expiry: str) -> Optional[float]:
    """Modal gap between consecutive strikes — robust to sparse far strikes."""
    strikes = get_strikes(underlying, expiry)
    if len(strikes) < 2:
        return None
    gaps: Dict[float, int] = {}
    for a, b in zip(strikes, strikes[1:]):
        gap = round(b - a, 4)
        if gap > 0:
            gaps[gap] = gaps.get(gap, 0) + 1
    if not gaps:
        return None
    return max(gaps.items(), key=lambda kv: kv[1])[0]


def atm_strike(underlying: str, spot: float,
               expiry: Optional[str] = None) -> Optional[float]:
    """Listed strike closest to spot."""
    if spot is None or spot <= 0:
        return None
    expiry = expiry or nearest_expiry(underlying)
    if not expiry:
        return None
    strikes = get_strikes(underlying, expiry)
    if not strikes:
        return None
    return min(strikes, key=lambda k: abs(k - spot))


def find_contract(underlying: str, expiry: str, strike: float,
                  option_type: str) -> Optional[Dict]:
    _ensure_loaded()
    u = (underlying or "").upper()
    ot = (option_type or "").upper()
    for r in _contracts:
        if (r.get("underlying") == u and r.get("expiry") == expiry
                and r.get("option_type") == ot
                and abs(r.get("strike", 0) - strike) < 1e-6):
            return dict(r)
    return None


def find_by_symbol(tradingsymbol: str) -> Optional[Dict]:
    _ensure_loaded()
    ts = (tradingsymbol or "").upper()
    for r in _contracts:
        if r.get("tradingsymbol", "").upper() == ts:
            return dict(r)
    return None


# ── live quotes ────────────────────────────────────────────────────────────

def _smart():
    """Return an authenticated Angel SmartConnect, or None."""
    try:
        import market_data as md
        provider = md._AngelDataProvider
        if provider._connect():
            return provider._smart
    except Exception as exc:  # pragma: no cover - depends on live creds
        logger.debug("Angel connect failed: %s", exc)
    return None


def _throttle() -> None:
    """Serialise broker calls so we never exceed Angel's per-second quota."""
    with _rate_lock:
        gap = time.monotonic() - _last_call[0]
        if gap < _MIN_CALL_GAP:
            time.sleep(_MIN_CALL_GAP - gap)
        _last_call[0] = time.monotonic()


def _is_rate_limited(exc: Exception) -> bool:
    """
    Angel signals throttling as a 403 with an 'exceeding access rate' body, and
    hammering it further degrades into SSL EOF / connection resets. All of
    these are transient and deserve a backoff rather than a hard failure.
    """
    msg = str(exc).lower()
    return any(tok in msg for tok in (
        "exceeding access rate", "403", "access denied",
        "ssl", "max retries", "connection", "timed out",
    ))


def _broker_call(fn, *args, **kwargs):
    """
    Invoke a broker endpoint with throttling and backoff.
    Returns None instead of raising so callers degrade gracefully.
    """
    delay = _RETRY_BASE_SLEEP
    for attempt in range(_RETRY_ATTEMPTS):
        _throttle()
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # pragma: no cover - network variance
            if attempt == _RETRY_ATTEMPTS - 1:
                logger.debug("broker call failed after retries: %s", exc)
                return None
            if _is_rate_limited(exc):
                time.sleep(delay)
                delay *= _RETRY_BACKOFF
            else:
                logger.debug("broker call error: %s", exc)
                return None
    return None


def _index_spot_fallback(underlying: str) -> Optional[float]:
    """Yahoo fallback for index spot when Angel is unavailable."""
    u = (underlying or "").upper()
    if u == "NIFTY":
        try:
            import market_data as md
            price = (md.get_nifty() or {}).get("price")
            if price:
                return float(price)
        except Exception:
            pass
    ticker = INDEX_YF_TICKERS.get(u)
    if not ticker:
        return None
    try:
        import yfinance as yf
        hist = yf.Ticker(ticker).history(period="5d", interval="1d")
        if hist is not None and not hist.empty:
            return float(hist["Close"].iloc[-1])
    except Exception as exc:  # pragma: no cover - network
        logger.debug("yf index spot failed for %s: %s", u, exc)
    return None


def get_spot(underlying: str) -> Optional[float]:
    """
    Spot/underlying price.

    Indices resolve via their NSE index token, falling back to Yahoo when the
    Angel session is throttled or expired. Stocks go through market_data,
    which already has its own provider fallback chain.
    """
    u = (underlying or "").upper()
    if u in INDEX_SPOT_TOKENS:
        name, token = INDEX_SPOT_TOKENS[u]
        smart = _smart()
        if smart is not None:
            resp = _broker_call(smart.ltpData, "NSE", name, token)
            ltp = (resp or {}).get("data", {}).get("ltp")
            try:
                if ltp:
                    return float(ltp)
            except (TypeError, ValueError):
                pass
        return _index_spot_fallback(u)
    try:
        import market_data as md
        return md.get_ltp(u)
    except Exception:  # pragma: no cover - network
        return None


def _quote_from_full(row: Dict) -> Dict:
    def _f(key, default=None):
        val = row.get(key, default)
        try:
            return float(val) if val is not None else default
        except (TypeError, ValueError):
            return default

    return {
        "tradingsymbol": row.get("tradingSymbol"),
        "token":         str(row.get("symbolToken", "")),
        "ltp":           _f("ltp"),
        "open":          _f("open"),
        "high":          _f("high"),
        "low":           _f("low"),
        "close":         _f("close"),
        "oi":            _f("opnInterest", 0.0),
        "volume":        _f("tradeVolume", 0.0),
        "net_change":    _f("netChange", 0.0),
        "pct_change":    _f("percentChange", 0.0),
        "bid":           None,
        "ask":           None,
    }


def get_quotes(contracts: Sequence[Dict]) -> Dict[str, Dict]:
    """
    Bulk quote fetch (includes open interest). Keyed by token.
    Returns {} when the broker session is unavailable.
    """
    tokens = [str(c.get("token")) for c in contracts if c.get("token")]
    if not tokens:
        return {}
    smart = _smart()
    if smart is None:
        return {}

    out: Dict[str, Dict] = {}
    for i in range(0, len(tokens), _QUOTE_BATCH):
        batch = tokens[i:i + _QUOTE_BATCH]
        resp = _broker_call(smart.getMarketData, "FULL", {"NFO": batch})
        if resp is None:
            continue
        for row in (resp or {}).get("data", {}).get("fetched", []) or []:
            quote = _quote_from_full(row)
            depth = row.get("depth") or {}
            buys, sells = depth.get("buy") or [], depth.get("sell") or []
            if buys:
                quote["bid"] = buys[0].get("price")
            if sells:
                quote["ask"] = sells[0].get("price")
            if quote["token"]:
                out[quote["token"]] = quote
    return out


def get_quote(contract: Dict) -> Optional[Dict]:
    """Single-contract quote; falls back to ltpData if FULL mode returns nothing."""
    quotes = get_quotes([contract])
    token = str(contract.get("token", ""))
    if token in quotes:
        return quotes[token]

    smart = _smart()
    if smart is None:
        return None
    resp = _broker_call(smart.ltpData, "NFO", contract.get("tradingsymbol"), token)
    data = (resp or {}).get("data") or {}
    if not data:
        return None
    try:
        ltp = float(data.get("ltp")) if data.get("ltp") is not None else None
    except (TypeError, ValueError):
        ltp = None
    return {
        "tradingsymbol": data.get("tradingsymbol"),
        "token": str(data.get("symboltoken", token)),
        "ltp": ltp,
        "open": data.get("open"), "high": data.get("high"),
        "low": data.get("low"), "close": data.get("close"),
        "oi": 0.0, "volume": 0.0, "net_change": 0.0, "pct_change": 0.0,
        "bid": None, "ask": None,
    }


def get_underlying_candles(underlying: str, days: int = 200, interval: str = "1d"):
    """
    Daily candles for an underlying, handling the index/equity split.

    market_data.get_candles() assumes an NSE *equity* symbol and would look up
    "NIFTY.NS", which does not exist. Indices are routed to their Yahoo index
    ticker instead. Returns a DataFrame[Open, High, Low, Close, Volume] or None.
    """
    u = (underlying or "").upper()
    if u in INDEX_SPOT_TOKENS:
        ticker = INDEX_YF_TICKERS.get(u)
        if not ticker:
            return None
        try:
            import yfinance as yf
            period = f"{max(int(days), 30)}d"
            hist = yf.Ticker(ticker).history(period=period, interval=interval)
            if hist is None or hist.empty:
                return None
            return hist[["Open", "High", "Low", "Close", "Volume"]]
        except Exception as exc:  # pragma: no cover - network
            logger.debug("index candles failed for %s: %s", u, exc)
            return None
    try:
        import market_data as md
        return md.get_candles(u, interval=interval, days=days)
    except Exception as exc:  # pragma: no cover - network
        logger.debug("candles failed for %s: %s", u, exc)
        return None


def build_chain(underlying: str, expiry: Optional[str] = None, width: int = 5,
                with_quotes: bool = True, spot: Optional[float] = None) -> Dict:
    """
    Build an option chain around ATM.

    width = number of strikes on EACH side of ATM (so 5 -> up to 11 rows).
    Returns {underlying, expiry, spot, atm, rows:[{strike, CE:{}, PE:{}}...]}.
    Quote fields are None when the broker session is unavailable — callers must
    handle that rather than assume a price.
    """
    expiry = expiry or nearest_expiry(underlying)
    if not expiry:
        return {"underlying": underlying, "expiry": None, "spot": None,
                "atm": None, "rows": [], "error": "no expiry"}

    if spot is None:
        spot = get_spot(underlying)
    atm = atm_strike(underlying, spot, expiry) if spot else None

    strikes = get_strikes(underlying, expiry)
    if atm is not None and strikes:
        idx = strikes.index(atm)
        lo, hi = max(0, idx - width), min(len(strikes), idx + width + 1)
        strikes = strikes[lo:hi]
    elif width:
        strikes = strikes[:width * 2 + 1]

    contracts: List[Dict] = []
    for k in strikes:
        for ot in OPTION_TYPES:
            c = find_contract(underlying, expiry, k, ot)
            if c:
                contracts.append(c)

    quotes = get_quotes(contracts) if (with_quotes and contracts) else {}

    by_strike: Dict[float, Dict] = {}
    for c in contracts:
        row = by_strike.setdefault(c["strike"], {"strike": c["strike"],
                                                 "CE": None, "PE": None})
        entry = dict(c)
        entry["quote"] = quotes.get(str(c["token"]))
        row[c["option_type"]] = entry

    return {
        "underlying": (underlying or "").upper(),
        "expiry": expiry,
        "spot": spot,
        "atm": atm,
        "rows": [by_strike[k] for k in sorted(by_strike)],
        # False means the broker session is throttled/expired: strikes are
        # real but premiums and OI are missing. Callers must not treat an
        # unquoted chain as "no open interest".
        "quotes_available": bool(quotes),
        "contracts": len(contracts),
    }


# ── Black-Scholes ──────────────────────────────────────────────────────────

def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def years_to_expiry(expiry_iso: str, now: Optional[datetime] = None) -> float:
    """
    Time to expiry in years, using 15:30 IST on expiry day as the cutoff.
    Floors at ~1 hour so pricing never divides by zero on expiry day.
    """
    now = now or datetime.now()
    try:
        exp_date = date.fromisoformat(expiry_iso)
    except (TypeError, ValueError):
        return 0.0
    expiry_dt = datetime(exp_date.year, exp_date.month, exp_date.day, 15, 30)
    seconds = (expiry_dt - now).total_seconds()
    return max(seconds, 3600.0) / (365.0 * 24 * 3600.0)


def bs_price(S: float, K: float, T: float, r: float, sigma: float,
             option_type: str) -> float:
    """Black-Scholes price for a European option (Indian index/stock options)."""
    ot = (option_type or "").upper()
    if S <= 0 or K <= 0:
        return 0.0
    if T <= 0 or sigma <= 0:
        intrinsic = (S - K) if ot == "CE" else (K - S)
        return max(intrinsic, 0.0)

    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    if ot == "CE":
        return S * _norm_cdf(d1) - K * math.exp(-r * T) * _norm_cdf(d2)
    return K * math.exp(-r * T) * _norm_cdf(-d2) - S * _norm_cdf(-d1)


def bs_greeks(S: float, K: float, T: float, r: float, sigma: float,
              option_type: str) -> Dict:
    """
    Delta, gamma, theta (per DAY), vega (per 1 vol point), rho (per 1%).
    Degenerate inputs return zeroed greeks with a directional delta.
    """
    ot = (option_type or "").upper()
    if S <= 0 or K <= 0 or T <= 0 or sigma <= 0:
        if ot == "CE":
            delta = 1.0 if S > K else 0.0
        else:
            delta = -1.0 if S < K else 0.0
        return {"delta": delta, "gamma": 0.0, "theta": 0.0,
                "vega": 0.0, "rho": 0.0}

    sqrt_t = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * sqrt_t)
    d2 = d1 - sigma * sqrt_t
    pdf = _norm_pdf(d1)
    disc = math.exp(-r * T)

    gamma = pdf / (S * sigma * sqrt_t)
    vega = S * pdf * sqrt_t / 100.0

    if ot == "CE":
        delta = _norm_cdf(d1)
        theta = (-(S * pdf * sigma) / (2 * sqrt_t)
                 - r * K * disc * _norm_cdf(d2)) / 365.0
        rho = K * T * disc * _norm_cdf(d2) / 100.0
    else:
        delta = _norm_cdf(d1) - 1.0
        theta = (-(S * pdf * sigma) / (2 * sqrt_t)
                 + r * K * disc * _norm_cdf(-d2)) / 365.0
        rho = -K * T * disc * _norm_cdf(-d2) / 100.0

    return {"delta": round(delta, 6), "gamma": round(gamma, 8),
            "theta": round(theta, 4), "vega": round(vega, 4),
            "rho": round(rho, 4)}


def implied_vol(price: float, S: float, K: float, T: float, r: float,
                option_type: str, lo: float = 1e-4, hi: float = 5.0,
                tol: float = 1e-5, iters: int = 100) -> Optional[float]:
    """
    Implied volatility by bisection. Returns None when the price is outside
    no-arbitrage bounds (common for illiquid far strikes).
    """
    if price is None or price <= 0 or S <= 0 or K <= 0 or T <= 0:
        return None
    intrinsic = max((S - K) if option_type.upper() == "CE" else (K - S), 0.0)
    if price < intrinsic - 1e-6:
        return None

    lo_p = bs_price(S, K, T, r, lo, option_type)
    hi_p = bs_price(S, K, T, r, hi, option_type)
    if not (lo_p - tol <= price <= hi_p + tol):
        return None

    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        val = bs_price(S, K, T, r, mid, option_type)
        if abs(val - price) < tol:
            return round(mid, 6)
        if val < price:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 6)


def enrich_greeks(contract: Dict, premium: float, spot: float,
                  rate: float = DEFAULT_RATE,
                  now: Optional[datetime] = None) -> Dict:
    """Back out IV from the traded premium, then return greeks at that IV."""
    T = years_to_expiry(contract.get("expiry"), now=now)
    iv = implied_vol(premium, spot, contract.get("strike", 0), T, rate,
                     contract.get("option_type", "CE"))
    greeks = bs_greeks(spot, contract.get("strike", 0), T, rate, iv or 0.0,
                       contract.get("option_type", "CE"))
    greeks["iv"] = iv
    greeks["t_years"] = round(T, 6)
    greeks["days_to_expiry"] = round(T * 365.0, 2)
    return greeks


if __name__ == "__main__":  # pragma: no cover - manual probe
    import argparse

    ap = argparse.ArgumentParser(description="NFO options chain probe")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--underlying", default="NIFTY")
    ap.add_argument("--width", type=int, default=3)
    args = ap.parse_args()

    n = refresh_contracts(force=args.refresh)
    print(f"contracts cached: {n}")
    u = args.underlying.upper()
    print(f"expiries: {get_expiries(u)[:5]}")
    chain = build_chain(u, width=args.width)
    print(f"{u} spot={chain['spot']} atm={chain['atm']} expiry={chain['expiry']}")
    for row in chain["rows"]:
        ce, pe = row.get("CE") or {}, row.get("PE") or {}
        cq, pq = ce.get("quote") or {}, pe.get("quote") or {}
        print(f"  {row['strike']:>10,.1f}  CE {str(cq.get('ltp')):>8}"
              f" oi={cq.get('oi')!s:>10}   PE {str(pq.get('ltp')):>8}"
              f" oi={pq.get('oi')!s:>10}")
