"""
overlap_check.py -- data-consistency diagnostics (no selection):
  1. Yahoo ^NSEI vs the Angel IS cache on the overlapping IS dates (2026-08-07 .. 2026-09-17):
     bar alignment and level differences, so the fresh signal series = the IS signal series.
  2. Locked config on the overlap: Angel-index fills (IS method) vs Yahoo ^NSEI -> NIFTYBEES fills.
  3. ETF-vs-index execution delta, all days, 10:30 open -> 15:10 close (no signal), overlap & fresh.
"""
import json
import os
import sys
from datetime import date

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trend_core as tc  # noqa: E402
import fresh_test as ft  # noqa: E402

lock = json.load(open(os.path.join(HERE, "lock.json")))
cfg = lock["chosen_cfg"]
O0, O1 = date(2026, 8, 7), date(2026, 9, 17)

angel = tc.load_is_index()
ynsei, ybees = ft.load("^NSEI"), ft.load("NIFTYBEES.NS")
a = angel[(angel.index.date >= O0) & (angel.index.date <= O1)]
y = ynsei[(ynsei.index.date >= O0) & (ynsei.index.date <= O1)]
j = a[["Close", "High", "Low"]].join(y[["Close", "High", "Low"]], rsuffix="_y", how="inner")
dclose = 1e4 * (j["Close_y"] / j["Close"] - 1)
ra, ry = j["Close"].pct_change(), j["Close_y"].pct_change()
print(f"1. overlap bars matched {len(j)} (angel {len(a)}, yahoo {len(y)}); close diff bp: median "
      f"{dclose.median():.2f}, mean|.| {dclose.abs().mean():.2f}, >5bp {100 * (dclose.abs() > 5).mean():.1f}%; "
      f"5-min return corr {ra.corr(ry):.4f}")
lag = ra.corr(ry.shift(1))
print(f"   (shifted-by-one-bar corr {lag:.4f} -> labels aligned if much lower)")

adays, ag = tc.to_grid(angel)
sdays, sg = tc.to_grid(ynsei)
edays, eg = tc.to_grid(ybees)
t_a = tc.run_config(cfg, adays, ag, d0=O0, d1=O1, exec_scale=tc.IS_PROXY_SCALE, slips=(tc.SLIP,))
t_y = tc.run_config(cfg, sdays, sg, exec_days=edays, eg=eg, d0=O0, d1=O1, slips=(tc.SLIP,))
print("2. locked config on overlap (IS dates):")
for nm, t in (("angel index fills", t_a), ("yahoo ^NSEI -> NIFTYBEES fills", t_y)):
    s = tc.stats(t)
    print(f"   {nm:32s} trades {s['trades']} net {s['net']} gross {s['gross']} days {list(t.date) if len(t) else []}")


def exec_delta(d0, d1):
    out = []
    e = tc.slot_of("10:30")
    for d in sorted(set(sdays) & set(edays)):
        if not (d0 <= d <= d1):
            continue
        i, k = sdays.index(d), edays.index(d)
        ri = sg["Close"][i, tc.S1510] / sg["Open"][i, e] - 1
        rb = eg["Close"][k, tc.S1510] / eg["Open"][k, e] - 1
        if np.isfinite(ri) and np.isfinite(rb):
            out.append(1e4 * (rb - ri))
    out = np.array(out)
    return len(out), round(out.mean(), 2), round(out.std(ddof=1), 2), round(out.mean() / (out.std(ddof=1) / np.sqrt(len(out))), 2)


print("3. NIFTYBEES minus ^NSEI, 10:30 open -> 15:10 close, all days (n, mean bp, sd bp, t):")
print("   overlap (IS dates):", exec_delta(O0, O1))
print("   fresh window      :", exec_delta(ft.F0, ft.F1))
