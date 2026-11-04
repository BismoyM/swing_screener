"""Check 6 (claim side-statements): live long sleeve re-implemented from the prereg text + one-book combination."""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v, kit
HERE = os.path.dirname(os.path.abspath(__file__))
dt = v.data()
K = kit.close_slot("1030")   # 14
def long_cands(d):
    npc, nck = float(dt.npc[d]), float(dt.NC[d, K])
    if not (np.isfinite(npc) and np.isfinite(nck)) or not (nck / npc - 1 > 0):
        return []
    n_ret = nck / npc - 1
    C = np.asarray(dt.C[d, K], float); pc = np.asarray(dt.pc[d], float); O0 = np.asarray(dt.O[d, 0], float)
    H = np.asarray(dt.H[d, K], float); L = np.asarray(dt.L[d, K], float); mto = np.asarray(dt.med_to[d], float)
    rv = v.rvol_table(K)[d]
    with np.errstate(all="ignore"):
        r = C / pc - 1; rel = r - n_ret
        ok = (np.isfinite(C) & np.isfinite(pc) & np.isfinite(O0) & np.isfinite(rv) & (pc > 100) & (mto >= 50e5)
              & (np.abs(O0 / pc - 1) < 0.2) & (r < 0.18) & (H > L) & (rel >= 0.04) & (rv >= 3))
    return sorted(np.where(ok)[0].tolist(), key=lambda i: -rel[i])[:2]
days = [i for i, x in enumerate(dt.dates) if "2022-11-01" <= x <= "2026-11-03"]
short = pd.read_csv(os.path.join(HERE, "my_final_trades.csv"))
short_days = set(short["date"])
L_rows, L_book = [], []
for d in days:
    idx = long_cands(d)
    for s in idx:
        e = float(dt.O[d, K + 1, s]); a = float(dt.atr[d, K, s])
        if not (np.isfinite(e) and np.isfinite(a) and a > 0):
            continue
        stop = round(max(e * (1 - 3 * a), e * 0.95), 2)
        t = kit.sim(dt, d, s, "long", K + 1, stop=stop, notional=kit.DEPLOY / len(idx))
        if t:
            L_rows.append(t)
            if dt.dates[d] not in short_days:
                L_book.append(t)
Lg = pd.DataFrame(L_rows); Lb = pd.DataFrame(L_book)
print("long sleeve alone:", len(Lg), "trades, net %.0f (claim: ~661, +30.5k)" % Lg["net_0.0003"].sum())
overlap = sorted(set(Lg["date"]) & short_days)
print("overlap days (short traded, long would have):", len(overlap))
S = short.drop(columns=[c for c in short.columns if c not in Lg.columns])
combo = pd.concat([S, Lb], ignore_index=True).sort_values("date")
print("one-book combo 4y:", kit.summary(combo))
print("long alone 4y   :", kit.summary(Lg))
for p in ("DEV", "HOLDOUT", "SEEN"):
    a, b = kit.PERIODS[p]
    c = combo[(combo.date >= a) & (combo.date <= b)]
    l = Lg[(Lg.date >= a) & (Lg.date <= b)]
    print(p, "combo net %.0f | long alone %.0f" % (c["net_0.0003"].sum(), l["net_0.0003"].sum()))
y = combo[(combo.date >= "2024-11-01") & (combo.date <= "2025-10-31")]
print("combo Nov-24..Oct-25 net %.0f" % y["net_0.0003"].sum())
ms = short.assign(m=short.date.str[:7]).groupby("m")["net_0.0003"].sum()
ml = Lb.assign(m=Lb.date.str[:7]).groupby("m")["net_0.0003"].sum()
mm = pd.concat([ms, ml], axis=1).fillna(0)
print("monthly corr short vs long(book) = %.2f" % mm.corr().iloc[0, 1])
