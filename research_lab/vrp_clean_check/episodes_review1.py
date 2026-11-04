"""episodes_review1.py -- reviewer check (ai_assisted: true). Read-only.
Where does the gated-day P&L come from? Group gated days by calendar month (episode proxy)."""
import os, numpy as np, pandas as pd
H = os.path.dirname(os.path.abspath(__file__))
for sym in ["BANKNIFTY", "NIFTY"]:
    df = pd.read_csv(os.path.join(H, f"paired_decay_{sym}_review1.csv")).dropna(subset=["same"])
    g = df[df["gated"]].copy()
    g["m"] = g["d"].str[:7]
    print("=" * 90)
    for sp in ["IS", "OOS"]:
        s = g[g["split"] == sp]
        by = s.groupby("m")["same"].agg(["size", "sum"]).sort_values("sum", ascending=False)
        tot = s["same"].sum()
        print(f"{sym} {sp}: gated days {len(s)} in {len(by)} months; total 1-lot P&L {tot:,.0f}; "
              f"top-3 months {by['sum'].iloc[:3].sum():,.0f} ({100*by['sum'].iloc[:3].sum()/tot:.0f}%); "
              f"ex top-3 months mean/day {s[~s['m'].isin(by.index[:3])]['same'].mean():.0f}")
        print("   top months:", "; ".join(f"{m} n={int(r['size'])} {r['sum']:,.0f}" for m, r in by.head(4).iterrows()))
        hi = s[s["vrp"] >= 0.10]
        print(f"   VRP>=10 days: {len(hi)} in months {sorted(hi['d'].str[:7].unique())}")
    # engine trades (variant 2) vs all gated days within cells
    t = pd.read_csv(os.path.join(H, f"trades_{sym}_2.csv"))
    t["dow"] = pd.to_datetime(t["entry_date"]).dt.day_name().str[:3]
    t["dte"] = (pd.to_datetime(t["expiry"]) - pd.to_datetime(t["entry_date"])).dt.days
    for sp in ["IS", "OOS"]:
        a = t[t["split"] == sp]
        s = g[g["split"] == sp]
        print(f"   {sp}: engine trades mean {a['net'].mean():.0f}/trade (n={len(a)}) vs all gated days mean {s['same'].mean():.0f}/day (n={len(s)})")
