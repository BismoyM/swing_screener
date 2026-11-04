"""
verify_core.py -- sanity checks of trend_core on IS data only:
  1. TWAP/HOD/LOD vs a naive pandas recomputation on every IS day
  2. look-ahead test: scramble every bar after the decision bar -> identical signal & stop
  3. cost check: engine charges for a typical NIFTYBEES-sized trade, in bps
  4. hand-check printout of a few trades of one config
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trend_core as tc  # noqa: E402

df = tc.load_is_index()
days, g = tc.to_grid(df)
O, H, L, C = g["Open"], g["High"], g["Low"], g["Close"]
pcs = tc.prev_closes(C)

# 1. features vs naive
bad = 0
for i, day in enumerate(days):
    sd = df[df.index.date == day]
    sd = sd[(sd.index.hour * 60 + sd.index.minute >= 555) & (sd.index.hour * 60 + sd.index.minute <= 925)]
    tp = (sd.High + sd.Low + sd.Close) / 3
    naive_twap = tp.expanding().mean().to_numpy()
    twap, hod, lod = tc.day_features(O[i], H[i], L[i], C[i])
    slots = ((sd.index.hour * 60 + sd.index.minute - 555) // 5).to_numpy()
    if not (np.allclose(twap[slots], naive_twap) and np.allclose(hod[slots], sd.High.cummax())
            and np.allclose(lod[slots], sd.Low.cummin())):
        bad += 1
print("1. feature mismatches:", bad, "of", len(days), "days")

# prev close check vs naive
pc_naive = df.groupby(df.index.date)["Close"].last().shift(1)
print("   prev_close mismatches:", int((~np.isclose(pc_naive.to_numpy()[1:], pcs[1:])).sum()))

# 2. look-ahead: scramble future bars
rng = np.random.default_rng(0)
cfgs = [dict(fam="A", entry="11:00", X=0.0, N=0.0025, stop="twap"),
        dict(fam="A", entry="10:30", X=0.0025, N=0.0025, stop="lod"),
        dict(fam="B", b_start="11:00", b_end="13:55", X=0.0, stop="twap")]
viol = 0
checked = 0
for cfg in cfgs:
    for i in range(1, len(days)):
        s = tc.find_signal(cfg, O[i], H[i], L[i], C[i], pcs[i])
        if s is None:
            continue
        d, stop = s
        O2, H2, L2, C2 = (a[i].copy() for a in (O, H, L, C))
        noise = rng.normal(0, 200, size=tc.NSLOT - d - 1)
        for a in (O2, H2, L2, C2):
            a[d + 1:] = a[d + 1:] + noise
        H2[d + 1:] = np.maximum(H2[d + 1:], 1e9 * (rng.random(tc.NSLOT - d - 1) < 0.2))
        s2 = tc.find_signal(cfg, O2, H2, L2, C2, pcs[i])
        checked += 1
        if s2 is None or s2[0] != d or abs(s2[1] - stop) > 1e-9:
            viol += 1
print("2. look-ahead violations:", viol, "of", checked, "signals")

# 3. cost in bps for a NIFTYBEES-like trade
p = 270.0
sh = int(tc.NOTIONAL // p)
ch = tc.calculate_intraday_charges(p * 1.0001, p * 0.9999, sh)["total"]
print(f"3. charges at Rs{p} x {sh}: Rs{ch:.2f} = {1e4 * ch / (p * sh):.2f} bps (+2.00 bps slippage, "
      f"+4.00 bps at 2x)")

# 4. hand check
t = tc.run_config(cfgs[0], days, g, d0=tc.IS_START, d1=tc.IS_END, exec_scale=tc.IS_PROXY_SCALE,
                  slips=(tc.SLIP,))
print("4. sample trades", tc.cfg_name(cfgs[0]))
print(t.head(6).to_string(index=False))
day = t.iloc[0]["date"]
i = [x.isoformat() for x in days].index(day)
d = int(t.iloc[0]["dec_slot"])
twap, hod, lod = tc.day_features(O[i], H[i], L[i], C[i])
print(f"   {day}: prev_close {pcs[i]:.2f} dec bar C {C[i, d]:.2f} twap {twap[d]:.2f} hod {hod[d]:.2f} "
      f"lod {lod[d]:.2f} entry O {O[i, d + 1]:.2f} 15:10 C {C[i, 71]:.2f} min L after {np.nanmin(L[i, d + 1:72]):.2f}")
