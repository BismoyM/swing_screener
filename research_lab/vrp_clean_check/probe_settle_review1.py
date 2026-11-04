"""probe_settle_review1.py -- reviewer probe (ai_assisted: true).
What is 'settle' for BANKNIFTY options in the local parquet vs 'close'? Read-only."""
import os, pandas as pd, numpy as np
P = os.path.expanduser("~/gamma_lab_data/parquet")
df = pd.read_parquet(os.path.join(P, "by_symbol", "BANKNIFTY.parquet"))
print(df.columns.tolist())
df = df[df["option_type"].isin(["CE", "PE"])].copy()
df["yr"] = pd.to_datetime(df["trade_date"]).dt.year
df["traded"] = df["volume_lots"].fillna(0) > 0
for yr, g in df.groupby("yr"):
    t = g[g["traded"]]
    n = g[~g["traded"]]
    eq_t = (np.isclose(t["settle"], t["close"])).mean() if len(t) else np.nan
    eq_n = (np.isclose(n["settle"], n["close"])).mean() if len(n) else np.nan
    rel = ((t["settle"] - t["close"]).abs() / t["close"].replace(0, np.nan)).median()
    print(f"{yr}: rows {len(g):7d} traded {len(t):7d}  settle==close traded {eq_t:.3f}  untraded {eq_n:.3f}  median|settle-close|/close traded {rel:.4f}")
for c in ["source", "src", "bhav_format", "file"]:
    if c in df.columns:
        print(c, df[c].value_counts().head())
u = pd.read_parquet(os.path.join(P, "underlying_panel.parquet"))
print(u.columns.tolist())
u = u[u["symbol"] == "BANKNIFTY"]
u["yr"] = pd.to_datetime(u["trade_date"]).dt.year
print(u.groupby(["yr", "close_source"]).size())
