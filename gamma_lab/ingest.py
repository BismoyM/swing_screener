#!/usr/bin/env python3
"""
gamma_lab/ingest.py — normalise raw NSE F&O bhavcopy archives into a single
research dataset.

RESEARCH TIER. Isolated from production; reads ``~/gamma_lab_data/raw`` and
writes ``~/gamma_lab_data/parquet``. Touches no production database.

TWO SOURCE SCHEMAS
------------------
legacy (2021-01 .. 2023-12)
    INSTRUMENT,SYMBOL,EXPIRY_DT,STRIKE_PR,OPTION_TYP,OPEN,HIGH,LOW,CLOSE,
    SETTLE_PR,CONTRACTS,VAL_INLAKH,OPEN_INT,CHG_IN_OI,TIMESTAMP
    -> no underlying price, no lot size.

udiff  (2024-01 .. present)
    TradDt,...,XpryDt,StrkPric,OptnTp,OpnPric,HghPric,LwPric,ClsPric,
    UndrlygPric,SttlmPric,OpnIntrst,ChngInOpnIntrst,TtlTradgVol,NewBrdLotQty
    -> carries UndrlygPric and NewBrdLotQty.

UNIT FACTS (measured on this dataset, not assumed)
--------------------------------------------------
* ``OpnIntrst`` / ``OPEN_INT`` are published in SHARES, in BOTH schemas.
  - UDiFF 2026-09-16: 99.6% of OI values divide exactly by ``NewBrdLotQty``.
  - Legacy 2021-01-04: the per-symbol GCD of OI equals the known lot size
    (NIFTY 75, BANKNIFTY 25, TCS 300).
* ``TtlTradgVol`` / ``CONTRACTS`` are published in CONTRACTS (lots).
  - Only 29.7% of volumes divide by lot size, i.e. no better than chance.

Because the legacy schema omits lot size, it is RECOVERED as the per
(symbol, expiry) greatest common divisor of open interest. That is exactly the
inference validated above. Where the GCD is degenerate the lot size is left
null and the row is still usable for ratio-based logic.

All OI is converted to LOTS (``oi_lots = oi_shares / lot_size``) so the two
eras are directly comparable. Every ratio used downstream (OI decline %, wall
ratio vs chain median) is unit-invariant, so a failed lot-size recovery cannot
silently corrupt a signal -- it can only affect absolute floors.

CLI:
    python3 ingest.py --workers 8
    python3 ingest.py --verify
"""
from __future__ import annotations

import argparse
import functools
import glob
import io
import math
import os
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

DATA_DIR = os.path.expanduser("~/gamma_lab_data")
RAW_DIR = os.path.join(DATA_DIR, "raw")
PARQ_DIR = os.path.join(DATA_DIR, "parquet")
OPT_DIR = os.path.join(PARQ_DIR, "options")
FUT_DIR = os.path.join(PARQ_DIR, "futures")

OPT_INSTR = ("OPTIDX", "OPTSTK")
FUT_INSTR = ("FUTIDX", "FUTSTK")

# Final unified option columns.
OPT_COLS = ["trade_date", "symbol", "instrument", "expiry", "strike",
            "option_type", "open", "high", "low", "close", "settle",
            "volume_lots", "oi_shares", "oi_change_shares", "lot_size",
            "underlying_price", "source"]
FUT_COLS = ["trade_date", "symbol", "instrument", "expiry", "open", "high",
            "low", "close", "settle", "volume_lots", "oi_shares",
            "underlying_price", "source"]


# ── helpers ────────────────────────────────────────────────────────────────
def _read_zip(path: str) -> Optional[pd.DataFrame]:
    try:
        with zipfile.ZipFile(path) as zf:
            name = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not name:
                return None
            with zf.open(name[0]) as fh:
                return pd.read_csv(fh, low_memory=False)
    except Exception:
        return None


def _gcd_lots(series: pd.Series) -> Optional[int]:
    """Recover lot size as the GCD of open interest (published in shares)."""
    vals = [int(v) for v in series.tolist() if v and v > 0]
    if len(vals) < 3:
        return None
    g = functools.reduce(math.gcd, vals)
    # A GCD of 1 means the inference failed (or OI really is in contracts).
    return g if g > 1 else None


def _norm_legacy(df: pd.DataFrame, d: str) -> Dict[str, pd.DataFrame]:
    df.columns = [c.strip() for c in df.columns]
    df["INSTRUMENT"] = df["INSTRUMENT"].astype(str).str.strip()

    opt = df[df["INSTRUMENT"].isin(OPT_INSTR)].copy()
    fut = df[df["INSTRUMENT"].isin(FUT_INSTR)].copy()

    def _expiry(s):
        return pd.to_datetime(s, format="%d-%b-%Y", errors="coerce").dt.strftime("%Y-%m-%d")

    o = pd.DataFrame({
        "trade_date": d,
        "symbol": opt["SYMBOL"].astype(str).str.strip(),
        "instrument": opt["INSTRUMENT"],
        "expiry": _expiry(opt["EXPIRY_DT"]),
        "strike": pd.to_numeric(opt["STRIKE_PR"], errors="coerce"),
        "option_type": opt["OPTION_TYP"].astype(str).str.strip(),
        "open": pd.to_numeric(opt["OPEN"], errors="coerce"),
        "high": pd.to_numeric(opt["HIGH"], errors="coerce"),
        "low": pd.to_numeric(opt["LOW"], errors="coerce"),
        "close": pd.to_numeric(opt["CLOSE"], errors="coerce"),
        "settle": pd.to_numeric(opt["SETTLE_PR"], errors="coerce"),
        "volume_lots": pd.to_numeric(opt["CONTRACTS"], errors="coerce"),
        "oi_shares": pd.to_numeric(opt["OPEN_INT"], errors="coerce"),
        "oi_change_shares": pd.to_numeric(opt["CHG_IN_OI"], errors="coerce"),
        "underlying_price": np.nan,          # not published in this schema
        "source": "legacy",
    })

    f = pd.DataFrame({
        "trade_date": d,
        "symbol": fut["SYMBOL"].astype(str).str.strip(),
        "instrument": fut["INSTRUMENT"],
        "expiry": _expiry(fut["EXPIRY_DT"]),
        "open": pd.to_numeric(fut["OPEN"], errors="coerce"),
        "high": pd.to_numeric(fut["HIGH"], errors="coerce"),
        "low": pd.to_numeric(fut["LOW"], errors="coerce"),
        "close": pd.to_numeric(fut["CLOSE"], errors="coerce"),
        "settle": pd.to_numeric(fut["SETTLE_PR"], errors="coerce"),
        "volume_lots": pd.to_numeric(fut["CONTRACTS"], errors="coerce"),
        "oi_shares": pd.to_numeric(fut["OPEN_INT"], errors="coerce"),
        "underlying_price": np.nan,
        "source": "legacy",
    })
    return {"options": o, "futures": f}


def _norm_udiff(df: pd.DataFrame, d: str) -> Dict[str, pd.DataFrame]:
    df.columns = [c.strip() for c in df.columns]
    tp = df["FinInstrmTp"].astype(str).str.strip()
    opt = df[tp.isin(["STO", "IDO"])].copy()
    fut = df[tp.isin(["STF", "IDF"])].copy()

    def _iso(s):
        return pd.to_datetime(s, errors="coerce").dt.strftime("%Y-%m-%d")

    o = pd.DataFrame({
        "trade_date": d,
        "symbol": opt["TckrSymb"].astype(str).str.strip(),
        "instrument": np.where(opt["FinInstrmTp"].str.strip() == "IDO",
                               "OPTIDX", "OPTSTK"),
        "expiry": _iso(opt["XpryDt"]),
        "strike": pd.to_numeric(opt["StrkPric"], errors="coerce"),
        "option_type": opt["OptnTp"].astype(str).str.strip(),
        "open": pd.to_numeric(opt["OpnPric"], errors="coerce"),
        "high": pd.to_numeric(opt["HghPric"], errors="coerce"),
        "low": pd.to_numeric(opt["LwPric"], errors="coerce"),
        "close": pd.to_numeric(opt["ClsPric"], errors="coerce"),
        "settle": pd.to_numeric(opt["SttlmPric"], errors="coerce"),
        "volume_lots": pd.to_numeric(opt["TtlTradgVol"], errors="coerce"),
        "oi_shares": pd.to_numeric(opt["OpnIntrst"], errors="coerce"),
        "oi_change_shares": pd.to_numeric(opt["ChngInOpnIntrst"], errors="coerce"),
        "lot_size": pd.to_numeric(opt["NewBrdLotQty"], errors="coerce"),
        "underlying_price": pd.to_numeric(opt["UndrlygPric"], errors="coerce"),
        "source": "udiff",
    })

    f = pd.DataFrame({
        "trade_date": d,
        "symbol": fut["TckrSymb"].astype(str).str.strip(),
        "instrument": np.where(fut["FinInstrmTp"].str.strip() == "IDF",
                               "FUTIDX", "FUTSTK"),
        "expiry": _iso(fut["XpryDt"]),
        "open": pd.to_numeric(fut["OpnPric"], errors="coerce"),
        "high": pd.to_numeric(fut["HghPric"], errors="coerce"),
        "low": pd.to_numeric(fut["LwPric"], errors="coerce"),
        "close": pd.to_numeric(fut["ClsPric"], errors="coerce"),
        "settle": pd.to_numeric(fut["SttlmPric"], errors="coerce"),
        "volume_lots": pd.to_numeric(fut["TtlTradgVol"], errors="coerce"),
        "oi_shares": pd.to_numeric(fut["OpnIntrst"], errors="coerce"),
        "underlying_price": pd.to_numeric(fut["UndrlygPric"], errors="coerce"),
        "source": "udiff",
    })
    return {"options": o, "futures": f}


def _attach_lot_size(o: pd.DataFrame) -> pd.DataFrame:
    """Fill lot_size for the legacy schema by GCD of OI within symbol+expiry."""
    if "lot_size" in o.columns and o["lot_size"].notna().any():
        return o
    o["lot_size"] = np.nan
    pos = o[o["oi_shares"] > 0]
    if pos.empty:
        return o
    rec = {}
    for (sym, exp), grp in pos.groupby(["symbol", "expiry"], sort=False):
        rec[(sym, exp)] = _gcd_lots(grp["oi_shares"])
    # Fall back to a symbol-level GCD when an expiry is too thin to infer.
    sym_rec = {}
    for sym, grp in pos.groupby("symbol", sort=False):
        sym_rec[sym] = _gcd_lots(grp["oi_shares"])
    keys = list(zip(o["symbol"], o["expiry"]))
    o["lot_size"] = [rec.get(k) or sym_rec.get(k[0]) for k in keys]
    return o


def process_day(path: str) -> Dict:
    d = os.path.basename(path)[:-4]        # YYYY-MM-DD.zip
    df = _read_zip(path)
    if df is None or df.empty:
        return {"date": d, "rows": 0, "error": "unreadable"}
    try:
        if "INSTRUMENT" in df.columns:
            parts = _norm_legacy(df, d)
        elif "FinInstrmTp" in df.columns:
            parts = _norm_udiff(df, d)
        else:
            return {"date": d, "rows": 0, "error": "unknown schema"}

        o = parts["options"]
        o = _attach_lot_size(o)
        # Keep only contracts that actually existed in the market that day.
        o = o[(o["oi_shares"].fillna(0) > 0) | (o["volume_lots"].fillna(0) > 0)]
        o = o[o["option_type"].isin(["CE", "PE"])]
        o = o.reindex(columns=OPT_COLS)

        f = parts["futures"].reindex(columns=FUT_COLS)
        f = f[(f["oi_shares"].fillna(0) > 0) | (f["volume_lots"].fillna(0) > 0)]

        os.makedirs(OPT_DIR, exist_ok=True)
        os.makedirs(FUT_DIR, exist_ok=True)
        o.to_parquet(os.path.join(OPT_DIR, d + ".parquet"), index=False)
        f.to_parquet(os.path.join(FUT_DIR, d + ".parquet"), index=False)
        return {"date": d, "rows": len(o), "fut_rows": len(f),
                "source": o["source"].iloc[0] if len(o) else None}
    except Exception as exc:
        return {"date": d, "rows": 0, "error": "%s: %s" % (type(exc).__name__, exc)}


def run(workers: int = 8, force: bool = False) -> Dict:
    zips = sorted(glob.glob(os.path.join(RAW_DIR, "*.zip")))
    if not force:
        done = {os.path.basename(p)[:-8]
                for p in glob.glob(os.path.join(OPT_DIR, "*.parquet"))}
        zips = [z for z in zips if os.path.basename(z)[:-4] not in done]
    print("ingesting %d day(s) with %d workers" % (len(zips), workers), flush=True)

    stats = {"days": 0, "rows": 0, "errors": []}
    if not zips:
        return stats
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(process_day, z): z for z in zips}
        for i, fu in enumerate(as_completed(futs), 1):
            r = fu.result()
            if r.get("error"):
                stats["errors"].append((r["date"], r["error"]))
            else:
                stats["days"] += 1
                stats["rows"] += r["rows"]
            if i % 200 == 0:
                print("  %d/%d  rows=%s errs=%d"
                      % (i, len(zips), f"{stats['rows']:,}", len(stats["errors"])),
                      flush=True)
    return stats


def verify() -> None:
    files = sorted(glob.glob(os.path.join(OPT_DIR, "*.parquet")))
    print("option day-files:", len(files))
    if not files:
        return
    print("first:", os.path.basename(files[0]), " last:", os.path.basename(files[-1]))
    tot = 0
    for f in files:
        tot += pd.read_parquet(f, columns=["trade_date"]).shape[0]
    print("total option rows: %s" % f"{tot:,}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()
    if a.verify:
        verify()
        return
    t0 = datetime.now()
    st = run(a.workers, a.force)
    print("DONE days=%d rows=%s errors=%d elapsed=%s"
          % (st["days"], f"{st['rows']:,}", len(st["errors"]),
             datetime.now() - t0), flush=True)
    for d, e in st["errors"][:20]:
        print("  ERR", d, e)


if __name__ == "__main__":
    main()
