"""diag_engine.py -- engine validation: RET.period vs direct S(E')/F2(E)-1; outliers; period list."""
import numpy as np, pandas as pd
import futures_basis_backtest as fb

f, R, snap, px, dates, expiries, nifty = fb.load_data()
RET = fb.Ret(R)
sched = fb.monthly_schedule(dates, expiries)
ca = pd.read_parquet(fb.CA_PATH)
rows = []
for t, x0, x1 in sched:
    s = snap.loc[t]; s = s[s.E2 == x1]
    held = pd.DataFrame({"symbol": s.index, "expiry": x1})
    pr = RET.period(held, x0, x1)
    for sym in s.index:
        try:
            a = px.loc[(x0, sym, x1)]; b = px.loc[(x1, sym, x1)]
        except KeyError:
            continue
        n_ca = ((ca.symbol == sym) & (ca.trade_date > x0) & (ca.trade_date <= x1)).sum()
        rows.append((x0, sym, pr.get((sym, x1), np.nan), b / a - 1, n_ca))
d = pd.DataFrame(rows, columns=["E", "sym", "engine", "direct", "n_ca"])
clean = d[d.n_ca == 0]
print("no-CA stock-cycles:", len(clean), " max |engine-direct|:", (clean.engine - clean.direct).abs().max())
print("CA stock-cycles:", (d.n_ca > 0).sum())
print("engine period-return distribution (%):", (d.engine * 100).describe(percentiles=[.001, .01, .5, .99, .999]).round(2).to_dict())
print("most negative engine returns:"); print(d.nsmallest(5, "engine").round(3).to_string())
print("most positive engine returns:"); print(d.nlargest(5, "engine").round(3).to_string())
p = pd.read_csv("periods_A_LSrev_ALL_q0.2.csv", parse_dates=["start", "end"])
p["net%"] = p.net * 100
print(p[["start", "end", "n_univ", "n_leg", "gross", "cost", "net%", "ic", "carry_spread"]].round(4).to_string())
