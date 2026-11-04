"""Check 3b: fill realism variants on the SAME picks (DEV / HOLDOUT / SEEN)."""
import functools, json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v, kit
HERE = os.path.dirname(os.path.abspath(__file__))
CFG = dict(k=11, X=0.03, Y=3.0, katr=2.0, tgt=1.0, top=1, gate="down")
variants = {
    "kit.sim (claimed)": {},
    "independent sim, touch": dict(simfn=functools.partial(v.sim_strict, target_mode="touch")),
    "target needs trade-through 1 tick": dict(simfn=functools.partial(v.sim_strict, target_mode="through", tick=0.05)),
    "target needs trade-through 2 ticks": dict(simfn=functools.partial(v.sim_strict, target_mode="through", tick=0.10)),
    "no target fill on entry bar": dict(simfn=functools.partial(v.sim_strict, target_on_entry_bar=False)),
    "entry 5 min late (open slot 13)": dict(entry_delay=1),
    "entry 10 min late (open slot 14)": dict(entry_delay=2),
}
res = {}
for name, kw in variants.items():
    cfg = dict(CFG); cfg.update(kw)
    row = {}
    for p in ("DEV", "HOLDOUT", "SEEN"):
        tr = v.run(v.period(p), **cfg)
        s = v.summ(tr)
        row[p] = {k: s[k] for k in ("n", "win", "net", "net_2x", "pf", "t_day", "gross_bps")}
    res[name] = row
    print(f"{name:38s}", " | ".join(f"{p}: n={row[p]['n']} win={row[p]['win']} net={row[p]['net']} 2x={row[p]['net_2x']} pf={row[p]['pf']} t={row[p]['t_day']}" for p in row))
# extra adverse slippage on the HOLDOUT trades (both legs), from the claimed trade list
tr = pd.read_csv(os.path.join(HERE, "my_final_trades.csv"))
from intraday_paper_engine import calculate_intraday_charges
for p in ("DEV", "HOLDOUT", "SEEN"):
    t = tr[tr.period == p]
    out = []
    for sl in (0.0, 0.0003, 0.0005, 0.0006, 0.0010):
        net = []
        for _, r in t.iterrows():
            sf, bf = r["entry"] * (1 - sl), r["exit"] * (1 + sl)
            net.append(r["shares"] * (sf - bf) - calculate_intraday_charges(bf, sf, r["shares"])["total"])
        out.append(f"{sl*100:.2f}%: {sum(net):,.0f}")
    print(p, "net vs slippage/side:", " | ".join(out))
# break-even slippage per side for HOLDOUT
t = tr[tr.period == "HOLDOUT"]
def net_at(sl):
    return sum(r["shares"] * (r["entry"] * (1 - sl) - r["exit"] * (1 + sl)) - calculate_intraday_charges(r["exit"] * (1 + sl), r["entry"] * (1 - sl), r["shares"])["total"] for _, r in t.iterrows())
lo, hi = 0.0, 0.002
for _ in range(40):
    mid = (lo + hi) / 2
    lo, hi = (mid, hi) if net_at(mid) > 0 else (lo, mid)
print("HOLDOUT break-even slippage per side: %.4f%%" % (100 * lo))
# claimed HOLDOUT stats
w = t[t["net_0.0003"] > 0]["net_0.0003"]; l = t[t["net_0.0003"] <= 0]["net_0.0003"]
print("HOLDOUT avg win %.0f avg loss %.0f ratio %.2f breakeven win%% %.1f" % (w.mean(), -l.mean(), -l.mean() / w.mean(), 100 * (-l.mean()) / (w.mean() - l.mean())))
json.dump(res, open(os.path.join(HERE, "check3b_fills.json"), "w"), indent=1)
