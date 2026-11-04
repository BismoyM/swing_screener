"""
fsp_check_review0.py -- reviewer check (ai_assisted: true) of the retest's "true FSP" claim.

For every expiry day e (rows with trade_date == expiry):
  * is the expiring options' settle constant across strikes/types?  (min/max/n)
  * does it equal the settle of the INDEX FUTURE expiring the same day (monthly expiries;
    an independent exchange print of the final settlement price)?
  * does it equal the underlying_panel close on e (published 2024+, PCP reconstruction
    2021-23 -- built from the NEXT expiry's settles on expiry days)?
Read-only; writes nothing.
"""
import os
import glob

import numpy as np
import pandas as pd

P = os.path.expanduser("~/gamma_lab_data/parquet")
pd.set_option("display.width", 220)

fut = []
for f in sorted(glob.glob(os.path.join(P, "futures", "*.parquet"))):
    x = pd.read_parquet(f, columns=["trade_date", "symbol", "expiry", "settle", "close"])
    x = x[x.symbol.isin(["NIFTY", "BANKNIFTY"])]
    fut.append(x)
fut = pd.concat(fut, ignore_index=True)
fut["d"] = fut.trade_date.astype(str).str[:10]
fut["e"] = fut.expiry.astype(str).str[:10]
u = pd.read_parquet(os.path.join(P, "underlying_panel.parquet"), columns=["trade_date", "symbol", "close", "close_source"])
u["d"] = u.trade_date.astype(str).str[:10]

for sym in ("BANKNIFTY", "NIFTY"):
    df = pd.read_parquet(os.path.join(P, "by_symbol", f"{sym}.parquet"),
                         columns=["trade_date", "expiry", "strike", "option_type", "settle", "close",
                                  "volume_lots", "oi_shares"])
    df = df[df.option_type.isin(["CE", "PE"])]
    df["d"] = df.trade_date.astype(str).str[:10]
    df["e"] = df.expiry.astype(str).str[:10]
    ex = df[(df.d == df.e)]
    g = ex.groupby("e")["settle"].agg(["count", "min", "max", "median"])
    g["spread"] = g["max"] - g["min"]
    g0 = ex[ex.settle > 0].groupby("e")["settle"].agg(["count", "min", "max", "median"])
    g0["spread"] = g0["max"] - g0["min"]
    print(f"\n===== {sym}: expiry-day rows of expiring options")
    print(f"  expiries with expiry-day rows: {len(g)};  with settle>0 rows: {len(g0)}")
    print(f"  expiries whose settle>0 values are NOT constant (max-min > 0.01): {(g0['spread'] > 0.01).sum()}")
    if (g0['spread'] > 0.01).any():
        print(g0[g0['spread'] > 0.01].head(20).to_string())
    print(f"  expiries with any settle<=0 / NaN row: {(ex.groupby('e')['settle'].apply(lambda s: (~(s > 0)).sum()) > 0).sum()}")
    fsp = g0["median"]
    # independent check 1: expiring future's settle on its expiry day
    fx = fut[(fut.symbol == sym) & (fut.d == fut.e)].groupby("e")["settle"].first()
    j = pd.concat([fsp.rename("fsp_opt"), fx.rename("fut_settle_on_expiry")], axis=1).dropna()
    j["diff"] = j["fsp_opt"] - j["fut_settle_on_expiry"]
    print(f"  vs expiring FUTURE settle on expiry day: n={len(j)}  max|diff|={j['diff'].abs().max():.4f}  "
          f"n(|diff|>0.05)={(j['diff'].abs() > 0.05).sum()}")
    if (j['diff'].abs() > 0.05).any():
        print(j[j['diff'].abs() > 0.05].to_string())
    # check 2: panel close on e
    s = u[u.symbol == sym].drop_duplicates("d").set_index("d")
    k = pd.concat([fsp.rename("fsp_opt"), s["close"].rename("panel"), s["close_source"].rename("src")], axis=1, join="inner")
    k["diff"] = k["panel"] - k["fsp_opt"]
    k["pct"] = 100 * k["diff"] / k["fsp_opt"]
    print("  panel close minus FSP on expiry days, by close_source:")
    print(k.groupby("src")["pct"].describe(percentiles=[.05, .5, .95]).round(4).to_string())
    print("  largest |panel - FSP| (pct):")
    print(k.reindex(k["pct"].abs().sort_values(ascending=False).index).head(8).round(3).to_string())
    # check 3: does the expiring-contract settle look like intrinsic instead of FSP anywhere?
    # (would show up as non-constant values; already covered by the spread test above)
