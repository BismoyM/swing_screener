"""
fetch_hist.py -- 5-minute bars for the live intraday_v2 universe (the NIFTY 500 list) + NIFTY 50 from
Angel SmartAPI, as ONE consistent snapshot. Angel's history is split/bonus ADJUSTED as of the fetch date
(probe.py: RELIANCE 2022 ~Rs1,150 after its 2024 bonus; no jump at BAJFINANCE's June 2025 split), so it is
never mixed with older caches.

Two segments so the 3 years asked for are complete first:
  A = 2023-10-01 .. 2026-11-03   (3 years + a month of lookback)
  B = 2022-10-01 .. 2023-09-30   (the 4th year)
  V = 2019-10-01 .. 2022-09-30   (the VAULT: never looked at; round-2 strategies are frozen first)
Output: cache_5m/<SYM>__<SEG>.pkl  (naive-IST index, Open/High/Low/Close/Volume); empty frame = no data.

Gentle on the broker account the live paper books share: one request every SPACING s, backoff on Angel's
rate-limit reply, a 5-minute pause if it keeps biting, and a hard stop at --stop-at (before the 08:20
universe build and the market). Resumable: finished symbols are skipped.

  HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 fetch_hist.py --segment A --stop-at 07:50
"""
import argparse
import os
import sys
import time
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, REPO)
import pandas as pd                                            # noqa: E402
import intraday_v2 as v2                                       # noqa: E402
from market_data import _AngelDataProvider as A                # noqa: E402
from angel_instruments import get_symbol_token                 # noqa: E402

SEGMENTS = {"A": (date(2023, 10, 1), date(2026, 11, 3)), "B": (date(2022, 10, 1), date(2023, 9, 30)),
            "V": (date(2019, 10, 1), date(2022, 9, 30))}   # V = the untouched vault for round 2
WINDOW_DAYS = 85                # Angel caps FIVE_MINUTE requests (~90 days worked, 100 did not)
SPACING = 1.2
CACHE = os.path.join(HERE, "cache_5m")
LOG = os.path.join(HERE, "fetch_hist.log")


def log(msg):
    line = f"{datetime.now():%H:%M:%S} {msg}"
    with open(LOG, "a") as f:
        f.write(line + "\n")
    print(line, flush=True)


def windows(start, end):
    out, d = [], start
    while d <= end:
        e = min(d + timedelta(days=WINDOW_DAYS - 1), end)
        out.append((d, e))
        d = e + timedelta(days=1)
    return out


class Throttled(Exception):
    pass


def request(token, frm, to):
    """Rows for one window ([] = Angel has no bars there). Raises Throttled if the limit keeps biting."""
    params = {"exchange": "NSE", "symboltoken": str(token), "interval": "FIVE_MINUTE",
              "fromdate": f"{frm} 09:15", "todate": f"{to} 15:30"}
    for wait in (0, 5, 10, 20, 40, 60):
        if wait:
            time.sleep(wait)
        if not A._connect():
            time.sleep(30)
            continue
        try:
            r = A._smart.getCandleData(params)
        except Exception as exc:             # SmartAPI raises on the plain-text rate-limit body
            if "access rate" not in str(exc).lower() and "exceeding" not in str(exc).lower():
                log(f"  exception {type(exc).__name__}: {str(exc)[:120]}")
            continue
        if r and r.get("status"):
            return r.get("data") or []
        code, msg = (r or {}).get("errorCode"), str((r or {}).get("message"))
        if code in ("AG8001", "AB8050"):     # token expired: clear and log in again
            A._invalidate_token()
            continue
        if "access rate" not in msg.lower():
            log(f"  bad response {code} {msg[:120]}")
    raise Throttled(f"{token} {frm}..{to}")


def fetch_symbol(token, start, end, stop_at):
    frames = []
    for frm, to in windows(start, end):
        if datetime.now() >= stop_at:
            return None                      # time box: leave this symbol for the next run
        for strike in range(3):
            try:
                rows = request(token, frm, to)
                break
            except Throttled:
                log(f"  throttled on {frm}..{to} -- pausing 5 min ({strike + 1}/3)")
                time.sleep(300)
        else:
            raise SystemExit("Angel keeps rate-limiting -- stopping so the penalty can clear")
        if rows:
            frames.append(pd.DataFrame(rows, columns=["datetime", "Open", "High", "Low", "Close", "Volume"]))
        time.sleep(SPACING)
    if not frames:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    df = pd.concat(frames, ignore_index=True)
    idx = pd.to_datetime(df.pop("datetime"), utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    df.index = pd.DatetimeIndex(idx)
    df = df[~df.index.duplicated(keep="last")].sort_index().astype(float)
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--segment", choices=sorted(SEGMENTS), required=True)
    ap.add_argument("--stop-at", default="07:50")
    a = ap.parse_args()
    h, m = map(int, a.stop_at.split(":"))
    stop_at = datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)
    if stop_at <= datetime.now():
        stop_at += timedelta(days=1)
    os.makedirs(CACHE, exist_ok=True)
    start, end = SEGMENTS[a.segment]
    targets = [("__NIFTY__", "99926000")] + [(s, get_symbol_token(s)) for s in v2.nifty500_symbols()]
    todo = [(s, t) for s, t in targets if not os.path.exists(os.path.join(CACHE, f"{s}__{a.segment}.pkl"))]
    log(f"START segment {a.segment} {start}..{end}: {len(todo)}/{len(targets)} to fetch, "
        f"{len(windows(start, end))} windows each, stop at {stop_at:%H:%M}")
    for i, (s, tok) in enumerate(todo, 1):
        if datetime.now() >= stop_at:
            log("time box reached -- resume with the same command")
            return
        if not tok:
            log(f"[{i}/{len(todo)}] {s} NO TOKEN")
            continue
        t0 = time.time()
        df = fetch_symbol(tok, start, end, stop_at)
        if df is None:
            log("time box reached mid-symbol -- resume with the same command")
            return
        df.to_pickle(os.path.join(CACHE, f"{s}__{a.segment}.pkl"))
        span = f"{df.index.min():%Y-%m-%d}..{df.index.max():%Y-%m-%d}" if len(df) else "no data"
        log(f"[{i}/{len(todo)}] {s} {len(df)} bars {span} ({time.time() - t0:.0f}s)")
    log(f"DONE segment {a.segment}")


if __name__ == "__main__":
    main()
