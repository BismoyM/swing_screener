"""analysis.py -- diagnostics from the stored runs only (no new configurations): drawdown in each stress episode
(daily marks), losing years, cash spells of the 200-day filter, and the merged yearly_2L.csv."""
import os
import pickle
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import engine as E  # noqa: E402

ISK = pickle.load(open(os.path.join(HERE, "is_runs.pkl"), "rb"))["keep"]
OOK = pickle.load(open(os.path.join(HERE, "oos_runs.pkl"), "rb"))["keep"]
Y = E.load_yahoo()
idx = Y["close"].index
nif = Y["nifty"]
OVS = ["stop15", "ma200", "none"]

EPIS = [("2011 bear", "2010-11", "2011-12"), ("2013 taper", "2013-05", "2013-08"),
        ("2015-16 fall", "2015-03", "2016-02"), ("2018 midcap crash", "2018-01", "2018-12"),
        ("2020 COVID", "2020-01", "2020-05"), ("2021-22 fall", "2021-10", "2022-06"),
        ("2024-25 fall", "2024-07", "2025-03"), ("2026 fall", "2026-01", "2026-10")]


def window_dd(eq, ix, a, b):
    start = pd.Period(a, "M").start_time
    end = pd.Period(b, "M").end_time
    s = pd.Series(eq[:len(ix)], index=ix)
    base = s[s.index < start].iloc[-1:]
    w = pd.concat([base, s[(s.index >= start) & (s.index <= end)]])
    return float((w / w.cummax() - 1).min())


rows = []
for name, a, b in EPIS:
    is_ep = pd.Period(b, "M") <= pd.Period("2018-12", "M")
    rec = dict(episode=name, window=f"{a}..{b}", nifty=window_dd(nif.values, idx, a, b))
    for ov in E.OVERLAYS:
        if is_ep:
            k = ISK[("primary", "pit150", ov)]
            ix = idx[:len(k["eq"])]
            rec[ov] = window_dd(k["eq"], ix, a, b)
        elif ov in OVS:
            k = OOK[("primary", "pit150", ov)]
            rec[ov] = window_dd(k["eq"], idx, a, b)
        else:
            rec[ov] = np.nan
    rows.append(rec)
EP = pd.DataFrame(rows).set_index("episode")
EP.to_csv(os.path.join(HERE, "episodes.csv"), float_format="%.4f")
pd.set_option("display.width", 250)
print("Peak-to-trough inside each stress window, daily marks (PIT top-150, primary assumptions); OOS windows only "
      "for the 3 OOS overlays")
print((EP.drop(columns="window") * 100).round(1).to_string())

# cash spells of the live 200-day filter (full run)
ex = OOK[("primary", "pit150", "ma200")]["execs"]
off = ex[ex.expo_target <= 0].month
spells = []
if len(off):
    cur = [off.iloc[0], off.iloc[0]]
    for m in off.iloc[1:]:
        if m == cur[1] + 1:
            cur[1] = m
        else:
            spells.append(tuple(cur))
            cur = [m, m]
    spells.append(tuple(cur))
print("\nlive 200-day filter: months held in cash (execution months):",
      ", ".join(f"{a}" if a == b else f"{a}..{b}" for a, b in spells))
ex = OOK[("primary", "pit150", "stop15")]["execs"]
st = ex[ex.n_stopped > 0]
print("stop15 binding stops (signal month: count):", ", ".join(f"{d.strftime('%Y-%m')}:{n}" for d, n in zip(st.sig_date, st.n_stopped)))

# merged yearly table
iy = pd.read_csv(os.path.join(HERE, "is_yearly.csv"))
oy = pd.read_csv(os.path.join(HERE, "oos_yearly.csv"))
iy = iy[~iy.overlay.isin(OVS)].assign(universe="pit150")
Yl = pd.concat([oy, iy], ignore_index=True)
Yl["period"] = np.where(Yl.universe.isin(["fo_real", "panel"]), "REF",
                        np.where(Yl.year <= 2018, "IS", "OOS"))
Yl["months_note"] = np.where(Yl.year == 2010, "Feb-Dec", np.where(Yl.year == 2026, "Jan-Oct", "Jan-Dec"))
Yl.loc[(Yl.universe == "fo_real") & (Yl.year == 2021), "months_note"] = "Feb-Dec"
Yl.loc[(Yl.universe == "panel") & (Yl.year == 2022), "months_note"] = "Feb-Dec"
Yl.loc[(Yl.universe == "panel") & (Yl.year == 2026), "months_note"] = "Jan-Aug"
Yl = Yl.rename(columns={"ret": "return", "end_value_2L": "end_value_on_2L", "maxdd_daily": "maxdd_daily_in_year",
                        "pos_m": "pos_months", "neg_m": "neg_months"})
Yl["nifty_tr_end_value_on_2L"] = (E.CAP * (1 + Yl.nifty_tr)).round(-2)
order = {"pit150": 0, "pit100": 1, "pit200": 2, "fo_real": 3, "panel": 4}
Yl["_o"] = Yl.universe.map(order)
Yl["_v"] = Yl.overlay.map({o: i for i, o in enumerate(E.OVERLAYS)})
Yl = Yl.sort_values(["_o", "_v", "year"]).drop(columns=["_o", "_v"])
cols = ["universe", "overlay", "period", "year", "months_note", "months", "months_invested", "avg_expo", "return",
        "end_value_on_2L", "nifty_tr", "nifty_tr_end_value_on_2L", "maxdd_daily_in_year", "pos_months", "neg_months"]
Yl[cols].to_csv(os.path.join(HERE, "yearly_2L.csv"), index=False, float_format="%.4f")
p = Yl[Yl.universe == "pit150"]
lose = p[p["return"] < 0].groupby("overlay").year.apply(lambda s: ", ".join(map(str, s)))
worst = p.groupby("overlay")["return"].min()
print("\nlosing calendar years (PIT top-150):")
for ov in E.OVERLAYS:
    yrs_ = p[p.overlay == ov].year
    span = f"{yrs_.min()}-{yrs_.max()}"
    print(f"  {ov:9s} ({span}): {lose.get(ov, '-')}   worst year {worst[ov]:+.1%}")
for uni in ("fo_real", "panel"):
    q = Yl[Yl.universe == uni]
    print(f"\n{uni} yearly Rs2L:")
    print(q.pivot(index="year", columns="overlay", values="end_value_on_2L")[OVS].to_string())

# return-gap tests between overlays (Newey-West t, 3 lags, of the monthly return difference)
gt = []
for lab, a, b, key in (("PIT150 2010-26", "2010-02", "2026-10", ("primary", "pit150")),
                       ("PIT150 IS 2010-18", "2010-02", "2018-12", ("primary", "pit150")),
                       ("PIT150 OOS 2019-26", "2019-01", "2026-10", ("primary", "pit150")),
                       ("real F&O 2021-26", "2021-02", "2026-10", ("ref_fo_real", "fo_real")),
                       ("panel 2022-26", "2022-02", "2026-08", ("ref_panel", "panel"))):
    for x, y in (("none", "ma200"), ("stop15", "none")):
        d = (OOK[key + (x,)]["monthly"]["ret"] - OOK[key + (y,)]["monthly"]["ret"]).loc[a:b]
        gt.append(dict(sample=lab, pair=f"{x} - {y}", months=len(d), mean_gap_pts_per_yr=d.mean() * 1200,
                       nw_t=float(E.eng.nw_t(d.values, 3))))
GT = pd.DataFrame(gt)
GT.to_csv(os.path.join(HERE, "gap_tests.csv"), index=False, float_format="%.4f")
print("\nmonthly return gap between overlays (arithmetic mean x12, Newey-West t):")
print(GT.round(2).to_string(index=False))
