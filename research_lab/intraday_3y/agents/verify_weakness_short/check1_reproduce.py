"""Check 1: reproduce DEV / HOLDOUT / SEEN for t1015_X3_Y3_k2_tgt1_top1 and diff against the claim."""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RES = "/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_3y/agents/weakness_short"

CFG = dict(k=11, X=0.03, Y=3.0, katr=2.0, tgt=1.0, top=1, gate="down")
out = {}
allt = []
for p in ("DEV", "HOLDOUT", "SEEN"):
    tr = v.run(v.period(p), **CFG)
    tr["period"] = p
    allt.append(tr)
    s = v.summ(tr)
    s["skips"] = tr.attrs["skips"]
    out[p] = s
    print(p, json.dumps(s))
mine = pd.concat(allt, ignore_index=True)
mine.to_csv(os.path.join(HERE, "my_final_trades.csv"), index=False)

theirs = pd.read_csv(os.path.join(RES, "final_trades.csv"))
theirs = theirs[theirs["sleeve"] == "short"] if "sleeve" in theirs else theirs
print("\ntheirs rows:", len(theirs), theirs["period"].value_counts().to_dict())
m = mine.merge(theirs, on=["date"], how="outer", suffixes=("_v", "_r"), indicator=True)
print("date-level merge:", m["_merge"].value_counts().to_dict())
both = m[m["_merge"] == "both"]
same_sym = (both["sym_v"] == both["sym_r"])
print("same symbol on common dates:", int(same_sym.sum()), "/", len(both))
diffsym = both[~same_sym][["date", "sym_v", "sym_r", "rel_v", "rel_r"]]
if len(diffsym):
    print(diffsym.to_string())
ss = both[same_sym]
for col in ("entry", "exit", "shares", "net_0.0003"):
    dif = (ss[f"{col}_v"] - ss[f"{col}_r"]).abs()
    print(f"{col}: max abs diff {dif.max():.4f}, n>0.01: {(dif > 0.01).sum()}")
print("reason mismatch:", int((ss["reason_v"] != ss["reason_r"]).sum()))
only_v = m[m["_merge"] == "left_only"][["date", "sym_v", "rel_v"]]
only_r = m[m["_merge"] == "right_only"][["date", "sym_r", "rel_r"]]
print("only mine:\n", only_v.to_string())
print("only theirs:\n", only_r.to_string())
claimed = {"DEV": dict(n=113, win=78.8, net=85432, net_2x=72096, pf=2.04, t_day=3.07),
           "HOLDOUT": dict(n=90, win=70.0, net=7398, net_2x=-3194, pf=1.07, t_day=0.27),
           "SEEN": dict(n=60, win=75.0, net=18192, net_2x=11127, pf=1.35, t_day=0.97)}
for p in claimed:
    print(p, "claimed", claimed[p], "\n      mine   ", {k: out[p][k] for k in claimed[p]})
json.dump(out, open(os.path.join(HERE, "check1_summary.json"), "w"), indent=1, default=str)
