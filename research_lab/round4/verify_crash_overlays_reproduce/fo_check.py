import os, sys
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import numpy as np, pandas as pd
import vdata, vengine as V
D = vdata.load()
c, o, v, nif = D["close"], D["open"], D["volume"], D["nifty"]
idx = c.index
dead = vdata.dead_prices(idx)
cF = pd.concat([c, dead], axis=1); oF = pd.concat([o, dead * np.nan], axis=1)
UF = vdata.fo_membership(cF.index, cF.columns)
u = pd.read_parquet(vdata.PANEL); u["trade_date"] = pd.to_datetime(u["trade_date"])
pc = u[~u.is_index.astype(bool)].groupby("trade_date").symbol.nunique()
print("panel stock count per day: min", pc.min(), "q05", pc.quantile(.05), "median", pc.median())
print("lowest panel days:", pc.sort_values().head(12).to_dict())
M = V.Mkt(cF, oF, nif, {"fo": UF})
me = M.mlast
cnt = pd.Series(UF.sum(axis=1), index=idx).iloc[me]
cnt = cnt[(cnt.index >= "2021-01-01") & (cnt.index <= "2026-10-31")]
print("F&O members at month-end signal rows:", cnt.describe().round(1).to_dict())
print(cnt[cnt < 170])
# which panel date was used for those signal rows
mem_dates = pc.index
for d in cnt[cnt < 170].index:
    p = mem_dates[mem_dates.searchsorted(d, side="right") - 1]
    print(d.date(), "-> membership taken from panel date", p.date(), "with", pc.loc[p], "stocks")
# robustness: membership = union over the previous 5 panel days (fills partial days)
u2 = u[~u.is_index.astype(bool)].copy()
u2["symbol"] = u2.symbol.map(lambda s: vdata.RENAMES.get(s, s))
memb = u2.pivot_table(index="trade_date", columns="symbol", values="close", aggfunc="first").notna()
memb5 = memb.rolling(5, min_periods=1).max().astype(bool)
pos = memb5.index.searchsorted(idx, side="right") - 1
mv = memb5.reindex(columns=cF.columns, fill_value=False).values
U5 = np.zeros((len(idx), cF.shape[1]), bool); ok = pos >= 0; U5[ok] = mv[pos[ok]]
cnt5 = pd.Series(U5.sum(axis=1), index=idx).iloc[me]
cnt5 = cnt5[(cnt5.index >= "2021-01-01") & (cnt5.index <= "2026-10-31")]
print("membership (5-day union) at month-ends:", cnt5.describe().round(1).to_dict())
M5 = V.Mkt(cF, oF, nif, {"fo": UF, "fo5": U5})
for k in ("fo", "fo5"):
    none = V.run(M5, "none", k)
    for ov in ("stop15", "ma200", "none"):
        r = none if ov == "none" else V.run(M5, ov, k, none_run=none)
        m = V.metrics(r, "2021-02", "2026-10")
        print(f"  {k:4s} {ov:7s} cagr {m['cagr']:.4f} dd {m['maxdd_d']:.4f} pos {m['pos']:.3f}")
