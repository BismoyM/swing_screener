"""diag_carry.py -- diagnostics: E-1 carry signal vs carry locked at E; F1 vs published spot."""
import numpy as np, pandas as pd
import futures_basis_backtest as fb

f, R, snap, px, dates, expiries, nifty = fb.load_data()
sched = fb.monthly_schedule(dates, expiries)
rows = []
for t, x0, x1 in sched:
    s = snap.loc[t]
    s = s[s.E2 == x1]
    for sym in s.index:
        try:
            fe = px.loc[(x0, sym, x1)]; se = px.loc[(x0, sym, x0)]
        except KeyError:
            continue
        days = (x1 - x0).days
        rows.append((t, x0, sym, s.loc[sym, "slope12"], (fe / se - 1) * 365 / days, s.loc[sym, "oin"],
                     fb.repo_rate(x0)))
d = pd.DataFrame(rows, columns=["t", "E", "sym", "sig", "lock", "oin", "repo"])
d["yr"] = d.E.dt.year
print("annualised %: E-1 signal vs locked-at-E carry (all stocks)")
print((d.groupby("yr")[["sig", "lock", "repo"]].median() * 100).round(2))
# top-10 by signal within LIQ100
top = []
for E, g in d.groupby("E"):
    g = g.sort_values("oin", ascending=False).head(100).sort_values("sig", ascending=False).head(10)
    top.append(g)
top = pd.concat(top)
print("top-10 by E-1 signal (LIQ100): mean annualised %")
print((top.groupby("yr")[["sig", "lock", "repo"]].mean() * 100).round(2))
print("corr(sig, lock) all:", d[["sig", "lock"]].corr().iloc[0, 1].round(3))
# expiry-day effect: is basis of next contract on E lower than on E-1 and E+1?
rows = []
for t, x0, x1 in sched:
    xp = fb.next_trading_day(dates, x0)
    if xp is None:
        continue
    for lab, dd in (("E-1", t), ("E", x0), ("E+1", xp)):
        try:
            s = snap.loc[dd]
        except KeyError:
            continue
        s = s[(s.E2 == x1) | (s.E1 == x1)]
        F = np.where(s.E2 == x1, s.F2, s.F1)
        if lab == "E-1":
            base = s.F1
        elif lab == "E":
            base = s.F1          # expiring contract final settlement = spot
        else:
            base = None
        if base is not None:
            v = (F / base - 1) * 365 / (x1 - x0).days
            rows.append((x0, lab, np.nanmedian(v)))
e = pd.DataFrame(rows, columns=["E", "lab", "med"]).pivot(index="E", columns="lab", values="med")
print("median annualised basis of the E_next contract measured at E-1 vs at E (%):")
print((e.groupby(e.index.year).mean() * 100).round(2))
# F1 vs published spot on E-1 (2024+)
x = []
for t, x0, x1 in sched:
    if t < fb.OOS_START:
        continue
    g = f[(f.trade_date == t) & (f.expiry == x0)]
    x.append((g.settle / g.underlying_price - 1) * 100)
x = pd.concat(x)
print("2024+: F_near(E-1)/published spot - 1 (%):", x.describe(percentiles=[.05, .25, .5, .75, .95]).round(3).to_dict())
