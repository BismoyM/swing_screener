"""data_checks3.py -- one-day close-to-close moves >20% in HELD names during holding segments, Yahoo PIT runs
(all 22 schedules, 0.20%); classify, and estimate how much each event moves each schedule's equity."""
import os, sys, pickle
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import vlib as V
Y = V.load_yahoo()
C = Y["close"]; idx = C.index
val = C.ffill()
r = val.pct_change(fill_method=None)
nr = Y["nifty"].ffill().pct_change()
R = pickle.load(open(os.path.join(HERE, "v_eq.pkl"), "rb"))
cols = list(C.columns)
ev = []
for (u, c, s), log in R["FL"].items():
    if not u.startswith("pit"):
        continue
    for k, (d, x, names) in enumerate(log):
        end = log[k + 1][1] if k + 1 < len(log) else len(idx)
        if not names:
            continue
        seg = r.iloc[x + 1:end][names]
        big = seg.where(seg.abs() > 0.20).stack()
        for (dt, nm), mv in big.items():
            ev.append((u, s, str(dt.date()), nm, float(mv), float(nr.loc[dt])))
E = pd.DataFrame(ev, columns=["u", "sched", "date", "sym", "move", "nifty"])
U = E.drop_duplicates(["date", "sym"]).copy()
print("held-name one-day moves >20% (Yahoo PIT, all schedules):", len(E), "event-schedule rows;", len(U), "unique name-days")
# next-day and 5-day reversal, raw-vs-clean comparison
raw = Y["raw"]["close"].reindex(idx)
out = []
for _, e in U.iterrows():
    i = idx.get_loc(pd.Timestamp(e.date))
    s = val[e.sym]
    nxt = s.iloc[i + 1] / s.iloc[i] - 1 if i + 1 < len(idx) else np.nan
    n5 = s.iloc[min(i + 5, len(idx) - 1)] / s.iloc[i] - 1
    rr = raw[e.sym].ffill()
    rawmv = rr.iloc[i] / rr.iloc[i - 1] - 1
    nsch = int((E.sym.eq(e.sym) & E.date.eq(e.date)).sum())
    out.append((e.date, e.sym, round(e.move, 3), round(e.nifty, 3), round(nxt, 3), round(n5, 3), round(rawmv, 3), nsch))
T = pd.DataFrame(out, columns=["date", "sym", "move", "nifty", "next1", "next5", "raw_move", "n_sched_rows"]).sort_values("date")
pd.set_option("display.width", 200)
print(T.to_string(index=False))
T.to_csv(os.path.join(HERE, "v_big_moves_held_pit.csv"), index=False)
