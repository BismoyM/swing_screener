"""verify_sim.py -- independent pandas re-implementation of one config to cross-check common.sim_day."""
import json, numpy as np, pandas as pd
import common as C
nifty = C.load_is_nifty()
days = sorted(set(nifty.index.normalize()))
feats = C.daily_features(days)
cfg = json.load(open("pick_B.json"))
arr = [(d, C.day_arrays(nifty[nifty.index.normalize() == d])) for d in days]
t_main = C.run(arr, feats, cfg)
rows = []
for d in days:
    g = nifty[nifty.index.normalize() == d].copy()
    f = feats[d]
    o0 = g["Open"].iloc[0]
    tm = g.index.strftime("%H:%M")
    win = (tm >= cfg["w0"]) & (tm <= cfg["w1"])
    trig = win & (g["Close"] / o0 - 1 <= -cfg["k"] * f["adr20"])
    if not trig.any():
        continue
    i = int(np.argmax(trig.values))
    e = g.iloc[i + 1:]
    e = e[e.index.strftime("%H:%M") <= "15:10"]
    entry = e["Open"].iloc[0]
    stop = entry * (1 - cfg["stop_k"] * f["adr20"])
    hit = e[e["Low"] <= stop]
    ex = min(stop, hit["Open"].iloc[0]) if len(hit) else e["Close"].iloc[-1]
    rows.append({"date": d.date().isoformat(), "entry_t": e.index[0].strftime("%H:%M"),
                 "ret_bp": (ex / entry - 1) * 1e4})
v = pd.DataFrame(rows)
m = t_main[["date", "ret_bp"]].merge(v, on="date", how="outer", suffixes=("_main", "_indep"))
print("trades main/indep:", len(t_main), len(v), "| max |diff| bp:", float((m.ret_bp_main - m.ret_bp_indep).abs().max()))
print("mean gross bp main/indep:", round(t_main.ret_bp.mean(), 3), round(v.ret_bp.mean(), 3))
# spot-check: one TWAP-target trade printed bar by bar
c2 = dict(cfg, tgt="twap")
t2 = C.run(arr, feats, c2)
r = t2[t2.reason == "target"].iloc[0]
d = pd.Timestamp(r["date"]); g = nifty[nifty.index.normalize() == d]
a = C.day_arrays(g); i = int(np.where(a["t"] == r["entry_t"])[0][0]) - 1
print(f"\nTWAP-target trade {r['date']}: decision bar {g.index[i].time()} close {a['c'][i]:.2f}, open0 {a['open0']:.2f}, "
      f"drop {(a['c'][i]/a['open0']-1)*100:.3f}% vs -{cfg['k']}xADR={-cfg['k']*feats[d]['adr20']*100:.3f}%, TWAP {a['twap'][i]:.2f}")
print(f"  entry(ETF) {r['entry']:.4f} (index open {a['o'][i+1]:.2f} x ratio), target {r['target']:.4f} (+{(r['target']/r['entry']-1)*1e4:.1f}bp), "
      f"stop {r['stop']:.4f} (-{(1-r['stop']/r['entry'])*1e4:.1f}bp), exit {r['exit']:.4f} at {r['exit_t']//60}:{r['exit_t']%60:02d}, gross {r['gross']:.0f}, net {r['net']:.0f}")
