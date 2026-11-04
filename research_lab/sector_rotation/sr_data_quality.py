"""
data_quality.py -- cross-check the gamma_lab underlying panel closes against the
near-month stock-futures close (an independent, exchange-traded print) and
build a CLEAN close panel for return computation.

Findings that motivated this (see sector_rotation_backtest.py):
  * panel closes before 2024 are derived ('pcp'), and on the day BEFORE a
    corporate-action ex-date they are often garbage (RELIANCE 2023-07-19 panel
    2196.87 vs future 2840.8; IOC 2022-06-29 95.98 vs 109.7; PEL 2022-08-29).
  * normal basis (future/spot - 1) is ~ -0.5% .. +0.8% (p1..p99).

  * from 2024 the panel close is the exchange-published underlying price and
    matches the independent OHLCV cache (e.g. WIPRO/RVNL 2026), while some
    UDiFF futures closes are off by ~10% -> the published era is NOT touched.
  * 3-5% gaps in 2021-23 cluster on expiry days where either print can be stale,
    so only gross gaps (> DEV_MAX = 5%) are treated as panel errors.

Repair rule (pre-2024 only): where |panel/future - 1| > DEV_MAX, the panel close
is replaced by future / (1 + b), b = that symbol's median basis over the
PREVIOUS 21 rows where both agree (trailing, so no future information enters).
"""
import os
import glob
import numpy as np
import pandas as pd

ROOT = os.path.expanduser("~/gamma_lab_data/parquet")
FUT_DIR = os.path.join(ROOT, "futures")
HERE = os.path.dirname(os.path.abspath(__file__))
FUT_CACHE = os.path.join(HERE, "_near_futures_close.parquet")
DEV_MAX = 0.05
PCP_END = pd.Timestamp("2024-01-01")   # panel closes are derived (pcp) before this


def near_futures_close(refresh=False):
    """(date x symbol) close of the nearest-expiry FUTSTK/FUTIDX contract."""
    if os.path.exists(FUT_CACHE) and not refresh:
        return pd.read_parquet(FUT_CACHE)
    parts = []
    for p in sorted(glob.glob(os.path.join(FUT_DIR, "*.parquet"))):
        f = pd.read_parquet(p, columns=["trade_date", "symbol", "expiry", "close"])
        f = f.sort_values("expiry").groupby("symbol", as_index=False).first()
        parts.append(f[["trade_date", "symbol", "close"]])
    fut = pd.concat(parts, ignore_index=True)
    fut["trade_date"] = pd.to_datetime(fut["trade_date"])
    piv = fut.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    piv.to_parquet(FUT_CACHE)
    return piv


def clean_close(px, fut, verbose=True):
    """Return (clean close pivot, report DataFrame of replaced cells)."""
    fut = fut.reindex(index=px.index, columns=px.columns)
    basis = fut / px - 1
    good = basis.abs() <= DEV_MAX
    b_med = basis.where(good).rolling(21, min_periods=5).median().shift(1).fillna(0.0)
    pcp_era = pd.DataFrame(np.repeat((px.index < PCP_END)[:, None], px.shape[1], axis=1),
                           index=px.index, columns=px.columns)
    bad = (basis.abs() > DEV_MAX) & fut.notna() & px.notna() & pcp_era
    repl = fut / (1 + b_med)
    clean = px.where(~bad, repl)
    rep = bad.stack()
    rep = rep[rep].reset_index()
    rep.columns = ["trade_date", "symbol", "flag"]
    if len(rep):
        rep["panel"] = [px.at[d, s] for d, s in zip(rep.trade_date, rep.symbol)]
        rep["future"] = [fut.at[d, s] for d, s in zip(rep.trade_date, rep.symbol)]
        rep["clean"] = [clean.at[d, s] for d, s in zip(rep.trade_date, rep.symbol)]
        rep["dev"] = rep["panel"] / rep["future"] - 1
    if verbose:
        n_cells = int(px.notna().sum().sum())
        print(f"[data_quality] replaced {len(rep)} of {n_cells} panel closes "
              f"(pre-2024, |panel/future-1| > {DEV_MAX:.0%}); by year:")
        if len(rep):
            print(rep.groupby(rep.trade_date.dt.year).size().to_string())
    return clean, rep


if __name__ == "__main__":
    u = pd.read_parquet(os.path.join(ROOT, "underlying_panel.parquet"))
    u["trade_date"] = pd.to_datetime(u["trade_date"])
    px = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    fut = near_futures_close(refresh=True)
    b = (fut.reindex(index=px.index, columns=px.columns) / px - 1).stack()
    print("basis quantiles:", b.quantile([.001, .01, .05, .5, .95, .99, .999]).round(4).to_dict())
    clean, rep = clean_close(px, fut)
    pd.set_option("display.width", 200)
    print(rep.sort_values("dev").head(25).to_string(index=False))
    print(rep.sort_values("dev").tail(15).to_string(index=False))
