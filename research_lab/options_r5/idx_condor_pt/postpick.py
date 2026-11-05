"""
postpick.py -- POST-PICK DIAGNOSTICS (run only after run_oos_pick.py; nothing here can change the pick).

ai_assisted: true

  1. whole 60-config grid on OOS at 1x and 2x slippage -> oos_grid_postpick.csv; Spearman rank correlation
     IS net vs OOS net (and IS win vs OOS win) over the 60 configs; per-axis main effects
  2. the pick's lattice neighbours (one step on one axis; configs.neighbours) on OOS at 1x
     -> neighbours_postpick.csv; second half of PASS-BAR criterion 6 (majority OOS net-positive)
  3. sensitivities of the pick (IS and OOS): t+1 entry (next settle, same strikes); margin without the
     expiry-day ELM add-on; NIFTY+BANKNIFTY only -> sensitivities_postpick.csv
  4. entries dropped by the screens for the pick, per index -> screens_drops.csv
Outputs also: postpick.json, postpick.out (stdout)
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as CM  # noqa: E402
import configs as C  # noqa: E402
import icp_engine as E  # noqa: E402
import icp_lib as IL  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_rows", 200)


def spearman(a, b):
    a, b = pd.Series(a).rank(), pd.Series(b).rank()
    return float(np.corrcoef(a, b)[0, 1])


def main():
    CM.check_prereg()
    dry = "--dry" in sys.argv                    # code-path test on IS dates only (dry_ files)
    P = CM.pfx(dry)
    O_FROM, O_TO = CM.oos_window(dry)
    pk = json.load(open(os.path.join(HERE, P + "oos_pick.json")))
    pick = pk["pick"]
    isr = pd.read_csv(os.path.join(HERE, "is_results.csv")).set_index("config")
    datas, sess = IL.load_all("r5")
    if dry:
        for D in datas.values():
            D.dates = [d for d in D.dates if d <= CM.IS_TO]
            D.dates_set = set(D.dates)
    G = C.grid()
    print("=" * 110)
    print("POST-PICK DIAGNOSTIC 1: whole grid on OOS 2024-01-01..2026-09-18 (NOT used for selection)")
    rows, all_tr = [], []
    for cid, cfg in G.items():
        r = dict(config=cid, **cfg["axes"])
        for lab, slip in (("1x", C.SLIP_1X), ("2x", C.SLIP_2X)):
            tr, eq, meta = E.run(datas, cfg, O_FROM, O_TO, sess=sess, slip=slip, end_label="data_end")
            st = E.stats(tr, eq, O_FROM, O_TO)
            if not tr.empty:
                all_tr.append(tr.drop(columns=["net_raw"]).assign(config=cid, slippage=lab, split="OOS"))
            if lab == "1x":
                y = st["years"]
                r.update(oos_trades=st["trades"], oos_tr_per_yr=st["trades_per_year"], oos_win=st["win"],
                         oos_net=st["net"], oos_pct_yr=st["pct_per_year"], oos_pf=st["pf"], oos_dd=st["max_dd"],
                         oos_wm=st["worst_month"], oos_2024=y.get("2024", {}).get("net", 0.0),
                         oos_2025=y.get("2025", {}).get("net", 0.0), oos_2026=y.get("2026", {}).get("net", 0.0))
            else:
                r["oos_net_2x"] = st["net"]
        r.update(is_trades=isr.loc[cid, "trades"], is_win=isr.loc[cid, "win"], is_net=isr.loc[cid, "net"],
                 is_net_2x=isr.loc[cid, "net_2x"], is_dd=isr.loc[cid, "max_dd"], is_eligible=bool(isr.loc[cid, "eligible"]))
        rows.append(r)
    g = pd.DataFrame(rows)
    g.to_csv(os.path.join(HERE, P + "oos_grid_postpick.csv"), index=False)
    pd.concat(all_tr, ignore_index=True).to_csv(os.path.join(HERE, P + "oos_trades_all_postpick.csv.gz"), index=False)
    show = ["config", "is_trades", "is_win", "is_net", "is_dd", "oos_trades", "oos_win", "oos_net", "oos_net_2x",
            "oos_dd", "oos_wm", "oos_2024", "oos_2025", "oos_2026"]
    print(g[show].round(1).to_string(index=False))
    rc_net = spearman(g["is_net"], g["oos_net"])
    rc_win = spearman(g["is_win"], g["oos_win"])
    print(f"\nSpearman rank corr IS net vs OOS net over {len(g)} configs: {rc_net:.2f};  IS win vs OOS win: {rc_win:.2f}")
    print(f"IS net > 0: {(g['is_net'] > 0).sum()}/{len(g)};  OOS net > 0: {(g['oos_net'] > 0).sum()}/{len(g)};  "
          f"OOS win >= 70%: {(g['oos_win'] >= 70).sum()}/{len(g)};  IS win >= 70%: {(g['is_win'] >= 70).sum()}/{len(g)}")
    print("\nPer-axis main effects (mean over configs at each level):")
    eff = []
    for ax in ("X", "W", "G", "S", "K", "T"):
        for lev, sub in g.groupby(ax):
            eff.append(dict(axis=ax, level=lev, n=len(sub), is_net=sub["is_net"].mean(), oos_net=sub["oos_net"].mean(),
                            is_win=sub["is_win"].mean(), oos_win=sub["oos_win"].mean(),
                            is_trades=sub["is_trades"].mean(), oos_trades=sub["oos_trades"].mean()))
    eff = pd.DataFrame(eff)
    eff.to_csv(os.path.join(HERE, P + "axis_effects_postpick.csv"), index=False)
    print(eff.round(1).to_string(index=False))

    print("=" * 110)
    print(f"POST-PICK DIAGNOSTIC 2: lattice neighbours of the pick {pick} on OOS (1x)")
    nrows = []
    for nb in C.neighbours(pick):
        cfg = C.cfg_of(nb)
        tr, eq, meta = E.run(datas, cfg, O_FROM, O_TO, sess=sess, slip=C.SLIP_1X, end_label="data_end")
        st = E.stats(tr, eq, O_FROM, O_TO)
        nrows.append(dict(neighbour=nb, in_grid=nb in G, oos_trades=st["trades"], oos_win=st["win"],
                          oos_net=st["net"], oos_dd=st["max_dd"], oos_wm=st["worst_month"]))
    nb = pd.DataFrame(nrows)
    nb.to_csv(os.path.join(HERE, P + "neighbours_postpick.csv"), index=False)
    print(nb.to_string(index=False))
    npos, nn = int((nb["oos_net"] > 0).sum()), len(nb)
    print(f"neighbours OOS net-positive: {npos}/{nn} -> majority: {npos > nn / 2}")

    print("=" * 110)
    print(f"POST-PICK DIAGNOSTIC 3: sensitivities of the pick {pick} (1x unless noted)")
    base = C.grid()[pick]
    variants = [("base", base, 0), ("t_plus_1_entry", base, 1),
                ("no_expiry_day_ELM", dict(base, expiry_extra=False), 0),
                ("NIFTY_BANKNIFTY_only", dict(base, syms=["NIFTY", "BANKNIFTY"]), 0)]
    srows = []
    for nm, cfg, lag in variants:
        for split, (a, b, lab) in (("IS", (CM.IS_FROM, CM.IS_TO, "split_end")), ("OOS", (O_FROM, O_TO, "data_end"))):
            tr, eq, meta = E.run(datas, cfg, a, b, sess=sess, slip=C.SLIP_1X, end_label=lab, entry_lag=lag)
            st = E.stats(tr, eq, a, b)
            srows.append(dict(variant=nm, split=split, trades=st["trades"], win=st["win"], net=st["net"],
                              pct_per_year=st["pct_per_year"], max_dd=st["max_dd"], worst_month=st["worst_month"],
                              worst_trade=st["worst_trade"], max_open=meta["max_open"]))
    sens = pd.DataFrame(srows)
    sens.to_csv(os.path.join(HERE, P + "sensitivities_postpick.csv"), index=False)
    print(sens.to_string(index=False))

    print("=" * 110)
    print(f"POST-PICK DIAGNOSTIC 4: entries the screens drop for the pick {pick} (gate-passing attempts)")
    drows = []
    for split in ("IS_1x", "OOS_1x"):
        m = pk["meta"][split]
        for s in C.INDICES:
            sk = m["skips"].get(s, {})
            att = m["attempts"].get(s, 0)
            gate_pass = att - sum(sk.get(k, 0) for k in ("no_rv", "no_atm", "gate"))
            liq, scr = sk.get("liquidity", 0), sk.get("screens", 0)
            bld = sum(v for k, v in sk.items() if k.startswith("build:"))
            drows.append(dict(split=split[:-3], index=s, attempt_days=att, no_rv=sk.get("no_rv", 0),
                              no_atm_iv=sk.get("no_atm", 0), gate_fail=sk.get("gate", 0), gate_pass=gate_pass,
                              dropped_vol_oi_floor=liq, dropped_price_screens=scr, dropped_structure=bld,
                              over_15k_one_lot=sk.get("one_lot_over_cap", 0), margin_full=sk.get("margin_cap", 0),
                              bad_credit=sk.get("bad_credit", 0), no_lot=sk.get("no_lot", 0)))
    dr = pd.DataFrame(drows)
    dr.to_csv(os.path.join(HERE, P + "screens_drops.csv"), index=False)
    print(dr.to_string(index=False))

    out = dict(pick=pick, spearman_is_oos_net=rc_net, spearman_is_oos_win=rc_win,
               oos_net_pos=int((g["oos_net"] > 0).sum()), is_net_pos=int((g["is_net"] > 0).sum()),
               n_configs=len(g), neighbours_pos=npos, neighbours_n=nn,
               neighbours_majority_pos=bool(npos > nn / 2))
    json.dump(out, open(os.path.join(HERE, P + "postpick.json"), "w"), indent=1)
    print("done")


if __name__ == "__main__":
    main()
