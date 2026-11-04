"""gate_value_review1.py -- reviewer analysis (ai_assisted: true). Read-only.
Uses paired_decay_<SYM>_review1.csv (every day with a clean condor, 1 lot, same-day entry P&L).
(a) raw and within-cell gate premium, expiry-clustered bootstrap
(b) P&L by VRP bucket (is the response smooth?)
(c) calendar-day IV vs trading-day RV: gate on a trading-day-consistent VRP
(d) the live regime: monthly-only expiries after Nov-2024, and Tuesday expiries from Sep-2025"""
import os, sys, math, numpy as np, pandas as pd
H = os.path.dirname(os.path.abspath(__file__))
RNG = np.random.default_rng(11)
P = os.path.expanduser("~/gamma_lab_data/parquet")
u = pd.read_parquet(os.path.join(P, "underlying_panel.parquet"))
cal = np.array(sorted(set(pd.to_datetime(u["trade_date"]).dt.strftime("%Y-%m-%d"))))

def ntd(d, e):
    return int(((cal > d) & (cal <= e)).sum())

def cboot(df, fn, n=2000):
    groups = [g for _, g in df.groupby("e")]
    pt = fn(df)
    vals = []
    for _ in range(n):
        idx = RNG.integers(0, len(groups), len(groups))
        vals.append(fn(pd.concat([groups[j] for j in idx])))
    vals = np.array([v for v in vals if np.isfinite(v)])
    return pt, np.percentile(vals, 5), np.percentile(vals, 95)

def prem(df, flag="gated", col="same", cells=True):
    if not cells:
        return df.loc[df[flag], col].mean() - df.loc[~df[flag], col].mean()
    num = den = 0
    for _, g in df.groupby(["dow", "dte"]):
        gg, gu = g[g[flag]], g[~g[flag]]
        if len(gg) < 1 or len(gu) < 3:
            continue
        num += len(gg) * (gg[col].mean() - gu[col].mean()); den += len(gg)
    return num / den if den else np.nan

for sym in sys.argv[1:] or ["BANKNIFTY"]:
    df = pd.read_csv(os.path.join(H, f"paired_decay_{sym}_review1.csv")).dropna(subset=["same"])
    df["ntd"] = [ntd(a, b) for a, b in zip(df["d"], df["e"])]
    # vrp column = iv_cal - rv ; recover iv_cal needs rv: iv_td - rv = iv_cal*f - rv where f = sqrt((dte/365)/(ntd/252))
    # we stored vrp only, so rebuild iv via vcc data is avoided: carry rv from the panel
    close = u[u["symbol"] == sym].copy()
    close["d"] = pd.to_datetime(close["trade_date"]).dt.strftime("%Y-%m-%d")
    close = close.sort_values("d").drop_duplicates("d").set_index("d")["close"].astype(float)
    rv = (np.log(close / close.shift(1)).rolling(20).std() * math.sqrt(252)).to_dict()
    df["rv"] = df["d"].map(rv)
    df["iv"] = df["vrp"] + df["rv"]
    df["f"] = np.sqrt((df["dte"] / 365.0) / (df["ntd"] / 252.0))
    df["vrp_td"] = df["iv"] * df["f"] - df["rv"]
    df["gated_td"] = df["vrp_td"] >= 0.05
    print("=" * 100)
    print(sym, " (1 lot, same-day entry at settle, clean data, every day with a clean condor)")
    for sp in ["IS", "OOS"]:
        s = df[df["split"] == sp]
        print(f"\n-- {sp}: days {len(s)}, gated {int(s['gated'].sum())}, expiry clusters {s['e'].nunique()}; "
              f"mean P&L gated {s.loc[s['gated'],'same'].mean():.0f} vs ungated {s.loc[~s['gated'],'same'].mean():.0f}")
        for lab, cells in (("raw", False), ("within dow x DTE", True)):
            pt, lo, hi = cboot(s, lambda x: prem(x, cells=cells))
            print(f"   gate premium ({lab:16s}): {pt:6.0f}  [90% {lo:6.0f}, {hi:6.0f}]")
        pt, lo, hi = cboot(s, lambda x: x.loc[x["gated"], "same"].mean())
        print(f"   mean P&L on gated days: {pt:6.0f}  [90% {lo:6.0f}, {hi:6.0f}]")
        # VRP buckets
        b = pd.cut(s["vrp"] * 100, [-100, 0, 2, 3, 4, 5, 6, 7, 10, 100])
        print("   P&L by VRP bucket (cal-IV minus RV, vol pts):")
        print("   " + s.groupby(b, observed=True)["same"].agg(["size", "mean"]).round(0).to_string().replace("\n", "\n   "))
        # trading-day-consistent gate
        pt, lo, hi = cboot(s, lambda x: prem(x, flag="gated_td", cells=True))
        n_td = int(s["gated_td"].sum())
        print(f"   trading-day-consistent gate (IV_td-RV>=5): gated days {n_td}; mean gated P&L "
              f"{s.loc[s['gated_td'],'same'].mean():.0f}; within-cell premium {pt:.0f} [90% {lo:.0f}, {hi:.0f}]")
        print(f"   mean IV_cal/IV_td on gated days {1/s.loc[s['gated'],'f'].mean():.3f}; on all days {1/s['f'].mean():.3f}")
    if sym == "BANKNIFTY":
        for lab, m in (("monthly-only (expiry > 2024-11-20)", df["e"] > "2024-11-20"),
                       ("Tuesday expiries (expiry >= 2025-09-01)", df["e"] >= "2025-09-01")):
            s = df[m]
            print(f"\n-- live regime {lab}: days {len(s)}, gated {int(s['gated'].sum())} in "
                  f"{s.loc[s['gated'],'e'].nunique()} expiry cycles (of {s['e'].nunique()})")
            print(f"   mean P&L gated {s.loc[s['gated'],'same'].mean():.0f} (n={int(s['gated'].sum())}) vs ungated {s.loc[~s['gated'],'same'].mean():.0f}")
            print(f"   mean IV_cal/IV_td: all days {1/s['f'].mean():.3f}; entry-day weekday x DTE mix:")
            print("   " + s.groupby(["dow", "dte"]).agg(n=("same", "size"), gated=("gated", "sum"), f=("f", lambda x: round(1/x.mean(), 3))).to_string().replace("\n", "\n   "))
        # IS/weekly-era mix for comparison
        s = df[df["split"] == "IS"]
        print("\n-- IS weekly era for comparison: weekday x DTE mix of gated days and IV_cal/IV_td")
        print("   " + s.groupby(["dow", "dte"]).agg(n=("same", "size"), gated=("gated", "sum"), f=("f", lambda x: round(1/x.mean(), 3)), pnl_gated=("same", lambda x: round(x[s.loc[x.index, 'gated']].mean(), 0))).to_string().replace("\n", "\n   "))
