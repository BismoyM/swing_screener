"""
explore_structure.py -- STRUCTURAL checks before pre-registration (entry-day quantities only:
no exit prices, no P&L, no win rates).

ai_assisted: true

Prints, per index x year x window x side x short-SD: how often a spread can be built, width,
credit after entry slippage, credit/width, 1-lot max loss, share of days where ONE lot fits the
Rs15,000 max-loss cap, lots at the cap, peak margin per lot, leg liquidity; ATM IV_td, RV20 and
the IV_td - RV20 >= 0 gate pass rate; and the entry-signal frequency of every grid config
(window-days and distinct monthly cycles in which the config could open a 1-lot-fitting spread).
"""
import math
import time
from collections import defaultdict

import numpy as np
import pandas as pd

import configs as C
import its_engine as E
import its_lib as L

t0 = time.time()
mkt = L.Market()
tab = L.build_table(mkt, "2021-01-01", mkt.data_end)
print(f"market + table built in {time.time() - t0:.0f}s; data end {mkt.data_end}")

recs = []
for s in mkt.syms:
    for d, row in tab[s].items():
        base = dict(sym=s, d=d, year=d[:4], e=row["e"], n=row["n"], iv=row["iv"], rv=row["rv20"],
                    T200=row["state"]["T200"], S50=row["state"]["S50"], BOTH=row["state"]["BOTH"],
                    win="9-21" if row["n"] >= 9 else "4-8", close=row["close"])
        if not row["cand"]:
            recs.append(dict(base, side=None, k=None, ok=False, why=row.get("why_none", "?")))
            continue
        for (side, k), c in row["cand"].items():
            r = dict(base, side=side, k=k, ok=c["legs"] is not None, why=c["why"])
            if c["legs"] is not None:
                f_s = L.slip_fill(c["px"][0], "SELL")
                f_l = L.slip_fill(c["px"][1], "BUY")
                cr = f_s - f_l
                lot = c["lot"]
                ml = (c["width"] - cr) * lot
                r.update(width=c["width"], credit=cr, cw=cr / c["width"], lot=lot, ml_lot=ml,
                         fits=(0 < cr < c["width"]) and ml <= E.MAX_LOSS_CAP,
                         lots_cap=int(math.floor(E.MAX_LOSS_CAP / ml)) if ml > 0 else 0,
                         m_lot=L.margin_per_lot(c["width"], lot, row["close"], row["e"], "peak"),
                         m_lot_entry=L.margin_per_lot(c["width"], lot, row["close"], row["e"], "entry"),
                         minvol=min(c["vol"]), minoi=min(c["oi_lots"]))
            recs.append(r)
df = pd.DataFrame(recs)

# ---- 1. coverage
one = df.drop_duplicates(["sym", "d"])
print("\nwindow-days (4..21 sessions to the front monthly) by index x year; no ATM IV:")
print(pd.crosstab([one["sym"], one["year"]], one["iv"].isna()).to_string())

# ---- 2. IV / RV / gate
one = one[np.isfinite(one["iv"])].copy()
one["vrp"] = one["iv"] - one["rv"]
print("\nmedian ATM IV_td, RV20, IV_td-RV20 (vol pts) and share of window-days passing IV_td-RV20 >= 0:")
g = one.groupby(["sym", "year", "win"])
print(pd.DataFrame({"iv": g["iv"].median() * 100, "rv": g["rv"].median() * 100,
                    "vrp": g["vrp"].median() * 100,
                    "gate0_pass": g["vrp"].apply(lambda v: (v >= 0).mean())}).round(2).to_string())

# ---- 3. spread structure
b = df[df["side"].notna()]
print("\nbuild success share by index x side x k (all window-days):")
print(b.groupby(["sym", "side", "k"])["ok"].mean().round(3).to_string())
print("\nbuild failure reasons:")
print(b[~b["ok"]].groupby(["sym", "why"]).size().to_string())
ok = b[b["ok"]].copy()
print("\nspread structure (medians) by index x year x window x side x k:")
g = ok.groupby(["sym", "year", "win", "side", "k"])
tabs = pd.DataFrame({
    "n": g.size(), "width": g["width"].median(), "credit": g["credit"].median(),
    "cw": g["cw"].median(), "lot": g["lot"].median(), "ml_lot": g["ml_lot"].median(),
    "fits15k": g["fits"].mean(), "lots_cap": g["lots_cap"].median(),
    "mpeak_lot": g["m_lot"].median(), "minvol": g["minvol"].median(),
    "minvol_p10": g["minvol"].quantile(0.1)})
pd.set_option("display.width", 250)
print(tabs.round({"width": 0, "credit": 1, "cw": 3, "ml_lot": 0, "fits15k": 2, "mpeak_lot": 0,
                  "minvol": 0, "minvol_p10": 0}).to_string())

# ---- 4. signal frequency of every config (entry-day conditions only)
print("\nENTRY-SIGNAL FREQUENCY per config: window-days with a buildable spread whose ONE lot fits the "
      "Rs15k cap and passes the config's trend/gate rule; and distinct (index, expiry) cycles with >= 1 such day.")
print("Per period (IS 2021-23 / OOS 2024-26-09). Positions, exits and re-entries are NOT simulated here.")
lookup = {}
for r in ok.itertuples():
    lookup[(r.sym, r.d, r.side, r.k)] = r
rows = []
for cfg in C.ALL:
    lo, hi = E.WINDOWS[cfg["win"]]
    cnt = defaultdict(int)
    cyc = defaultdict(set)
    for s in mkt.syms:
        for d, row in tab[s].items():
            if not (lo <= row["n"] <= hi) or not np.isfinite(row["iv"]):
                continue
            if cfg["gate"] is not None and not (np.isfinite(row["rv20"]) and row["iv"] - row["rv20"] >= cfg["gate"]):
                continue
            per = "IS" if d <= "2023-12-31" else "OOS"
            for side in E.desired_sides(cfg, row):
                r = lookup.get((s, d, side, cfg["k"]))
                if r is None or not r.fits:
                    continue
                cnt[per] += 1
                cyc[per].add((s, row["e"], side))
    rows.append(dict(config=cfg["id"], days_IS=cnt["IS"], cycles_IS=len(cyc["IS"]),
                     cycles_IS_per_yr=round(len(cyc["IS"]) / 3.0, 1), days_OOS=cnt["OOS"],
                     cycles_OOS=len(cyc["OOS"]), cycles_OOS_per_yr=round(len(cyc["OOS"]) / 2.716, 1)))
freq = pd.DataFrame(rows)
print(freq.to_string(index=False))
freq.to_csv("structure_signal_frequency.csv", index=False)

# share of buildable days where one lot fits, by period x window x k
ok["per"] = np.where(ok["d"] <= "2023-12-31", "IS", "OOS")
print("\nshare of buildable window-days where ONE lot fits the Rs15k cap, by index x year x window x k (both sides):")
print(ok.groupby(["sym", "year", "win", "k"])["fits"].mean().unstack(["win", "k"]).round(2).to_string())
print(f"\ndone in {time.time() - t0:.0f}s")
