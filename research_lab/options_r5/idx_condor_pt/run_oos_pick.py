"""
run_oos_pick.py -- the ONE out-of-sample pass, for the pre-registered pick only (selection.json).

ai_assisted: true

  * writes oos_pass.started (timestamp) first; refuses to run twice (oos_pick.json present)
  * pick on OOS 2024-01-01..2026-09-18 at 1x and 2x slippage (positions open on 2026-09-18 close at
    that day's marks); the pick is re-run on IS (1x) and must equal run_is.py's trades
  * PASS-BAR criteria 1-5 and the 2x half of criterion 6 (the neighbour half is post-pick: postpick.py)
Outputs: oos_pick.json, trades.csv (pick, IS+OOS, 1x), trades_2x.csv, equity_pick.csv, run_oos_pick.out
"""
import json
import os
import sys
from datetime import datetime

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as CM  # noqa: E402
import configs as C  # noqa: E402
import icp_engine as E  # noqa: E402
import icp_lib as IL  # noqa: E402

COLS = ["split", "symbol", "signal_date", "entry_date", "exit_date", "expiry", "window", "entry_no",
        "sess_entry", "dte_entry", "legs", "lots", "lot_size", "units", "credit", "credit_rs", "exit_cost",
        "exit_cost_rs", "gross", "charges", "net", "reason", "max_loss", "margin", "margin_base", "width",
        "spot_entry", "spot_exit", "settle_src", "iv", "rv", "vrp", "missing_marks", "stop_checks"]


def main():
    CM.check_prereg()
    dry = "--dry" in sys.argv                    # code-path test on IS dates only (dry_ files)
    P = CM.pfx(dry)
    O_FROM, O_TO = CM.oos_window(dry)
    if not dry and os.path.exists(os.path.join(HERE, "oos_pick.json")):
        raise SystemExit("the OOS pass for the pick has already been run (oos_pick.json exists)")
    sel = json.load(open(os.path.join(HERE, "selection.json")))
    pick = sel["selected"]
    if not dry:
        with open(os.path.join(HERE, "oos_pass.started"), "w") as fh:
            fh.write(f"{datetime.now().astimezone().isoformat(timespec='seconds')} pick={pick}\n")
    cfg = C.grid()[pick]
    datas, sess = IL.load_all("r5")
    if dry:
        for D in datas.values():
            D.dates = [d for d in D.dates if d <= CM.IS_TO]
            D.dates_set = set(D.dates)
    res = {}
    for lab, slip in (("1x", C.SLIP_1X), ("2x", C.SLIP_2X)):
        res[("IS", lab)] = E.run(datas, cfg, CM.IS_FROM, CM.IS_TO, sess=sess, slip=slip, end_label="split_end")
        res[("OOS", lab)] = E.run(datas, cfg, O_FROM, O_TO, sess=sess, slip=slip, end_label="data_end")
    st = {k: E.stats(v[0], v[1], *((CM.IS_FROM, CM.IS_TO) if k[0] == "IS" else (O_FROM, O_TO)))
          for k, v in res.items()}
    # consistency with run_is.py
    ist = pd.read_csv(os.path.join(HERE, "is_trades_all.csv"))
    ist = ist[(ist["config"] == pick) & (ist["slippage"] == "1x")]
    same = len(ist) == len(res[("IS", "1x")][0]) and \
        abs(ist["net"].sum() - res[("IS", "1x")][0]["net"].sum()) < 1
    print(f"IS re-run equals run_is.py: {same}")
    year_net = {}
    for k in (("IS", "1x"), ("OOS", "1x")):
        for y, v in st[k]["years"].items():
            if dry and k[0] == "OOS":
                continue
            year_net[y] = year_net.get(y, 0.0) + v["net"]
    checks, verdict_wo_neigh = CM.pass_bar(st[("IS", "1x")], st[("OOS", "1x")], st[("OOS", "2x")], year_net)
    tr = pd.concat([res[("IS", "1x")][0].assign(split="IS"), res[("OOS", "1x")][0].assign(split="OOS")],
                   ignore_index=True)
    tr[COLS].to_csv(os.path.join(HERE, P + "trades.csv"), index=False)
    tr2 = pd.concat([res[("IS", "2x")][0].assign(split="IS"), res[("OOS", "2x")][0].assign(split="OOS")],
                    ignore_index=True)
    tr2[COLS].to_csv(os.path.join(HERE, P + "trades_2x.csv"), index=False)
    eqi, eqo = res[("IS", "1x")][1], res[("OOS", "1x")][1]
    mi, mo = res[("IS", "1x")][2]["margin"], res[("OOS", "1x")][2]["margin"]
    pd.DataFrame({"date": list(eqi.index) + list(eqo.index),
                  "split": ["IS"] * len(eqi) + ["OOS"] * len(eqo),
                  "equity_in_split": list(eqi.values) + list(eqo.values),
                  "reserved_margin": list(mi.values) + list(mo.values)}).to_csv(
        os.path.join(HERE, P + "equity_pick.csv"), index=False)
    out = dict(pick=pick, note=sel["note"], run_at=datetime.now().astimezone().isoformat(timespec="seconds"),
               is_rerun_equal=bool(same), stats={f"{a}_{b}": v for (a, b), v in st.items()},
               meta={f"{a}_{b}": dict(skips=v[2]["skips"], attempts=v[2]["attempts"],
                                       peak_margin=v[2]["peak_margin"], max_open=v[2]["max_open"])
                     for (a, b), v in res.items()},
               year_net=year_net, checks_pre_neighbours=checks)
    json.dump(out, open(os.path.join(HERE, P + "oos_pick.json"), "w"), indent=1, default=str)
    print("=" * 100)
    print(f"PICK {pick}  ({sel['note']})")
    for k in (("IS", "1x"), ("IS", "2x"), ("OOS", "1x"), ("OOS", "2x")):
        s = st[k]
        print(f"  {k[0]:3s} {k[1]}: trades {s['trades']} ({s['trades_per_year']}/yr) win {s['win']}% net {s['net']:,.0f} "
              f"({s['pct_per_year']}%/yr) PF {s['pf']} maxDD {s['max_dd']:,.0f} worst month {s['worst_month']:,.0f} "
              f"(closed {s['worst_month_closed']:,.0f} / MTM {s['worst_month_mtm']:,.0f}) worst trade {s['worst_trade']:,.0f} "
              f"avg win {s['avg_win']:,.0f} avg loss {s['avg_loss']:,.0f} pt/stop/expiry {s['pts']}/{s['stops']}/{s['expiries']}")
    print("  calendar years (exit year):", {y: round(v) for y, v in sorted(year_net.items())})
    print("  PASS-BAR criteria 1-5 + 2x half of 6 (neighbour half pending, post-pick):")
    for k, v in checks.items():
        print(f"     {'ok ' if v else 'NO '} {k}")
    print("done")


if __name__ == "__main__":
    main()
