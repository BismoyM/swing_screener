"""
diag_ceiling.py -- POST-HOC structural diagnostic (after the OOS pass; changes nothing).

ai_assisted: true

"Perfect-win ceiling": for every config and period, the rupees the book would have made if EVERY condor it
actually opened had kept its full net credit (sum of credit_rs - entry charges, i.e. all four legs expiring
worthless). It bounds what this structure can earn under the Rs15k max-loss sizing, the Rs1.8L margin model,
the gate and the screens -- whatever the win rate.
Output: diag_ceiling.csv, diag_ceiling.out (stdout)
"""
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
YRS = {"IS": 1094 / 365.25, "OOS": 991 / 365.25}


def main():
    a = pd.read_csv(os.path.join(HERE, "is_trades_all.csv"))
    b = pd.read_csv(os.path.join(HERE, "oos_trades_all_postpick.csv.gz"))
    t = pd.concat([a, b], ignore_index=True)
    t = t[t["slippage"] == "1x"]
    # entry charges are not stored separately: expiry trades pay entry orders only (plus tiny exercise STT),
    # so use the median charges of expiry trades per config/split as the entry-charge estimate
    rows = []
    for (cfg, split), g in t.groupby(["config", "split"]):
        ent = g.loc[g["reason"] == "expiry", "charges"].median()
        ent = 105.0 if pd.isna(ent) else ent
        ceiling = float((g["credit_rs"] - ent).sum())
        rows.append(dict(config=cfg, split=split, trades=len(g), actual_net=float(g["net"].sum()),
                         ceiling_net=ceiling, ceiling_pct_yr=round(100 * ceiling / 200000 / YRS[split], 1),
                         actual_pct_yr=round(100 * g["net"].sum() / 200000 / YRS[split], 1),
                         avg_credit_rs=round(g["credit_rs"].mean(), 0), avg_max_loss=round(g["max_loss"].mean(), 0)))
    d = pd.DataFrame(rows)
    d.to_csv(os.path.join(HERE, "diag_ceiling.csv"), index=False)
    p = d.pivot(index="config", columns="split", values=["ceiling_pct_yr", "actual_pct_yr", "trades"])
    pd.set_option("display.width", 200)
    pd.set_option("display.max_rows", 100)
    print(p.sort_values(("ceiling_pct_yr", "OOS"), ascending=False).to_string())
    print("\nconfigs whose perfect-win ceiling reaches 10%/yr: IS", int((d[d.split == 'IS'].ceiling_pct_yr >= 10).sum()),
          "/ 60, OOS", int((d[d.split == 'OOS'].ceiling_pct_yr >= 10).sum()), "/ 60")
    print("median ceiling %/yr: IS", d[d.split == "IS"].ceiling_pct_yr.median(), " OOS", d[d.split == "OOS"].ceiling_pct_yr.median())
    print("average credit per condor (Rs):", round(d.avg_credit_rs.mean()), " average max loss per condor (Rs):",
          round(d.avg_max_loss.mean()))


if __name__ == "__main__":
    main()
