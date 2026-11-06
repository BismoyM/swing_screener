import glob, os, numpy as np, pandas as pd
ME = "/root/Bismoy_new/bismoy/swing_screener/research_lab/momentum_enhance"
P = os.path.expanduser("~/gamma_lab_data/parquet")
C = pd.read_parquet(f"{ME}/adj_close.parquet"); O = pd.read_parquet(f"{ME}/adj_open.parquet")[C.columns]
fs = []
for f in sorted(glob.glob(f"{P}/futures/*.parquet")):
    x = pd.read_parquet(f, columns=["trade_date","symbol","instrument","expiry","high","low","close","volume_lots"])
    x = x[x.instrument == "FUTSTK"]
    v = x.groupby("symbol").volume_lots.sum()
    x = x.sort_values("volume_lots").groupby("symbol").tail(1).set_index("symbol")
    x["vol"] = v
    fs.append(x[["trade_date","high","low","close","vol"]].reset_index())
F = pd.concat(fs); F["trade_date"] = pd.to_datetime(F.trade_date)
def piv(c): return F.pivot_table(index="trade_date", columns="symbol", values=c).reindex(index=C.index, columns=C.columns)
fh, fl, fc, fv = piv("high"), piv("low"), piv("close"), piv("vol")
H = C * fh / fc; L = C * fl / fc
H = np.maximum(H, C); L = np.minimum(L, C)
u = pd.read_parquet(f"{P}/underlying_panel.parquet")
n = u[u.symbol == "NIFTY"].copy(); n["trade_date"] = pd.to_datetime(n.trade_date)
N = n.set_index("trade_date").close.reindex(C.index).ffill()
pd.to_pickle(dict(C=C, O=O, H=H, L=L, V=fv, N=N), "panel.pkl")
print(C.shape, H.notna().mean().mean(), fv.notna().mean().mean())
