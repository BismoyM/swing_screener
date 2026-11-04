"""DEV-only robustness of the pick (pre-registered): drop best 5, 5-min-late entry, per-year split; plus where the
gross return comes from (15:15 -> day close, overnight gap, 09:15 -> 09:30) and weekday/size diagnostics."""
import json
import numpy as np, pandas as pd
import overnight_lib as ol
kit = ol.kit
data = kit.load(); F = ol.build_features(data)
P = json.load(open("pick.json")); cfg = P["cfg"]
tr = ol.period_run(data, F, cfg, "DEV")
late = ol.period_run(data, F, cfg, "DEV", entry_slots=ol.LATE_SLOTS)
pd.set_option("display.width", 220)
print("PICK", P["pick"], cfg)
print("DEV           ", ol.stats(tr))
print("DEV late entry", ol.stats(late))
srt = tr.sort_values("net_0.0003", ascending=False)
print("DEV drop best 5 trades: net %.0f (best 5 sum %.0f) | drop best 10: %.0f" % (srt["net_0.0003"].iloc[5:].sum(), srt["net_0.0003"].iloc[:5].sum(), srt["net_0.0003"].iloc[10:].sum()))
daily = tr.groupby("date")["net_0.0003"].sum().sort_values(ascending=False)
print("DEV drop best 10 DAYS: net %.0f ; worst day %.0f ; best day %.0f" % (daily.iloc[10:].sum(), daily.min(), daily.max()))
print("halves", ol.halves(tr))
print(ol.yearly(tr).to_string())
print(kit.monthly(tr).to_string())
# decomposition of gross return per trade (bps): entry -> day-d last close (pc of d+1), overnight gap (pc[d+1] -> first open d+1), open -> exit
pc = np.asarray(data.pc); di = {x: i for i, x in enumerate(data.dates)}; si = {x: i for i, x in enumerate(data.syms)}
a, b, c = [], [], []
for _, r in tr.iterrows():
    d, s, e = di[r["date"]], si[r["sym"]], di[r["exit_date"]]
    lc = pc[d + 1, s]; fo = float(F["fo"][e, s])
    if not (np.isfinite(lc) and np.isfinite(fo)): continue
    a.append(1e4 * np.log(lc / r["entry"])); b.append(1e4 * np.log(fo / lc)); c.append(1e4 * np.log(r["exit"] / fo))
print("gross decomposition (mean log bps): 15:15->close %.1f | close->next open %.1f | open->exit %.1f | n=%d" % (np.mean(a), np.mean(b), np.mean(c), len(a)))
print("medians: %.1f | %.1f | %.1f" % (np.median(a), np.median(b), np.median(c)))
tr["wd"] = pd.to_datetime(tr["date"]).dt.dayofweek
print(tr.groupby("wd").agg(n=("net_0.0003", "size"), win=("net_0.0003", lambda x: round(100 * (x > 0).mean(), 1)), net=("net_0.0003", "sum"), gross_bps=("ret_bps", "mean")).round(1).to_string())
tr["relb"] = pd.cut(tr["rel"], [0.03, 0.05, 0.08, 0.12, 0.3])
print(tr.groupby("relb", observed=True).agg(n=("net_0.0003", "size"), win=("net_0.0003", lambda x: round(100 * (x > 0).mean(), 1)), net=("net_0.0003", "sum"), gross_bps=("ret_bps", "mean")).round(1).to_string())
print("npicks:", tr["npicks"].value_counts().to_dict(), "entry slots:", tr["entry_slot"].value_counts().to_dict(), "exit slots:", tr["exit_slot"].value_counts().head(5).to_dict())
print("top symbols:", tr["sym"].value_counts().head(10).to_dict())
print("top 10 trades:\n", srt.head(10)[["date", "sym", "rel", "rvol", "entry", "exit", "ret_bps", "net_0.0003"]].to_string())
print("worst 10 trades:\n", srt.tail(10)[["date", "sym", "rel", "rvol", "entry", "exit", "ret_bps", "net_0.0003"]].to_string())
