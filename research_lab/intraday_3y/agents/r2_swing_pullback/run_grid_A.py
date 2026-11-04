"""Part-A selection grid (prereg.json). Sessions used: 2022-10-03..2024-11-20 (warm-up + A + exits of A trades).
Only trades with ENTRY date 2022-11-01..2024-10-31 are scored. Writes grid_A.csv, grid_A_trades.csv.gz, selection.json."""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sp_core as sp  # noqa: E402

A_START, A_END, RUN_END = "2022-11-01", "2024-10-31", "2024-11-20"


def main():
    t0 = time.time()
    data = sp.kit.load()
    pre = sp.load_pre(os.path.join(HERE, "pre_design.npz"))
    assert pre.dates == data.dates
    inds = {"C": sp.indicators(pre, "C"), "O": sp.indicators(pre, "O")}
    inds["L"] = inds["O"]
    rows, all_tr = [], []
    for (X, T, S, R) in sp.GRID:
        cid = sp.config_id(X, T, S, R)
        tr = sp.simulate(data, pre, inds[T], X, T, S, R, K=5, start=A_START, end=RUN_END)
        trA = tr[(tr.entry_date >= A_START) & (tr.entry_date <= A_END)].copy() if len(tr) else tr
        sm = sp.kit.summary(trA)
        sm.update(cid=cid, X=X, T=T, S=("atr3" if S else "none"), R=R,
                  n_end=int((trA.reason == "end").sum()) if len(trA) else 0,
                  first_entry=trA.entry_date.min() if len(trA) else None,
                  avg_hold=round(float(trA.hold.mean()), 2) if len(trA) else None,
                  avg_ret_bps=round(float(trA.ret_bps.mean()), 1) if len(trA) else None)
        rows.append(sm)
        if len(trA):
            all_tr.append(trA.assign(cid=cid))
        print(f"{cid:24s} n={sm['n']:4d} win={sm['win']:5.1f} net={sm['net']:8d} net2x={sm['net_2x']:8d} "
              f"pf={sm['pf']:5.2f} mpos={sm['months_pos']:5.1f} t={sm['t_day']:5.2f} ({time.time()-t0:.0f}s)", flush=True)
    g = pd.DataFrame(rows)
    # plateau score over X-neighbours with the other dimensions fixed
    nb = {5: (5, 10), 10: (5, 10, 15), 15: (10, 15)}
    key = g.set_index(["X", "T", "S", "R"])
    plat, nbpos = [], []
    for _, r in g.iterrows():
        vals = [key.loc[(x, r["T"], r["S"], r["R"]), "net"] for x in nb[r["X"]]]
        others = [key.loc[(x, r["T"], r["S"], r["R"]), "net"] for x in nb[r["X"]] if x != r["X"]]
        plat.append(float(np.mean(vals)))
        nbpos.append(all(v > 0 for v in others))
    g["plateau"] = np.round(plat, 0)
    g["nb_pos"] = nbpos
    g["eligible"] = (g.n >= 100) & (g.win >= 60) & (g.net_2x > 0) & g.nb_pos
    g = g.sort_values("plateau", ascending=False)
    cols = ["cid", "X", "T", "S", "R", "n", "win", "net", "net_2x", "per_year", "months_pos", "worst_month", "pf",
            "t_day", "avg_hold", "avg_ret_bps", "plateau", "nb_pos", "eligible", "n_end", "first_entry"]
    g[cols].to_csv(os.path.join(HERE, "grid_A.csv"), index=False)
    pd.concat(all_tr).to_csv(os.path.join(HERE, "grid_A_trades.csv.gz"), index=False, compression="gzip")
    el = g[g.eligible]
    if len(el):
        pick = el.sort_values(["plateau", "win", "n"], ascending=[False, False, True]).iloc[0]
        rule = "eligible, highest plateau"
    else:
        pool = g[g.net_2x > 0] if (g.net_2x > 0).any() else g
        pick = pool.sort_values(["plateau", "win", "n"], ascending=[False, False, True]).iloc[0]
        rule = "FALLBACK: no eligible config; highest plateau among net_2x>0 (else all)"
    sel = dict(selected=pick["cid"], rule=rule, X=int(pick["X"]), T=pick["T"], S=pick["S"], R=pick["R"],
               A_metrics={k: (float(pick[k]) if isinstance(pick[k], (np.floating, float, np.integer, int)) else pick[k])
                          for k in ["n", "win", "net", "net_2x", "per_year", "months_pos", "worst_month", "pf",
                                    "t_day", "plateau"]},
               n_eligible=int(g.eligible.sum()), written=time.strftime("%Y-%m-%d %H:%M:%S"))
    with open(os.path.join(HERE, "selection.json"), "w") as f:
        json.dump(sel, f, indent=2)
    pd.set_option("display.width", 250)
    print(g[cols].to_string(index=False))
    print(json.dumps(sel, indent=2))


if __name__ == "__main__":
    main()
