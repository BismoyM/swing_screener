"""Check 4: robustness -- one-step neighbours, HOLDOUT halves, outliers, slippage."""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v, kit
HERE = os.path.dirname(os.path.abspath(__file__))
BASE = dict(k=11, X=0.03, Y=3.0, katr=2.0, tgt=1.0, top=1, gate="down")
NB = [("base", {})]
NB += [(f"t={t}", dict(k=kit.close_slot(t))) for t in ("1010", "1020", "1030")]
NB += [(f"X={x}", dict(X=x)) for x in (0.02, 0.025, 0.035, 0.04)]
NB += [(f"Y={y}", dict(Y=y)) for y in (2.0, 2.5, 3.5, 4.0)]
NB += [(f"kATR={a}", dict(katr=a)) for a in (1.5, 3.0)]
NB += [(f"tgt={g}", dict(tgt=g)) for g in (0.75, 1.25, 1.5)]
NB += [("top=2", dict(top=2)), ("no NIFTY gate", dict(gate="all")), ("stop cap 4%", dict(cap=0.04)),
       ("min price 50", dict(minpx=50.0)), ("min price 200", dict(minpx=200.0)),
       ("turnover>=25L", dict(minto=25e5)), ("turnover>=1cr", dict(minto=100e5)),
       ("RVOL lookback 20", dict(rv_lookback=20))]
rows = []
for name, kw in NB:
    cfg = dict(BASE); cfg.update(kw)
    r = dict(cfg=name)
    for p in ("DEV", "HOLDOUT", "SEEN"):
        tr = v.run(v.period(p), **cfg)
        s = v.summ(tr)
        r.update({f"{p}_n": s["n"], f"{p}_win": s["win"], f"{p}_net": s["net"], f"{p}_2x": s["net_2x"],
                  f"{p}_pf": s["pf"], f"{p}_t": s["t_day"]})
    rows.append(r)
    print(f"{name:18s} DEV n={r['DEV_n']:4d} win={r['DEV_win']:5.1f} net={r['DEV_net']:8.0f} t={r['DEV_t']:5.2f} | "
          f"HOLD n={r['HOLDOUT_n']:3d} win={r['HOLDOUT_win']:5.1f} net={r['HOLDOUT_net']:7.0f} 2x={r['HOLDOUT_2x']:7.0f} pf={r['HOLDOUT_pf']:4.2f} t={r['HOLDOUT_t']:5.2f} | "
          f"SEEN n={r['SEEN_n']:3d} net={r['SEEN_net']:7.0f} t={r['SEEN_t']:5.2f}")
pd.DataFrame(rows).to_csv(os.path.join(HERE, "check4_neighbours.csv"), index=False)

tr = pd.read_csv(os.path.join(HERE, "my_final_trades.csv"))
h = tr[tr.period == "HOLDOUT"].copy()
print("\nHOLDOUT halves:")
for nm, a, b in (("H1 2024-11..2025-06", "2024-11-01", "2025-06-30"), ("H2 2025-07..2026-02", "2025-07-01", "2026-02-28")):
    x = h[(h.date >= a) & (h.date <= b)]
    print(nm, json.dumps(kit.summary(x)))
for p in ("DEV", "HOLDOUT", "SEEN"):
    x = tr[tr.period == p]
    net = np.sort(x["net_0.0003"].values)
    daily = np.sort(x.groupby("date")["net_0.0003"].sum().values)
    print(f"{p}: net {net.sum():,.0f} | ex best 3 trades {net[:-3].sum():,.0f} | ex best 5 trades {net[:-5].sum():,.0f} | "
          f"ex best 3 days {daily[:-3].sum():,.0f} | ex best 5 days {daily[:-5].sum():,.0f} | at 0.06%/side {x['net_0.0006'].sum():,.0f}")
print("\nHOLDOUT best 5 trades:")
print(h.sort_values("net_0.0003", ascending=False).head(5)[["date", "sym", "reason", "net_0.0003", "rel", "rvol"]].to_string())
print("HOLDOUT worst 5 trades:")
print(h.sort_values("net_0.0003").head(5)[["date", "sym", "reason", "net_0.0003", "rel", "rvol"]].to_string())
print("\nHOLDOUT monthly:")
print(kit.monthly(h).to_string())
