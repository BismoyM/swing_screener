"""
diag_posthoc.py -- POST-HOC descriptive diagnostics from the saved IS / OOS outputs (reads CSVs
only; computes nothing new from market data; not used for any selection).

ai_assisted: true
"""
import numpy as np
import pandas as pd

pd.set_option("display.width", 220)
is_tr = pd.read_csv("is_trades_all.csv.gz")
is_tr = is_tr[is_tr["slip"] == "1x"].assign(period="IS")
oos_tr = pd.read_csv("postpick_oos_trades_all.csv.gz").assign(period="OOS")
allt = pd.concat([is_tr, oos_tr], ignore_index=True)
pick = "S50|TS|k0.75|w4-8|ptN|g0"


def summ(g):
    n = len(g)
    w = g[g["net"] > 0]["net"]
    lo = g[g["net"] <= 0]["net"]
    return pd.Series(dict(trades=n, win=round(100 * (g["net"] > 0).mean(), 1), net=round(g["net"].sum()),
                          per_trade=round(g["net"].mean()), avg_win=round(w.mean()) if len(w) else np.nan,
                          avg_loss=round(lo.mean()) if len(lo) else np.nan,
                          breakeven_win=round(100 * (-lo.mean()) / (w.mean() - lo.mean()), 1)
                          if len(w) and len(lo) else np.nan,
                          charges=round(g["charges"].sum())))


p = allt[allt["config"] == pick]
print(f"PICK {pick}")
print("by period:\n" + p.groupby("period").apply(summ).to_string())
print("\nby period x exit reason:\n" + p.groupby(["period", "reason"]).apply(summ).to_string())
print("\nby period x side:\n" + p.groupby(["period", "side"]).apply(summ).to_string())
print("\nby period x index:\n" + p.groupby(["period", "symbol"]).apply(summ).to_string())
print("\nlots / max loss / margin / credit (Rs) by period:")
p = p.assign(credit_rs=p["credit"] * p["units"])
print(p.groupby("period")[["lots", "max_loss", "margin", "credit_rs", "charges"]].median().round(0).to_string())
print("\nworst 6 trades of the pick:")
print(p.nsmallest(6, "net")[["period", "symbol", "side", "entry_date", "exit_date", "reason", "legs", "lots",
                             "credit", "exit_cost", "net"]].to_string(index=False))

# controls: side x agreement with T200 / S50
ctl = allt[allt["config"].str.startswith("C-")]
for st in ("T200", "S50", "BOTH"):
    c = ctl.assign(trend=np.where(ctl["st_" + st] == 1, "up", np.where(ctl["st_" + st] == -1, "down", "neutral")))
    print(f"\nCONTROLS (16 configs pooled): side x {st} state at entry")
    print(c.groupby(["period", "side", "trend"]).apply(summ)[["trades", "win", "net", "per_trade"]].to_string())

# grid summary
g = pd.read_csv("postpick_oos_results.csv")
t = g[g["kind"] == "trend"]
print("\nGRID (post-pick): trend configs with win>=70% in IS and OOS:",
      int(((t["IS_win"] >= 70) & (t["OOS_win"] >= 70)).sum()), "of 48;",
      " net>0 in IS and OOS:", int(((t["IS_net"] > 0) & (t["OOS_net"] > 0)).sum()),
      "; best IS %/yr:", t["IS_pct_per_year"].max(), "; best OOS %/yr:", t["OOS_pct_per_year"].max())
print("trend configs: IS net>0:", int((t["IS_net"] > 0).sum()), " OOS net>0:", int((t["OOS_net"] > 0).sum()),
      " OOS net>0 at 2x:", int((t["OOS_net_2x"] > 0).sum()))
c = g[g["kind"] == "control"]
print("controls: IS net>0:", int((c["IS_net"] > 0).sum()), " OOS net>0:", int((c["OOS_net"] > 0).sum()))
print("\nmean net by axis level (trend configs), IS / OOS:")
for ax in ("state", "side", "k", "win", "pt", "gate"):
    print(t.groupby(ax)[["IS_net", "OOS_net"]].mean().round(0).to_string(), "\n")
both = t[(t["IS_net"] > 0) | (t["OOS_net"] > 0)][["config", "IS_trades", "IS_win", "IS_net", "OOS_trades", "OOS_win",
                                                    "OOS_net", "OOS_net_2x", "OOS_pct_per_year"]]
print("trend configs net>0 in either period:\n" + both.to_string(index=False))
fv = pd.read_csv("filter_value.csv")
print("\nfilter value (trend config minus matched control), mean over 48 configs: "
      f"IS per-trade {fv['IS_d_per_trade'].mean():.0f}, OOS per-trade {fv['OOS_d_per_trade'].mean():.0f}; "
      f"IS total {fv['IS_d_net'].mean():.0f}, OOS total {fv['OOS_d_net'].mean():.0f}")
print(fv[fv["config"] == pick].T.to_string())
