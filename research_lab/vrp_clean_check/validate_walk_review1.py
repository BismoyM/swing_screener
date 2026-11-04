"""validate_walk_review1.py -- reviewer check (ai_assisted: true): does the paired analysis'
per-day 'same' P&L reproduce vcc variant-2 trades (same entry day, same strikes)?"""
import os, pandas as pd, numpy as np
H = os.path.dirname(os.path.abspath(__file__))
for sym in ["BANKNIFTY"]:
    t = pd.read_csv(os.path.join(H, f"trades_{sym}_2.csv"))
    p = pd.read_csv(os.path.join(H, f"paired_decay_{sym}_review1.csv"))
    print("lots distribution in variant 2:", t["lots"].value_counts().to_dict())
    m = t.merge(p, left_on="entry_date", right_on="d", how="left")
    m["mine_scaled"] = m["same"] * m["lots"]
    m["err"] = m["mine_scaled"] - m["net"]
    print(f"{sym}: variant-2 trades {len(t)}, matched {m['same'].notna().sum()}, "
          f"|err|<=2 Rs: {(m['err'].abs() <= 2).sum()}, max |err| {m['err'].abs().max():.1f}")
    print(m.loc[m["err"].abs() > 2, ["entry_date", "expiry", "reason", "lots", "net", "mine_scaled", "gated", "vrp_x" if "vrp_x" in m else "vrp"]].head(10).to_string(index=False))
    # gated flag consistency
    print("variant-2 entries flagged gated in my run:", int(m["gated"].sum()), "of", len(m))
