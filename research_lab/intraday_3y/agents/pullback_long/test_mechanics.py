"""
test_mechanics.py -- verifies the limit/fill/no-look-ahead mechanics of pb_core on real DEV bars.
Checks, for every filled trade of two configs on the first 60 DEV days:
  * the limit for fill bar j equals VWAP / high computed independently from bars <= j-1 only
  * no earlier bar in the window traded through its own limit; the fill bar did (low <= limit - tick)
  * fill = min(limit, open_j); stop / target as specified; kit.sim entry == fill; exit inside the session
  * decision features recomputed from scratch for the picked names match the cached arrays
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pb_core as pb  # noqa: E402
from probe_decision import load_feat  # noqa: E402
kit = pb.kit


def vwap_ref(data, d, s, upto):
    h, l, c, v = (np.asarray(x[d, :upto + 1, s], dtype=np.float64) for x in (data.H, data.L, data.C, data.V))
    g = np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & np.isfinite(v)
    return float(((h + l + c) / 3)[g] @ v[g] / v[g].sum())


def main():
    data = kit.load()
    feat = load_feat(data)
    dev = kit.days(data, "DEV")[:60]
    cache = pb.DayCache(data)
    nchk = 0
    for cfg in ({"rs": 0.02, "rvol": 2, "gate": "all", "lim": "vwap", "z": 0, "tgt": "hodf", "f": 0.5, "stop": 1.5},
                {"rs": 0.02, "rvol": 2, "gate": "all", "lim": "hod", "z": 1.5, "tgt": "hodf", "f": 1.0, "stop": 3.0}):
        tr = pb.run(data, feat, cfg, dev, cache, keep_unfilled=True)
        for _, t in tr[tr["filled"]].iterrows():
            d = data.dates.index(t["date"])
            s = data.syms.index(t["sym"])
            j = int(t["fill_slot"])
            a = float(data.atr[d, pb.K_DEC, s])
            # decision features from scratch
            k = pb.K_DEC
            nr = float(data.NC[d, k]) / float(data.npc[d]) - 1
            rel = float(data.C[d, k, s]) / float(data.pc[d, s]) - 1 - nr
            lo = max(0, d - 10)
            hist = [float(data.cumv[x, k, s]) for x in range(lo, d) if data.nbar[x, k, s] >= 7.5]
            rv = float(data.cumv[d, k, s]) / np.mean(hist)
            assert abs(rel - t["rel"]) < 1e-3 and abs(rv - t["rvol"]) < 0.02 and len(hist) >= 5, (rel, t["rel"], rv, t["rvol"])
            assert rel >= cfg["rs"] and rv >= cfg["rvol"]
            # limits recomputed from bars <= j'-1 for every window bar up to the fill
            for jj in range(pb.FILL_FIRST, j + 1):
                if cfg["lim"] == "vwap":
                    lim = round(vwap_ref(data, d, s, jj - 1), 2)
                else:
                    lim = round(float(np.nanmax(data.H[d, :jj, s])) * (1 - cfg["z"] * a), 2)
                low = float(data.L[d, jj, s])
                if jj < j:
                    assert not (low <= lim - pb.TICK), ("earlier bar traded through", jj, low, lim)
                else:
                    assert abs(lim - t["limit"]) < 0.011, (lim, t["limit"])
                    assert low <= lim - pb.TICK
                    o = float(data.O[d, j, s])
                    assert abs(t["entry"] - round(min(lim, o), 2)) < 0.011, (t["entry"], lim, o)
            fill = t["entry"]
            assert abs(t["stop"] - round(max(fill * (1 - cfg["stop"] * a), fill * 0.95), 2)) < 0.02
            hi = float(np.nanmax(data.H[d, :j, s]))
            if t["target"] == t["target"] and t["target"] is not None:
                assert abs(t["target"] - round(fill + cfg["f"] * (hi - fill), 2)) < 0.02
            assert j <= t["exit_slot"] <= pb.EXIT_SLOT
            # the decision close must be above the first limit (order rests)
            c14 = float(data.C[d, k, s])
            lim0 = vwap_ref(data, d, s, k) if cfg["lim"] == "vwap" else float(np.nanmax(data.H[d, :k + 1, s])) * (1 - cfg["z"] * a)
            assert c14 > lim0
            nchk += 1
        print(pb.cfg_name(cfg), "orders", len(tr), "filled", int(tr["filled"].sum()))
    print(f"mechanics OK on {nchk} filled trades")
    # kit.sim fill-bar semantics: target not credited in the fill bar, stop is
    print("kit selftest of target_from_next is documented in kit.sim; spot-check a trade row:")
    print(tr[tr["filled"]].head(3)[["date", "sym", "fill_slot", "limit", "entry", "stop", "target", "reason", "exit_slot", "exit"]])


if __name__ == "__main__":
    main()
