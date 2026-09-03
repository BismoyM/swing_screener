"""
options_history.py — Historical NSE F&O bhavcopy option data.

DATA TIER. Downloads NSE F&O UDiFF bhavcopy archives, stores compressed
CSV caches outside the repo (~/nse_fo_bhavcopy), and indexes option rows in
SQLite for backtests. It owns no trading logic and imports nothing from the
analysis/decision/presentation tiers.

Important OI unit invariant:
    NSE bhavcopy ``OpnIntrst`` is stored exactly as published, in CONTRACTS
    (lots), not units/shares. The SQLite/DataFrame column is deliberately named
    ``oi_lots``. Live Angel OI is reported in units/shares; multiply bhavcopy
    ``oi_lots`` by ``lot_size`` (``NewBrdLotQty``) before comparing them.

Public API
    fetch_day(d) -> Optional[str]
    download_range(start, end, force=False) -> dict
    load_day(d) -> pandas.DataFrame
    index_day(d) -> dict
    build_index(start=None, end=None) -> dict
    get_chain(symbol, trade_date, expiry=None) -> pandas.DataFrame
    get_contract_series(symbol, expiry, strike, option_type, start, end) -> pandas.DataFrame
    available_dates(symbol=None) -> List[date]
    get_underlying_series(symbol, start, end) -> pandas.DataFrame
    expiries_for(symbol, trade_date) -> List[str]
"""
from __future__ import annotations

import argparse
import gzip
import io
import logging
import math
import os
import random
import sqlite3
import time
import zipfile
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd
import requests

logger = logging.getLogger(__name__)

CACHE_DIR = os.path.expanduser("~/nse_fo_bhavcopy")
DB_PATH = os.path.join(CACHE_DIR, "fo_history.db")

NSE_BHAVCOPY_URL = (
    "https://nsearchives.nseindia.com/content/fo/"
    "BhavCopy_NSE_FO_0_0_0_{yyyymmdd}_F_0000.csv.zip"
)
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)
HEADERS = {"User-Agent": USER_AGENT, "Accept": "*/*"}

OPTION_TYPES = ("CE", "PE")
OPTION_INSTRUMENTS = ("STO", "IDO")
EXPECTED_COLUMNS = [
    "TradDt", "BizDt", "Sgmt", "Src", "FinInstrmTp", "FinInstrmId", "ISIN",
    "TckrSymb", "SctySrs", "XpryDt", "FininstrmActlXpryDt", "StrkPric",
    "OptnTp", "FinInstrmNm", "OpnPric", "HghPric", "LwPric", "ClsPric",
    "LastPric", "PrvsClsgPric", "UndrlygPric", "SttlmPric", "OpnIntrst",
    "ChngInOpnIntrst", "TtlTradgVol", "TtlTrfVal", "TtlNbOfTxsExctd", "SsnId",
    "NewBrdLotQty", "Rmks", "Rsvd1", "Rsvd2", "Rsvd3", "Rsvd4",
]
NUMERIC_COLUMNS = [
    "StrkPric", "OpnPric", "HghPric", "LwPric", "ClsPric", "LastPric",
    "PrvsClsgPric", "UndrlygPric", "SttlmPric", "OpnIntrst", "ChngInOpnIntrst",
    "TtlTradgVol", "TtlTrfVal", "TtlNbOfTxsExctd", "NewBrdLotQty",
]

_MIN_DOWNLOAD_GAP = 1.7
_RETRY_ATTEMPTS = 3
_DB_INITIALIZED = False
_LAST_DOWNLOAD_AT = [0.0]


class NSEBlockedError(RuntimeError):
    """Raised when NSE explicitly blocks the request (usually HTTP 403)."""


# ── paths/cache ────────────────────────────────────────────────────────────

def _ensure_cache_dir() -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)


def _coerce_date(value) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str):
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    raise TypeError("expected date, datetime or YYYY-MM-DD string")


def _cache_path(d: date) -> str:
    return os.path.join(CACHE_DIR, "fo_bhavcopy_%s.csv.gz" % d.isoformat())


def _empty_marker_path(d: date) -> str:
    return os.path.join(CACHE_DIR, "fo_bhavcopy_%s.no_data" % d.isoformat())


def _has_empty_marker(d: date) -> bool:
    return os.path.exists(_empty_marker_path(d))


def _mark_no_data(d: date, reason: str) -> None:
    _ensure_cache_dir()
    with open(_empty_marker_path(d), "w") as fh:
        fh.write("%s\n%s\n" % (d.isoformat(), reason))


def _is_weekend(d: date) -> bool:
    return d.weekday() >= 5


def _iter_dates(start: date, end: date) -> Iterable[date]:
    cur = start
    while cur <= end:
        yield cur
        cur += timedelta(days=1)


def _cached_dates() -> List[date]:
    _ensure_cache_dir()
    out = []
    for name in os.listdir(CACHE_DIR):
        if not name.startswith("fo_bhavcopy_") or not name.endswith(".csv.gz"):
            continue
        raw = name[len("fo_bhavcopy_"):-len(".csv.gz")]
        try:
            out.append(_coerce_date(raw))
        except (TypeError, ValueError):
            continue
    return sorted(out)


# ── download ───────────────────────────────────────────────────────────────

def _throttle() -> None:
    elapsed = time.time() - _LAST_DOWNLOAD_AT[0]
    wait = _MIN_DOWNLOAD_GAP + random.uniform(0.0, 0.8) - elapsed
    if wait > 0:
        time.sleep(wait)


def _looks_like_zip(resp: requests.Response) -> bool:
    content = resp.content or b""
    ctype = (resp.headers.get("content-type") or "").lower()
    if not content.startswith(b"PK"):
        return False
    if len(content) < 200:
        return False
    if "html" in ctype:
        return False
    return True


def _extract_csv_from_zip(raw: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not csv_names:
            raise ValueError("NSE archive contains no CSV")
        return zf.read(csv_names[0])


def fetch_day(d: date) -> Optional[str]:
    """
    Download and cache one NSE F&O bhavcopy day. Returns cached .csv.gz path.

    Weekends/holidays/missing archives are recorded as no-data markers and
    return None. HTTP 403/block pages raise NSEBlockedError so callers can stop
    instead of hammering NSE.
    """
    d = _coerce_date(d)
    _ensure_cache_dir()
    path = _cache_path(d)
    if os.path.exists(path):
        return path
    if _is_weekend(d):
        _mark_no_data(d, "weekend")
        return None
    if _has_empty_marker(d):
        return None

    url = NSE_BHAVCOPY_URL.format(yyyymmdd=d.strftime("%Y%m%d"))
    last_error = None
    for attempt in range(_RETRY_ATTEMPTS):
        _throttle()
        try:
            resp = requests.get(url, headers=HEADERS, timeout=60)
            _LAST_DOWNLOAD_AT[0] = time.time()
        except requests.RequestException as exc:
            last_error = exc
            logger.warning("NSE bhavcopy request failed for %s: %s", d, exc)
            time.sleep((attempt + 1) * 2.0)
            continue

        if resp.status_code == 403:
            raise NSEBlockedError("NSE blocked bhavcopy request for %s (HTTP 403)" % d)
        if resp.status_code == 404:
            _mark_no_data(d, "HTTP 404/no archive")
            return None
        if resp.status_code >= 500:
            last_error = RuntimeError("HTTP %s" % resp.status_code)
            time.sleep((attempt + 1) * 3.0)
            continue
        if resp.status_code != 200:
            last_error = RuntimeError("HTTP %s" % resp.status_code)
            time.sleep((attempt + 1) * 2.0)
            continue
        if not _looks_like_zip(resp):
            body = (resp.content or b"")[:80].decode("utf-8", errors="ignore")
            if "html" in (resp.headers.get("content-type") or "").lower() or "<html" in body.lower():
                _mark_no_data(d, "non-zip/HTML response")
                return None
            last_error = RuntimeError("response was not a valid zip archive")
            time.sleep((attempt + 1) * 2.0)
            continue

        try:
            csv_bytes = _extract_csv_from_zip(resp.content)
        except (zipfile.BadZipFile, ValueError) as exc:
            last_error = exc
            time.sleep((attempt + 1) * 2.0)
            continue
        with gzip.open(path, "wb") as fh:
            fh.write(csv_bytes)
        logger.info("Cached NSE F&O bhavcopy %s -> %s", d, path)
        return path

    logger.error("Failed to fetch NSE F&O bhavcopy %s: %s", d, last_error)
    return None


def download_range(start: date, end: date, force: bool = False) -> Dict:
    """Download a date range, resumably. Already cached/no-data days are skipped."""
    start = _coerce_date(start)
    end = _coerce_date(end)
    stats = {"fetched": 0, "cached": 0, "weekend": 0, "no_data": 0, "failed": 0, "blocked": False}
    for d in _iter_dates(start, end):
        path = _cache_path(d)
        marker = _empty_marker_path(d)
        if _is_weekend(d):
            stats["weekend"] += 1
            if not os.path.exists(marker):
                _mark_no_data(d, "weekend")
            continue
        if not force and os.path.exists(path):
            stats["cached"] += 1
            continue
        if not force and os.path.exists(marker):
            stats["no_data"] += 1
            continue
        if force:
            for p in (path, marker):
                if os.path.exists(p):
                    os.remove(p)
        try:
            got = fetch_day(d)
        except NSEBlockedError as exc:
            logger.error(str(exc))
            stats["blocked"] = True
            break
        if got:
            stats["fetched"] += 1
        elif _has_empty_marker(d):
            stats["no_data"] += 1
        else:
            stats["failed"] += 1
    return stats


# ── parsing ────────────────────────────────────────────────────────────────

def _read_cached_csv(path: str) -> pd.DataFrame:
    return pd.read_csv(path, compression="gzip", dtype=str, keep_default_na=False)


def _normalise_options_df(raw: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in EXPECTED_COLUMNS if c not in raw.columns]
    if missing:
        raise ValueError("Bhavcopy schema missing columns: %s" % ", ".join(missing))
    df = raw.copy()
    for c in NUMERIC_COLUMNS:
        df[c] = pd.to_numeric(df[c].replace("", pd.NA), errors="coerce")
    for c in ("TradDt", "BizDt", "XpryDt", "FininstrmActlXpryDt"):
        df[c] = df[c].replace("", pd.NA)

    df["FinInstrmTp"] = df["FinInstrmTp"].astype(str).str.upper().str.strip()
    df["OptnTp"] = df["OptnTp"].astype(str).str.upper().str.strip()
    df["TckrSymb"] = df["TckrSymb"].astype(str).str.upper().str.strip()
    df = df[df["FinInstrmTp"].isin(OPTION_INSTRUMENTS)]
    df = df[df["OptnTp"].isin(OPTION_TYPES)]
    df = df[df["StrkPric"].notna()]

    out = pd.DataFrame({
        "trade_date": df["TradDt"],
        "business_date": df["BizDt"],
        "symbol": df["TckrSymb"],
        "expiry": df["XpryDt"],
        "actual_expiry": df["FininstrmActlXpryDt"],
        "strike": df["StrkPric"],
        "option_type": df["OptnTp"],
        "open": df["OpnPric"],
        "high": df["HghPric"],
        "low": df["LwPric"],
        "close": df["ClsPric"],
        "last": df["LastPric"],
        "previous_close": df["PrvsClsgPric"],
        "underlying_price": df["UndrlygPric"],
        "settlement": df["SttlmPric"],
        "oi_lots": df["OpnIntrst"],
        "oi_change_lots": df["ChngInOpnIntrst"],
        "volume": df["TtlTradgVol"],
        "turnover": df["TtlTrfVal"],
        "trades": df["TtlNbOfTxsExctd"],
        "lot_size": df["NewBrdLotQty"],
        "instrument_id": df["FinInstrmId"],
        "instrument_name": df["FinInstrmNm"],
        "instrument_type": df["FinInstrmTp"],
    })
    return out.reset_index(drop=True)


def load_day(d: date) -> pd.DataFrame:
    """Load cached option rows for one day; futures are excluded."""
    d = _coerce_date(d)
    path = _cache_path(d)
    if not os.path.exists(path):
        return pd.DataFrame(columns=[
            "trade_date", "business_date", "symbol", "expiry", "actual_expiry", "strike",
            "option_type", "open", "high", "low", "close", "last", "previous_close",
            "underlying_price", "settlement", "oi_lots", "oi_change_lots", "volume",
            "turnover", "trades", "lot_size", "instrument_id", "instrument_name",
            "instrument_type",
        ])
    return _normalise_options_df(_read_cached_csv(path))


# ── db ─────────────────────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db() -> None:
    _ensure_cache_dir()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS fo_options (
                trade_date       TEXT NOT NULL,
                business_date    TEXT,
                symbol           TEXT NOT NULL,
                expiry           TEXT NOT NULL,
                actual_expiry    TEXT,
                strike           REAL NOT NULL,
                option_type      TEXT NOT NULL,
                open             REAL,
                high             REAL,
                low              REAL,
                close            REAL,
                last             REAL,
                previous_close   REAL,
                underlying_price REAL,
                settlement       REAL,
                oi_lots          REAL,
                oi_change_lots   REAL,
                volume           REAL,
                turnover         REAL,
                trades           REAL,
                lot_size         REAL,
                instrument_id    TEXT,
                instrument_name  TEXT,
                instrument_type  TEXT,
                PRIMARY KEY (trade_date, symbol, expiry, strike, option_type)
            )
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_fo_symbol_trade ON fo_options(symbol, trade_date)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_fo_symbol_expiry_trade ON fo_options(symbol, expiry, trade_date)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_fo_trade_date ON fo_options(trade_date)")
        conn.commit()
    finally:
        conn.close()


def ensure_db() -> None:
    global _DB_INITIALIZED
    if not _DB_INITIALIZED:
        _init_db()
        _DB_INITIALIZED = True


def _none_if_missing(value):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def index_day(d: date) -> Dict:
    """Parse and INSERT OR REPLACE one cached day into SQLite."""
    ensure_db()
    df = load_day(d)
    if df.empty:
        return {"date": _coerce_date(d).isoformat(), "rows": 0, "indexed": False}
    cols = list(df.columns)
    placeholders = ",".join(["?"] * len(cols))
    sql = "INSERT OR REPLACE INTO fo_options (%s) VALUES (%s)" % (",".join(cols), placeholders)
    rows = []
    for rec in df.to_dict("records"):
        rows.append(tuple(_none_if_missing(rec.get(c)) for c in cols))
    conn = _connect()
    try:
        conn.executemany(sql, rows)
        conn.commit()
    finally:
        conn.close()
    return {"date": _coerce_date(d).isoformat(), "rows": len(rows), "indexed": True}


def build_index(start: Optional[date] = None, end: Optional[date] = None) -> Dict:
    """Index cached CSVs one day at a time. Re-running is idempotent."""
    dates = _cached_dates()
    if start is not None:
        s = _coerce_date(start)
        dates = [d for d in dates if d >= s]
    if end is not None:
        e = _coerce_date(end)
        dates = [d for d in dates if d <= e]
    stats = {"days": 0, "rows": 0, "failed": 0}
    for d in dates:
        try:
            res = index_day(d)
            if res.get("indexed"):
                stats["days"] += 1
                stats["rows"] += int(res.get("rows") or 0)
        except Exception as exc:  # keep bulk indexing resumable
            logger.exception("Failed to index %s: %s", d, exc)
            stats["failed"] += 1
    return stats


def _df_from_rows(rows: Sequence[sqlite3.Row]) -> pd.DataFrame:
    return pd.DataFrame([dict(r) for r in rows])


def get_chain(symbol: str, trade_date: date, expiry: Optional[str] = None) -> pd.DataFrame:
    """Historical option chain for symbol as published on trade_date."""
    ensure_db()
    symbol = (symbol or "").upper().strip()
    d = _coerce_date(trade_date).isoformat()
    conn = _connect()
    try:
        params = [symbol, d]
        where = "symbol = ? AND trade_date = ?"
        if expiry:
            where += " AND expiry = ?"
            params.append(str(expiry)[:10])
        rows = conn.execute(
            "SELECT strike, option_type, close, settlement, oi_lots, volume, "
            "underlying_price, lot_size, expiry, trade_date, symbol "
            "FROM fo_options WHERE " + where + " ORDER BY expiry, strike, option_type",
            tuple(params),
        ).fetchall()
        return _df_from_rows(rows)
    finally:
        conn.close()


def get_contract_series(symbol: str, expiry: str, strike: float, option_type: str,
                        start: date, end: date) -> pd.DataFrame:
    """Daily premium/OI history for one exact option contract."""
    ensure_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT trade_date, symbol, expiry, strike, option_type, open, high, low, "
            "close, settlement, last, oi_lots, oi_change_lots, volume, turnover, "
            "underlying_price, lot_size FROM fo_options "
            "WHERE symbol = ? AND expiry = ? AND strike = ? AND option_type = ? "
            "AND trade_date BETWEEN ? AND ? ORDER BY trade_date",
            (
                (symbol or "").upper().strip(), str(expiry)[:10], float(strike),
                (option_type or "").upper().strip(), _coerce_date(start).isoformat(),
                _coerce_date(end).isoformat(),
            ),
        ).fetchall()
        return _df_from_rows(rows)
    finally:
        conn.close()


def available_dates(symbol: Optional[str] = None) -> List[date]:
    ensure_db()
    conn = _connect()
    try:
        if symbol:
            rows = conn.execute(
                "SELECT DISTINCT trade_date FROM fo_options WHERE symbol = ? ORDER BY trade_date",
                ((symbol or "").upper().strip(),),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT DISTINCT trade_date FROM fo_options ORDER BY trade_date"
            ).fetchall()
        return [_coerce_date(r["trade_date"]) for r in rows]
    finally:
        conn.close()


def get_underlying_series(symbol: str, start: date, end: date) -> pd.DataFrame:
    ensure_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT trade_date, AVG(underlying_price) AS underlying_price "
            "FROM fo_options WHERE symbol = ? AND trade_date BETWEEN ? AND ? "
            "AND underlying_price IS NOT NULL GROUP BY trade_date ORDER BY trade_date",
            ((symbol or "").upper().strip(), _coerce_date(start).isoformat(), _coerce_date(end).isoformat()),
        ).fetchall()
        return _df_from_rows(rows)
    finally:
        conn.close()


def expiries_for(symbol: str, trade_date: date) -> List[str]:
    ensure_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT DISTINCT expiry FROM fo_options WHERE symbol = ? AND trade_date = ? ORDER BY expiry",
            ((symbol or "").upper().strip(), _coerce_date(trade_date).isoformat()),
        ).fetchall()
        return [str(r["expiry"]) for r in rows]
    finally:
        conn.close()


# ── status/cli ─────────────────────────────────────────────────────────────

def _disk_usage(path: str) -> int:
    if not os.path.exists(path):
        return 0
    if os.path.isfile(path):
        return os.path.getsize(path)
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            total += os.path.getsize(os.path.join(root, name))
    return total


def _fmt_bytes(n: int) -> str:
    units = ["B", "KB", "MB", "GB"]
    val = float(n)
    for unit in units:
        if val < 1024.0 or unit == units[-1]:
            return "%.1f %s" % (val, unit)
        val /= 1024.0
    return "%d B" % n


def status() -> Dict:
    _ensure_cache_dir()
    cached = _cached_dates()
    no_data = [n for n in os.listdir(CACHE_DIR) if n.endswith(".no_data")]
    db_rows = 0
    db_min = None
    db_max = None
    if os.path.exists(DB_PATH):
        ensure_db()
        conn = _connect()
        try:
            row = conn.execute("SELECT COUNT(*) AS n, MIN(trade_date) AS mn, MAX(trade_date) AS mx FROM fo_options").fetchone()
            db_rows = int(row["n"] or 0)
            db_min = row["mn"]
            db_max = row["mx"]
        finally:
            conn.close()
    return {
        "cache_dir": CACHE_DIR,
        "cached_days": len(cached),
        "first_cached": cached[0].isoformat() if cached else None,
        "last_cached": cached[-1].isoformat() if cached else None,
        "no_data_markers": len(no_data),
        "db_path": DB_PATH,
        "db_rows": db_rows,
        "db_first_date": db_min,
        "db_last_date": db_max,
        "disk_bytes": _disk_usage(CACHE_DIR),
        "disk_usage": _fmt_bytes(_disk_usage(CACHE_DIR)),
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="NSE F&O bhavcopy historical options cache")
    parser.add_argument("--download", action="store_true", help="download archives")
    parser.add_argument("--index", action="store_true", help="index cached archives into SQLite")
    parser.add_argument("--status", action="store_true", help="print cache/DB status")
    parser.add_argument("--days", type=int, default=0, help="calendar days back through today")
    parser.add_argument("--start", help="start date YYYY-MM-DD")
    parser.add_argument("--end", help="end date YYYY-MM-DD (default today)")
    parser.add_argument("--force", action="store_true", help="re-download days even if cached/marked")
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = _parse_args()
    today = date.today()
    end = _coerce_date(args.end) if args.end else today
    if args.start:
        start = _coerce_date(args.start)
    elif args.days:
        start = end - timedelta(days=max(args.days - 1, 0))
    else:
        start = end

    if args.download:
        stats = download_range(start, end, force=args.force)
        print("download", stats)
    if args.index:
        stats = build_index(start if (args.download or args.start or args.days) else None, end if (args.download or args.start or args.days) else None)
        print("index", stats)
    if args.status or not (args.download or args.index):
        info = status()
        for k in sorted(info.keys()):
            print("%s: %s" % (k, info[k]))


if __name__ == "__main__":
    main()
