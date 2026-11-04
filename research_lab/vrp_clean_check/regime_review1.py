"""regime_review1.py -- reviewer analysis (ai_assisted: true). Read-only on inputs.
1) How much of the OOS sample is in the regime the live engine actually trades
   (BANKNIFTY monthly-only after the weekly contracts ended Nov-2024; Tuesday expiries from Sep-2025)?
2) Weekday/DTE make-up of entries; VRP gate with calendar-day IV vs trading-day RV.
3) Concentration of net in a few trades."""
import os, math, pandas as pd, numpy as np
H = os.path.dirname(os.path.abspath(__file__))
P = os.path.expanduser("~/gamma_lab_data/parquet")
u = pd.read_parquet(os.path.join(P, "underlying_panel.parquet"))
cal = sorted(set(pd.to_datetime(u["trade_date"]).dt.strftime("%Y-%m-%d")))
cal_idx = {d: i for i, d in enumerate(cal)}

def ntd(d, e):
    """trading sessions after d up to and including e."""
    return sum(1 for x in cal if d < x <= e)

def pf(x):
    w, l = x[x > 0].sum(), -x[x < 0].sum()
    return round(w / l, 2) if l > 0 else float("inf")

def summ(t):
    if len(t) == 0:
        return "n=0"
    return f"n={len(t):3d} net={t['net'].sum():9,.0f} PF={pf(t['net']):5} win={100*(t['net']>0).mean():5.1f}% mean={t['net'].mean():7,.0f}"

for sym in ["BANKNIFTY", "NIFTY"]:
    print("=" * 100)
    print(sym)
    opt = pd.read_parquet(os.path.join(P, "by_symbol", f"{sym}.parquet"), columns=["trade_date", "expiry"])
    exps = sorted(set(pd.to_datetime(opt["expiry"]).dt.strftime("%Y-%m-%d")))
    # monthly expiry = last expiry of its calendar month
    em = pd.Series(exps)
    last_in_month = set(em.groupby(em.str[:7]).max())
    for v in ["1", "2", "3"]:
        f = os.path.join(H, f"trades_{sym}_{v}.csv")
        t = pd.read_csv(f)
        t["exp_dow"] = pd.to_datetime(t["expiry"]).dt.day_name().str[:3]
        t["ent_dow"] = pd.to_datetime(t["entry_date"]).dt.day_name().str[:3]
        t["dte"] = (pd.to_datetime(t["expiry"]) - pd.to_datetime(t["entry_date"])).dt.days
        t["ntd"] = [ntd(a, b) for a, b in zip(t["entry_date"], t["expiry"])]
        t["monthly"] = t["expiry"].isin(last_in_month)
        o = t[t["split"] == "OOS"]
        print(f"\n-- variant {v}: OOS all            {summ(o)}")
        if sym == "BANKNIFTY":
            a = o[o["expiry"] <= "2024-11-20"]; b = o[o["expiry"] > "2024-11-20"]; c = o[o["expiry"] >= "2025-09-01"]
            print(f"   OOS weekly era (exp<=2024-11-20) {summ(a)}")
            print(f"   OOS monthly-only (exp>2024-11-20) {summ(b)}")
            print(f"   OOS Tuesday-expiry era (exp>=2025-09-01) {summ(c)}")
            print(f"   OOS monthly-expiry trades in weekly era {summ(a[a['monthly']])}")
            if len(b):
                print(b[[c for c in ["signal_date", "entry_date", "expiry", "exp_dow", "ent_dow", "dte", "ntd", "iv", "rv", "vrp", "reason", "net"] if c in b.columns]].to_string(index=False))
        if v == "2":
            # weekday / DTE composition
            for sp in ["IS", "OOS"]:
                s = t[t["split"] == sp]
                print(f"\n   {sp} entries by entry-weekday x DTE (n, net):")
                g = s.groupby(["ent_dow", "dte"]).agg(n=("net", "size"), net=("net", "sum"))
                print("   " + g.to_string().replace("\n", "\n   "))
            # calendar-day IV vs trading-day RV: IV_td = IV_cal * sqrt((dte/365)/(ntd/252))
            t["iv_td"] = t["iv"] * np.sqrt((t["dte"] / 365.0) / (t["ntd"] / 252.0))
            t["vrp_td"] = t["iv_td"] - t["rv"]
            t["iv_infl"] = t["iv"] / t["iv_td"]
            for sp in ["IS", "OOS"]:
                s = t[t["split"] == sp]
                keep = s[s["vrp_td"] >= 0.05]
                drop = s[s["vrp_td"] < 0.05]
                print(f"\n   {sp}: mean IV_cal/IV_td factor {s['iv_infl'].mean():.3f}; mean VRP_cal {100*s['vrp'].mean():.1f} vs VRP_td {100*s['vrp_td'].mean():.1f} pts")
                print(f"   {sp}: entries still >=5 pts on a trading-day-consistent VRP: {summ(keep)}")
                print(f"   {sp}: entries that fall below 5 pts                         : {summ(drop)}")
            # concentration
            for sp in ["IS", "OOS"]:
                s = t[t["split"] == sp].sort_values("net", ascending=False)
                tot = s["net"].sum()
                print(f"\n   {sp}: top-1/3/5 winners = {100*s['net'].iloc[:1].sum()/tot:.0f}% / {100*s['net'].iloc[:3].sum()/tot:.0f}% / {100*s['net'].iloc[:5].sum()/tot:.0f}% of net {tot:,.0f};"
                      f" PF ex top-1 {pf(s['net'].iloc[1:])}, ex top-3 {pf(s['net'].iloc[3:])}")
                print("   top 5:", "; ".join(f"{r.entry_date}->{r.expiry} vrp {100*r.vrp:.1f} net {r.net:,.0f}" for r in s.head(5).itertuples()))
            # by calendar year
            t["yr"] = t["entry_date"].str[:4]
            print("\n   by year (variant 2):")
            print("   " + t.groupby("yr").agg(n=("net", "size"), net=("net", "sum"), pf=("net", pf)).to_string().replace("\n", "\n   "))
