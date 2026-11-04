"""explore_structure.py -- STRUCTURAL statistics only (no trade outcomes, no P&L), used to
design sizing / windows / liquidity rules BEFORE pre-registration.
ai_assisted: true

For every trading day and the front monthly expiry: DTE, clean ATM IV, RV20, VRP.
For days inside the candidate entry windows: would the 1.0/0.5 SD (and 1.25/0.5 SD) condor
build, its width, entry credit (settle, 1% slippage), 1-lot max loss, margin per lot, and the
volume / OI of its legs."""
import math
import sys

import numpy as np
import pandas as pd

import bmc_lib as L

WINDOWS = {"W1": (22, 35), "W2": (15, 21), "W3": (9, 14), "W4": (2, 8)}


def window_of(d_te):
    for w, (lo, hi) in WINDOWS.items():
        if lo <= d_te <= hi:
            return w
    return None


rows = []
for sym in sys.argv[1:] or ["BANKNIFTY", "NIFTY"]:
    D = L.MonthlyData(sym)
    for d in D.dates:
        e = D.front[d]
        if e is None:
            continue
        n = L.dte(d, e)
        w = window_of(n)
        rv = D.rv.get(d, np.nan)
        a = D.atm(d, e) if n >= 1 else None
        rec = dict(sym=sym, d=d, e=e, dte=n, win=w, rv=rv, iv=a[0] if a else np.nan,
                   year=d[:4])
        rec["vrp"] = rec["iv"] - rv
        if w is not None and a is not None:
            S = D.spot[d]
            iv = a[0]
            sd = S * iv * math.sqrt(max(n, 1) / 365.0)
            for tag, ssd in (("s10", 1.0), ("s125", 1.25)):
                legs, why = D.build(d, e, S, sd, ssd, 0.5, 0.0)
                rec[tag + "_why"] = why
                if legs is None:
                    continue
                px, vols, ois, lots = [], [], [], []
                for k, o, side in legs:
                    lg = D.leg(d, e, k, o)
                    px.append(lg[0]); vols.append(lg[1]); ois.append(lg[2]); lots.append(lg[3])
                credit = sum((-side) * L.slip_fill(p, 1.0, "SELL" if side < 0 else "BUY")
                             for (k, o, side), p in zip(legs, px))
                width = max(legs[2][0] - legs[0][0], legs[1][0] - legs[3][0])
                lot = lots[0]
                rec[tag + "_width"] = width
                rec[tag + "_credit"] = credit
                rec[tag + "_cw"] = credit / width
                rec[tag + "_ml_lot"] = (width - credit) * lot
                rec[tag + "_margin_lot2"] = width * lot + 0.02 * S * lot * 2
                rec[tag + "_margin_lot1"] = width * lot + 0.02 * S * lot
                rec[tag + "_minvol"] = min(vols)
                rec[tag + "_minoi_lots"] = min(o_ / lot for o_ in ois)
                rec[tag + "_wingvol"] = min(vols[2], vols[3])
                rec[tag + "_shortvol"] = min(vols[0], vols[1])
                rec["lot"] = lot
                rec["S"] = S
        rows.append(rec)

df = pd.DataFrame(rows)
df.to_csv("explore_structure_days.csv", index=False)
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 40)
for sym, g in df.groupby("sym"):
    print(f"\n==================== {sym}")
    gw = g[g["win"].notna()]
    print("\nATM IV / RV / VRP (vol pts) by window (median):")
    print((gw.groupby("win")[["iv", "rv", "vrp"]].median() * 100).round(2))
    print("\nVRP quantiles by window (vol pts):")
    print((gw.groupby("win")["vrp"].quantile([.1, .25, .5, .75, .9]).unstack() * 100).round(2))
    print("\nshare of window-days with VRP >= gate, by year:")
    for gate in (0.03, 0.05, 0.07):
        t = gw.assign(p=gw["vrp"] >= gate).groupby(["year", "win"])["p"].mean().unstack().round(2)
        print(f"  gate {gate*100:.0f} pts:\n{t}")
    print("\nwindows (expiry x window) with at least one gate-pass day, by year:")
    for gate in (0.03, 0.05, 0.07):
        t = gw.assign(p=gw["vrp"] >= gate).groupby(["year", "win", "e"])["p"].max().groupby(["year", "win"]).sum().unstack()
        print(f"  gate {gate*100:.0f} pts:\n{t}")
    for tag in ("s10", "s125"):
        print(f"\nstructure {tag} (median by year x window): width, credit/width, 1-lot max loss, margin/lot (2-leg / 1-leg exposure)")
        cols = [tag + c for c in ("_width", "_cw", "_ml_lot", "_margin_lot2", "_margin_lot1")]
        print(gw.groupby(["year", "win"])[cols].median().round(2).unstack("win").to_string())
        print(f"  build failures by reason ({tag}):")
        print(gw[tag + "_why"].value_counts(dropna=False).to_string())
        print(f"  leg liquidity ({tag}) min-leg volume (lots) quantiles by year x window:")
        print(gw.groupby(["year", "win"])[tag + "_minvol"].quantile([.1, .5]).unstack().unstack().round(0).to_string())
        print(f"  share of buildable window-days with 1-lot max loss > Rs25k:")
        print(gw.assign(big=gw[tag + "_ml_lot"] > 25000).groupby(["year", "win"])["big"].mean().unstack().round(2).to_string())
    print("\nlot size by year:", g.groupby("year")["lot"].agg(lambda s: sorted(set(s.dropna().astype(int)))).to_dict())
