"""
build_panel.py -- one-off: concatenate the daily futures bhavcopy parquet files
into a single long table cached inside this research folder (read-only on source).

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 build_panel.py
"""
import glob
import os

import pandas as pd

SRC = os.path.expanduser("~/gamma_lab_data/parquet/futures")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache_futures_all.parquet")
COLS = ["trade_date", "symbol", "instrument", "expiry", "open", "high", "low", "close",
        "settle", "volume_lots", "oi_shares"]


def main():
    files = sorted(glob.glob(os.path.join(SRC, "*.parquet")))
    parts = [pd.read_parquet(f, columns=COLS) for f in files]
    df = pd.concat(parts, ignore_index=True)
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df["expiry"] = pd.to_datetime(df["expiry"])
    for c in ("symbol", "instrument"):
        df[c] = df[c].astype("category")
    df.to_parquet(OUT, index=False)
    print(len(files), "files", df.shape, df.trade_date.min().date(), df.trade_date.max().date())


if __name__ == "__main__":
    main()
