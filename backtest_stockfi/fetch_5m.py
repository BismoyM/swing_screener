"""
fetch_5m.py — Pull ~6 months of 5-minute OHLCV for the NIFTY 500 (+ NIFTY 50 spot)
from Angel One SmartAPI, chunked to respect the per-request cap and rate-limited
to avoid starving the live intraday session that shares this broker account.

Resumable: already-cached symbols are skipped. Output: one pickle per instrument
in ./cache_5m/<NAME>.pkl  (DataFrame[Open,High,Low,Close,Volume], UTC index).

Usage:
    HOME=/root/Bismoy_new/bismoy python3 fetch_5m.py [LIMIT]
    LIMIT (optional) = fetch only the first N instruments (smoke test).
"""
import os, sys, time, json, datetime

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)                      # swing_screener/
sys.path.insert(0, _ROOT)

import pandas as pd
from market_data import _AngelDataProvider as A
from angel_instruments import get_symbol_token

CACHE_DIR = os.path.join(_HERE, "cache_5m")
os.makedirs(CACHE_DIR, exist_ok=True)
LOG = os.path.join(_HERE, "fetch_progress.log")

# Three ~61-day windows — each safely under Angel's FIVE_MINUTE per-request cap
# (days=90 worked, days=100 returned empty in probing).
CHUNKS = [
    ("2026-03-18 09:15", "2026-05-19 15:30"),
    ("2026-05-19 09:15", "2026-07-19 15:30"),
    ("2026-07-19 09:15", "2026-09-18 15:30"),
]
INTERVAL = "FIVE_MINUTE"
SPACING  = 1.5     # seconds between requests (leaves headroom for live scans)


def log(msg):
    line = f"{datetime.datetime.now().strftime('%H:%M:%S')} {msg}"
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass
    print(line, flush=True)


def fetch_one(token, exch="NSE"):
    frames = []
    for frm, to in CHUNKS:
        params = {"exchange": exch, "symboltoken": str(token),
                  "interval": INTERVAL, "fromdate": frm, "todate": to}
        rows = None
        for attempt in range(5):
            try:
                r = A._smart.getCandleData(params)
                if r and r.get("status") and r.get("data") is not None:
                    rows = r["data"]
                    break
                time.sleep(1.0 + attempt)          # empty/bad → gentle retry
            except Exception as e:
                m = str(e).lower()
                if "access rate" in m or "exceeding" in m:
                    time.sleep(2 ** (attempt + 1))  # exponential backoff on rate cap
                else:
                    time.sleep(1.0 + attempt)
        if rows:
            frames.append(pd.DataFrame(
                rows, columns=["datetime", "Open", "High", "Low", "Close", "Volume"]))
        time.sleep(SPACING)
    if not frames:
        return None
    df = pd.concat(frames, ignore_index=True)
    df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
    df = df.drop_duplicates(subset="datetime").set_index("datetime").sort_index()
    for c in ["Open", "High", "Low", "Close", "Volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["Close", "Open"])
    return df if not df.empty else None


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else None
    if not A._connect():
        log("FATAL: Angel session not available")
        sys.exit(1)

    cons = json.load(open(os.path.join(_ROOT, "nifty_constituents_cache.json")))
    syms = cons["nifty500"]
    targets = [("__NIFTY50__", "99926000")] + [(s, get_symbol_token(s)) for s in syms]
    if limit:
        targets = targets[:limit]

    total = len(targets)
    ok = skipped = 0
    fail = []
    log(f"START fetch {total} instruments x {len(CHUNKS)} chunks (spacing {SPACING}s)")
    for i, (name, tok) in enumerate(targets, 1):
        path = os.path.join(CACHE_DIR, f"{name}.pkl")
        if os.path.exists(path):
            skipped += 1
            continue
        if not tok:
            fail.append(name)
            log(f"[{i}/{total}] {name} NO TOKEN")
            continue
        df = fetch_one(tok)
        if df is not None and len(df) > 50:
            df.to_pickle(path)
            ok += 1
            log(f"[{i}/{total}] {name} OK rows={len(df)} "
                f"{df.index.min().date()}..{df.index.max().date()}")
        else:
            fail.append(name)
            log(f"[{i}/{total}] {name} EMPTY")
    log(f"DONE ok={ok} skipped={skipped} fail={len(fail)} failed={fail[:50]}")


if __name__ == "__main__":
    main()
