"""
01_nifty_effect.py -- Does the Gao-Han-Li-Zhou (2018) market intraday momentum
effect exist on NIFTY 50 in this sample?  Checked separately on IS and OOS.

Predictors (all known by the decision time, no look-ahead):
  r_gap  = O[09:15] / prev_close - 1
  r1     = C[09:40 bar] / prev_close - 1       (first half-hour incl. overnight, Gao def)
  r1x    = C[09:40 bar] / O[09:15] - 1          (first half-hour ex-gap)
  r12    = C[14:55 bar] / C[14:25 bar] - 1      (14:30-15:00 half-hour, 2nd-to-last in NSE)
  rsofar = C[14:25 bar] / prev_close - 1        (day so far at 14:30)
Targets:
  last30 = C[15:25] / C[14:55] - 1             (true last half-hour, 15:00-15:30)
  last60 = C[15:25] / C[14:25] - 1
  t1430  = C[15:10 bar] / O[14:30] - 1         (engine-tradeable 14:30 -> 15:15)
  t1445  = C[15:10 bar] / O[14:45] - 1         (engine-tradeable 14:45 -> 15:15)
  t1000  = C[15:10 bar] / O[10:00] - 1         (engine-tradeable 10:00 -> 15:15)
"""
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_index_momentum")
from common import load_grid, prev_session_close, in_range, slot_of, IS_RANGE, OOS_RANGE

days, g = load_grid("__NIFTY50__")
O, C = g["Open"], g["Close"]
prev, last = prev_session_close(C)
s = slot_of
f = pd.DataFrame(index=pd.Index(days, name="date"))
f["r_gap"] = O[:, 0] / prev - 1
f["r1"] = C[:, s(9, 40)] / prev - 1
f["r1x"] = C[:, s(9, 40)] / O[:, 0] - 1
f["r12"] = C[:, s(14, 55)] / C[:, s(14, 25)] - 1
f["rsofar"] = C[:, s(14, 25)] / prev - 1
f["r_mid"] = C[:, s(14, 25)] / C[:, s(9, 40)] - 1
lastc = C[:, s(15, 25)]
f["last30"] = lastc / C[:, s(14, 55)] - 1
f["last60"] = lastc / C[:, s(14, 25)] - 1
f["t1430"] = C[:, s(15, 10)] / O[:, s(14, 30)] - 1
f["t1445"] = C[:, s(15, 10)] / O[:, s(14, 45)] - 1
f["t1000"] = C[:, s(15, 10)] / O[:, s(10, 0)] - 1
f["t0945"] = C[:, s(15, 10)] / O[:, s(9, 45)] - 1

pd.set_option("display.width", 200)
print("NIFTY days:", len(f), " missing 15:25 close:", int(np.isnan(lastc).sum()),
      " missing 15:10 close:", int(np.isnan(C[:, s(15, 10)]).sum()))
print("abs mean move (bp): ", {k: round(float(np.nanmean(np.abs(f[k]))) * 1e4, 1)
                              for k in ["last30", "last60", "t1430", "t1445", "t1000"]})

rows = []
for half, rng in (("IS", IS_RANGE), ("OOS", OOS_RANGE)):
    m = in_range(days, rng)
    sub = f[m]
    for pred in ["r1", "r1x", "r_gap", "r12", "rsofar", "r_mid"]:
        for tgt in ["last30", "last60", "t1430", "t1445", "t1000", "t0945"]:
            if pred in ("r12",) and tgt in ("t1430", "t1445", "last60"):
                continue  # r12 not known before those entries
            if pred in ("rsofar", "r_mid") and tgt in ("t1000", "t0945"):
                continue
            if pred in ("r1",) and tgt == "t0945":
                pass
            x = sub[pred]; y = sub[tgt]
            ok = x.notna() & y.notna()
            x = x[ok]; y = y[ok]
            if len(x) < 10:
                continue
            corr = float(np.corrcoef(x, y)[0, 1])
            hit = float((np.sign(x) == np.sign(y)).mean())
            up = y[x > 0]; dn = y[x <= 0]
            # simple OLS t-stat
            b = np.polyfit(x, y, 1)[0]
            res = y - np.polyval(np.polyfit(x, y, 1), x)
            se = np.sqrt((res ** 2).sum() / (len(x) - 2) / ((x - x.mean()) ** 2).sum())
            rows.append(dict(half=half, pred=pred, tgt=tgt, n=len(x), corr=round(corr, 3),
                             tstat=round(b / se, 2), hit=round(hit, 3),
                             n_up=len(up), mean_tgt_up_bp=round(up.mean() * 1e4, 1),
                             mean_tgt_dn_bp=round(dn.mean() * 1e4, 1)))
res = pd.DataFrame(rows)
print(res.to_string(index=False))
res.to_csv("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_index_momentum/01_nifty_effect.csv",
           index=False)
f.to_csv("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_index_momentum/nifty_daily_features.csv")
