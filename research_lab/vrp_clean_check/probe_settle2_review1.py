"""probe_settle2_review1.py -- reviewer probe (ai_assisted: true). Read-only.
For traded BANKNIFTY options where settle != close, how do they differ (liquid near-ATM only)?"""
import os, pandas as pd, numpy as np
P = os.path.expanduser("~/gamma_lab_data/parquet")
df = pd.read_parquet(os.path.join(P, "by_symbol", "BANKNIFTY.parquet"))
df = df[df["option_type"].isin(["CE", "PE"])].copy()
df = df[df["volume_lots"].fillna(0) > 1000]
df["mny"] = df["strike"] / df["underlying_price"] - 1
df = df[df["mny"].abs() < 0.03]
df["diff"] = df["settle"] - df["close"]
df["yr"] = pd.to_datetime(df["trade_date"]).dt.year
d = df[~np.isclose(df["settle"], df["close"])]
print("liquid near-ATM rows:", len(df), " settle!=close:", len(d), f"({len(d)/len(df):.3f})")
print(d.groupby(["yr", "source"]).agg(n=("diff", "size"), med_abs_rel=("diff", lambda x: float((x.abs() / d.loc[x.index, "close"]).median()))))
d2 = d.assign(s_in=(d["settle"] >= d["low"] - 1e-6) & (d["settle"] <= d["high"] + 1e-6),
              c_in=(d["close"] >= d["low"] - 1e-6) & (d["close"] <= d["high"] + 1e-6))
print("settle within [low,high]:", d2["s_in"].mean().round(3), " close within:", d2["c_in"].mean().round(3))
print(d.sample(8, random_state=1)[["trade_date", "expiry", "strike", "option_type", "open", "high", "low", "close", "settle", "volume_lots", "underlying_price", "source"]].to_string())
