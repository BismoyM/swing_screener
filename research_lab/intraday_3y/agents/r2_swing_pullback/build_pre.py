"""Build and cache the per-session arrays for the design panel (data prep only)."""
import time, sys, os
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sp_core as sp
t = time.time()
data = sp.kit.load()
pre = sp.precompute(data, verbose=True)
sp.save_pre(pre, os.path.join(HERE, "pre_design.npz"))
print(f"done in {time.time()-t:.1f}s")
# --- data quality (no returns computed)
C = pre.C
D, S = C.shape
has = ~np.isnan(C)
first = np.where(has.any(0), np.argmax(has, axis=0), D)
gaps = 0; tot = 0
for s in range(S):
    if first[s] < D:
        seg = has[first[s]:, s]
        gaps += (~seg).sum(); tot += seg.size
print(f"missing sessions after a symbol's first bar: {gaps}/{tot} = {100*gaps/tot:.3f}%")
liq = (pre.med_to >= 5e6) & (pre.C > 100)
print("liquid names per session (med_to>=50L & close>100): min/median/max", int(liq[20:].sum(1).min()), int(np.median(liq[20:].sum(1))), int(liq[20:].sum(1).max()))
m = liq & has
print("liquid name-sessions with a slot-72..74 bar: %.3f%%" % (100*np.isfinite(pre.O72[m]).mean()))
print("liquid name-sessions where the first bar is slot 0: %.3f%%" % (100*(pre.FS[m]==0).mean()))
print("liquid name-sessions with P71 at slot 71 exactly unknown here; P71 finite: %.3f%%" % (100*np.isfinite(pre.P71[m]).mean()))
print("NIFTY daily close NaN count:", int(np.isnan(pre.NC).sum()), " N71 NaN:", int(np.isnan(pre.N71).sum()))
