"""
putwrite_backtest.py -- directional defined-risk premium selling on NIFTY / BANKNIFTY.

ai_assisted: true

Family: options_putwrite. Bull put credit spreads (and bear call spreads) gated by
trend (close vs SMA) and/or a VRP gate (ATM IV - 20d RV), weekly or monthly cycles,
wing always bought. Benchmark = zero; PASS needs Sharpe > 0.5 in IS and OOS.

PRE-REGISTERED PROTOCOL (written before any result was seen):
  Stage 1 (30 configs)  U x Gate x k
      U    : NIFTY-weekly, NIFTY-monthly, BANKNIFTY-monthly
             (BANKNIFTY weeklies were discontinued Nov-2024 -> not a consistent
              strategy across IS/OOS, excluded from selection)
      Gate : G0 PUT always (no gate)            G1 PUT if close>SMA50
             G2 PUT if close>SMA50 else CALL    G3 PUT if VRP>=0
             G4 PUT if close>SMA50 and VRP>=0
      k    : short strike 0.5 or 1.0 SD OTM;  wing fixed at +0.5 SD; hold to expiry
  Selection (IS ONLY): eligible = IS trades >= 30 (weekly) or >= 20 with >= 24
      monthly periods (monthly). Pick the (U, Gate) cell with the best MEAN IS daily
      Sharpe over both k (robustness to strike distance), then the k with the
      higher IS Sharpe inside it.
  Stage 2 (<= 9 configs) neighbours of the chosen config, one parameter at a time:
      k +/- 0.25, wing 0.25 / 1.0, SMA 20 / 100 (if trend-gated),
      VRP -0.02 / +0.02 (if VRP-gated), 2x-credit stop (EOD, exec next close).
  Reference (not selectable): the live VRP iron condor (BANKNIFTY, IV-RV>=5,
      1 SD shorts, +0.5 SD wings, 2x stop, nearest expiry DTE 2-8 re-checked
      daily) re-run in THIS engine (next-close fill, FSP settlement); plus the
      original vrp_backtest.py numbers for the same rule.

Run:
  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 \
      research_lab/options_putwrite/putwrite_backtest.py
"""
import os
import sys
import json
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import numpy as np            # noqa: E402
import pandas as pd           # noqa: E402

import putwrite_lib as L      # noqa: E402

OUT = _HERE
pd.set_option("display.width", 260)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_colwidth", 60)

UNIVERSE = [("NIFTY", "W"), ("NIFTY", "M"), ("BANKNIFTY", "M")]
GATES = {
    "G0_put_always":      dict(mode="PUT", sma=None, vrp=None),
    "G1_put_sma50":       dict(mode="PUT", sma=50, vrp=None),
    "G2_both_sma50":      dict(mode="BOTH", sma=50, vrp=None),
    "G3_put_vrp0":        dict(mode="PUT", sma=None, vrp=0.0),
    "G4_put_sma50_vrp0":  dict(mode="PUT", sma=50, vrp=0.0),
}
KS = [0.5, 1.0]
BASE = dict(w=0.5, stop=None)

books = {}


def book(sym):
    if sym not in books:
        books[sym] = L.Book(sym)
    return books[sym]


def evaluate(name, cfg, keep=None):
    b = book(cfg["sym"])
    pnl, tr = L.run(b, cfg)
    row = dict(name=name, **{k: cfg.get(k) for k in ("sym", "cycle", "mode", "k", "w", "sma",
                                                      "vrp", "stop")})
    for tag, (a, z) in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE)):
        st = L.period_stats(pnl, tr, a, z)
        for kk, vv in st.items():
            row[f"{tag}_{kk}"] = vv
    if keep is not None:
        keep[name] = (pnl, tr)
    return row


def eligible(r):
    if r["cycle"] == "W":
        return r.get("IS_trades", 0) >= 30
    return r.get("IS_trades", 0) >= 20 and r.get("IS_months", 0) >= 24


def passes(r):
    """Full PASS test of a single config (both periods)."""
    ok_n = lambda p: (r.get(f"{p}_trades", 0) >= 30) or (
        r.get(f"{p}_trades", 0) >= 20 and r.get(f"{p}_months", 0) >= 24)
    return bool(r.get("IS_sharpe", -9) > 0.5 and r.get("OOS_sharpe", -9) > 0.5
                and r.get("IS_ret_pct", -1) > 0 and r.get("OOS_ret_pct", -1) > 0
                and ok_n("IS") and ok_n("OOS"))


IS_COLS = ["name", "sym", "cycle", "mode", "k", "w", "sma", "vrp", "stop", "IS_trades",
           "IS_ret_pct", "IS_cagr_pct", "IS_sharpe", "IS_sharpe_m", "IS_maxdd_pct",
           "IS_win_pct", "IS_pf", "IS_avgR", "IS_net_ex_top2_rs"]
OOS_COLS = ["name", "OOS_trades", "OOS_ret_pct", "OOS_cagr_pct", "OOS_sharpe", "OOS_sharpe_m",
            "OOS_maxdd_pct", "OOS_win_pct", "OOS_pf", "OOS_avgR", "OOS_net_ex_top2_rs"]


def main():
    t0 = time.time()
    keep = {}
    n_cfg = 0

    # ------------------------------------------------------------------ stage 1
    rows = []
    for sym, cyc in UNIVERSE:
        for gname, g in GATES.items():
            for k in KS:
                name = f"{sym}-{cyc}|{gname}|k{k}"
                cfg = dict(sym=sym, cycle=cyc, k=k, **BASE, **g)
                rows.append(evaluate(name, cfg, keep))
                n_cfg += 1
    s1 = pd.DataFrame(rows)
    s1["cell"] = s1["name"].str.rsplit("|", n=1).str[0]
    s1["eligible"] = s1.apply(eligible, axis=1)
    s1.to_csv(os.path.join(OUT, "stage1_grid.csv"), index=False)
    print(f"[stage1] {len(s1)} configs in {time.time()-t0:.1f}s\n")
    print("STAGE 1 -- IN-SAMPLE ONLY (2021-01-01..2023-12-31)")
    print(s1[IS_COLS + ["eligible"]].to_string(index=False))

    # ------------------------------------------------------------------ selection (IS only)
    cells = (s1.groupby("cell")
             .apply(lambda g: pd.Series({"mean_IS_sharpe": g["IS_sharpe"].mean(),
                                         "all_eligible": bool(g["eligible"].all())}),
                    include_groups=False)
             .reset_index())
    cells = cells[cells["all_eligible"]].sort_values("mean_IS_sharpe", ascending=False)
    print("\nCELL RANKING (mean IS Sharpe over k=0.5/1.0; eligible cells only)")
    print(cells.to_string(index=False))
    best_cell = cells.iloc[0]["cell"]
    inside = s1[s1["cell"] == best_cell].sort_values("IS_sharpe", ascending=False)
    chosen = inside.iloc[0]
    chosen_cfg = dict(sym=chosen["sym"], cycle=chosen["cycle"], mode=chosen["mode"],
                      k=float(chosen["k"]), w=float(chosen["w"]),
                      sma=None if pd.isna(chosen["sma"]) else int(chosen["sma"]),
                      vrp=None if pd.isna(chosen["vrp"]) else float(chosen["vrp"]),
                      stop=None)
    with open(os.path.join(OUT, "chosen_config.json"), "w") as f:
        json.dump(dict(name=chosen["name"], cfg=chosen_cfg,
                       IS_sharpe=float(chosen["IS_sharpe"]),
                       selected_on="IS only (mean-of-cell rule)"), f, indent=2)
    print(f"\nCHOSEN (IS only): {chosen['name']}  IS Sharpe {chosen['IS_sharpe']}  "
          f"IS trades {chosen['IS_trades']}  -> {chosen_cfg}")

    # ------------------------------------------------------------------ stage 2 neighbours
    nb = []
    for dk in (-0.25, +0.25):
        kk = round(chosen_cfg["k"] + dk, 2)
        if kk > 0:
            nb.append((f"k{kk}", dict(chosen_cfg, k=kk)))
    for ww in (0.25, 1.0):
        nb.append((f"w{ww}", dict(chosen_cfg, w=ww)))
    if chosen_cfg["sma"]:
        for n in (20, 100):
            nb.append((f"sma{n}", dict(chosen_cfg, sma=n)))
    if chosen_cfg["vrp"] is not None:
        for v in (chosen_cfg["vrp"] - 0.02, chosen_cfg["vrp"] + 0.02):
            nb.append((f"vrp{v:+.2f}", dict(chosen_cfg, vrp=round(v, 4))))
    nb.append(("stop2x", dict(chosen_cfg, stop=2.0)))
    rows2 = [evaluate(f"CHOSEN|{chosen['name']}", chosen_cfg, keep)]
    for tag, cfg in nb:
        rows2.append(evaluate(f"nbr|{tag}", cfg, keep))
        n_cfg += 1
    s2 = pd.DataFrame(rows2)
    s2["PASS"] = s2.apply(passes, axis=1)
    s2.to_csv(os.path.join(OUT, "stage2_neighbours.csv"), index=False)

    # ------------------------------------------------------------------ reference IC
    ref_rows = []
    ic_cfg = dict(sym="BANKNIFTY", cycle="W", mode="IC", k=1.0, w=0.5, sma=None, vrp=0.05,
                  stop=2.0, daily_entry=True, min_dte_w=2, max_dte=8)
    ref_rows.append(evaluate("REF|BANKNIFTY IC vrp>=5 (this engine)", ic_cfg, keep))
    n_cfg += 1
    ref = pd.DataFrame(ref_rows)

    # ------------------------------------------------------------------ OOS reveal
    print("\n" + "=" * 100)
    print("OUT-OF-SAMPLE (2024-01-01..2026-09-18) -- revealed after the IS choice above")
    s1o = s1[["name"] + IS_COLS[9:12] + ["IS_sharpe"] + OOS_COLS[1:]].copy()
    s1o["PASS"] = s1.apply(passes, axis=1)
    print("\nStage 1, all configs (IS Sharpe shown for reference):")
    print(s1o[["name", "IS_trades", "IS_sharpe", "OOS_trades", "OOS_ret_pct", "OOS_sharpe",
               "OOS_maxdd_pct", "OOS_pf", "PASS"]].to_string(index=False))
    print("\nStage 2, chosen config + neighbours (IS and OOS):")
    print(s2[["name", "k", "w", "sma", "vrp", "stop", "IS_trades", "IS_ret_pct", "IS_sharpe",
              "IS_maxdd_pct", "OOS_trades", "OOS_ret_pct", "OOS_sharpe", "OOS_maxdd_pct",
              "PASS"]].to_string(index=False))
    print("\nReference iron condor in this engine:")
    print(ref[["name", "IS_trades", "IS_ret_pct", "IS_sharpe", "IS_maxdd_pct", "IS_pf",
               "OOS_trades", "OOS_ret_pct", "OOS_sharpe", "OOS_maxdd_pct",
               "OOS_pf"]].to_string(index=False))

    # ------------------------------------------------------------------ chosen detail
    pnl, tr = keep[f"CHOSEN|{chosen['name']}"]
    tr.to_csv(os.path.join(OUT, "chosen_trades.csv"), index=False)
    pnl.to_frame("pnl_rs").to_csv(os.path.join(OUT, "chosen_daily_pnl.csv"))
    tr["year"] = tr["entry"].str[:4]
    print("\nChosen config: per-year net P&L (Rs, risk Rs 20k/trade on Rs 10L) and trades")
    print(tr.groupby("year").agg(trades=("net", "size"), net=("net", "sum"),
                                 win=("net", lambda x: round(100 * (x > 0).mean(), 1)),
                                 worstR=("R", "min")).to_string())
    for tag, (a, z) in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE)):
        t = tr[(tr["entry"] >= a) & (tr["entry"] <= z)]
        if len(t):
            srt = t["net"].sort_values(ascending=False)
            print(f"  {tag}: total {t['net'].sum():,.0f}  top1 {srt.iloc[0]:,.0f}  top2 "
                  f"{srt.iloc[:2].sum():,.0f}  ex-top2 {t['net'].sum()-srt.iloc[:2].sum():,.0f}  "
                  f"worst {srt.iloc[-1]:,.0f}  max-loss trades {(t['R'] < -0.9).sum()}")

    print(f"\nTOTAL CONFIGS RUN (stage1 + stage2 + reference): {n_cfg}   "
          f"elapsed {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
