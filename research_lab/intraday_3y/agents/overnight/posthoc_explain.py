"""POST-HOC, descriptive only (after the single HOLDOUT run; nothing here can change the pick or the verdict):
where the final config's gross return came from in each period, and the unconditional overnight drift of the
whole liquid universe per period (context for why the DEV edge decayed)."""
import numpy as np, pandas as pd
import overnight_lib as ol
kit = ol.kit
data = kit.load(); F = ol.build_features(data)
T = pd.read_csv("final_trades.csv")
di = {x: i for i, x in enumerate(data.dates)}; si = {x: i for i, x in enumerate(data.syms)}
pc = np.asarray(data.pc)
print("final config, mean log-bps per leg (median in brackets)")
for per, g in T.groupby("period", sort=False):
    L = {"15:15->15:20": [], "15:20->close": [], "close->open": [], "open->09:30": []}
    for _, r in g.iterrows():
        d, s, e = di[r["date"]], si[r["sym"]], di[r["exit_date"]]
        O72, O73, lc, fo = float(data.O[d,72,s]), float(data.O[d,73,s]), pc[d+1, s], float(F["fo"][e, s])
        if np.isfinite(O73) and np.isfinite(O72): L["15:15->15:20"].append(1e4*np.log(O73/O72))
        if np.isfinite(O73) and np.isfinite(lc): L["15:20->close"].append(1e4*np.log(lc/O73))
        if np.isfinite(lc) and np.isfinite(fo): L["close->open"].append(1e4*np.log(fo/lc))
        if np.isfinite(fo): L["open->09:30"].append(1e4*np.log(r["exit"]/fo))
    print(f"  {per:8s} n={len(g):3d} " + " | ".join(f"{k} {np.mean(v):6.1f} ({np.median(v):5.1f})" for k, v in L.items()))
print("\nunconditional universe (all base names, every day / NIFTY-up days): mean gross bps, 15:15 open -> exit")
for per in ("DEV", "HOLDOUT", "SEEN"):
    end = kit.PERIODS[per][1]
    res = {}
    for ex in ("X0915", "X0930"):
        allv, upv = [], []
        for d in kit.days(data, per):
            if d + 1 >= data.D or F["nifty_bars"][d+1] < 60: continue
            ss = np.where(F["base"][d] == 1)[0]
            for s in ss:
                e, _ = ol.entry_fill(F, d, s)
                if e is None: continue
                x, xe, _ = ol.exit_fill(F, d, s, ex, data.D)
                if x is None or data.dates[xe] > end: continue
                v = 1e4 * (x / e - 1); allv.append(v)
                if F["n_ret"][d] > 0: upv.append(v)
        res[ex] = (np.mean(allv), np.mean(upv), len(allv))
    print(f"  {per:8s} " + " | ".join(f"{ex}: all {a:5.1f} / up-days {u:5.1f} (n={n})" for ex, (a, u, n) in res.items()))
# NIFTY itself: close->next open per period
nc_last = np.array([np.asarray(data.NC[d])[np.isfinite(np.asarray(data.NC[d]))][-1] if np.isfinite(np.asarray(data.NC[d])).any() else np.nan for d in range(data.D)])
no0 = np.asarray(data.NO[:, 0])
for per in ("DEV", "HOLDOUT", "SEEN"):
    ix = [d for d in kit.days(data, per) if d + 1 < data.D]
    on = np.array([1e4*np.log(no0[d+1]/nc_last[d]) for d in ix if np.isfinite(no0[d+1]) and np.isfinite(nc_last[d])])
    print(f"  NIFTY {per}: mean close->next-open {on.mean():.1f} bps over {len(on)} nights")
