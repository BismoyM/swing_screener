"""
diag.py -- DEV ONLY.  (1) engine validation: my feature code + kit.sim must reproduce the live selective-strength
trades on DEV (trades_locked_from_2022-11-01.csv, 327 trades, +Rs63,371).  (2) regression: the selected grid config
is unchanged after adding the diagnostic switches.  (3) the 5 pre-registered diagnostics D1..D5 on the selected
config.  Writes diag_dev.csv.
"""
import json
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pb_core as pb  # noqa: E402
from probe_decision import load_feat  # noqa: E402
from grid import stats  # noqa: E402
kit = pb.kit


def main():
    data = kit.load()
    feat = load_feat(data)
    dev = kit.days(data, "DEV")
    cache = pb.DayCache(data)
    rows = []

    # (1) validation against the live engine's own trades
    live = dict(rs=0.04, rvol=3, gate="up", lim="vwap", z=0, market=True, rest=False, tgt=None, stop=3.0, k=2)
    tr = pb.run(data, feat, live, dev, cache)
    ref = pd.read_csv(os.path.join(pb.LAB, "trades_locked_from_2022-11-01.csv"))
    ref = ref[(ref["date"] >= kit.PERIODS["DEV"][0]) & (ref["date"] <= kit.PERIODS["DEV"][1])]
    a = tr[["date", "sym", "net_0.0003"]].merge(ref[["date", "sym", "net_0.0003"]], on=["date", "sym"], how="outer",
                                                  suffixes=("_mine", "_live"), indicator=True)
    both = a[a["_merge"] == "both"]
    print(f"VALIDATION live config on DEV: mine n={len(tr)} net={tr['net_0.0003'].sum():,.0f} | live n={len(ref)} "
          f"net={ref['net_0.0003'].sum():,.0f} | matched {len(both)}, max |diff| "
          f"{(both['net_0.0003_mine'] - both['net_0.0003_live']).abs().max():.2f}, only-mine "
          f"{(a['_merge'] == 'left_only').sum()}, only-live {(a['_merge'] == 'right_only').sum()}")
    s, _ = stats(tr.assign(filled=True))
    rows.append(dict(run="V0_live_selective_strength", **s))

    # (2) regression of the selected config
    sel = json.load(open(os.path.join(HERE, "selection.json")))
    g = pd.read_csv(os.path.join(HERE, "grid_dev.csv")).set_index("config").loc[sel["config"]]
    base = dict(rs=float(g["rs"]) if "rs" in g else None)
    tiers = {"rs2_rv2": (0.02, 2), "rs4_rv3": (0.04, 3)}
    rs, rv = tiers[sel["config"][:7]]
    cfg = dict(rs=rs, rvol=rv, gate=g["gate"], lim=g["lim"], z=float(g["z"]), tgt="hodf", f=float(g["f"]),
               stop=float(g["stop"]), k=2)
    assert pb.cfg_name(cfg) == sel["config"], (pb.cfg_name(cfg), sel["config"])
    tr_all = pb.run(data, feat, cfg, dev, cache, keep_unfilled=True)
    s, _ = stats(tr_all)
    assert s["n"] == sel["dev"]["n"] and abs(s["net"] - sel["dev"]["net"]) < 1, (s, sel["dev"])
    print(f"REGRESSION selected {sel['config']}: n={s['n']} net={s['net']:,} (grid: {sel['dev']['n']}, {sel['dev']['net']:,})")
    rows.append(dict(run=f"SEL_{sel['config']}", **s))

    # (3) pre-registered diagnostics
    diags = {
        "D1_touch_fill": {**cfg, "tick": 0.0},
        "D2_market_control": {**cfg, "market": True},
        "D3_no_target": {**cfg, "tgt": None},
        "D4_window_1200": {**cfg, "last": kit.close_slot("1200")},
        "D5_top1": {**cfg, "k": 1},
    }
    for name, c in diags.items():
        tr_all = pb.run(data, feat, c, dev, cache, keep_unfilled=True)
        s, _ = stats(tr_all)
        rows.append(dict(run=name, **s))
    out = pd.DataFrame(rows)
    out.to_csv(os.path.join(HERE, "diag_dev.csv"), index=False)
    cols = ["run", "orders", "n", "fill_rate", "win", "net", "net_2x", "pf", "t_day", "months_pos", "gross_bps",
            "pct_target", "pct_stop", "pct_eod"]
    print(out[cols].to_string(index=False))


if __name__ == "__main__":
    main()
