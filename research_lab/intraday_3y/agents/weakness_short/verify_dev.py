"""Hand-check of the DEV pick (no HOLDOUT/SEEN days): recompute trades from raw arrays, look for look-ahead."""
import os, sys
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import wshort as W
kit = W.kit
data = kit.load(); ctx = W.Ctx(data)
tr = pd.read_csv(os.path.join(HERE, "dev_pick_trades.csv"))
di = {x: i for i, x in enumerate(data.dates)}; si = {x: i for i, x in enumerate(data.syms)}
k = 11
print(tr[["date","sym","entry","exit","stop0","target0","atr_pct","reason","exit_slot","ret_bps","net_0.0003","rel","rvol","n_ret"]].head(12).to_string())
print("\nexit-slot distribution (entry slot 12):", tr["exit_slot"].describe().round(1).to_dict())
print("target hit IN the entry bar:", int(((tr.reason=="target") & (tr.exit_slot==12)).sum()), "of", int((tr.reason=="target").sum()))
print("stop hit IN the entry bar:", int(((tr.reason=="stop") & (tr.exit_slot==12)).sum()), "of", int((tr.reason=="stop").sum()))
# independent recomputation of 5 random trades, bar by bar from raw arrays
rng = np.random.default_rng(1)
for idx in rng.choice(len(tr), 5, replace=False):
    r = tr.iloc[idx]; d, s = di[r.date], si[r.sym]
    pc = float(data.pc[d, s]); n_ret = float(data.NC[d, k]) / float(data.npc[d]) - 1
    c = float(data.C[d, k, s]); rel = c / pc - 1 - n_ret
    e = float(data.O[d, 12, s]); a = float(data.atr[d, k, s])
    stop = round(min(e * (1 + 2 * a), e * 1.05), 2); tgt = e * (1 - a)
    ex = None
    for j in range(12, 72):
        h, l, cc = float(data.H[d, j, s]), float(data.L[d, j, s]), float(data.C[d, j, s])
        if not np.isfinite(cc): continue
        if h >= stop: ex = ("stop", j, stop if j == 12 else max(stop, float(data.O[d, j, s]))); break
        if l <= tgt: ex = ("target", j, tgt); break
        last = (j, cc)
    if ex is None: ex = ("eod", 71, last[1])
    # ATR check: mean (H-L)/C of last 14 existing bars up to slot k
    hh = np.concatenate([np.asarray(data.H[d-1, :, s]), np.asarray(data.H[d, :k+1, s])])
    ll = np.concatenate([np.asarray(data.L[d-1, :, s]), np.asarray(data.L[d, :k+1, s])])
    cc_ = np.concatenate([np.asarray(data.C[d-1, :, s]), np.asarray(data.C[d, :k+1, s])])
    rr = ((hh - ll) / cc_); rr = rr[np.isfinite(rr)][-14:]
    print(f"{r.date} {r.sym}: NIFTY {n_ret*100:+.2f}%  stock {100*(c/pc-1):+.2f}%  rel {rel*100:+.2f}% (csv {r.rel*100:+.2f})  "
          f"entry {e:.2f} (csv {r.entry})  atr {a*100:.3f}% (recomputed {rr.mean()*100:.3f}%)  stop {stop} tgt {tgt:.2f}  "
          f"-> {ex[0]} @slot {ex[1]} {ex[2]:.2f} (csv {r.reason} @{r.exit_slot} {r.exit})")
    print("   decision-bar close %.2f, entry-bar O/H/L/C %.2f/%.2f/%.2f/%.2f" % (c, *[float(x[d, 12, s]) for x in (data.O, data.H, data.L, data.C)]))
