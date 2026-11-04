"""run_variants.py -- sensitivity of the headline (PIT top-100/150/200, 0.20%) to: PIT rank lag, execution price,
regime filter off. For each: L, median/worst/best day, K21, K4 canonical, cond1/cond2, luck share, CAGR SD."""
import os, sys
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import vlib as V
import vvar
Y = V.load_yahoo()
C, O, Vo = Y["close"], Y["open"], Y["volume"]
idx = C.index
def ll(ym):
    return int(np.flatnonzero(idx.to_period("M") == pd.Period(ym, "M"))[-1])
a, z = ll("2010-02"), ll("2026-10")
nif = Y["nifty"].iloc[a:z + 1]
tr = nif / nif.iloc[0] * (1 + V.TR_YIELD) ** np.asarray((idx[a:z + 1] - idx[a]).days / 365.25)
SCH = [str(i) for i in range(1, 22)] + ["L"]
DAYS = {s: V.rank_days(idx, s) for s in SCH}
def summarize(tag, EQ):
    M = {s: V.metrics(EQ[s], nif, tr)[0] for s in SCH}
    f = pd.DataFrame({s: M[s] for s in SCH[:21]}).T
    L = M["L"]
    k4 = V.metrics(sum(EQ[s] for s in ["5", "11", "16", "L"]) / 4, nif, tr)[0]
    k21 = V.metrics(sum(EQ[s] for s in SCH[:21]) / 21, nif, tr)[0]
    ph = [V.metrics(sum(EQ[str(p + b)] for b in (0, 5, 11, 16)) / 4, nif, tr)[0] for p in range(1, 6)]
    phc = np.array([x["cagr"] for x in ph])
    rank = int((f.cagr > L["cagr"]).sum() + 1)
    return dict(variant=tag, L_cagr=L["cagr"], L_ex=L["ex_tr"], L_mdd=L["mdd"], L_rank=rank, med_cagr=f.cagr.median(), med_ex=f.ex_tr.median(),
                med_mdd=f.mdd.median(), worst=f.cagr.min(), best=f.cagr.max(), sd1=f.cagr.std(), k21=k21["cagr"], k4_cagr=k4["cagr"],
                k4_ex=k4["ex_tr"], k4_mdd=k4["mdd"], cond1=k4["ex_tr"] - f.ex_tr.median(), cond2=k4["mdd"] - f.mdd.median(),
                luck_med=(L["ex_tr"] - f.ex_tr.median()) / L["ex_tr"], luck_k21=(L["ex_tr"] - k21["ex_tr"]) / L["ex_tr"], sd_k4ph=phc.std(ddof=1),
                k4ph_min=phc.min(), k4ph_max=phc.max())
rows = []
for k in (100, 150, 200):
    for lag_lr in (0, 1, 5):
        LR = V.liq_rank(C, Vo, lag=lag_lr)
        b = V.Book(C, O, Y["nifty"], LR <= k)
        variants = [("base open next", dict())] if lag_lr else [
            ("base open next", dict()), ("fill next close", dict(price="close")), ("fill signal close", dict(lag=0, price="close")),
            ("open, close if |o/c-1|>15%", dict(price="open_capped", cap=0.15)), ("open, close if |o/c-1|>8%", dict(price="open_capped", cap=0.08)),
            ("regime OFF", dict(regime=False))]
        for tag, kw in variants:
            EQ = {}
            for s in SCH:
                eq, _ = vvar.run_var(b, DAYS[s], 0.002, **kw)
                EQ[s] = pd.Series(eq[a:z + 1] / eq[a], index=idx[a:z + 1])
            r = summarize(f"top{k} | LR lag {lag_lr} | {tag}", EQ)
            rows.append(r)
            print(f"{r['variant']:58s} L {100*r['L_cagr']:.2f} (rk {r['L_rank']:2d}) med {100*r['med_cagr']:.2f} [{100*r['worst']:.1f}..{100*r['best']:.1f}] "
                  f"SD1 {100*r['sd1']:.2f} K21 {100*r['k21']:.2f} K4 {100*r['k4_cagr']:.2f} SDk4ph {100*r['sd_k4ph']:.2f} | luck med {100*r['luck_med']:.0f}% k21 {100*r['luck_k21']:.0f}% | "
                  f"c1 {100*r['cond1']:+.2f} c2 {100*r['cond2']:+.2f} | mdd L {100*r['L_mdd']:.1f} med {100*r['med_mdd']:.1f} K4 {100*r['k4_mdd']:.1f}", flush=True)
pd.DataFrame(rows).to_csv(os.path.join(HERE, "v_variants.csv"), index=False, float_format="%.6f")
