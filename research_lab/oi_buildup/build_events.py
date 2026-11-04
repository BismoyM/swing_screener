"""
build_events.py -- detect corporate-action adjustment days (split / bonus / demerger /
special dividend) for every F&O stock, from the option chain only.

When NSE adjusts F&O contracts for a corporate action, the existing strike grid of a live
expiry is replaced by adjusted (re-based) strikes overnight.  On a genuine price move the
old strikes all survive (new ones are only added).  So for each (symbol, expiry) we measure
the fraction of yesterday's strikes that still exist today; a day where that fraction is
low for the nearest common expiry is an adjustment day.  Lot-size changes are recorded too.

Output (inside this folder): cache_events.parquet  [symbol, trade_date, persist, lot_prev, lot]

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 build_events.py
"""
import glob
import os

import numpy as np
import pandas as pd

SRC = os.path.expanduser("~/gamma_lab_data/parquet/by_symbol")
HERE = os.path.dirname(os.path.abspath(__file__))
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYFPI"}


def one_symbol(path):
    sym = os.path.basename(path)[:-8]
    if sym in INDICES:
        return None
    x = pd.read_parquet(path, columns=["trade_date", "expiry", "strike", "lot_size"])
    if x.empty:
        return None
    x["trade_date"] = pd.to_datetime(x["trade_date"])
    x["expiry"] = pd.to_datetime(x["expiry"])
    lot = x.groupby("trade_date")["lot_size"].median()
    dates = lot.index.sort_values()
    strikes = {k: set(np.round(v.values, 4)) for k, v in x.groupby(["trade_date", "expiry"])["strike"]}
    exp_by_date = x.groupby("trade_date")["expiry"].apply(lambda s: sorted(s.unique()))
    rows = []
    for i in range(1, len(dates)):
        d0, d1 = dates[i - 1], dates[i]
        common = [e for e in exp_by_date[d1] if e in set(exp_by_date[d0]) and e >= d1]
        if not common:
            continue
        e = common[0]
        s0, s1 = strikes[(d0, e)], strikes[(d1, e)]
        persist = len(s0 & s1) / max(len(s0), 1)
        rows.append((sym, d1, persist, lot[d0], lot[d1]))
    return pd.DataFrame(rows, columns=["symbol", "trade_date", "persist", "lot_prev", "lot"])


def main():
    files = sorted(glob.glob(os.path.join(SRC, "*.parquet")))
    out = [one_symbol(f) for f in files]
    ev = pd.concat([o for o in out if o is not None], ignore_index=True)
    ev.to_parquet(os.path.join(HERE, "cache_events.parquet"), index=False)
    adj = ev[ev.persist < 0.5]
    print("symbol-days", len(ev), "adjust days (persist<0.5)", len(adj))
    pd.set_option("display.width", 200)
    print(adj.to_string())


if __name__ == "__main__":
    main()
