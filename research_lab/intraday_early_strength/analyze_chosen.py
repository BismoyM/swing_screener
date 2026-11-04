"""analyze_chosen.py -- concentration / significance diagnostics for the chosen config."""
import os, numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
n = "t1015_pc_all_k3_atr3_ratchet"
tr = {s: pd.read_csv(os.path.join(HERE, f"trades_{s}_{n}.csv")) for s in ("IS", "OOS")}
full = pd.concat([tr["IS"].assign(split="IS"), tr["OOS"].assign(split="OOS")])
for s, t in tr.items():
    print(f"== {s}: top 5 trades by net")
    print(t.sort_values("net", ascending=False).head(5)[["date", "sym", "entry", "exit", "shares", "stop0", "reason", "gross", "net", "ret_gross_bps"]].to_string(index=False))
    print(f"== {s}: bottom 5 trades by net")
    print(t.sort_values("net").head(5)[["date", "sym", "entry", "exit", "reason", "net", "ret_gross_bps"]].to_string(index=False))
    net = t["net"].values
    daily = t.groupby("date")["net"].sum()
    print(f"{s}: trade mean={net.mean():.1f} sd={net.std(ddof=1):.1f} t={net.mean()/(net.std(ddof=1)/np.sqrt(len(net))):.2f} | "
          f"daily mean={daily.mean():.1f} sd={daily.std(ddof=1):.1f} t={daily.mean()/(daily.std(ddof=1)/np.sqrt(len(daily))):.2f} days={len(daily)} pos_days={int((daily>0).sum())}")
    print(f"{s}: exit reasons:", t["reason"].value_counts().to_dict(),
          " net by reason:", t.groupby("reason")["net"].sum().round(0).to_dict())
    for k in (1, 3, 5):
        print(f"{s}: net excluding own top-{k} trades = {np.sort(net)[:-k].sum():.0f}")
    print(f"{s}: median trade net = {np.median(net):.1f}; trimmed (drop top & bottom 3) = {np.sort(net)[3:-3].sum():.0f}")
# overall top-3 removal (alternative reading)
top3 = full.sort_values("net", ascending=False).head(3)
print("== overall top-3 trades:", top3[["date", "sym", "split", "net"]].to_dict("records"))
rest = full.drop(top3.index if False else full.sort_values("net", ascending=False).head(3).index)
