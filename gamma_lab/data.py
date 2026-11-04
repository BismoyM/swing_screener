#!/usr/bin/env python3
"""
gamma_lab/data.py — research dataset access layer.

RESEARCH TIER. Isolated from production. Reads only the parquet produced by
``ingest.py`` and writes symbol-partitioned datasets under
``~/gamma_lab_data/parquet/by_symbol`` plus an underlying OHLC series under
``~/gamma_lab_data/parquet/underlying``.

THE UNDERLYING-PRICE PROBLEM (and how it is solved here)
--------------------------------------------------------
The strategy needs an underlying *chart* (OHLC) to locate support/resistance.
Neither archive gives that directly:

  * UDiFF (2024+) publishes ``UndrlygPric`` -- a single daily value, no OHLC.
  * Legacy (2021-2023) publishes no underlying price at all.

Three candidate reconstructions were measured against the 2024+ published
``UndrlygPric`` (see GAMMA_RESEARCH.md for the full table):

  near-month futures close   median abs err 0.236%   p95 0.839%
  put-call parity on close   median abs err 0.209%   p95 1.283%
  put-call parity on settle  median abs err 0.141%   p95 0.770%

So the close is built as:

    close = UndrlygPric            when published (2024+)
          = PCP-from-settlement    otherwise      (2021-2023)

and the bar *shape* comes from the near-month future, rescaled so its close
matches the anchor above:

    scale            = close / fut_close
    open/high/low    = fut_open/high/low * scale

Rescaling per day means the series has NO roll discontinuity: every bar is
independently anchored to a spot estimate, so the futures basis cancels out of
the level geometry instead of accumulating into a step at each expiry.

Put-call parity is used with the discount factor exp(-r*T), r = 6.5% flat. A
flat rate is an approximation; its effect is second order (T < 0.1yr here, so
a 200bp rate error moves the estimate by <0.06%) and is dominated by the
measured 0.141% reconstruction error above.

NO LOOK-AHEAD: every value for date D is computed only from the bhavcopy of
date D. Nothing in this module reads a later file.
"""
from __future__ import annotations

import argparse
import glob
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

DATA_DIR = os.path.expanduser("~/gamma_lab_data")
PARQ = os.path.join(DATA_DIR, "parquet")
OPT_DIR = os.path.join(PARQ, "options")
FUT_DIR = os.path.join(PARQ, "futures")
SYM_DIR = os.path.join(PARQ, "by_symbol")
UND_DIR = os.path.join(PARQ, "underlying")

RISK_FREE = 0.065          # flat; see module docstring for sensitivity


# ── underlying reconstruction ──────────────────────────────────────────────
def _pcp_spot(opt: pd.DataFrame, d: str) -> pd.Series:
    """Synthetic spot per symbol via put-call parity on settlement prices.

    Restricted to the NEAREST expiry and the 5 nearest-to-ATM strikes; both
    choices were measured to reduce error against published spot (see the
    estimator-tuning table in GAMMA_RESEARCH.md):
        all expiries, 3 strikes   median 0.158%  p95 0.795%
        nearest expiry, 5 strikes median 0.153%  p95 0.580%
    """
    df = opt[(opt["expiry"] > d) & (opt["settle"] > 0)]
    if df.empty:
        return pd.Series(dtype=float)
    out: Dict[str, float] = {}
    dts = pd.Timestamp(d)
    for sym, gs in df.groupby("symbol", sort=False):
        exps = sorted(gs["expiry"].unique())
        if not exps:
            continue
        g = gs[gs["expiry"] == exps[0]]          # nearest expiry only
        ce = g[g["option_type"] == "CE"].set_index("strike")["settle"]
        pe = g[g["option_type"] == "PE"].set_index("strike")["settle"]
        ce = ce[~ce.index.duplicated()]
        pe = pe[~pe.index.duplicated()]
        common = ce.index.intersection(pe.index)
        if len(common) < 3:
            continue
        T = max((pd.Timestamp(exps[0]) - dts).days, 0) / 365.0
        disc = float(np.exp(-RISK_FREE * T))
        atm = (ce[common] - pe[common]).abs().nsmallest(min(5, len(common))).index
        syn = ce[atm] - pe[atm] + pd.Series(atm, index=atm) * disc
        v = float(np.median(syn.values))
        if np.isfinite(v) and v > 0:
            out[sym] = v
    if not out:
        return pd.Series(dtype=float)
    return pd.Series(out)


def build_underlying_day(d: str) -> Optional[pd.DataFrame]:
    """One day of underlying OHLC for every symbol with options that day."""
    op = os.path.join(OPT_DIR, d + ".parquet")
    fp = os.path.join(FUT_DIR, d + ".parquet")
    if not os.path.exists(op):
        return None
    opt = pd.read_parquet(op, columns=["symbol", "expiry", "strike",
                                       "option_type", "settle",
                                       "underlying_price", "instrument"])
    if opt.empty:
        return None

    published = opt.groupby("symbol")["underlying_price"].median()
    published = published[published > 0]
    pcp = _pcp_spot(opt, d)

    close = published.copy()
    missing = [s for s in pcp.index if s not in close.index]
    if missing:
        close = pd.concat([close, pcp[missing]])
    close = close[close > 0]
    if close.empty:
        return None

    src = pd.Series(np.where(close.index.isin(published.index),
                             "published", "pcp"), index=close.index)

    # Bar shape from the near-month future, rescaled to the anchor close.
    o = h = l = pd.Series(np.nan, index=close.index)
    if os.path.exists(fp):
        fut = pd.read_parquet(fp, columns=["symbol", "expiry", "open", "high",
                                           "low", "close", "volume_lots"])
        fut = fut[(fut["expiry"] > d) & (fut["close"] > 0)]
        if not fut.empty:
            fut = fut.sort_values(["symbol", "expiry"]).groupby("symbol").first()
            scale = (close / fut["close"]).replace([np.inf, -np.inf], np.nan)
            o = fut["open"] * scale
            h = fut["high"] * scale
            l = fut["low"] * scale

    inst = opt.groupby("symbol")["instrument"].first()
    out = pd.DataFrame({
        "trade_date": d,
        "symbol": close.index,
        "open": o.reindex(close.index).values,
        "high": h.reindex(close.index).values,
        "low": l.reindex(close.index).values,
        "close": close.values,
        "close_source": src.reindex(close.index).values,
        "is_index": inst.reindex(close.index).eq("OPTIDX").values,
    })
    # Where futures were unusable, degrade to a flat bar rather than invent range.
    for c in ("open", "high", "low"):
        out[c] = out[c].where(out[c] > 0, out["close"])
    out["high"] = out[["high", "close", "open"]].max(axis=1)
    out["low"] = out[["low", "close", "open"]].min(axis=1)
    return out


def _und_worker(d: str):
    try:
        df = build_underlying_day(d)
        if df is None or df.empty:
            return (d, 0)
        os.makedirs(UND_DIR, exist_ok=True)
        df.to_parquet(os.path.join(UND_DIR, d + ".parquet"), index=False)
        return (d, len(df))
    except Exception as exc:
        return (d, "ERR %s: %s" % (type(exc).__name__, exc))


def build_underlying(workers: int = 8, force: bool = False) -> Dict:
    days = sorted(os.path.basename(p)[:-8]
                  for p in glob.glob(os.path.join(OPT_DIR, "*.parquet")))
    if not force:
        done = {os.path.basename(p)[:-8]
                for p in glob.glob(os.path.join(UND_DIR, "*.parquet"))}
        days = [d for d in days if d not in done]
    print("underlying: %d day(s)" % len(days), flush=True)
    stats = {"days": 0, "rows": 0, "errors": []}
    if not days:
        return stats
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_und_worker, d) for d in days]
        for i, fu in enumerate(as_completed(futs), 1):
            d, n = fu.result()
            if isinstance(n, str):
                stats["errors"].append((d, n))
            else:
                stats["days"] += 1
                stats["rows"] += n
            if i % 250 == 0:
                print("  %d/%d" % (i, len(days)), flush=True)
    return stats


# ── symbol partitioning ────────────────────────────────────────────────────
def partition_by_symbol(min_days: int = 200) -> Dict:
    """Rewrite day-partitioned option rows as symbol-partitioned parquet."""
    files = sorted(glob.glob(os.path.join(OPT_DIR, "*.parquet")))
    os.makedirs(SYM_DIR, exist_ok=True)
    print("partitioning %d day-files by symbol" % len(files), flush=True)

    buf: Dict[str, List[pd.DataFrame]] = {}
    counts: Dict[str, int] = {}
    written = 0

    def _flush(sym: str):
        nonlocal written
        parts = buf.pop(sym, None)
        if not parts:
            return
        df = pd.concat(parts, ignore_index=True)
        path = os.path.join(SYM_DIR, "%s.parquet" % sym.replace("/", "_"))
        if os.path.exists(path):
            df = pd.concat([pd.read_parquet(path), df], ignore_index=True)
        df.to_parquet(path, index=False)
        written += 1

    for i, f in enumerate(files, 1):
        df = pd.read_parquet(f)
        for sym, g in df.groupby("symbol", sort=False):
            buf.setdefault(sym, []).append(g)
            counts[sym] = counts.get(sym, 0) + len(g)
        if i % 100 == 0:
            for sym in list(buf):
                _flush(sym)
            print("  %d/%d files" % (i, len(files)), flush=True)
    for sym in list(buf):
        _flush(sym)
    return {"symbols": len(counts), "files": len(files)}


def load_symbol(symbol: str) -> pd.DataFrame:
    p = os.path.join(SYM_DIR, "%s.parquet" % symbol.replace("/", "_"))
    if not os.path.exists(p):
        return pd.DataFrame()
    df = pd.read_parquet(p)
    return df.sort_values(["trade_date", "expiry", "strike", "option_type"])


def load_underlying(symbol: Optional[str] = None) -> pd.DataFrame:
    files = sorted(glob.glob(os.path.join(UND_DIR, "*.parquet")))
    if not files:
        return pd.DataFrame()
    parts = []
    for f in files:
        df = pd.read_parquet(f)
        if symbol is not None:
            df = df[df["symbol"] == symbol]
        if not df.empty:
            parts.append(df)
    if not parts:
        return pd.DataFrame()
    out = pd.concat(parts, ignore_index=True)
    return out.sort_values(["symbol", "trade_date"]).reset_index(drop=True)


def build_underlying_panel() -> str:
    """Collapse per-day underlying files into one panel parquet."""
    df = load_underlying()
    path = os.path.join(PARQ, "underlying_panel.parquet")
    df.to_parquet(path, index=False)
    print("underlying panel: %s rows, %d symbols -> %s"
          % (f"{len(df):,}", df["symbol"].nunique(), path))
    return path


def trading_days() -> List[str]:
    return sorted(os.path.basename(p)[:-8]
                  for p in glob.glob(os.path.join(OPT_DIR, "*.parquet")))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--underlying", action="store_true")
    ap.add_argument("--partition", action="store_true")
    ap.add_argument("--panel", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.underlying:
        st = build_underlying(a.workers, a.force)
        print("DONE underlying days=%d rows=%s errors=%d"
              % (st["days"], f"{st['rows']:,}", len(st["errors"])))
        for d, e in st["errors"][:10]:
            print("  ERR", d, e)
    if a.partition:
        print(partition_by_symbol())
    if a.panel:
        build_underlying_panel()


if __name__ == "__main__":
    main()
