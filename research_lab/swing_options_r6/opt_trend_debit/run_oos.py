import json, sys, random; sys.path.insert(0, "."); import engine as E, optkit as ok, pandas as pd
OOS = ok.OOS_RANGE; IS = ok.IS_RANGE
pick = json.load(open("selection.json"))["config"]
rows = {}; pick_tr = None
for c in E.GRID:
    tr, daily, _ = E.run_alloc(E.sims_for(c, *OOS), *OOS)
    s = E.stats(tr, daily, *OOS); rows[E.cid(c)] = s
    if E.cid(c) == pick: pick_tr, pick_daily, pc = tr, daily, c
pd.DataFrame([dict(config=k, **v) for k, v in rows.items()]).to_csv("oos_results_all.csv", index=False)
pick_tr.to_csv("oos_pick_trades.csv", index=False)
nb = [rows[E.cid(n)]["net"] for n in E.neighbours(pc)]
plateau = 100 * sum(v > 0 for v in nb) / len(nb)
tr2, d2, _ = E.run_alloc(E.sims_for(pc, *OOS, slip=2.0), *OOS)
# live mirror
live = rows["W|w2|pt0.5|s0.4"]
# random control
random.seed(7); S = ok.sessions(); days = [d for d in S if OOS[0] <= d <= OOS[1]]
actual = rows[pick]["net"]; nets = []
for k in range(300):
    sims = []
    for sym in E.SYMS:
        ch, _ = E.chain(sym); n = int((pick_tr["symbol"] == sym).sum())
        cands = []
        while len(cands) < n:
            x = E.build_cand(ch, random.choice(days), random.choice([1, -1]), pc)
            if x: cands.append(x)
        sims += ok.simulate(ch, cands, E.rules(pc))
    t, d, _ = E.run_alloc(sims, *OOS); nets.append(float(t["net"].sum()) if len(t) else 0.0)
p = (1 + sum(v >= actual for v in nets)) / (1 + len(nets))
out = dict(pick=pick, oos=rows[pick], plateau_pct=plateau, nbr_oos_nets=nb, oos_net_2x=float(tr2["net"].sum()),
           live_mirror_oos=live, random_p=p, random_mean=sum(nets) / len(nets),
           yearly=pick_tr.assign(y=pick_tr.exit_date.str[:4]).groupby("y")["net"].agg(["count", "sum"]).round().to_dict())
json.dump(out, open("oos_result.json", "w"), indent=1, default=float); print(json.dumps(out, indent=1, default=float))
