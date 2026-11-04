"""check_secondary.py -- secondary claims: CAGR match (fixed merge), rank correlation of days across periods,
ex-Feb-Apr-2020 lead, yearly Rs2L rows, sell orders/yr, phase pass counts, coincidence of offsets with L."""
import os, sys, pickle
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import vlib as V
RES = os.path.join(HERE, "..", "timing_tranches")
OFFV = pd.read_csv(os.path.join(HERE, "v_offsets.csv")); OFFV["schedule"] = OFFV.schedule.astype(str)
TRV = pd.read_csv(os.path.join(HERE, "v_tranches.csv"))
OFF = pd.read_csv(os.path.join(RES, "offsets.csv")); OFF["schedule"] = OFF.schedule.astype(str)
TRA = pd.read_csv(os.path.join(RES, "tranches.csv"))
j = OFFV.merge(OFF, on=["universe", "cost", "schedule"], suffixes=("_v", "_r"))
print("single cagr max|diff|", (j.cagr_v - j.cagr_r).abs().max(), "rows", len(j))
jt = TRV.merge(TRA[TRA.row_type == "config"], on=["universe", "cost", "config"], suffixes=("_v", "_r"))
print("tranche cagr max|diff|", (jt.cagr_v - jt.cagr_r).abs().max(), "rows", len(jt))
print("sell orders/yr (mine vs theirs) pit150 L:", OFFV.query("universe=='pit_top150' and cost==0.002 and schedule=='L'").sells_pa.iloc[0],
      OFF.query("universe=='pit_top150' and cost==0.002 and schedule=='L'").sell_orders_pa.iloc[0])
k4s = sum(OFFV.query(f"universe=='pit_top150' and cost==0.002 and schedule=='{s}'").sells_pa.iloc[0] for s in ["5","11","16","L"])
print("K4 sells/yr", round(k4s,1), "theirs", TRA.query("universe=='pit_top150' and cost==0.002 and config=='K4 canonical'").sell_orders_pa.iloc[0])
print("turnover pit150 L mine", OFFV.query("universe=='pit_top150' and cost==0.002 and schedule=='L'").turn.iloc[0],
      "theirs", OFF.query("universe=='pit_top150' and cost==0.002 and schedule=='L'").traded_pct_pa.iloc[0])
R = pickle.load(open(os.path.join(HERE, "v_eq.pkl"), "rb"))
MON = R["MON"]; EQ = R["EQ"]
FWD = [str(i) for i in range(1, 22)]
cg = lambda r: float((1 + r).prod() ** (12 / len(r)) - 1)
def spr(u, a1, b1, a2, b2):
    D = pd.DataFrame({s: MON[(u, 0.002, s)] for s in FWD})
    x = D[(D.index >= pd.Period(a1, "M")) & (D.index <= pd.Period(b1, "M"))].apply(cg)
    y = D[(D.index >= pd.Period(a2, "M")) & (D.index <= pd.Period(b2, "M"))].apply(cg)
    return x.rank().corr(y.rank()), len(D[(D.index >= pd.Period(a1, "M")) & (D.index <= pd.Period(b1, "M"))]), x, y
print("\nRANK CORRELATIONS of the 21 days' CAGR")
for u in ("pit_top100", "pit_top150", "pit_top200"):
    r1 = spr(u, "2010-03", "2019-12", "2021-01", "2026-10")[0]
    r1b = spr(u, "2010-03", "2020-12", "2021-01", "2026-10")[0]
    r1c = spr(u, "2010-03", "2018-06", "2018-07", "2026-10")[0]
    r2 = spr(u, "2010-03", "2014-12", "2015-01", "2019-12")[0]
    r3 = spr(u, "2015-01", "2019-12", "2021-01", "2026-10")[0]
    print(f"{u}: 2010-19 vs 2021-26 {r1:+.2f} | incl 2020 in first half {r1b:+.2f} | halves split 2018-06 {r1c:+.2f} | 2010-14 vs 15-19 {r2:+.2f} | 15-19 vs 21-26 {r3:+.2f}")
print("fo_panel 2022-03..2024-06 vs 2024-07..2026-08", round(spr("fo_panel", "2022-03", "2024-06", "2024-07", "2026-08")[0], 2))
# lead of L over median day with Feb-Apr 2020 replaced by the median day's month
print("\nEX FEB-APR 2020 (months replaced by the median day's return)")
for u in ("pit_top100", "pit_top150", "pit_top200"):
    D = pd.DataFrame({s: MON[(u, 0.002, s)] for s in FWD + ["L"]})
    med = D[FWD].median(axis=1)
    full = D.apply(cg)
    X = D.copy()
    for m in ("2020-02", "2020-03", "2020-04"):
        X.loc[pd.Period(m, "M")] = med.loc[pd.Period(m, "M")]
    ex = X.apply(cg)
    print(f"{u}: L-median lead full {100*(full['L']-full[FWD].median()):.2f} pts | ex Feb-Apr-2020 {100*(ex['L']-ex[FWD].median()):.2f} pts"
          f" | SD of 21 days full {100*full[FWD].std():.2f} ex {100*ex[FWD].std():.2f} | range full {100*(full[FWD].max()-full[FWD].min()):.1f} ex {100*(ex[FWD].max()-ex[FWD].min()):.1f}")
# yearly Rs2L (pit_top150, K=4 equal tranches at year start)
print("\nYEARLY Rs2L pit_top150 (K4 re-equalised yearly, L, median/worst/best day)")
def yr(e):
    ye = e.groupby(e.index.year).last(); base = np.r_[e.iloc[0], ye.values[:-1]]; return pd.Series(ye.values / base - 1, index=ye.index)
Yr = {s: yr(EQ[("pit_top150", 0.002, s)]) for s in FWD + ["L"]}
F = pd.DataFrame({s: Yr[s] for s in FWD})
k4 = pd.concat([Yr[s] for s in ["5", "11", "16", "L"]], axis=1).mean(axis=1)
YRr = pd.read_csv(os.path.join(RES, "yearly_2L.csv")); YRr["year"] = YRr.year.astype(str)
for y in k4.index:
    rr = YRr[(YRr.universe == "pit_top150") & (YRr.year == str(y))].iloc[0]
    mine = (round(2e5 * (1 + k4[y])), round(2e5 * (1 + Yr["L"][y])), round(2e5 * (1 + F.loc[y].median())), round(2e5 * (1 + F.loc[y].min())), round(2e5 * (1 + F.loc[y].max())))
    theirs = (rr.k4_end_value_on_2L, rr.live_L_end_value_on_2L, rr.single_median_end_value_on_2L, rr.single_worst_end_value_on_2L, rr.single_best_end_value_on_2L)
    flag = "" if all(abs(a - b) <= 1 for a, b in zip(mine, theirs)) else "  <-- DIFF"
    print(y, mine, flag)
# coincidence of offsets with L
Y = V.load_yahoo()
idx = Y["close"].index
w = idx[(idx > "2010-02-26") & (idx <= "2026-10-30")]
per = w.to_period("M")
ns = pd.Series(1, index=w).groupby(per).sum()
print("\nsessions per month 2010-03..2026-10: min", ns.min(), "max", ns.max(), "distribution", ns.value_counts().sort_index().to_dict())
for o in (17, 18, 19, 20, 21):
    print(f"offset {o} == last session in {100*(ns <= o).mean():.0f}% of months")
