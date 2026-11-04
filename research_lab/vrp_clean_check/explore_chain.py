"""explore_chain.py -- EXPLORATORY: inspect the no-arb greedy on one chain at both tolerances.
ai_assisted: true
usage: explore_chain.py SYM DATE EXPIRY TYPE(CE|PE) KLO KHI"""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np                     # noqa: E402
import pandas as pd                    # noqa: E402
import vcc_lib as L                    # noqa: E402
from options_chain import implied_vol  # noqa: E402
pd.set_option("display.width", 250)
sym, d, e, ot, lo, hi = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5]), float(sys.argv[6])
o = 0 if ot == "CE" else 1
D = L.Data(sym)
out = None
for tol in ((1.0, 0.05), (1.0, 0.02)):
    D.set_tolerance(*tol)
    c = D.clean(d, e)
    sfx = "c" if o == 0 else "p"
    ks = c["k" + sfx]
    m = (ks >= lo) & (ks <= hi)
    if out is None:
        out = pd.DataFrame(dict(K=ks[m], px=c["x" + sfx][m], vol=c["v" + sfx][m], oi=c["o" + sfx][m],
                                pcpdev=np.round(100 * c["dev" + sfx][m], 3)))
        out["iv"] = [implied_vol(p, c["S"], k, c["T"], L.RATE, ot) for k, p in zip(out.K, out.px)]
    out[f"noarb_{tol[1]}"] = c["ok" + sfx][m]
print(f"{sym} {d} exp {e} {ot} S={c['S']:.1f} F={c['F']:.1f}")
print(out.to_string(index=False))
