"""exitbar_verify_timing.py -- Angel vs Yahoo agreement at the exact bars the strategy trades:
10:25 close (decision), 10:30 open (entry), 15:10 close (exit), split by closing-auction days
(Angel has no 15:15/15:20 bars) vs normal days, and for momentum names (day ret >= 4% at 10:30).
Read-only."""
import glob, os, numpy as np, pandas as pd
CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m/"
Y = pd.read_pickle("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength/fresh_oos/yahoo_5m.pkl")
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
        try:
            r = dict(sym=s, d=d, cas=(T("15:15") not in a.index) and (T("15:20") not in a.index),
                     a_dec=a.Close[T("10:25")], y_dec=b.Close[T("10:25")],
                     a_ent=a.Open[T("10:30")], y_ent=b.Open[T("10:30")],
                     a_ex=a.Close[T("15:10")], y_ex=b.Close[T("15:10")],
                     a_o=a.Open.iloc[0], a_915=a.index[0] == T("09:15"))
        except KeyError:
            continue
        rows.append(r)
r = pd.DataFrame(rows)
r["mom"] = False
print("stock-days with all bars:", len(r), " closing-auction days:", int(r.cas.sum()))
for name, sub in (("all", r), ("CAS days", r[r.cas]), ("normal days", r[~r.cas])):
    for k in ("dec", "ent", "ex"):
        x = 1e4 * (sub[f"y_{k}"] / sub[f"a_{k}"] - 1)
        print(f"  {name:12s} {k:3s}: n={len(x)} mean(Y/A-1)={x.mean():+.2f}bps  frac|diff|>5bps={np.mean(np.abs(x)>5):.4f}  "
              f"frac>20bps={np.mean(np.abs(x)>20):.4f}")
# trade-relevant: ex/ent ratio difference (the P&L a long trade books) between sources
pa = 1e4 * (r.a_ex / r.a_ent - 1); py = 1e4 * (r.y_ex / r.y_ent - 1)
print(f"  long 10:30->15:10 return, Yahoo minus Angel: mean {np.mean(py-pa):+.2f}bps, median {np.median(py-pa):+.2f}, "
      f"CAS days mean {np.mean((py-pa)[r.cas]):+.2f}bps")
