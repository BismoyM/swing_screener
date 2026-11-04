"""data_checks2.py -- (a) big one-day moves while held (fake splits / glitches inside the drawdown measure);
(b) names with prices but too little Yahoo volume to be ranked (data-gap exclusions from the PIT universe)."""
import os, sys
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import numpy as np, pandas as pd
import vdata, vengine as V
pd.set_option("display.width", 220)
D = vdata.load()
c, o, v, nif = D["close"], D["open"], D["volume"], D["nifty"]
idx = c.index
LR = vdata.liq_rank(c, v)
M = V.Mkt(c, o, nif, {"pit150": np.nan_to_num(LR.values, nan=np.inf) <= 150})
val = M.val
dret = np.r_[np.full((1, M.N), np.nan), val[1:] / val[:-1] - 1]
nr = pd.Series(M.nif, index=idx).pct_change(fill_method=None).values
rows = []
for ov in ("none", "ma200", "stop15"):
    r = V.run(M, ov, "pit150", none_run=None)
    lg = r["log"]
    for k in range(len(lg)):
        x0 = lg.x_row.iloc[k]
        x1 = lg.x_row.iloc[k + 1] if k + 1 < len(lg) else M.T - 1
        names = lg.names.iloc[k].split(";") if lg.names.iloc[k] else []
        for s in names:
            j = np.where(M.cols == s)[0][0]
            seg = dret[x0 + 1:x1 + 1, j]
            for q in np.nonzero(np.abs(np.nan_to_num(seg)) > 0.15)[0]:
                t = x0 + 1 + q
                nxt = val[min(t + 5, M.T - 1), j] / val[t, j] - 1
                rows.append(dict(overlay=ov, date=idx[t].date(), sym=s, move=round(seg[q], 3), nifty=round(nr[t], 3),
                                 next5=round(nxt, 3), vol=v.iat[t, j], vol_med60=float(np.nanmedian(v.values[max(0, t - 60):t, j]))))
B = pd.DataFrame(rows).drop_duplicates(["date", "sym"])
print(f"(a) one-day moves beyond 15% in held names (none/ma200/stop15 books, 2010-26): {len(B)}")
print(B.sort_values("move").to_string(index=False))
# (b) data-gap exclusions
for d in ("2010-01-29", "2011-12-30", "2013-12-31", "2016-12-30", "2018-12-31"):
    i = idx.get_loc(pd.Timestamp(d))
    has_px = np.isfinite(M.px[i])
    w = v.iloc[max(0, i - 125):i + 1]
    nvol = (w > 0).sum().values
    unranked = has_px & ~np.isfinite(LR.values[i])
    zero_heavy = has_px & (nvol < 100)
    print(f"(b) {d}: names with a price {has_px.sum()}, ranked {np.isfinite(LR.values[i]).sum()}, "
          f"priced but unranked {unranked.sum()} (of which <100 volume days: {zero_heavy.sum()}); examples:",
          list(M.cols[unranked][:8]))
