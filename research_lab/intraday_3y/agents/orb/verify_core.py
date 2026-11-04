"""verify_core.py -- brute-force cross-check of orb_core.select / rvol on DEV days (ai_assisted: true)."""
import sys, warnings
import numpy as np
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_3y/agents/orb")
import orb_core as oc
kit = oc.kit
warnings.simplefilter("ignore")
data = kit.load()
dev = kit.days(data, "DEV")
rng = np.random.default_rng(0)
days = sorted(rng.choice(dev, 25, replace=False))

def brute(d, r, side, rv_min, use_mkt=True, mode="close"):
    cands = []
    npc = float(data.npc[d])
    for s in range(data.S):
        med, pc = float(data.med_to[d, s]), float(data.pc[d, s])
        o0 = float(data.O[d, 0, s])
        if not (med >= 50e5 and pc > 100 and np.isfinite(o0) and abs(o0 / pc - 1) < 0.2):
            continue
        hs = [float(data.H[d, j, s]) for j in range(r)]; ls = [float(data.L[d, j, s]) for j in range(r)]
        if int(data.nbar[d, r - 1, s]) != r or not all(np.isfinite(hs + ls)):
            continue
        RH, RL = max(hs), min(ls)
        if not (RH - RL) / ((RH + RL) / 2) >= 0.005:
            continue
        for direction in (["long"] if side == "long" else ["long", "short"]):
            kb = None
            for k in range(r, oc.CUT + 1):
                c, h, l = float(data.C[d, k, s]), float(data.H[d, k, s]), float(data.L[d, k, s])
                if mode == "close":
                    hit = (c > RH) if direction == "long" else (c < RL)
                else:
                    hit = (h > RH) if direction == "long" else (l < RL)
                if hit:
                    kb = k; break
            if kb is None:
                continue
            kf = kb if mode == "close" else kb - 1
            # RVOL brute force
            hist = []
            for dd in range(max(0, d - 10), d):
                if int(data.nbar[dd, kf, s]) >= (kf + 1) / 2:
                    hist.append(float(data.cumv[dd, kf, s]))
            if len(hist) < 5 or np.mean(hist) <= 0:
                continue
            rv = float(data.cumv[d, kf, s]) / np.mean(hist)
            nr = float(data.NC[d, kf]) / npc - 1
            cf = float(data.C[d, kf, s]); dr = cf / pc - 1
            okk = rv >= rv_min and float(data.H[d, kf, s]) > float(data.L[d, kf, s])
            if direction == "long":
                okk = okk and dr < 0.18 and (nr > 0 or not use_mkt)
            else:
                okk = okk and dr > -0.18 and (nr < 0 or not use_mkt)
            if okk:
                cands.append((kb, s, direction, rv))
    if not cands:
        return None, []
    ks = min(c[0] for c in cands)
    first = sorted([c for c in cands if c[0] == ks], key=lambda c: -c[3])[:2]
    return ks, [(s, dr, v) for (_, s, dr, v) in first]

nchk = nbad = 0
for d in days:
    for r in (3, 6):
        F = oc.day_features(data, d, r)
        for side in ("long", "both"):
            for rv in (2, 3):
                for mode in ("close", "stop"):
                    for mkt in (True, False):
                        a = oc.select(F, side, rv, use_mkt=mkt, mode=mode)
                        b = brute(d, r, side, rv, use_mkt=mkt, mode=mode)
                        nchk += 1
                        same = a[0] == b[0] and [(x[0], x[1]) for x in a[1]] == [(x[0], x[1]) for x in b[1]] \
                            and np.allclose([x[2] for x in a[1]], [x[2] for x in b[1]], rtol=1e-5)
                        if not same:
                            nbad += 1
                            print("MISMATCH", data.dates[d], r, side, rv, mode, mkt, a, b)
print(f"checked {nchk} selections on {len(days)} DEV days: mismatches {nbad}")
# show one example trade in detail
d = days[3]; F = oc.day_features(data, d, 3)
k, picks = oc.select(F, "both", 2)
print("example", data.dates[d], "signal slot", k, picks)
for (s, dr, v) in picks:
    print("  ", data.syms[s], dr, "RH", round(F["RH"][s], 2), "RL", round(F["RL"][s], 2), "C[k]", round(F["C"][k, s], 2),
          "nret", round(F["nret"][k], 4), "next open", round(float(data.O[d, k + 1, s]), 2))
    for ex in ("mid1", "oppE"):
        print("     ", ex, oc.trade(data, F, s, dr, k, len(picks), ex))
