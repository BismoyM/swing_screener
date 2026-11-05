"""
why_no_trade.py -- month by month over the last 3 years, why the as-coded P5 traded or sat out.  ai_assisted: true
Read-only: re-runs as_coded_p5's 'coded' variant, then replays the condor entry checks (same order as
condor_engine.run: open position -> expiry 2-8 days out -> VRP gate -> liquid strikes -> credit -> margin).
  cd research_lab/round3/portfolio_as_coded
  HOME=/root/Bismoy_new/bismoy ../../../venv/bin/python3 -B why_no_trade.py
"""
import math
import os

import numpy as np
import pandas as pd

import as_coded_p5 as a

ns, pe = a.ns, a.pe
ce, data, M = ns["ce"], ns["data"], ns["M"]
vb = ce.vb
a.pe.roll = a.roll_coded
a.pe.make_capacity = a.make_capacity_coded
a.pe.three_year_periods = lambda: [("2023-11", "2026-09", a.pe.CAP)]
ns["evaluate"]("P5", "base", "conservative", 1.0, a.YIELD)
tr, sk, _ = ns["CONDOR_CACHE"][("P5", "3y", "base", "conservative", 1.0)]
mom = ns["MOMS"]["base"]
VRP_MIN = 0.05

# ---- momentum: NIFTY vs its 200-day average on each rebalance day
nifty = M["nifty"].dropna()
nifty.index = pd.to_datetime(nifty.index).strftime("%Y-%m-%d")
ma200 = nifty.rolling(200).mean()
months = pe.months_between("2023-11", "2026-09")
mrows = []
for m in months:
    reb = str(pd.Timestamp(mom.rebalance[m]).date())
    n_at, ma_at = nifty.loc[:reb].iloc[-1], ma200.loc[:reb].iloc[-1]
    mrows.append(dict(month=m, invested=mom.on(m), rebalance=reb, nifty=n_at, ma200=ma_at,
                      rule_agrees=(n_at >= ma_at) == mom.on(m)))
mdf = pd.DataFrame(mrows)

# ---- condor: replay every entry day's checks
short_k, wing_k = vb.STRUCTS["iron_condor"]
held = [(t.entry_date, t.exit_date) for t in tr.itertuples()]
entered = set(tr["entry_date"])
skip_by = {(s.date, s.expiry): s for s in sk.itertuples()}
rows = []
for d in [d for d in data.dates if "2023-11-01" <= d < ns["END"]]:
    cand = sorted((e for e in data.exp_by_date.get(d, ()) if vb.ENTRY_DTE_MIN <= vb.dte(d, e) <= vb.ENTRY_DTE_MAX),
                  key=lambda e: vb.dte(d, e))
    if not cand:
        continue
    e = cand[0]
    r = dict(date=d, expiry=e, blocked=any(en < d < ex for en, ex in held), entered=d in entered,
             vrp=np.nan, built=False, credit_ok=False, margin_skip=(d, e) in skip_by)
    S = float(data.close.loc[d])
    T = max(vb.dte(d, e), 1) / 365.0
    iv = vb.atm_iv(data.settle, data.chain, d, e, S, T)
    rv = data.rv.loc[d] if d in data.rv.index else np.nan
    if iv is not None and np.isfinite(rv):
        r["vrp"] = iv - rv
        if iv - rv >= VRP_MIN:
            built = ce._build(data, d, e, S, S * iv * math.sqrt(T), short_k, wing_k, True)
            if built is not None:
                r["built"] = True
                legs, width = built
                credit = sum((-side) * ce.apply_slippage(px, 1.0, "SELL" if side < 0 else "BUY")
                             for k, ot, side, px in legs)
                r["credit_ok"] = credit > 0 and width > credit
    rows.append(r)
cd = pd.DataFrame(rows)


def expiry_reason(g):
    e = g["expiry"].iloc[0]
    if g["entered"].any():
        return "TRADED"
    free = g[~g["blocked"]]
    if free.empty:
        return "previous condor still open"
    if not (free["vrp"] >= VRP_MIN).any():
        best = free["vrp"].max()
        return f"options too cheap (best VRP {100 * best:+.1f} pts, needs +5)" if np.isfinite(best) \
            else "no option prices"
    if not free["built"].any():
        return "VRP ok but no strikes that traded"
    if not free["credit_ok"].any():
        return "VRP ok but credit check failed"
    ms = [skip_by[(d, e)] for d in free.loc[free["margin_skip"], "date"]]
    if ms:
        return f"MARGIN: 1 lot needs Rs{min(s.margin_1lot for s in ms) / 1e5:.2f}L, had Rs{ms[0].capital / 1e5:.2f}L"
    return "other"


ex = cd.groupby("expiry").apply(expiry_reason).rename("reason").reset_index()
ex["month"] = ex["expiry"].str[:7]
ex = ex[ex["month"].isin(months)]
best = cd[~cd["blocked"]].groupby("expiry")["vrp"].max()

out = []
for r in mdf.itertuples():
    e_m = ex[ex["month"] == r.month]
    con = "; ".join(f"{x.expiry[5:]} {x.reason}" for x in e_m.itertuples()) or "no expiry"
    mo = "invested" if r.invested else f"CASH (NIFTY {r.nifty:,.0f} < 200d {r.ma200:,.0f})"
    out.append(dict(month=r.month, momentum=mo, condor=con))
res = pd.DataFrame(out)
pd.set_option("display.width", 250)
pd.set_option("display.max_colwidth", 200)
print(res.to_string(index=False))
print("\nmomentum rule check (NIFTY>=200d on rebalance day == invested):",
      f"{int(mdf['rule_agrees'].sum())}/{len(mdf)} months agree")
print("\ncondor expiries by outcome:")
ex["kind"] = ex["reason"].str.extract(r"^(TRADED|previous condor still open|options too cheap|MARGIN|VRP ok[^(]*|"
                                      r"no option prices|other)")[0]
ex["era"] = np.where(ex["expiry"] < "2024-11-20", "weekly+monthly era (to Nov-2024)", "monthly only (Nov-2024 on)")
print(ex.groupby(["era", "kind"]).size().to_string())
res.to_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "why_no_trade.csv"), index=False)
ex.to_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "why_no_trade_expiries.csv"), index=False)
