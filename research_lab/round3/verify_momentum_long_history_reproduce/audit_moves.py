import sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
import vsim
D = vsim.load()
cc = pd.read_pickle("clean_close.pkl")
val = cc.ffill()
pk = pd.read_csv("v_picks_fo.csv", parse_dates=["date", "next"])
nif = D["nifty"].reindex(cc.index).ffill()
nr = nif.pct_change()
r = val.pct_change()
rows = []
for _, p in pk.iterrows():
    seg = r.loc[(r.index > p.date) & (r.index <= p.next), p.sym]
    for dt, x in seg.items():
        if abs(x) > 0.15:
            s = val[p.sym]
            i = s.index.get_loc(dt)
            after5 = s.iloc[min(i + 5, len(s) - 1)] / s.iloc[i] - 1
            before = s.iloc[i - 1]
            rows.append(dict(hold=str(p.next.to_period("M")), sym=p.sym, date=str(dt.date()), move=round(x, 3),
                             nifty=round(nr.loc[dt], 3), next5=round(after5, 3), month_ret=round(p.ret, 3),
                             vol=int(D["volume"].at[dt, p.sym]) if dt in D["volume"].index and pd.notna(D["volume"].at[dt, p.sym]) else -1,
                             vol_med=int(D["volume"][p.sym].iloc[max(0, i-60):i].median()) if i > 5 else -1))
a = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print(len(a), "big moves in held names;", (a.move > 0).sum(), "up,", (a.move < 0).sum(), "down")
print(a.sort_values("date").to_string())
a.to_csv("v_audit_big_moves.csv", index=False)
