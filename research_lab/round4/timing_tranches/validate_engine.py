"""validate_engine.py -- engine check before the study: the L (month-end) schedule of tt_lib.simulate must
reproduce round-3 momlib.simulate(exec_lag=True) (rank at month-end close, fill next open) month by month:
same picks, same open-to-open returns. Also re-derives round-3's quoted 'execute at next open' fo-list CAGRs
(27.8% 2010-20 / 39.4% 2021-26). Writes validate_engine.out only."""
import os
import sys

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tt_lib as tl  # noqa: E402

ml = tl.ml
out = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    out.append(s)


Y = tl.load_yahoo()
S = ml.Signals(Y["close"], Y["nifty"])
LR = tl.liquidity_rank(Y)
idx = Y["close"].index


def top_liquid(k):
    def f(d):
        r = LR.loc[d]
        return set(r[r <= k].index)
    return f


for name, uni_ml, mask in (("fo_static", Y["fo"], None), ("pit150", top_liquid(150), LR <= 150)):
    mon, _, _, _ = ml.simulate(S, universe=uni_ml, exec_lag=True, opn=Y["open"], keep_daily=False)
    if mask is None:
        cols = [c for c in Y["close"].columns if c in set(Y["fo"])]
        mk = tl.Market(Y["close"][cols], Y["open"][cols], Y["nifty"], None, name)
    else:
        mk = tl.Market(Y["close"], Y["open"], Y["nifty"], mask, name)
    res = tl.simulate(mk, tl.schedule(idx, "L"), 0.002)
    pk = pd.DataFrame(res["picks"], columns=["loc", "xl", "names", "e_pre"])
    pk["month"] = [str(idx[l].to_period("M")) for l in pk["loc"]]
    pk = pk.set_index("month")
    # momlib labels the holding period by the month of the NEXT rebalance; its row for label m holds the
    # names picked at the end of month m-1
    pk["ret"] = pk["e_pre"].shift(-1) / pk["e_pre"] - 1
    lab = [str((pd.Period(m, "M") + 1)) for m in pk.index]
    mine = pd.DataFrame({"ret": pk["ret"].values, "names": [";".join(n) for n in pk["names"]]}, index=lab)
    j = mon[["ret", "names"]].join(mine, rsuffix="_tt", how="inner").dropna()
    same_names = np.mean([set(a.split(";")) == set(b.split(";")) if a or b else True
                          for a, b in zip(j["names"], j["names_tt"])])
    d = (j["ret"] - j["ret_tt"]).abs()
    say(f"{name}: months compared {len(j)}, identical pick sets {same_names:.3%}, max |ret diff| {d.max():.2e}, "
        f"mean {d.mean():.2e}")
    for a, b in (("2010-01", "2020-12"), ("2021-01", "2026-10")):
        t = mon[(mon.index >= a) & (mon.index <= b)]
        cg = float((1 + t.ret).prod() ** (12 / len(t)) - 1)
        say(f"   momlib exec_lag {a}..{b}: CAGR {cg:.2%} ({len(t)} months)")
open(os.path.join(HERE, "validate_engine.out"), "w").write("\n".join(out) + "\n")
