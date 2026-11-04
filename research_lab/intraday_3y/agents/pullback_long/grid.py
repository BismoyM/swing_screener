"""
grid.py -- the pre-registered 48-config DEV grid + the pre-registered selection rule (prereg.json).
Writes grid_dev.csv (one row per config), grid_trades_dev.csv.gz (all DEV trades, all configs) and selection.json.
DEV ONLY -- this script never touches HOLDOUT or SEEN days.
"""
import itertools
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pb_core as pb  # noqa: E402
from probe_decision import load_feat  # noqa: E402
kit = pb.kit

TIERS = [("A", 0.02, 2), ("B", 0.04, 3)]
GATES = ["all", "up"]
LIMS = [("hod", 1.5), ("vwap", 0.0), ("hod", 3.0)]        # ordered shallow -> deep
FS = [0.5, 1.0]
STOPS = [1.5, 3.0]


def configs():
    out = []
    for (ti, (tn, rs, rv)), (gi, g), (li, (lk, z)), (fi, f), (si, st) in itertools.product(
            enumerate(TIERS), enumerate(GATES), enumerate(LIMS), enumerate(FS), enumerate(STOPS)):
        out.append(dict(cfg=dict(rs=rs, rvol=rv, gate=g, lim=lk, z=z, tgt="hodf", f=f, stop=st, k=2),
                        pos=(ti, gi, li, fi, si), tier=tn))
    return out


def stats(tr_all):
    tr = tr_all[tr_all["filled"]].copy() if len(tr_all) else tr_all
    s = kit.summary(tr)
    s["orders"] = int(len(tr_all))
    s["fill_rate"] = round(100 * len(tr) / max(len(tr_all), 1), 1)
    if len(tr):
        s["gross_bps"] = round(float(tr["ret_bps"].mean()), 1)
        for r in ("target", "stop", "eod"):
            s[f"pct_{r}"] = round(100 * float((tr["reason"] == r).mean()), 1)
        s["avg_win"] = round(float(tr.loc[tr["net_0.0003"] > 0, "net_0.0003"].mean()), 0) if (tr["net_0.0003"] > 0).any() else 0
        s["avg_loss"] = round(float(tr.loc[tr["net_0.0003"] <= 0, "net_0.0003"].mean()), 0) if (tr["net_0.0003"] <= 0).any() else 0
    return s, tr


def select(df):
    """Pre-registered rule. df has columns pos (tuple), n, net, net_2x, pf, win."""
    pos2i = {p: i for i, p in enumerate(df["pos"])}
    nets = df["net"].values
    scores, nb_pos_share, nb_list = [], [], []
    for p in df["pos"]:
        nbs = []
        for dim in range(5):
            for step in (-1, 1):
                q = list(p)
                q[dim] += step
                q = tuple(q)
                if q in pos2i:
                    nbs.append(pos2i[q])
        nb_list.append(nbs)
        grp = [pos2i[p]] + nbs
        scores.append(float(np.mean(nets[grp])))
        nb_pos_share.append(float(np.mean(nets[nbs] > 0)))
    df = df.assign(score=np.round(scores, 0), nb_pos=np.round(nb_pos_share, 2), n_nb=[len(x) for x in nb_list])
    elig = (df["n"] >= 100) & (df["net"] > 0) & (df["net_2x"] > 0) & (df["pf"] >= 1.10) & (df["nb_pos"] >= 0.5)
    df = df.assign(eligible=elig)
    order = lambda x: x.sort_values(["score", "net", "n"], ascending=[False, False, True])
    if (elig & (df["win"] >= 60)).any():
        pick, how = order(df[elig & (df["win"] >= 60)]).iloc[0], "eligible with DEV win >= 60%: highest score"
    elif elig.any():
        pick, how = order(df[elig]).iloc[0], "no eligible config reached 60% wins: highest score among eligible"
    else:
        pick, how = order(df[df["n"] >= 100]).iloc[0], "DEV-FAIL: nothing eligible; highest score among n >= 100"
    return df, pick, how


def main():
    data = kit.load()
    feat = load_feat(data)
    dev = kit.days(data, "DEV")
    cache = pb.DayCache(data)
    rows, trades = [], []
    for c in configs():
        tr_all = pb.run(data, feat, c["cfg"], dev, cache, keep_unfilled=True)
        s, tr = stats(tr_all)
        name = pb.cfg_name(c["cfg"])
        rows.append(dict(config=name, tier=c["tier"], pos=c["pos"], **{k: c["cfg"][k] for k in ("gate", "lim", "z", "f", "stop")}, **s))
        if len(tr):
            trades.append(tr.assign(config=name))
        print(f"{name:32s} n={s['n']:4d} fill%={s['fill_rate']:5.1f} win={s['win']:5.1f} net={s['net']:>8,.0f} "
              f"net2x={s['net_2x']:>8,.0f} pf={s['pf']:4.2f} t={s['t_day']:5.2f} m+={s['months_pos']:5.1f} "
              f"gbps={s.get('gross_bps', 0):6.1f} tgt/stop/eod={s.get('pct_target', 0)}/{s.get('pct_stop', 0)}/{s.get('pct_eod', 0)}",
              flush=True)
    df = pd.DataFrame(rows)
    df, pick, how = select(df)
    df.drop(columns=["pos"]).assign(pos=[str(p) for p in df["pos"]]).to_csv(os.path.join(HERE, "grid_dev.csv"), index=False)
    pd.concat(trades).to_csv(os.path.join(HERE, "grid_trades_dev.csv.gz"), index=False)
    sel = dict(rule=how, config=pick["config"], score=float(pick["score"]),
               dev=dict(n=int(pick["n"]), win=float(pick["win"]), net=float(pick["net"]), net_2x=float(pick["net_2x"]),
                        pf=float(pick["pf"]), t_day=float(pick["t_day"]), months_pos=float(pick["months_pos"])),
               n_eligible=int(df["eligible"].sum()), n_eligible_win60=int((df["eligible"] & (df["win"] >= 60)).sum()))
    with open(os.path.join(HERE, "selection.json"), "w") as fh:
        json.dump(sel, fh, indent=1)
    print("\nSELECTION:", json.dumps(sel, indent=1))
    cols = ["config", "n", "win", "net", "net_2x", "pf", "t_day", "months_pos", "score", "nb_pos", "eligible"]
    print(df.sort_values("score", ascending=False)[cols].head(15).to_string(index=False))


if __name__ == "__main__":
    main()
