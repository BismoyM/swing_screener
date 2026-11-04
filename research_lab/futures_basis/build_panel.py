"""
build_panel.py -- one-off cache: concatenate the per-day futures parquet files
into a single futures panel (stock + index futures, all expiries), written to
this folder. Read-only on the source data.

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 research_lab/futures_basis/build_panel.py
"""
import os, glob
import pandas as pd

SRC = os.path.expanduser("~/gamma_lab_data/parquet/futures")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fut_panel.parquet")
COLS = ["trade_date", "symbol", "instrument", "expiry", "open", "close", "settle",
        "volume_lots", "oi_shares", "underlying_price", "source"]


def main():
    files = sorted(glob.glob(os.path.join(SRC, "*.parquet")))
    dfs = [pd.read_parquet(f, columns=COLS) for f in files]
    df = pd.concat(dfs, ignore_index=True)
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df["expiry"] = pd.to_datetime(df["expiry"])
    df = df.sort_values(["trade_date", "symbol", "expiry"]).reset_index(drop=True)
    df.to_parquet(OUT, index=False)
    print(f"{len(files)} files -> {len(df):,} rows, {df.symbol.nunique()} symbols -> {OUT}")


if __name__ == "__main__":
    main()
