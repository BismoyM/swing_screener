"""xcheck.py -- reproduce the researcher's headline numbers with the verifier's own simulator (vsim.py)."""
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import vsim  # noqa: E402

RD = "/root/Bismoy_new/bismoy/swing_screener/research_lab/round4/crash_overlays"
t0 = time.time()
Y = vsim.load()
M = vsim.Mkt(Y)
print(f"data {M.idx[0].date()}..{M.idx[-1].date()} rows {len(M.idx)} [{time.time()-t0:.1f}s]", flush=True)
oos = pd.read_csv(os.path.join(RD, "overlays_oos.csv"))
iscsv = pd.read_csv(os.path.join(RD, "overlays_is.csv"))
rows = []
for k in (100, 150, 200):
    U = vsim.my_liq_rank(Y, k)
    for ov in ("none", "ma200", "stop15"):
        res = vsim.run(M, U, ov)
        for per, (a, b) in {"FULL_2010_2026": ("2010-02", "2026-10"), "OOS": ("2019-01", "2026-10"),
                            "IS": ("2010-02", "2018-12")}.items():
            s = vsim.stats(res, M, a, b)
            if per == "IS":
                grp = "primary" if k == 150 else "universe"
                ref = iscsv[(iscsv.group == grp) & (iscsv.universe == f"pit{k}") & (iscsv.overlay == ov)].iloc[0]
            else:
                grp = "primary" if k == 150 else "universe"
                ref = oos[(oos.group == grp) & (oos.universe == f"pit{k}") & (oos.overlay == ov) & (oos.period == per)].iloc[0]
            rows.append(dict(uni=f"pit{k}", overlay=ov, period=per, my_cagr=s["cagr"], their_cagr=ref.cagr,
                             my_dd=s["maxdd_daily"], their_dd=ref.maxdd_daily))
R = pd.DataFrame(rows)
R["d_cagr_bp"] = (R.my_cagr - R.their_cagr) * 1e4
R["d_dd_bp"] = (R.my_dd - R.their_dd) * 1e4
pd.set_option("display.width", 200)
print(R.round(4).to_string(index=False))
print("max |d_cagr| bp", R.d_cagr_bp.abs().max().round(3), " max |d_dd| bp", R.d_dd_bp.abs().max().round(3))
print(f"[{time.time()-t0:.1f}s]")
