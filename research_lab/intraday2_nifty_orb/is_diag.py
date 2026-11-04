"""is_diag.py -- IS-only diagnostics for the FAIL write-up (no new configs, no fresh data):
unconditional intraday drift vs breakout-conditional returns (no stop, no target)."""
import pandas as pd, numpy as np
from datetime import time
from orb_common import load_is_nifty, find_entry, daily_context, Cfg

sig = load_is_nifty(); sig = sig[sig.index.normalize() <= pd.Timestamp("2026-09-17")]
ctx = daily_context(sig)
by = {d: x for d, x in sig.groupby(sig.index.normalize())}
rows = []
for d, x in by.items():
    c15 = x[x.index.time <= time(15, 10)]["Close"].iloc[-1]
    r = dict(date=d, oc=(c15 / x.Open.iloc[0] - 1) * 1e4)
    for t in ("10:00", "11:00"):
        b = x[x.index.time == pd.Timestamp(t).time()]
        r["from" + t] = (c15 / b.Open.iloc[0] - 1) * 1e4 if len(b) else np.nan
    for o in (15, 30, 45):
        e = find_entry(x, Cfg(or_min=o, cutoff="13:00"), ctx[d])
        r[f"brk{o}"] = (c15 / x.loc[e[0], "Open"] - 1) * 1e4 if e else np.nan
    rows.append(r)
df = pd.DataFrame(rows)
print("IS sessions:", len(df))
print("mean bp (n): open->15:10 %.2f (%d) | 10:00->15:10 %.2f | 11:00->15:10 %.2f"
      % (df.oc.mean(), df.oc.count(), df["from10:00"].mean(), df["from11:00"].mean()))
for o in (15, 30, 45):
    s = df[f"brk{o}"].dropna()
    print(f"OR{o} up-break entry -> 15:10 close, no stop: n={len(s)} mean={s.mean():.2f}bp "
          f"median={s.median():.2f}bp hit={100*(s>0).mean():.1f}% t={s.mean()/(s.std()/np.sqrt(len(s))):.2f}")
