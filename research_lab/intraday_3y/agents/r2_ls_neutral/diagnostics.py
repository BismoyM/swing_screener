"""
diagnostics.py -- pre-registered diagnostics, run AFTER the freeze and the single B run (never used to choose).

1. pure signal (no stops, no costs): pick's return from the entry open to the 15:10 close minus NIFTY's over the
   same window, long and short legs, per 12-month block, for all 24 stage-1 entry configs
2. frozen rule: 5-minute-late entry; net without the 3 best days; exit-reason shares; long / short legs alone
3. random-pair benchmark (20 seeds): same days, same n, sizes and exits, random names from the guarded universe
4. the full 43-config grid on B (and A+B), information only
Writes diag_*.csv / diagnostics.json.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lsn_core as L  # noqa: E402

kit = L.kit
data = kit.load()
ctx = L.Ctx(data)
sel = json.load(open(os.path.join(HERE, "selection.json")))
FROZEN = sel["frozen"]
A, B = L.period_days(data, "A"), L.period_days(data, "B")
ALL = A + B
EX = L.EXIT_SLOT
out = {}


def last_close(d, s):
    c = np.asarray(data.C[d, : EX + 1, s], dtype=np.float64)
    ok = np.where(np.isfinite(c))[0]
    return float(c[ok[-1]]) if len(ok) else np.nan


def nifty_window(d, e):
    no = float(data.NO[d, e])
    nc = np.asarray(data.NC[d, : EX + 1], dtype=np.float64)
    ok = np.where(np.isfinite(nc))[0]
    if not (np.isfinite(no) and no > 0 and len(ok)):
        return np.nan
    return float(nc[ok[-1]]) / no - 1


# ---------- 1. pure signal ----------
rows = []
for t in L.T_GRID:
    k = kit.close_slot(t)
    e = k + 1
    for Y in L.Y_GRID:
        for X in L.X_GRID:
            for N in L.N_GRID:
                for d in ALL:
                    longs, shorts, n_ret = L.candidates(ctx, d, k, X, Y)
                    n = min(N, len(longs), len(shorts))
                    if n == 0:
                        continue
                    nw = nifty_window(d, e)
                    for side, picks in (("long", longs[:n]), ("short", shorts[:n])):
                        for s, rel, rv in picks:
                            en = float(data.O[d, e, s])
                            ex = last_close(d, s)
                            if not (np.isfinite(en) and en > 0 and np.isfinite(ex) and np.isfinite(nw)):
                                continue
                            r = ex / en - 1
                            sgn = 1 if side == "long" else -1
                            rows.append(dict(t=t, Y=Y, X=X, N=N, date=data.dates[d], block=L.block_of(data.dates[d]),
                                             side=side, raw_bps=1e4 * sgn * r, rel_bps=1e4 * sgn * (r - nw)))
ps = pd.DataFrame(rows)
g = ps.groupby(["t", "Y", "X", "N", "side", "block"])["rel_bps"].mean().unstack("block").round(1)
g["ALL"] = ps.groupby(["t", "Y", "X", "N", "side"])["rel_bps"].mean().round(1)
g.to_csv(os.path.join(HERE, "diag_pure_signal.csv"))
# per pair-day spread (long raw - short raw = market-neutral), averaged over legs per side
pair = (ps.groupby(["t", "Y", "X", "N", "date", "block", "side"])["raw_bps"].mean().unstack("side").dropna())
pair["spread_bps"] = pair["long"] + pair["short"]          # short already signed (profit of the short)
sp = pair.groupby(["t", "Y", "X", "N", "block"])["spread_bps"].mean().unstack("block").round(1)
sp["ALL"] = pair.groupby(["t", "Y", "X", "N"])["spread_bps"].mean().round(1)
sp.to_csv(os.path.join(HERE, "diag_pure_spread.csv"))
print("PURE SIGNAL: leg return vs NIFTY from entry open to 15:10 close, bps (no stops, no costs)")
print(g.to_string())
print("\nPURE SPREAD per pair-day (long leg + short leg, bps, no costs; cost hurdle ~29-33 bps at 0.03%/side)")
print(sp.to_string())

# ---------- 2. frozen rule variants ----------
tr = pd.read_csv(os.path.join(HERE, "frozen_all_trades.csv"))
late = L.run(ctx, FROZEN, ALL, delay=1)
dfr = L.day_frame(tr)
best3 = dfr.nlargest(3, "net_0.0003")
v = dict(base=L.stats(tr), late_entry=L.stats(late),
         without_best3_days_net=round(float(dfr["net_0.0003"].sum() - best3["net_0.0003"].sum())),
         best3_days=best3.to_dict("records"),
         reasons=tr["reason"].value_counts().to_dict(),
         long_only=kit.summary(tr[tr["side"] == "long"]), short_only=kit.summary(tr[tr["side"] == "short"]))
for p, idx in (("A", A), ("B", B)):
    lt = late[late["date"].isin([data.dates[i] for i in idx])]
    v[f"late_{p}"] = L.stats(lt)
out["frozen_variants"] = v
print("\nFROZEN variants:", json.dumps({k: v[k] for k in ("late_A", "late_B", "without_best3_days_net", "reasons")},
                                       default=str, indent=0))

# ---------- 3. random-pair benchmark ----------
traded = {(r["date"]): int(r["n_pairs"]) for _, r in tr.iterrows()}
date_idx = {x: i for i, x in enumerate(data.dates)}
k = kit.close_slot(FROZEN["t"])
res = []
for seed in range(20):
    rng = np.random.default_rng(1000 + seed)

    def picker(d, kk, lp, sp_, n):
        gg = L.guarded(ctx, d, kk)
        base, r, rel, rv, n_ret = gg
        okl = np.where(base & (r < L.MAX_DAY_RET))[0]
        oks = np.where(base & (r > -L.MAX_DAY_RET))[0]
        ls = rng.choice(okl, size=n, replace=False)
        rest = np.setdiff1d(oks, ls)
        ss = rng.choice(rest, size=n, replace=False)
        return [(int(s), float(rel[s]), float(rv[s])) for s in ls], [(int(s), float(rel[s]), float(rv[s])) for s in ss]

    days_tr = sorted(date_idx[x] for x in traded)
    rt = L.run(ctx, FROZEN, days_tr, picker=picker)
    for p, idx in (("A", set(A)), ("B", set(B))):
        sub = rt[rt["date"].isin([data.dates[i] for i in idx])]
        res.append(dict(seed=seed, period=p, net=float(sub["net_0.0003"].sum()), legs=len(sub),
                        day_win=L.stats(sub)["day_win"], gross_bps=float(sub["ret_bps"].mean())))
rp = pd.DataFrame(res)
rp.to_csv(os.path.join(HERE, "diag_random_pairs.csv"), index=False)
rule_net = {p: float(tr[tr["date"].isin([data.dates[i] for i in idx])]["net_0.0003"].sum()) for p, idx in (("A", A), ("B", B))}
rsum = {}
for p in ("A", "B"):
    x = rp[rp["period"] == p]
    rsum[p] = dict(rule_net=round(rule_net[p]), random_mean=round(x["net"].mean()), random_p10=round(x["net"].quantile(0.1)),
                   random_p90=round(x["net"].quantile(0.9)), share_random_beating_rule=float((x["net"] >= rule_net[p]).mean()),
                   random_day_win=round(x["day_win"].mean(), 1), random_gross_bps=round(x["gross_bps"].mean(), 1))
out["random_pairs"] = rsum
print("\nRANDOM PAIRS (20 seeds):", json.dumps(rsum, indent=0))

# ---------- 4. full grid on B and on A+B (info only) ----------
grid = []
estar = sel["estar"]
cfgs = [dict(t=t, Y=Y, X=X, N=N, ks=3, tg=None) for t in L.T_GRID for Y in L.Y_GRID for X in L.X_GRID for N in L.N_GRID]
cfgs += [dict(estar, ks=ks, tg=tg) for ks in L.KS_GRID for tg in L.TG_GRID if not (ks == 3 and tg is None)]
for c in cfgs:
    t_all = L.run(ctx, c, ALL)
    for p, idx in (("B", B), ("ALL", ALL)):
        sub = t_all[t_all["date"].isin([data.dates[i] for i in idx])] if p == "B" else t_all
        s = L.stats(sub)
        grid.append(dict(name=L.cfg_name(c), period=p, days=s["days"], legs=s["n"], net=s["net"], net_2x=s["net_2x"],
                         pf=s["pf"], day_win=s["day_win"], leg_win=s["win"], t_day=s["t_day"],
                         long_net=s["long_net"], short_net=s["short_net"]))
gb = pd.DataFrame(grid)
gb.to_csv(os.path.join(HERE, "diag_grid_B_and_all.csv"), index=False)
print("\nFULL GRID on B (info only, after the freeze):")
print(gb[gb["period"] == "B"].to_string(index=False))
print("\nFULL GRID on A+B (info only):")
print(gb[gb["period"] == "ALL"].to_string(index=False))
out["grid_B_positive"] = int((gb[gb["period"] == "B"]["net"] > 0).sum())
out["grid_ALL_positive"] = int((gb[gb["period"] == "ALL"]["net"] > 0).sum())
out["grid_B_positive_2x"] = int((gb[gb["period"] == "B"]["net_2x"] > 0).sum())
with open(os.path.join(HERE, "diagnostics.json"), "w") as f:
    json.dump(out, f, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x))
print(f"\nconfigs positive on B: {out['grid_B_positive']}/43 (2x slip: {out['grid_B_positive_2x']}/43); "
      f"on A+B: {out['grid_ALL_positive']}/43")
