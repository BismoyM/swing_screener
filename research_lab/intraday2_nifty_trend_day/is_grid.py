"""
is_grid.py -- IN-SAMPLE ONLY (NIFTY 50 index 5-min, 2026-03-18 .. 2026-09-17) grid for the
NIFTY trend-day continuation family. Index = proxy for NIFTYBEES. No fresh data is read here.

Grid (24 configs, declared before any result was seen):
  A: entry bar in {10:30, 11:00, 12:00} (decision on the close of the bar before it)
     x X (day return from prior close) in {0.00%, 0.25%, 0.50%}
     x stop in {twap, lod};  near-high tolerance N = 0.25%
  B: first close above the prior session high with decision bar 11:00..13:55
     x X in {0.00%, 0.25%, 0.50%} x stop in {twap, lod}
Selection rule (declared before running):
  1. eligible = trades >= 60, net > 0, PF > 1.10, >= 4 of 6 anchored months positive,
     net > 0 at doubled slippage, net > 0 without the top 3 trades (all IS, base slip 0.01%).
  2. rank eligible configs by IS net (base slippage); walk the ranking and pick the first
     whose one-step neighbours are ALL net-positive: grid neighbours (adjacent X, adjacent
     entry time for A; same family & stop) plus extra neighbours evaluated on demand
     (A: N in {0.15%, 0.40%};  B: start 10:30/11:30, end 13:25/14:25).
  3. if nothing qualifies, lock the highest-IS-net config anyway, flagged IS_FAIL, so the
     fresh window still yields an honest number.
Writes is_grid.csv, is_neighbours.csv, trades_IS_<chosen>.csv and lock.json.
"""
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trend_core as tc  # noqa: E402

GRID = []
for entry in ("10:30", "11:00", "12:00"):
    for X in (0.0, 0.0025, 0.005):
        for stop in ("twap", "lod"):
            GRID.append(dict(fam="A", entry=entry, X=X, N=0.0025, stop=stop))
for X in (0.0, 0.0025, 0.005):
    for stop in ("twap", "lod"):
        GRID.append(dict(fam="B", b_start="11:00", b_end="13:55", X=X, stop=stop))

ENTRIES = ["10:30", "11:00", "12:00"]
XS = [0.0, 0.0025, 0.005]


def evaluate(cfg, days, g):
    t = tc.run_config(cfg, days, g, d0=tc.IS_START, d1=tc.IS_END, exec_scale=tc.IS_PROXY_SCALE)
    if t.empty:
        return {"name": tc.cfg_name(cfg), "trades": 0, "net": 0}, t
    b = t[t.slip == tc.SLIP]
    s = tc.stats(b, tc.IS_MONTHS)
    s2 = tc.stats(t[t.slip == 2 * tc.SLIP])
    s0 = round(b.gross.sum())
    row = {"name": tc.cfg_name(cfg), **{k: v for k, v in s.items() if k != "cal_month_net"},
           "net_2xslip": s2["net"], "gross_0cost": s0, "cal_month_net": s["cal_month_net"]}
    return row, b


def eligible(r):
    return (r["trades"] >= 60 and r["net"] > 0 and r["pf"] > 1.10 and r.get("months_pos", 0) >= 4
            and r["net_2xslip"] > 0 and r["net_ex_top3"] > 0)


def grid_neighbours(cfg):
    out = []
    xi = XS.index(cfg["X"])
    for dx in (-1, 1):
        if 0 <= xi + dx < len(XS):
            out.append({**cfg, "X": XS[xi + dx]})
    if cfg["fam"] == "A":
        ei = ENTRIES.index(cfg["entry"])
        for de in (-1, 1):
            if 0 <= ei + de < len(ENTRIES):
                out.append({**cfg, "entry": ENTRIES[ei + de]})
    return out


def extra_neighbours(cfg):
    if cfg["fam"] == "A":
        return [{**cfg, "N": 0.0015}, {**cfg, "N": 0.0040}]
    return [{**cfg, "b_start": "10:30"}, {**cfg, "b_start": "11:30"},
            {**cfg, "b_end": "13:25"}, {**cfg, "b_end": "14:25"}]


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def main():
    df = tc.load_is_index()
    days, g = tc.to_grid(df)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    rows, trades = [], {}
    for cfg in GRID:
        r, b = evaluate(cfg, days, g)
        r["eligible"] = eligible(r) if r["trades"] else False
        rows.append(r)
        trades[r["name"]] = b
    res = pd.DataFrame(rows)
    cols = ["name", "trades", "win%", "pf", "net", "gross_0cost", "avg_gross_bp", "net_2xslip",
            "net_ex_top3", "months_pos", "month_net", "per_day_t", "maxdd", "stops", "eligible"]
    print("=== IS grid (base slippage 0.01%/side; NIFTY index as NIFTYBEES proxy) ===")
    print(res[cols].to_string(index=False))
    res.to_csv(os.path.join(HERE, "is_grid.csv"), index=False)
    configs_tried = len(GRID)
    by_name = {tc.cfg_name(c): c for c in GRID}
    resd = {r["name"]: r for r in rows}

    ranked = sorted((r for r in rows if r["eligible"]), key=lambda r: -r["net"])
    neigh_rows, chosen, plateau = [], None, None
    for r in ranked:
        cfg = by_name[r["name"]]
        gn = [resd[tc.cfg_name(n)] for n in grid_neighbours(cfg)]
        ok = all(x["net"] > 0 for x in gn)
        extra = []
        if ok:
            for n in extra_neighbours(cfg):
                er, _ = evaluate(n, days, g)
                configs_tried += 1
                extra.append(er)
            ok = all(x["net"] > 0 for x in extra)
        for x in gn:
            neigh_rows.append({"candidate": r["name"], "kind": "grid", **{k: x.get(k) for k in cols if k in x}})
        for x in extra:
            neigh_rows.append({"candidate": r["name"], "kind": "extra", **{k: x.get(k) for k in cols if k in x}})
        if ok:
            chosen = cfg
            plateau = {"grid": [(x["name"], x["net"]) for x in gn],
                       "extra": [(x["name"], x["net"]) for x in extra]}
            break
    status = "IS_PASS" if chosen else "IS_FAIL"
    if chosen is None:
        best = max(rows, key=lambda r: r["net"])
        chosen = by_name[best["name"]]
        gn = [resd[tc.cfg_name(n)] for n in grid_neighbours(chosen)]
        extra = []
        for n in extra_neighbours(chosen):
            er, _ = evaluate(n, days, g)
            configs_tried += 1
            extra.append(er)
        for x in gn:
            neigh_rows.append({"candidate": best["name"], "kind": "grid", **{k: x.get(k) for k in cols if k in x}})
        for x in extra:
            neigh_rows.append({"candidate": best["name"], "kind": "extra", **{k: x.get(k) for k in cols if k in x}})
        plateau = {"grid": [(x["name"], x["net"]) for x in gn],
                   "extra": [(x["name"], x["net"]) for x in extra]}
    if neigh_rows:
        nr = pd.DataFrame(neigh_rows)
        print("\n=== neighbour checks ===")
        print(nr.to_string(index=False))
        nr.to_csv(os.path.join(HERE, "is_neighbours.csv"), index=False)
    name = tc.cfg_name(chosen)
    trades[name].to_csv(os.path.join(HERE, f"trades_IS_{name}.csv"), index=False)
    print(f"\nconfigs tried: {configs_tried}   status: {status}   chosen: {name}")
    print("chosen IS stats:", json.dumps({k: v for k, v in resd[name].items()}, default=str))
    print("plateau:", plateau)

    fresh_files = sorted(os.listdir(os.path.join(HERE, "fresh_data")))
    lock = {
        "locked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": status, "chosen_name": name, "chosen_cfg": chosen,
        "is_stats": resd[name], "plateau": plateau, "configs_tried_is": configs_tried,
        "selection_rule": "eligible on all IS criteria; highest IS net whose one-step neighbours "
                          "(grid + extra) are all net-positive; else highest IS net flagged IS_FAIL",
        "fresh_protocol": {
            "window": ["2026-09-19", "2026-11-02"],
            "signal_series": "^NSEI 5-min (Yahoo), same definitions as IS (prev close = last 5-min "
                             "close of the previous session)",
            "execution_series": "NIFTYBEES.NS 5-min (Yahoo): entry = entry-bar Open, stop checked on "
                                "NIFTYBEES bar Low from the entry bar, exit at the 15:10 bar close",
            "stop_mapping": "stop_etf = entry_etf * stop_idx / index Open of the entry bar",
            "notional": tc.NOTIONAL, "slippage_per_side": [tc.SLIP, 2 * tc.SLIP],
            "pass_rule": "fresh net after costs (0.01%/side) > 0 and PF > 1.05",
        },
        "fresh_data_dir_listing_at_lock": fresh_files,
        "sha256": {"trend_core.py": sha(os.path.join(HERE, "trend_core.py")),
                   "is_grid.py": sha(os.path.join(HERE, "is_grid.py"))},
    }
    if fresh_files:
        print("WARNING: fresh_data/ not empty at lock time:", fresh_files)
    with open(os.path.join(HERE, "lock.json"), "w") as fh:
        json.dump(lock, fh, indent=1, default=str)
    print("lock written:", os.path.join(HERE, "lock.json"))


if __name__ == "__main__":
    main()
