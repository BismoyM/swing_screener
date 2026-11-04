"""
build_ca_days.py -- detect corporate-action adjustment days for stock F&O.

On a split / bonus / demerger / extraordinary-dividend ex-date NSE adjusts the
existing contracts: futures base prices and option strikes are rescaled, so a raw
settle-to-settle futures return across that day is NOT a real P&L. A genuine
price shock never rewrites the strike grid of an existing expiry (strikes are
only ever added), so a day is flagged as a corporate-action (CA) day when, for
the expiries that exist on both days, the median share of yesterday's strikes
still present today is < 50%.

Output: ca_days.parquet (symbol, trade_date, overlap) in this folder.
Read-only on the source data.
"""
import os, glob
import numpy as np
import pandas as pd

SRC = os.path.expanduser("~/gamma_lab_data/parquet/options")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "ca_days.parquet")


def main():
    files = sorted(glob.glob(os.path.join(SRC, "*.parquet")))
    prev = None
    rows = []
    for fp in files:
        o = pd.read_parquet(fp, columns=["trade_date", "symbol", "instrument", "expiry",
                                          "strike", "option_type"])
        o = o[(o.instrument == "OPTSTK") & (o.option_type == "CE")]
        o = o[["symbol", "expiry", "strike"]].drop_duplicates()
        o["expiry"] = o["expiry"].astype(str).replace("2023-06-29", "2023-06-28")
        d = os.path.basename(fp)[:10]
        if prev is not None and not o.empty:
            pcount = prev.groupby(["symbol", "expiry"]).size().rename("n_prev")
            m = prev.merge(o, on=["symbol", "expiry", "strike"], how="inner")
            hit = m.groupby(["symbol", "expiry"]).size().rename("n_hit")
            common = o[["symbol", "expiry"]].drop_duplicates()
            j = pcount.reset_index().merge(common, on=["symbol", "expiry"], how="inner")
            j = j.merge(hit.reset_index(), on=["symbol", "expiry"], how="left").fillna({"n_hit": 0})
            j = j[j.n_prev >= 4]
            j["ov"] = j.n_hit / j.n_prev
            s = j.groupby("symbol").ov.median()
            flag = s[s < 0.5]
            for sym, ov in flag.items():
                rows.append((sym, d, float(ov)))
        prev = o
    out = pd.DataFrame(rows, columns=["symbol", "trade_date", "overlap"])
    out["trade_date"] = pd.to_datetime(out["trade_date"])
    out.to_parquet(OUT, index=False)
    print(f"{len(out)} CA days flagged -> {OUT}")
    print(out.to_string())


if __name__ == "__main__":
    main()
