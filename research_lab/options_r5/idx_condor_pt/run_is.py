"""
run_is.py -- all 60 pre-registered configs on the IN-SAMPLE window (2021-01-01..2023-12-31) at 1x and 2x
slippage, then the pre-registered selection rule. No 2024+ price is visible (hard guard below).

ai_assisted: true

Outputs: is_results.csv, is_trades_all.csv, is_equity_all.csv, selection.json, run_is.out (stdout)
"""
import json
import os
import sys
import time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as CM  # noqa: E402
import configs as C  # noqa: E402
import icp_engine as E  # noqa: E402
import icp_lib as IL  # noqa: E402


def main():
    pre = CM.check_prereg()
    t0 = time.time()
    datas, sess = IL.load_all("r5")
    for D in datas.values():                         # hard guard: the IS run never sees 2024+ dates
        D.dates = [d for d in D.dates if d <= CM.IS_TO]
        D.dates_set = set(D.dates)
    G = C.grid()
    assert sorted(G) == sorted(pre["configs"]), "grid differs from prereg"
    rows, all_tr, all_eq = [], [], []
    for cid, cfg in G.items():
        res = {}
        for lab, slip in (("1x", C.SLIP_1X), ("2x", C.SLIP_2X)):
            tr, eq, meta = E.run(datas, cfg, CM.IS_FROM, CM.IS_TO, sess=sess, slip=slip, end_label="split_end")
            st = E.stats(tr, eq, CM.IS_FROM, CM.IS_TO)
            res[lab] = (tr, eq, meta, st)
            if not tr.empty:
                all_tr.append(tr.drop(columns=["net_raw"]).assign(config=cid, slippage=lab, split="IS"))
            all_eq.append(pd.DataFrame({"date": eq.index, "equity": eq.values, "config": cid, "slippage": lab}))
        st1, st2 = res["1x"][3], res["2x"][3]
        meta = res["1x"][2]
        el = CM.is_eligible(st1, st2)
        y = st1["years"]
        drops = {s: dict(liquidity=sk.get("liquidity", 0), screens=sk.get("screens", 0),
                         build=sum(v for k, v in sk.items() if k.startswith("build:")))
                 for s, sk in meta["skips"].items()}
        row = dict(config=cid, **cfg["axes"], trades=st1["trades"], trades_per_year=st1["trades_per_year"],
                   win=st1["win"], pf=st1["pf"], net=st1["net"], pct_per_year=st1["pct_per_year"],
                   net_2x=st2["net"], win_2x=st2["win"], max_dd=st1["max_dd"], worst_month=st1["worst_month"],
                   worst_month_closed=st1["worst_month_closed"], worst_month_mtm=st1["worst_month_mtm"],
                   worst_trade=st1["worst_trade"], avg_win=st1["avg_win"], avg_loss=st1["avg_loss"],
                   pts=st1["pts"], stops=st1["stops"], expiries=st1["expiries"],
                   net_2021=y.get("2021", {}).get("net", 0.0), net_2022=y.get("2022", {}).get("net", 0.0),
                   net_2023=y.get("2023", {}).get("net", 0.0), peak_margin=round(meta["peak_margin"], 0),
                   max_open=meta["max_open"], attempts=json.dumps(meta["attempts"]), drops=json.dumps(drops),
                   skips=json.dumps(meta["skips"]), **el)
        rows.append(row)
        print(f"{cid:26s} tr {row['trades']:3d} ({row['trades_per_year']:4.1f}/yr) win {row['win']:5.1f} "
              f"net {row['net']:9,.0f} ({row['pct_per_year']:5.1f}%/yr) 2x {row['net_2x']:9,.0f} "
              f"dd {row['max_dd']:8,.0f} wm {row['worst_month']:8,.0f} yrs {row['net_2021']:8,.0f} "
              f"{row['net_2022']:8,.0f} {row['net_2023']:8,.0f} {'ELIGIBLE' if el['eligible'] else ''}", flush=True)

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(HERE, "is_results.csv"), index=False)
    pd.concat(all_tr, ignore_index=True).to_csv(os.path.join(HERE, "is_trades_all.csv"), index=False)
    pd.concat(all_eq, ignore_index=True).to_csv(os.path.join(HERE, "is_equity_all.csv.gz"), index=False)

    # ------------------------------------------------------------------ pre-registered selection rule
    df["worst_year"] = df[["net_2021", "net_2022", "net_2023"]].min(axis=1)
    elig = df[df["eligible"]].sort_values(["net", "win", "worst_year"], ascending=False)
    if len(elig):
        sel, note = elig.iloc[0]["config"], "best IS net among IS-eligible configs"
    else:
        f1 = df[(df["win"] >= 70.0) & (df["net"] > 0)].sort_values(["net", "win"], ascending=False)
        f2 = df[df["net"] > 0].sort_values(["net", "win"], ascending=False)
        f3 = df.sort_values(["net", "win"], ascending=False)
        if len(f1):
            sel, note = f1.iloc[0]["config"], "NO config IS-eligible; fallback F1: best IS net among win>=70% & net>0"
        elif len(f2):
            sel, note = f2.iloc[0]["config"], "NO config IS-eligible; fallback F2: best IS net among net>0"
        else:
            sel, note = f3.iloc[0]["config"], "NO config IS-eligible; fallback F3: best IS net overall"
    elig_cols = ["config", "net", "win", "trades", "max_dd", "worst_month"]
    flags = [c for c in df.columns if c.startswith("E") and "_" in c]
    out = dict(selected=sel, note=note, n_eligible=int(df["eligible"].sum()),
               eligible_ranked=elig[elig_cols].to_dict("records"),
               flag_counts={f: int(df[f].sum()) for f in flags},
               selected_row=df[df["config"] == sel].iloc[0].drop(["skips"]).to_dict())
    json.dump(out, open(os.path.join(HERE, "selection.json"), "w"), indent=1, default=str)
    print(f"\nIS-eligibility flag counts (of {len(df)}): {out['flag_counts']}")
    print("SELECTED:", sel, "--", note, "| eligible:", out["n_eligible"])
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
