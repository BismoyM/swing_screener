import sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
import vsim, vsim2
D = vsim.load()
cc = pd.read_pickle("clean_close.pkl")
u = pd.read_parquet("/root/Bismoy_new/bismoy/gamma_lab_data/parquet/underlying_panel.parquet")
u = u[~u.is_index.astype(bool)].copy()
u["trade_date"] = pd.to_datetime(u.trade_date)
u["ysym"] = u.symbol.map(lambda s: vsim.RENAMES.get(s, s))
mem = u.groupby("trade_date").ysym.apply(set)
mdates = mem.index
a = pd.read_parquet("/root/Bismoy_new/bismoy/swing_screener/research_lab/momentum_enhance/adj_close.parquet")
a.index = pd.to_datetime(a.index)
dead = [s for s in ["HDFC", "IDFC", "MINDTREE", "PEL", "GUJGASLTD"] if s in a.columns]
comb = pd.concat([cc, a[dead].reindex(cc.index)], axis=1)
D2 = dict(D); D2["close"] = comb
D2["open"] = pd.concat([D["open"], a[dead].reindex(cc.index)], axis=1)
uni = sorted(set(comb.columns) & (set(u.ysym)))
print("PIT F&O universe names ever:", len(uni))
def fo_pit(T, i):
    k = mdates.searchsorted(T, side="right") - 1
    return mem.iloc[k] if k >= 0 else set()
res_pit = vsim2.simulate2(D2, uni, comb, universe_fn=fo_pit, start_me="2020-12-01", daily=False)
res_sta = vsim2.simulate2(D, D["fo"], cc, start_me="2020-12-01", daily=False)
for nm, res in (("static fo", res_sta), ("real PIT F&O", res_pit)):
    for (x, y) in (("2021-01", "2026-10"), ("2022-02", "2026-08")):
        s = vsim.stats(vsim2.per(res["r"], x, y))
        print(f"{nm:14s} {x}..{y} cagr {s['cagr']*100:5.1f}% maxdd {s['maxdd']*100:5.1f}")
# share of static picks that were not F&O members when picked, and overlap
ms, mp = res_sta["monthly"], res_pit["monthly"]
sel = ms[(ms.index >= "2022-01-01") & (ms.index <= "2026-07-31") & (ms.n > 0)]
nf, ov, tot = 0, [], 0
for T, row in sel.iterrows():
    ts = row.targets.split(","); memT = fo_pit(T, None)
    nf += sum(1 for s in ts if s not in memT); tot += len(ts)
    tp = mp.loc[T, "targets"].split(",") if T in mp.index and mp.loc[T, "targets"] else []
    if tp: ov.append(len(set(ts) & set(tp)) / 10)
print(f"static picks not F&O when picked: {nf}/{tot} = {nf/tot:.0%}; mean overlap static vs real list {np.mean(ov):.0%}")
