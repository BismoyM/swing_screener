"""Sanity checks: re-derive a few trades from raw bars; day/month concentration of signals."""
import os, sys
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gap_reversal_lab as L

tr = pd.read_csv(os.path.join(HERE, "trades_gap1.5_or30_none.csv"))
rng = np.random.default_rng(7)
for _, t in tr.iloc[rng.choice(len(tr), 3, replace=False)].iterrows():
    d = pd.read_pickle(os.path.join(L.CACHE, f"{t.sym}.pkl"))
    d.index = d.index.tz_convert(L.IST)
    dk = d.index.year * 10000 + d.index.month * 100 + d.index.day
    day = d[dk == t.dk]; prev = d[dk < t.dk]
    pc = prev["Close"].iloc[-1]; op = day["Open"].iloc[0]
    orh = day.between_time("09:15", "09:40")["High"].max()
    print(f"\n{t.sym} {t.dk}: prev close {pc} open {op} gap {op/pc-1:.4f} (csv {t.gap}) ORH30 {orh}")
    hm = lambda mm: f"{mm//60:02d}:{mm%60:02d}"
    sig = day.between_time(hm(t.sig_min), hm(t.sig_min)).iloc[0]
    ent = day.between_time(hm(t.entry_min), hm(t.entry_min)).iloc[0]
    lowsofar = day.between_time("09:15", hm(t.sig_min))["Low"].min()
    print(f"  signal bar {hm(t.sig_min)} close {sig.Close} > ORH {orh}? {sig.Close > orh}; "
          f"earlier closes > ORH: {(day.between_time('09:45', hm(t.sig_min - 5))['Close'] > orh).any() if t.sig_min > 585 else False}")
    print(f"  entry {hm(t.entry_min)} open {ent.Open} (csv {t.entry}); stop {lowsofar*(1-L.STOP_BUF):.4f} (csv {t.stop})")
    print(f"  exit {hm(t.exit_min)} reason {t.reason} px {t.exit}; net {t.net} gross {t.gross} charges {t.charges}")
    w = day.between_time(hm(t.entry_min), "15:15")
    print(f"  min low entry..15:10 {w.between_time(hm(t.entry_min), '15:10')['Low'].min()}  15:15 open "
          f"{w.between_time('15:15','15:15')['Open'].values}")

# charges sanity
from intraday_paper_engine import calculate_intraday_charges
print("\ncharges for Rs66k round trip @ flat price:", calculate_intraday_charges(1000, 1000, 66)["total"])

# concentration: events / signals per month and per day (all-signal population, chosen cfg)
ev, _, _ = L.load_events(1)
e = pd.DataFrame([dict(dk=x["dk"], gap=x["gap"], ngap=x["ngap"]) for x in ev])
e["month"] = e.dk // 100
print("\ngap-down>=1.5% events per month:\n", e.groupby("month").size().to_string())
print("\nevents with gap<=-4% per month:\n", e[e.gap <= -0.04].groupby("month").size().to_string())
cfg = dict(gap=0.015, ref="or30", target="none", nifty=False, trail=False)
allt = pd.DataFrame([t for t in (L.make_trade(x, cfg) for x in ev) if t is not None])
for lab, r in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE)):
    s = allt[(allt.dk >= r[0]) & (allt.dk <= r[1])]
    byday = s.groupby("dk")["net"].agg(["size", "sum"]).sort_values("sum")
    print(f"\n{lab} all-signal: {len(s)} trades on {len(byday)} days; top-5 days net "
          f"{byday['sum'].tail(5).round().tolist()} (sizes {byday['size'].tail(5).tolist()}); "
          f"total {s.net.sum():.0f}; ex top-5 days {byday['sum'].iloc[:-5].sum():.0f}")
nf = pd.Series(L.load_nifty_gaps())
print("\nNIFTY gap days <= -1%:", nf[nf <= -0.01].round(4).to_dict())
