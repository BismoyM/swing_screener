#!/usr/bin/env python3
"""
gamma_lab/fetch_raw.py — dual-format NSE F&O bhavcopy downloader.

RESEARCH TIER. Completely isolated from production. Downloads raw archives to
``~/gamma_lab_data/raw`` and never writes anywhere else.

Two archive formats exist and both are needed for a 2021-2026 span:

    LEGACY  (verified working 2021-01-04 .. 2023-12-xx)
        https://nsearchives.nseindia.com/content/historical/DERIVATIVES/
            {YYYY}/{MON}/fo{DDMONYYYY}bhav.csv.zip
        columns: INSTRUMENT,SYMBOL,EXPIRY_DT,STRIKE_PR,OPTION_TYP,OPEN,HIGH,
                 LOW,CLOSE,SETTLE_PR,CONTRACTS,VAL_INLAKH,OPEN_INT,CHG_IN_OI,
                 TIMESTAMP
        NOTE: carries NO underlying price and NO lot size.

    UDiFF   (verified working 2024-01-01 onward)
        https://nsearchives.nseindia.com/content/fo/
            BhavCopy_NSE_FO_0_0_0_{YYYYMMDD}_F_0000.csv.zip
        columns include UndrlygPric and NewBrdLotQty.

A day that legitimately has no trading (weekend/holiday) is recorded with a
``.no_data`` marker so re-runs do not re-request it.

CLI:
    python3 fetch_raw.py --start 2021-01-01 --end 2026-09-18
    python3 fetch_raw.py --status
"""
from __future__ import annotations

import argparse
import os
import random
import sys
import time
from datetime import date, datetime, timedelta
from typing import Optional, Tuple

import requests

RAW_DIR = os.path.expanduser("~/gamma_lab_data/raw")

LEGACY_URL = (
    "https://nsearchives.nseindia.com/content/historical/DERIVATIVES/"
    "{yyyy}/{mon}/fo{ddmonyyyy}bhav.csv.zip"
)
UDIFF_URL = (
    "https://nsearchives.nseindia.com/content/fo/"
    "BhavCopy_NSE_FO_0_0_0_{yyyymmdd}_F_0000.csv.zip"
)

# Empirically probed 2026-09-18 from this host: 2023-* returns 404 on the UDiFF
# path while 2024-01-02 returns 200, and the legacy path serves 2021..2023.
UDIFF_FIRST = date(2024, 1, 1)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
}

_MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
        "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


def urls_for(d: date) -> Tuple[str, str]:
    """Return (kind, url) for a given trade date."""
    if d >= UDIFF_FIRST:
        return "udiff", UDIFF_URL.format(yyyymmdd=d.strftime("%Y%m%d"))
    mon = _MON[d.month - 1]
    return "legacy", LEGACY_URL.format(
        yyyy=d.year, mon=mon,
        ddmonyyyy="%02d%s%d" % (d.day, mon, d.year),
    )


def paths_for(d: date) -> Tuple[str, str]:
    stem = os.path.join(RAW_DIR, d.isoformat())
    return stem + ".zip", stem + ".no_data"


def have(d: date) -> bool:
    z, n = paths_for(d)
    return os.path.exists(z) or os.path.exists(n)


def fetch_day(d: date, session: requests.Session,
              retries: int = 3) -> str:
    """Download one day. Returns 'cached' | 'ok' | 'no_data' | 'error'."""
    if have(d):
        return "cached"
    if d.weekday() >= 5:                       # Sat/Sun never trade
        open(paths_for(d)[1], "w").close()
        return "no_data"

    kind, url = urls_for(d)
    zpath, npath = paths_for(d)

    for attempt in range(retries):
        try:
            r = session.get(url, headers=HEADERS, timeout=45)
            if r.status_code == 200 and r.content[:2] == b"PK":
                tmp = zpath + ".part"
                with open(tmp, "wb") as fh:
                    fh.write(r.content)
                os.replace(tmp, zpath)
                return "ok"
            if r.status_code == 404:
                # Genuine holiday, or a date the archive does not carry.
                open(npath, "w").close()
                return "no_data"
            # 403/5xx -> back off and retry
            time.sleep(2.0 * (attempt + 1) + random.random())
        except Exception:
            time.sleep(2.0 * (attempt + 1) + random.random())
    return "error"


def run(start: date, end: date, pause: float = 0.35) -> dict:
    os.makedirs(RAW_DIR, exist_ok=True)
    stats = {"ok": 0, "cached": 0, "no_data": 0, "error": 0}
    errors = []
    session = requests.Session()
    d = start
    total = (end - start).days + 1
    done = 0
    while d <= end:
        res = fetch_day(d, session)
        stats[res] += 1
        if res == "error":
            errors.append(d.isoformat())
        if res == "ok":
            time.sleep(pause)
        done += 1
        if done % 50 == 0:
            print("  %s  %d/%d  ok=%d cached=%d no_data=%d err=%d"
                  % (d.isoformat(), done, total, stats["ok"], stats["cached"],
                     stats["no_data"], stats["error"]), flush=True)
        d += timedelta(days=1)
    stats["errors"] = errors
    return stats


def status() -> dict:
    if not os.path.isdir(RAW_DIR):
        return {"zips": 0, "no_data": 0}
    files = os.listdir(RAW_DIR)
    zips = sorted(f[:-4] for f in files if f.endswith(".zip"))
    return {
        "zips": len(zips),
        "no_data": sum(1 for f in files if f.endswith(".no_data")),
        "first": zips[0] if zips else None,
        "last": zips[-1] if zips else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2021-01-01")
    ap.add_argument("--end", default=date.today().isoformat())
    ap.add_argument("--pause", type=float, default=0.35)
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()

    if a.status:
        print(status())
        return

    s = datetime.strptime(a.start, "%Y-%m-%d").date()
    e = datetime.strptime(a.end, "%Y-%m-%d").date()
    print("Fetching NSE F&O bhavcopy %s .. %s -> %s" % (s, e, RAW_DIR), flush=True)
    st = run(s, e, a.pause)
    print("DONE:", {k: v for k, v in st.items() if k != "errors"}, flush=True)
    if st["errors"]:
        print("ERRORS (%d): %s" % (len(st["errors"]), st["errors"][:25]), flush=True)


if __name__ == "__main__":
    main()
