"""run_divadj.py -- does Yahoo's dividend back-adjustment (auto_adjust=True) bias the PIT liquidity rank?
Per-name dividend yield g estimated from Yahoo adj close / panel raw close drift over the published-close
period (2024-01..2026-09); names without an estimate get the median g. Traded value recomputed on
'de-adjusted' closes adj*exp(g*years_to_end); PIT top-100/150/200 schedules rerun (0.20%)."""
import os, sys
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import vlib as V
RENAME = {"AMARAJABAT": "ARE&M", "CADILAHC": "ZYDUSLIFE", "GMRINFRA": "GMRAIRPORT", "IBULHSGFIN": "SAMMAANCAP",
          "L&TFH": "LTF", "LTI": "LTM", "LTIM": "LTM", "MCDOWELL-N": "UNITDSPR", "MOTHERSUMI": "MOTHERSON",
          "PVR": "PVRINOX", "SRTRANSFIN": "SHRIRAMFIN", "TATAMOTORS": "TMPV", "ZOMATO": "ETERNAL"}
Y = V.load_yahoo()
C, O, Vo = Y["close"], Y["open"], Y["volume"]
PC, PO, ev, rawC, _ = V.load_panel()
yraw = Y["raw"]["close"]
g = {}
for s in PC.columns:
    t = RENAME.get(s, s)
    if t not in yraw.columns:
        continue
    ratio = (yraw[t].reindex(PC.index) / PC[s]).dropna()
    r1 = ratio.loc["2024-01-01":"2024-01-31"]; r2 = ratio.loc["2026-08-01":"2026-09-18"]
    if len(r1) < 10 or len(r2) < 10:
        continue
    jump = ratio.loc["2024-01-01":"2026-09-18"].pct_change().abs().max()
    f = r1.median() / r2.median()
    yrs = (pd.Timestamp("2026-08-25") - pd.Timestamp("2024-01-15")).days / 365.25
    if jump > 0.05 or not (0.75 < f < 1.005):
        continue
    g[t] = max(0.0, -np.log(f) / yrs)
G = pd.Series(g)
print("names with a yield estimate", len(G), "| g quantiles:", (100 * G.quantile([0.1, 0.25, 0.5, 0.75, 0.9, 0.99])).round(2).to_dict())
print("top yields:", (100 * G.sort_values(ascending=False).head(12)).round(1).to_dict())
gfull = pd.Series(G.median(), index=C.columns)
gfull.update(G)
yrs_to_end = ((C.index[-1] - C.index).days / 365.25).values[:, None]
Craw = C * np.exp(yrs_to_end * gfull.reindex(C.columns).values[None, :])
idx = C.index
a = int(np.flatnonzero(idx.to_period("M") == pd.Period("2010-02", "M"))[-1]); z = int(np.flatnonzero(idx.to_period("M") == pd.Period("2026-10", "M"))[-1])
nif = Y["nifty"].iloc[a:z + 1]; tr = nif / nif.iloc[0] * 1.013 ** np.asarray((idx[a:z + 1] - idx[a]).days / 365.25)
SCH = [str(i) for i in range(1, 22)] + ["L"]
for k in (100, 150, 200):
    LR0 = V.liq_rank(C, Vo); LR1 = V.liq_rank(Craw, Vo)
    m0, m1 = (LR0 <= k), (LR1 <= k)
    sel = idx[(idx >= "2010-01-01") & (idx <= "2015-12-31")]
    chg = (m0.loc[sel] != m1.loc[sel]).sum(axis=1).mean() / 2
    b = V.Book(C, O, Y["nifty"], m1)
    EQ = {}
    for s in SCH:
        r = V.run(b, V.rank_days(idx, s), 0.002)
        EQ[s] = pd.Series(r["eq"][a:z + 1] / r["eq"][a], index=idx[a:z + 1])
    M = {s: V.metrics(EQ[s], nif, tr)[0] for s in SCH}
    f = pd.DataFrame({s: M[s] for s in SCH[:21]}).T
    k4 = V.metrics(sum(EQ[s] for s in ["5", "11", "16", "L"]) / 4, nif, tr)[0]
    L = M["L"]
    print(f"top{k}: avg names swapped in/out of the universe per day 2010-15: {chg:.1f} | L {100*L['cagr']:.2f} (exTR {100*L['ex_tr']:+.2f}) "
          f"median {100*f.cagr.median():.2f} (exTR {100*f.ex_tr.median():+.2f}) K4 {100*k4['cagr']:.2f} | luck {(L['ex_tr']-f.ex_tr.median())/L['ex_tr']*100:.0f}% "
          f"| c1 {100*(k4['ex_tr']-f.ex_tr.median()):+.2f} c2 {100*(k4['mdd']-f.mdd.median()):+.2f} | SD1 {100*f.cagr.std():.2f}")
