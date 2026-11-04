"""
grid_A.py -- pre-registered grid on period A ONLY (2022-11-01..2024-10-31) + the selection rule (prereg.json).

Stage 1 (24 entry configs, fixed exits ks 3 / no target) -> E* by plateau mean with both A-years positive.
Stage 2 (20 exit configs on E*) -> FROZEN rule by the eligibility + plateau rule.
Writes grid_A.csv, selection.json, frozen_A_trades.csv. Never touches period B.
"""
import json
import os
import sys
import time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lsn_core as L  # noqa: E402

kit = L.kit
data = kit.load()
ctx = L.Ctx(data)
A = L.period_days(data, "A")
assert data.dates[A[0]] >= "2022-11-01" and data.dates[A[-1]] <= "2024-10-31"
MIN_DAYS = 150


def evaluate(cfg):
    tr = L.run(ctx, cfg, A)
    s = L.stats(tr)
    for b in ("A1", "A2"):
        a, z = L.PERIODS[b]
        sub = tr[(tr["date"] >= a) & (tr["date"] <= z)] if len(tr) else tr
        s[f"{b}_net"] = round(float(sub["net_0.0003"].sum())) if len(sub) else 0
    row = dict(name=L.cfg_name(cfg), **{k: (v if v is not None else "none") for k, v in cfg.items()}, **s)
    return row, tr


t0 = time.time()
rows, trades = [], {}
# ---------------- stage 1 ----------------
stage1 = [dict(t=t, Y=Y, X=X, N=N, ks=3, tg=None)
          for t in L.T_GRID for Y in L.Y_GRID for X in L.X_GRID for N in L.N_GRID]
for c in stage1:
    r, tr = evaluate(c)
    r["stage"] = 1
    rows.append(r)
    trades[r["name"]] = tr
    print(f"[s1] {r['name']:<40} days {r['days']:>3} legs {r['n']:>4} net {r['net']:>9,} net2x {r['net_2x']:>9,} "
          f"PF {r['pf']:<5} dayW {r['day_win']:>5} legW {r['win']:>5} A1 {r['A1_net']:>8,} A2 {r['A2_net']:>8,} "
          f"long {r['long_net']:>8,} short {r['short_net']:>8,}", flush=True)
s1 = pd.DataFrame(rows)


def s1_neighbours(c):
    out = []
    ti = L.T_GRID.index(c["t"])
    for dt in (-1, 1):
        if 0 <= ti + dt < len(L.T_GRID):
            out.append(dict(c, t=L.T_GRID[ti + dt]))
    out.append(dict(c, Y=[y for y in L.Y_GRID if y != c["Y"]][0]))
    out.append(dict(c, X=[x for x in L.X_GRID if x != c["X"]][0]))
    out.append(dict(c, N=[n for n in L.N_GRID if n != c["N"]][0]))
    return out


net_of = dict(zip(s1["name"], s1["net"]))
s1["plateau"] = [round(float(pd.Series([net_of[L.cfg_name(c)]] + [net_of[L.cfg_name(n)] for n in s1_neighbours(c)]).mean()))
                 for c in stage1]
q = s1[(s1["days"] >= MIN_DAYS) & (s1["A1_net"] > 0) & (s1["A2_net"] > 0)]
estar_rule = "highest plateau among >=150 days and both A-years positive"
if len(q) == 0:
    q = s1[s1["days"] >= MIN_DAYS]
    estar_rule = "FALLBACK (no config positive in both A-years): highest plateau among >=150 days"
best = q.sort_values(["plateau", "net"], ascending=False).iloc[0]
estar = [c for c in stage1 if L.cfg_name(c) == best["name"]][0]
print(f"\nE* = {best['name']}  plateau {best['plateau']:,}  ({estar_rule})\n", flush=True)

# ---------------- stage 2 ----------------
stage2 = [dict(estar, ks=ks, tg=tg) for ks in L.KS_GRID for tg in L.TG_GRID]
rows2 = []
for c in stage2:
    name = L.cfg_name(c)
    if name in trades:                       # E* itself (ks 3, no target)
        r = dict(s1[s1["name"] == name].iloc[0])
        r = {k: v for k, v in r.items() if k != "plateau"}
    else:
        r, tr = evaluate(c)
        trades[name] = tr
    r["stage"] = 2
    rows2.append(r)
    print(f"[s2] {r['name']:<40} days {r['days']:>3} legs {r['n']:>4} net {r['net']:>9,} net2x {r['net_2x']:>9,} "
          f"PF {r['pf']:<5} dayW {r['day_win']:>5} legW {r['win']:>5} A1 {r['A1_net']:>8,} A2 {r['A2_net']:>8,} "
          f"long {r['long_net']:>8,} short {r['short_net']:>8,}", flush=True)
s2 = pd.DataFrame(rows2)
net2 = dict(zip(s2["name"], s2["net"]))
KS_ORDER, TG_ORDER = L.KS_GRID, L.TG_GRID


def s2_neighbours(c):
    out = []
    ki, ti = KS_ORDER.index(c["ks"]), TG_ORDER.index(c["tg"])
    for dk in (-1, 1):
        if 0 <= ki + dk < len(KS_ORDER):
            out.append(dict(c, ks=KS_ORDER[ki + dk]))
    for dt in (-1, 1):
        if 0 <= ti + dt < len(TG_ORDER):
            out.append(dict(c, tg=TG_ORDER[ti + dt]))
    return out


s2["plateau2"] = [round(float(pd.Series([net2[L.cfg_name(c)]] + [net2[L.cfg_name(n)] for n in s2_neighbours(c)]).mean()))
                  for c in stage2]
s2["nbrs_all_pos"] = [all(net2[L.cfg_name(n)] > 0 for n in s2_neighbours(c)) for c in stage2]
s2["eligible"] = ((s2["net"] > 0) & (s2["net_2x"] > 0) & (s2["pf"] >= 1.10) & (s2["A1_net"] > 0)
                  & (s2["A2_net"] > 0) & (s2["days"] >= MIN_DAYS) & s2["nbrs_all_pos"])
el = s2[s2["eligible"]]
if len(el):
    hi = el[el["day_win"] >= 60]
    if len(hi):
        pick = hi.sort_values(["plateau2", "net"], ascending=False).iloc[0]
        rule = "eligible with A day-win >= 60%: highest plateau2"
    else:
        pick = el.sort_values(["plateau2", "net"], ascending=False).iloc[0]
        rule = "eligible (none with day-win >= 60%): highest plateau2"
    family_fails_A = False
else:
    pick = s2[s2["days"] >= MIN_DAYS].sort_values(["plateau2", "net"], ascending=False).iloc[0]
    rule = "NONE ELIGIBLE -> family FAILS on A; documented rule = highest plateau2 among >=150 days"
    family_fails_A = True
frozen = [c for c in stage2 if L.cfg_name(c) == pick["name"]][0]
print(f"\nFROZEN = {pick['name']}  ({rule})", flush=True)

grid = pd.concat([s1.assign(plateau2=None, nbrs_all_pos=None, eligible=None), s2], ignore_index=True)
grid.to_csv(os.path.join(HERE, "grid_A.csv"), index=False)
trades[pick["name"]].to_csv(os.path.join(HERE, "frozen_A_trades.csv"), index=False)
sel = dict(frozen=frozen, frozen_name=pick["name"], rule_applied=rule, family_fails_A=family_fails_A,
           estar=estar, estar_name=best["name"], estar_rule=estar_rule,
           eligible=list(el["name"]), A_result={k: (v.item() if hasattr(v, "item") else v)
                                                for k, v in pick.items()},
           configs_run=int(len(set(grid["name"]))), written=time.strftime("%Y-%m-%d %H:%M:%S"),
           note="Chosen on A only. B is run once for this rule in confirm_B.py; nothing is changed afterwards.")
with open(os.path.join(HERE, "selection.json"), "w") as f:
    json.dump(sel, f, indent=1, default=str)
print(f"\ndistinct configs run: {sel['configs_run']}  ({time.time() - t0:.0f}s)")
