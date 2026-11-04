"""a1_slippage.py -- reproduce the base, then slippage sweep, extra stop slippage, live sizing."""
import numpy as np
import pandas as pd
import vlib as V

print("repro check (same trades & net as lab CSVs):", V.check_repro())
c = V.cfg()


def line(tag, split, tr):
    m = V.stats(tr, split)
    print(f"{tag:<34} {split:3s} n={m['n']:3d} net={m['net']:>9,.0f} pf={m['pf']:.3f} "
          f"mean/day={m['mean_day']:>7.1f} t_day={m['t_day']:5.2f} ex-top3={m['ex3']:>8,.0f}")
    return m


print("\n== slippage per side sweep (charges recomputed on slipped fills)")
rows = []
for sl in [0.0, 0.0001, 0.0002, 0.0003, 0.0004, 0.0005, 0.0006, 0.0008, 0.0010]:
    for split in ("IS", "OOS"):
        m = line(f"slip {100*sl:.2f}%/side", split, V.run(c, split, slip=sl))
        rows.append(dict(slip=sl, split=split, **m))
df = pd.DataFrame(rows)
df.to_csv("a1_slippage_sweep.csv", index=False)
for split in ("IS", "OOS"):
    s = df[df.split == split].sort_values("slip")
    be = np.interp(0.0, s["net"].values[::-1], s["slip"].values[::-1])
    print(f"{split}: break-even slippage ~ {100*be:.3f}%/side")

print("\n== extra slippage on STOP exits only (SL-M orders into a falling tape), base 0.03%/side")
for se in [0.0005, 0.0010, 0.0020]:
    for split in ("IS", "OOS"):
        line(f"stop exits +{100*se:.2f}%", split, V.run(c, split, stop_extra=se))

print("\n== 0.06%/side + stop exits +0.10%")
for split in ("IS", "OOS"):
    line("slip .06 + stop .10", split, V.run(c, split, slip=0.0006, stop_extra=0.0010))

print("\n== LIVE sizing (runner _build_plan_v2: min(Rs2000/risk-per-share, Rs66k/px)) vs lab fixed Rs66k")
for sl in (0.0003, 0.0006):
    for split in ("IS", "OOS"):
        tr = V.run(c, split, slip=sl, sizing="live")
        m = line(f"live sizing slip {100*sl:.2f}%", split, tr)
        print(f"{'':34}     mean notional Rs{tr['notional'].mean():,.0f} (min {tr['notional'].min():,.0f})")
