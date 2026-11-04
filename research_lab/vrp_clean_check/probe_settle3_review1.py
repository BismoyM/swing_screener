"""probe_settle3_review1.py -- reviewer probe (ai_assisted: true). Read-only.
Are ALL liquid near-ATM rows with settle != close expiry-day rows?"""
import os, pandas as pd, numpy as np
P = os.path.expanduser("~/gamma_lab_data/parquet")
df = pd.read_parquet(os.path.join(P, "by_symbol", "BANKNIFTY.parquet"))
df = df[df["option_type"].isin(["CE", "PE"]) & (df["volume_lots"].fillna(0) > 1000)].copy()
df = df[(df["strike"] / df["underlying_price"] - 1).abs() < 0.03]
d = df[~np.isclose(df["settle"], df["close"])]
exp_day = pd.to_datetime(d["trade_date"]) == pd.to_datetime(d["expiry"])
print("differing rows", len(d), "of", len(df), "| on expiry day:", int(exp_day.sum()),
      "| settle==underlying on those:", int(np.isclose(d.loc[exp_day, "settle"], d.loc[exp_day, "underlying_price"]).sum()))
nd = df[pd.to_datetime(df["trade_date"]) != pd.to_datetime(df["expiry"])]
print("non-expiry-day liquid near-ATM rows: settle==close share", round(float(np.isclose(nd["settle"], nd["close"]).mean()), 4), "n", len(nd))
