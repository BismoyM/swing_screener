"""
rerun_checks_review0.py -- reviewer (ai_assisted: true).  Uses vcc_lib_review0 (byte-identical
copy of vcc_lib.py) to
  1. rerun 1r / 2g / 2c / 2 / 3 for both splits and print the headline stats;
  2. compare the RAW vs CLEAN ATM-IV gate decision on EVERY day the gate would be evaluated
     (not just on the entry days), to see whether cleaning changes any decision anywhere;
  3. check liquidity of the prints used for every variant-2 fill: entry legs (volume, settle==close),
     stop-exit legs (volume, settle==close) -- the stop exit uses mark-grade prints that do NOT
     require volume>0;
  4. check for duplicate (d, e, strike, type) rows in the option data.
Read-only on everything outside this directory; writes nothing (stdout only).
"""
import os
import sys
import math

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np                      # noqa: E402
import pandas as pd                     # noqa: E402
import vcc_lib_review0 as L             # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 50)
pd.set_option("display.max_colwidth", 200)

SYM = sys.argv[1] if len(sys.argv) > 1 else "BANKNIFTY"
D = L.Data(SYM)
print(f"{SYM}: lot={D.lot} dates={len(D.dates)} fsp={len(D.fsp)}")

# ---- 4. duplicates
r = pd.DataFrame(dict(K=D.K, X=D.X))
dup = 0
for (d, e, o), (s0, s1) in D.idx.items():
    ks = D.K[s0:s1]
    if len(ks) > 1 and (np.diff(ks) == 0).any():
        dup += 1
print(f"(4) (d,e,type) groups containing duplicate strikes: {dup}")

# ---- 1. rerun
V = {"1r": {}, "2g": dict(gate_src="clean"), "2c": dict(leg_src="clean"),
     "2": dict(gate_src="clean", leg_src="clean", settle_src="fsp"),
     "3": dict(gate_src="clean", leg_src="clean", settle_src="fsp", entry_lag=1)}
res = {}
for tag, cfg in V.items():
    for sp in ("IS", "OOS"):
        a, z = L.SPLITS[sp]
        tr, daily, det = L.simulate(D, cfg, a, z, record=True)
        res[(tag, sp)] = (tr, daily, det)
        s = L.stats(tr, daily)
        print(f"(1) {tag:<3} {sp:<3} trades {s['trades']:>3} PF {s['pf']:<5} Sharpe {s['sharpe']:<5} net {int(s['net']):>8,} "
              f"stops {s['stops']}  meta {tr.attrs.get('meta')}")

# ---- 2. raw vs clean gate on every evaluable day (same expiry rule as lag-0 engine)
rows = []
for d in D.dates:
    if not ("2021-01-01" <= d < "2026-09-19"):
        continue
    cands = sorted((e for e in D.exp_by_d.get(d, []) if 2 <= L.dte(d, e) <= 8), key=lambda e: L.dte(d, e))
    if not cands:
        continue
    e = cands[0]
    S = float(D.spot[d])
    T = max(L.dte(d, e), 1) / 365.0
    rv = D.rvd.get(d, np.nan)
    if not np.isfinite(rv):
        continue
    ar = D.atm_raw(d, e, S, T)
    ac = D.atm_clean(d, e, S, T)
    rows.append(dict(d=d, e=e, iv_raw=ar[0] if ar else np.nan, k_raw=ar[1] if ar else np.nan,
                     iv_cln=ac[0] if ac else np.nan, k_cln=ac[1] if ac else np.nan, rv=rv))
g = pd.DataFrame(rows)
g["pass_raw"] = (g.iv_raw - g.rv) >= 0.05
g["pass_cln"] = (g.iv_cln - g.rv) >= 0.05
g["split"] = np.where(g.d < "2024-01-01", "IS", "OOS")
print("\n(2) gate decisions on every evaluable day (nearest 2-8 DTE expiry):")
print(pd.crosstab([g.split, g.pass_raw], g.pass_cln).to_string())
diff = g[g.pass_raw != g.pass_cln]
print(f"    days where raw and clean gate disagree: {len(diff)}; clean ATM missing: {g.iv_cln.isna().sum()}; "
      f"|iv_raw-iv_cln|>0.5 vol pt: {((g.iv_raw - g.iv_cln).abs() > 0.005).sum()}")
if len(diff):
    print(diff.round(4).to_string(index=False))

# ---- 3. liquidity of every variant-2 fill
def leginfo(d, e, k, o):
    j = D.row(d, e, k, o)
    if j is None:
        return None
    return dict(px=float(D.X[j]), cl=float(D.CL[j]), vol=float(D.V[j]), hi=float(D.HI[j]), lo=float(D.LO[j]))

ent, stp = [], []
for sp in ("IS", "OOS"):
    tr, daily, det = res[("2", sp)]
    for dd in det:
        rec, pos = dd["rec"], dd["pos"]
        for k, o, s, px in pos["legs"]:
            f = leginfo(pos["entry_date"], pos["expiry"], k, o)
            ent.append(dict(split=sp, d=pos["entry_date"], k=k, o=o, side=s, px=px, vol=f["vol"],
                            settle_eq_close=abs(f["px"] - f["cl"]) <= 0.051,
                            in_hl=(f["lo"] - 0.051) <= f["px"] <= (f["hi"] + 0.051)))
        if rec["reason"] == "stop":
            for k, o, s, px in pos["legs"]:
                f = leginfo(rec["exit_date"], pos["expiry"], k, o)
                stp.append(dict(split=sp, entry=pos["entry_date"], exit=rec["exit_date"], k=k, o=o, side=s,
                                exit_px=f["px"] if f else np.nan, close=f["cl"] if f else np.nan,
                                vol=f["vol"] if f else np.nan))
ent = pd.DataFrame(ent)
print("\n(3a) variant-2 entry legs: n, min volume, share settle==close, share settle within day H-L")
print(ent.groupby("split").agg(n=("vol", "size"), min_vol=("vol", "min"), p5_vol=("vol", lambda s: s.quantile(.05)),
                               settle_eq_close=("settle_eq_close", "mean"), in_hl=("in_hl", "mean")).round(3).to_string())
print(ent[~ent.settle_eq_close | ~ent.in_hl].to_string(index=False))
print("\n(3b) variant-2 stop-exit legs (exit uses mark-grade prints; volume not required):")
print(pd.DataFrame(stp).to_string(index=False))

# ---- 5. how many OOS trades are on post-weekly-ban (monthly-only) BANKNIFTY expiries?
t2 = pd.concat([res[("2", sp)][0].assign(split=sp) for sp in ("IS", "OOS")])
o2 = t2[t2.split == "OOS"].copy()
o2["regime"] = np.where(o2.entry_date >= "2024-11-20", "monthly-only (>=2024-11-20)", "weeklies (2024-01..11)")
print("\n(5) variant-2 OOS trades by expiry regime:")
for rg, x in o2.groupby("regime"):
    w, l_ = x.loc[x.net > 0, "net"].sum(), -x.loc[x.net < 0, "net"].sum()
    print(f"    {rg}: n={len(x)} net={int(x.net.sum()):,} PF={(w / l_) if l_ else float('inf'):.2f} "
          f"stops={(x.reason == 'stop').sum()}")
