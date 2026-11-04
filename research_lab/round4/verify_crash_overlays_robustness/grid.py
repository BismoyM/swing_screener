"""grid.py -- robustness grid on the researcher's engine (imported read-only; cross-checked by xcheck.py).

All 8 overlays x PIT top-100/150/200 x cost 0.20% / 0.40% per side x signal offsets 0..20, continuous book
2009-2026 (monthly table + daily equity stored). Extra: top-150, 0.20%, cash 6%/yr, offsets 0..20.
Extra: real month-by-month F&O list (fo_reference) x all 8 overlays x offsets 0..20 x cost 0.20/0.40.
Writes grid_runs.pkl in this folder only."""
import os
import pickle
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
RD = "/root/Bismoy_new/bismoy/swing_screener/research_lab/round4/crash_overlays"
sys.path.insert(0, RD)
import numpy as np  # noqa: E402
import engine as E  # noqa: E402

t0 = time.time()
Y = E.load_yahoo()
M = E.Market(Y["close"], Y["open"], Y["nifty"], E.pit_universes(Y, (100, 150, 200)))
print(f"data {M.idx[0].date()}..{M.idx[-1].date()} rows {M.T} [{time.time()-t0:.1f}s]", flush=True)

out = {}


def grp(Mk, uni, cost, cash, offset, tag):
    none = E.simulate(Mk, "none", uni, offset=offset, cost=cost, cash_rate=cash)
    for ov in E.OVERLAYS:
        res = none if ov == "none" else E.simulate(Mk, ov, uni, offset=offset, cost=cost, cash_rate=cash, none_res=none)
        out[(tag, uni, cost, cash, offset, ov)] = dict(monthly=res["monthly"][["eq", "ret", "tri", "expo", "invested", "last_row"]],
                                                       eq=res["eq"].astype(np.float64))


for uni in ("pit150", "pit100", "pit200"):
    for cost in (0.002, 0.004):
        for off in range(21):
            grp(M, uni, cost, 0.0, off, "yahoo")
    print(f"{uni} done [{time.time()-t0:.0f}s]", flush=True)
for off in range(21):
    grp(M, "pit150", 0.002, 0.06, off, "yahoo")
print(f"cash6 done [{time.time()-t0:.0f}s]", flush=True)
c, o, n, U = E.fo_reference(Y)
Ma = E.Market(c, o, n, U)
for cost in (0.002, 0.004):
    for off in range(21):
        grp(Ma, "fo_real", cost, 0.0, off, "fo")
print(f"fo_real done [{time.time()-t0:.0f}s]", flush=True)
meta = dict(idx_yahoo=M.idx, idx_fo=Ma.idx, nifty=M.nif, mlast=M.m_last, mlab=M.m_label)
with open(os.path.join(HERE, "grid_runs.pkl"), "wb") as f:
    pickle.dump(dict(runs=out, meta=meta), f, protocol=4)
print(f"runs stored: {len(out)} [{time.time()-t0:.0f}s]")
