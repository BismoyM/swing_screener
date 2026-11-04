"""cycles_review1.py -- reviewer check (ai_assisted: true). Read-only.
One observation per expiry cycle (non-overlapping), clean data, 1 lot, same-day entry:
  first = first gated day of the cycle (~ the engine), avg = mean over all gated days of the cycle
  (= expected P&L if the entry day within the cycle were chosen at random among gated days)."""
import os, numpy as np, pandas as pd
H = os.path.dirname(os.path.abspath(__file__))
def pf(x):
    w, l = x[x > 0].sum(), -x[x < 0].sum()
    return round(w / l, 2) if l > 0 else float("inf")
for sym in ["BANKNIFTY", "NIFTY"]:
    df = pd.read_csv(os.path.join(H, f"paired_decay_{sym}_review1.csv")).dropna(subset=["same"])
    g = df[df["gated"]].sort_values("d")
    for sp in ["IS", "OOS"]:
        s = g[g["split"] == sp]
        cyc = s.groupby("e").agg(first=("same", "first"), avg=("same", "mean"), last=("same", "last"), n=("same", "size"))
        out = []
        for c in ["first", "avg", "last"]:
            x = cyc[c]
            t = x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))
            out.append(f"{c}: mean {x.mean():6.0f} t {t:4.2f} PF {pf(x):4}")
        print(f"{sym} {sp}: cycles with a gated day {len(cyc)}  |  " + "  |  ".join(out))
        if sym == "BANKNIFTY" and sp == "OOS":
            m = cyc[cyc.index > "2024-11-20"]
            print(f"   monthly-only cycles: {len(m)}  first-day P&L: {m['first'].round(0).tolist()}  avg-day: {m['avg'].round(0).tolist()}")
