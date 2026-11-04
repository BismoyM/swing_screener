"""exitproxy_verify_timing.py -- on closing-auction (CAS) days, is Angel's 15:10 close (= what a
15:15 square-off books as LTP) better proxied in Yahoo by the 15:15 bar OPEN than by Yahoo's 15:10
close?  Then re-price the FRESH trades' eod exits with that proxy and recompute net. Read-only."""
import glob, os, sys, numpy as np, pandas as pd
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
from intraday_paper_engine import calculate_intraday_charges
CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m/"
Y = pd.read_pickle("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength/fresh_oos/yahoo_5m.pkl")
HERE = os.path.dirname(os.path.abspath(__file__))
def angel(s):
    df = pd.read_pickle(CACHE + s + ".pkl").copy()
    df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None); return df
syms = sorted(os.path.basename(p)[:-4] for p in glob.glob(CACHE + "*.pkl") if not os.path.basename(p).startswith("__"))
rows = []
for s in syms:
    if s not in Y: continue
    A = angel(s); A = A[(A.index >= "2026-08-07") & (A.index < "2026-09-18")]
    B = Y[s]; B = B[(B.index >= "2026-08-07") & (B.index < "2026-09-18")]
    ad = {d: g for d, g in A.groupby(A.index.normalize())}
    for d, b in B.groupby(B.index.normalize()):
        a = ad.get(d)
        if a is None: continue
        T = lambda hm: d + pd.Timedelta(hm + ":00")
        y_cas = (T("15:20") not in b.index) and (T("15:25") not in b.index) and (T("15:15") in b.index)
        a_cas = (T("15:15") not in a.index) and (T("15:20") not in a.index)
        if T("15:10") not in a.index or T("15:10") not in b.index or T("10:25") not in a.index:
            continue
        pc = A[A.index.normalize() < d]
        rows.append(dict(sym=s, d=d, a_cas=a_cas, y_cas=y_cas, a_ex=a.Close[T("15:10")], y_ex=b.Close[T("15:10")],
                         y_1515o=b.Open.get(T("15:15"), np.nan), a_dec=a.Close[T("10:25")],
                         a_pc=pc.Close.iloc[-1] if len(pc) else np.nan))
r = pd.DataFrame(rows)
print("CAS classification agreement (Angel pattern vs Yahoo pattern):", pd.crosstab(r.a_cas, r.y_cas).to_dict())
c = r[r.a_cas & r.y_cas]
e1 = 1e4 * (c.y_ex / c.a_ex - 1); e2 = 1e4 * (c.y_1515o / c.a_ex - 1)
print(f"CAS days n={len(c)}: Yahoo 15:10 close vs Angel 15:10 close: frac|d|>5bps={np.mean(np.abs(e1)>5):.3f} mean={e1.mean():+.2f}")
print(f"                 Yahoo 15:15 OPEN  vs Angel 15:10 close: frac|d|>5bps={np.mean(np.abs(e2)>5):.3f} mean={e2.mean():+.2f}")
mom = c[(c.a_dec / c.a_pc - 1) >= 0.04]
m1 = 1e4 * (mom.y_ex / mom.a_ex - 1)
print(f"momentum names (up >=4% at 10:30) on CAS days n={len(mom)}: Yahoo-Angel 15:10 close mean {m1.mean():+.2f}bps "
      f"median {m1.median():+.2f}bps")
# re-price FRESH eod exits on Yahoo-CAS days with the Yahoo 15:15 open (Angel-equivalent 15:15 LTP)
tr = pd.read_csv(os.path.join(HERE, "trades_FRESH_t1030_rs4_rv3_k2_atr3_up.csv"))
out = []
for _, t in tr.iterrows():
    b = Y[t.sym]; d = pd.Timestamp(t.date)
    T = lambda hm: d + pd.Timedelta(hm + ":00")
    cas = (T("15:20") not in b.index) and (T("15:25") not in b.index) and (T("15:15") in b.index)
    ex = t.exit
    if t.reason == "eod" and cas:
        ex = float(b.Open[T("15:15")])
    ef, xf = t.entry * 1.0003, ex * 0.9997
    net = t.shares * (xf - ef) - calculate_intraday_charges(ef, xf, t.shares)["total"]
    out.append(dict(date=t.date, sym=t.sym, cas=cas, exit_ref=t.exit, exit_alt=round(ex, 2), net_ref=t["net_0.0003"], net_alt=net))
o = pd.DataFrame(out)
print(o.round(2).to_string(index=False))
pos, neg = o.net_alt[o.net_alt > 0].sum(), -o.net_alt[o.net_alt < 0].sum()
print(f"FRESH net ref={o.net_ref.sum():.0f}  net with Angel-equivalent 15:15 exit on CAS days={o.net_alt.sum():.0f}  PF={pos/neg:.3f}  "
      f"CAS trades={int(o.cas.sum())}/{len(o)}")
