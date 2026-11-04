import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener/research_lab/round4/verify_crash_overlays_reproduce")
import numpy as np, pandas as pd
import vdata, vengine as V
t0 = time.time()
D = vdata.load()
print("rows", D["close"].shape, "dropped", D["info"]["dropped"][:10], len(D["info"]["dropped"]), "stale", D["info"]["stale"], "spikes", len(D["info"]["spikes"]))
print("shifts", D["info"]["shifts"])
print(f"load {time.time()-t0:.1f}s")
LR = vdata.liq_rank(D["close"], D["volume"])
unis = {f"pit{k}": (np.nan_to_num(LR.values, nan=np.inf) <= k) for k in (100, 150, 200)}
M = V.Mkt(D["close"], D["open"], D["nifty"], unis)
print(f"mkt {time.time()-t0:.1f}s")
for ov in ["none", "ma200", "stop15"]:
    t1 = time.time()
    r = V.run(M, ov, "pit150")
    m = V.metrics(r, "2010-02", "2018-12")
    mo = V.metrics(r, "2019-01", "2026-10")
    print(ov, f"IS cagr {m['cagr']:.4f} dd {m['maxdd_d']:.4f} | OOS cagr {mo['cagr']:.4f} dd {mo['maxdd_d']:.4f}  [{time.time()-t1:.2f}s]")
