"""INFORMATION ONLY (run after lock.json): all 36 pre-registered configs over the whole design period, part B
metrics by ENTRY date 2024-11-01..2026-11-03. Cannot change the frozen rule. Writes info_grid_B.csv."""
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sp_core as sp  # noqa: E402


def main():
    data = sp.kit.load()
    pre = sp.load_pre(os.path.join(HERE, "pre_design.npz"))
    inds = {"C": sp.indicators(pre, "C"), "O": sp.indicators(pre, "O")}
    inds["L"] = inds["O"]
    ga = pd.read_csv(os.path.join(HERE, "grid_A.csv")).set_index("cid")
    rows = []
    for (X, T, S, R) in sp.GRID:
        cid = sp.config_id(X, T, S, R)
        tr = sp.simulate(data, pre, inds[T], X, T, S, R, K=5, start="2022-11-01")
        B = tr[tr.entry_date >= "2024-11-01"]
        A = tr[tr.entry_date <= "2024-10-31"]
        sb = sp.kit.summary(B)
        w = sp.per_window(B, "2024-11-01", "2026-11-03")
        rows.append(dict(cid=cid, A_n=len(A), A_net=round(A["net_0.0003"].sum()), A_matches_grid=int(round(A["net_0.0003"].sum())) == int(ga.loc[cid, "net"]),
                         B_n=sb["n"], B_win=sb["win"], B_net=sb["net"], B_net2x=sb["net_2x"], B_pf=sb["pf"],
                         B_mpos=sb["months_pos"], B_t=sb["t_day"], B_gross_bps=round(B.ret_bps.mean(), 1) if len(B) else None,
                         B_y1_net=int(w.net.iloc[0]), B_y2_net=int(w.net.iloc[1])))
        print(rows[-1], flush=True)
    g = pd.DataFrame(rows).sort_values("B_net", ascending=False)
    g.to_csv(os.path.join(HERE, "info_grid_B.csv"), index=False)
    pd.set_option("display.width", 250)
    print(g.to_string(index=False))
    print("\nconfigs with B net>0:", int((g.B_net > 0).sum()), "of", len(g), "; B net_2x>0:", int((g.B_net2x > 0).sum()),
          "; passing the full B bar:", int(((g.B_net > 0) & (g.B_net2x > 0) & (g.B_win >= 60) & (g.B_pf >= 1.15)
                                            & (g.B_mpos >= 55) & (g.B_t >= 1.0)).sum()))
    print("median B net:", g.B_net.median(), " median B win:", g.B_win.median(), " median B gross bps:", g.B_gross_bps.median())


if __name__ == "__main__":
    main()
