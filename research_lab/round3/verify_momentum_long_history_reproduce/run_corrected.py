import sys, json
sys.path.insert(0, ".")
import numpy as np, pandas as pd
import vsim, vsim2
D = vsim.load()
cc = pd.read_pickle("clean_close.pkl")
val = cc.ffill()
R = pd.read_pickle("v_realism.pkl")
nif = D["nifty"].reindex(cc.index).ffill()
def picks_from(mon):
    rows = []
    dates = list(mon.index)
    for k in range(len(dates) - 1):
        T, T2 = dates[k], dates[k + 1]
        tg = mon.loc[T, "targets"]
        if not tg:
            continue
        for s in tg.split(","):
            rows.append((T, T2, s, val.at[T2, s] / val.at[T, s] - 1))
    p = pd.DataFrame(rows, columns=["date", "next", "sym", "ret"])
    p["hm"] = pd.PeriodIndex(p["next"], freq="M")
    return p
def block(name, a="2010-02", b="2020-12"):
    r, mon, _ = R[name]
    rr = vsim2.per(r, a, b)
    s = vsim.stats(rr)
    p = picks_from(mon)
    pp = p[(p.hm >= pd.Period(a, "M")) & (p.hm <= pd.Period(b, "M"))]
    yrs = []
    for y in sorted(set(rr.index.year)):
        ry = rr[rr.index.year == y]; py = pp[pp.hm.dt.year == y]
        g = (1 + ry).prod()
        mes = [m for m in mon.index if m.year == y or (m.year == y - 1 and m.month == 12)]
        n0 = nif.loc[mes[0]] if mes else np.nan; n1 = nif.loc[mes[-1]] if mes else np.nan
        yrs.append(dict(year=str(y), trades=int(len(py)), win=round(100 * (py.ret > 0).mean(), 1) if len(py) else 0.0,
                        net=round(200000 * (g - 1), -2), end_value_on_2L=round(200000 * g, -2),
                        months=len(ry), invested=int(sum(1 for m in ry.index if True) - (ry == 0).sum()),
                        ret=round(100 * (g - 1), 1), nifty=round(100 * (n1 / n0 - 1), 1)))
    out = dict(trades=int(len(pp)), win=round(100 * (pp.ret > 0).mean(), 1),
               net=float(sum(y["net"] for y in yrs)), return_pct=round(100 * s["cagr"], 1),
               max_dd=round(100 * s["maxdd"], 1), months_pos_pct=round(100 * s["pos"], 1),
               pf=round(float(s["pf"]), 2), worst_month=round(100 * s["worst"], 1))
    return out, yrs
for nm in ["fo close 0.20%", "pitA150 close 0.20%", "pitA150 realistic", "pitA100 realistic", "pitA200 realistic", "pitA150 realistic + tax"]:
    o, y = block(nm)
    print(nm, json.dumps(o))
    if nm in ("pitA150 realistic", "pitA150 close 0.20%", "fo close 0.20%"):
        for row in y: print("   ", row)
o, y = block("pitA150 realistic")
oi, yi = block("pitA150 realistic", "2021-01", "2026-10")
print("pitA150 realistic IS", json.dumps(oi))
for row in yi: print("   ", row)
json.dump(dict(oos=o, yearly=y + yi, ins=oi), open("v_corrected_pit150_realistic.json", "w"), indent=1)
