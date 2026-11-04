"""describe_is.py -- IS-only descriptive stats to size thresholds (no forward returns used)."""
import numpy as np
import pandas as pd
import common as C

nifty = C.load_is_nifty()
days = sorted(set(nifty.index.normalize()))
feats = C.daily_features(days)
print(f"IS sessions: {len(days)} ({days[0].date()}..{days[-1].date()}); with daily features: {len(feats)}")
F = pd.DataFrame(feats).T
print("adr20 %: ", (F.adr20 * 100).describe().round(3).to_dict())
print("trend up (prev close > sma20):", int((F.prev_close > F.sma20).sum()), "of", len(F))

rows = []
for d in days:
    if d not in feats:
        continue
    g = nifty[nifty.index.normalize() == d]
    a = C.day_arrays(g)
    w = (a["t"] >= C.hm("10:55")) & (a["t"] <= C.hm("13:55"))
    w2 = (a["t"] >= C.hm("10:25")) & (a["t"] <= C.hm("13:55"))
    ro = a["c"] / a["open0"] - 1
    dv = a["c"] / a["twap"] - 1
    rows.append({"d": d, "adr": feats[d]["adr20"], "trend": feats[d]["prev_close"] > feats[d]["sma20"],
                 "min_ro": ro[w].min(), "min_dv": dv[w].min(), "min_ro2": ro[w2].min(), "min_dv2": dv[w2].min(),
                 "day_rng": (a["h"].max() - a["l"].min()) / a["open0"]})
D = pd.DataFrame(rows)
print("realised day range %:", (D.day_rng * 100).describe().round(3).to_dict())
print("\nfraction of days (all / trend-up) on which the trigger fires in window 10:55-13:55 [10:25-13:55]:")
for k in (0.2, 0.3, 0.4, 0.5, 0.6, 0.8):
    f_all = (D.min_ro <= -k * D.adr).mean(); f_tr = (D[D.trend].min_ro <= -k * D[D.trend].adr).mean()
    f2 = (D.min_ro2 <= -k * D.adr).mean()
    print(f"  open-drop <= -{k:.2f} x ADR20: all {f_all:.2f}  trend {f_tr:.2f}  [10:25 start: {f2:.2f}]")
for k in (0.1, 0.15, 0.2, 0.25, 0.3, 0.4):
    f_all = (D.min_dv <= -k * D.adr).mean(); f_tr = (D[D.trend].min_dv <= -k * D[D.trend].adr).mean()
    f2 = (D.min_dv2 <= -k * D.adr).mean()
    print(f"  TWAP-dev  <= -{k:.2f} x ADR20: all {f_all:.2f}  trend {f_tr:.2f}  [10:25 start: {f2:.2f}]")
