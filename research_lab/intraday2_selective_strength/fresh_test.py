"""
fresh_test.py -- FRESH HOLDOUT (2026-09-19 .. 2026-11-02, Yahoo 5-min; 2026-11-03 = live
session excluded). Runs ONLY the config locked in lock.json, with the same sel_core code
(hash-checked against the lock), and writes fresh_result.json. Nothing here feeds back
into the choice.

Data: the Yahoo bulk 5-min pull already on disk from today's early-strength fresh test
(intraday_v2.yahoo_5m(nifty500 + NIFTY, period="60d"), read-only) is reused, so no network
call is made; only if it is missing/incomplete is the single allowed bulk download done,
saved here as yahoo_5m.pkl.

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 fresh_test.py
"""
import os
import sys
import json
import hashlib
import warnings
from datetime import datetime

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sel_core as sc   # noqa: E402

FRESH = ("2026-09-19", "2026-11-02")
REUSE = ("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength/fresh_oos/"
         "yahoo_5m.pkl")
MINE = os.path.join(HERE, "yahoo_5m.pkl")
REF_TRADES = ("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength/fresh_oos/"
              "trades_yahoo_2026-09-19_2026-11-02.csv")


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def usable(data):
    if not isinstance(data, dict) or "__NIFTY__" not in data or len(data) < 450:
        return False
    nd = set(data["__NIFTY__"].index.normalize().strftime("%Y-%m-%d"))
    return "2026-09-08" in nd and "2026-11-02" in nd


def load_yahoo():
    for path in (MINE, REUSE):
        if os.path.exists(path):
            data = pd.read_pickle(path)
            if usable(data):
                return data, path
    sys.path.insert(0, sc.REPO)
    import intraday_v2 as v2
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        data = v2.yahoo_5m(v2.nifty500_symbols() + ["__NIFTY__"], period="60d")   # the one allowed fetch
    pd.to_pickle(data, MINE)
    return data, MINE


def show(tag, m):
    print(f"  {tag}: n={m['n']} win={m['win']}% PF={m['pf']} net={m['net']:.0f} net@2xslip={m['net_2x']:.0f} "
          f"gross(0-cost)={m['gross']:.0f} gross_bps={m['gross_bps']} ex-top3={m['net_ex_top3']:.0f} "
          f"days={m['days']} t_day={m['t_day']} maxDD={m['maxdd']:.0f}")


def main():
    with open(os.path.join(HERE, "lock.json")) as fh:
        lock = json.load(fh)
    assert sha(os.path.join(HERE, "sel_core.py")) == lock["sha256"]["sel_core.py"], "sel_core.py changed since lock"
    cfg = lock["config"]
    print(f"locked config: {lock['chosen']}  (locked {lock['locked_at']})")

    raw, src = load_yahoo()
    print(f"yahoo source: {src}  symbols={len(raw)}")
    frames = {k: v for k, v in raw.items() if k != "__NIFTY__"}
    p = sc.build_panel(frames, raw["__NIFTY__"], end=FRESH[1])
    sc.save_panel(p, os.path.join(HERE, "panel_fresh.npz"))
    data = sc.Data(p)
    days = [i for i, d in enumerate(data.dates) if FRESH[0] <= d <= FRESH[1]]
    print(f"panel: {data.S} symbols, {data.D} days {data.dates[0]}..{data.dates[-1]}; "
          f"fresh days={len(days)} {data.dates[days[0]]}..{data.dates[days[-1]]}")
    nb = (~np.isnan(p["NC"])).sum(1)
    have = ~np.isnan(p["C"][days])
    present = have.any(1)
    print(f"  data QA: NIFTY bars/day min={nb[days].min()} median={np.median(nb[days])}; "
          f"stocks/day median={np.median(present.sum(1))}; missing bar frac @10:25={1 - have[:, 14][present].mean():.4f} "
          f"@10:30={1 - have[:, 15][present].mean():.4f} @15:10={1 - have[:, 71][present].mean():.4f}")

    # pipeline check on the fresh panel: the reference base early-strength rule should reproduce
    # the validated Yahoo fresh backtest (87 trades, net -4,520 @0.03%)
    ref_cfg = dict(mode="fixed", t="1015", rs=1e-12, rvol=None, k=3, atr=3, mkt="all", tgt=None, size="fixedk")
    rt = sc.run(data, ref_cfg, days)
    rm = sc.metrics(rt)
    ref = pd.read_csv(REF_TRADES)
    ref = ref[ref.slip == 0.0003]
    common = rt.set_index(["date", "sym"]).index.intersection(ref.set_index(["date", "sym"]).index)
    print(f"pipeline check (base rule): mine n={rm['n']} net={rm['net']:.0f} | reference n={len(ref)} "
          f"net={ref.net.sum():.0f} | same picks {len(common)}")

    # ---------------- THE decisive run
    tr = sc.run(data, cfg, days)
    m = sc.metrics(tr, slip=0.0003)
    print("\nFRESH result, locked config:")
    show("0.03%/side", m)
    print("  calendar months:", sc.calendar_months(tr))
    if len(tr):
        print("  exits:", tr["reason"].value_counts().to_dict(), " avg notional", round(tr["notional"].mean()))
        print(tr[["date", "sym", "entry", "exit", "shares", "reason", "ret_bps", "net_0.0003", "rel", "rvol",
                  "n_ret"]].round(2).to_string(index=False))
    passed = bool(m["n"] > 0 and m["net"] > 0 and m["pf"] > 1.05)
    print(f"\nFRESH gate (net>0 and PF>1.05): {'PASS' if passed else 'FAIL'}")
    tr.to_csv(os.path.join(HERE, f"trades_FRESH_{lock['chosen']}.csv"), index=False)

    # ---------------- info only, AFTER the verdict (cannot change the choice)
    info = {}
    print("\n[info only, post-verdict] IS plateau neighbours + info variants on the fresh window:")
    for name in list(lock["plateau_neighbours"]) + list(lock["info_variants"]):
        c = dict(cfg)
        for part in name.split("_"):
            if part.startswith("scan"):
                c.update(mode="scan", t0=part[4:8], t1=part[9:13])
            elif part.startswith("t") and part[1:].isdigit():
                c["t"] = part[1:]
            elif part.startswith("rs"):
                c["rs"] = float(part[2:]) / 100
            elif part.startswith("rv"):
                c["rvol"] = float(part[2:])
            elif part.startswith("k") and part[1:].isdigit():
                c["k"] = int(part[1:])
            elif part.startswith("atr"):
                c["atr"] = float(part[3:])
            elif part in ("up", "all"):
                c["mkt"] = part
        assert sc.cfg_name(c) == name, (name, sc.cfg_name(c))
        mi = sc.metrics(sc.run(data, c, days))
        info[name] = {k: mi[k] for k in ("n", "win", "pf", "net", "net_2x", "gross")}
        print(f"   {name:<40} n={mi['n']:3d} pf={mi['pf']:.3f} net={mi['net']:>8.0f} "
              f"net2x={mi['net_2x']:>8.0f} gross={mi['gross']:>8.0f}")

    out = {"run_at": datetime.now().isoformat(timespec="seconds"), "locked_config": lock["chosen"],
           "lock_sha256": sha(os.path.join(HERE, "lock.json")), "yahoo_source": src,
           "fresh_days": len(days), "metrics_0.03": m, "calendar_months": sc.calendar_months(tr),
           "fresh_gate_pass": passed, "pipeline_check_base_rule": {"mine_n": rm["n"], "mine_net": rm["net"],
                                                                  "ref_n": int(len(ref)), "ref_net": float(ref.net.sum()),
                                                                  "same_picks": int(len(common))},
           "info_neighbours_post_verdict": info}
    with open(os.path.join(HERE, "fresh_result.json"), "w") as fh:
        json.dump(out, fh, indent=1, default=float)
    print("\nfresh_result.json written")


if __name__ == "__main__":
    main()
