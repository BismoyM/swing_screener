"""explore_audit2.py -- EXPLORATORY: inspect flagged legs + NIFTY audit.  ai_assisted: true"""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np                     # noqa: E402
import pandas as pd                    # noqa: E402
import vcc_lib as L                    # noqa: E402
import vcc_audit as A                  # noqa: E402
from options_chain import implied_vol  # noqa: E402
pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 60)
pd.set_option("display.max_colwidth", 400)


def show_chain(D, d, e, lo, hi, o):
    c = D.clean(d, e)
    sfx = "c" if o == 0 else "p"
    ks = c["k" + sfx]
    m = (ks >= lo) & (ks <= hi)
    out = pd.DataFrame(dict(K=ks[m], px=c["x" + sfx][m], vol=c["v" + sfx][m], oi=c["o" + sfx][m],
                            noarb=c["ok" + sfx][m], pcpdev=np.round(100 * c["dev" + sfx][m], 3),
                            tradable=c["tr" + sfx][m]))
    out["iv"] = [implied_vol(p, c["S"], k, c["T"], L.RATE, "CE" if o == 0 else "PE") for k, p in zip(out.K, out.px)]
    g = [c["s" + sfx].start + j for j in np.flatnonzero(m)]
    out["close"] = D.CL[g]
    out["high"] = D.HI[g]
    out["low"] = D.LO[g]
    print(f"--- {D.sym} {d} exp {e} {'CE' if o == 0 else 'PE'}  S={c['S']:.1f} F={c['F']:.1f}")
    print(out.to_string(index=False))


D = L.Data("BANKNIFTY")
show_chain(D, "2022-01-27", "2022-02-03", 34800, 36000, 1)
show_chain(D, "2024-05-29", "2024-06-05", 43800, 45200, 1)
for sp, (a, z) in L.SPLITS.items():
    tr, daily, det = L.simulate(D, {}, a, z, record=True)
    au = A.audit(D, det)
    for _, r in au[au.category != "CLEAN"].iterrows():
        print(sp, r.entry_date, r.category, r.legs, r.get("stop_marks", ""))

D = L.Data("NIFTY")
for sp, (a, z) in L.SPLITS.items():
    tr, daily, det = L.simulate(D, {}, a, z, record=True)
    print(sp, L.stats(tr, daily))
    au = A.audit(D, det)
    print(f"\n===== NIFTY {sp}: {len(au)} entries")
    print(au.category.value_counts().to_string())
    print(au[["entry_date", "expiry", "dte", "atm_k", "atm_CE_px", "atm_PE_px", "atm_CE_vol", "atm_PE_vol",
              "atm_CE_pcpdev_pct", "atm_bad", "atm_untraded", "iv_orig", "iv_clean", "vrp_orig", "vrp_clean",
              "gate_clean_pass", "legs_bad", "legs_untraded", "credit_used", "credit_fair", "net",
              "category"]].to_string())
    for _, r in au[au.category != "CLEAN"].iterrows():
        print(sp, r.entry_date, r.category, r.legs)
