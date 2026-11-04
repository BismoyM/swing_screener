"""
fresh_test.py -- the decisive holdout run of the LOCKED NIFTY ORB config (lock.json).
Refuses to run without lock.json. The ONLY network call is one yfinance bulk 5-min download
(NIFTYBEES.NS + ^NSEI, period=60d) via intraday_v2.yahoo_5m, cached as fresh_yahoo_5m.pkl.

Primary (the decision): signal on ^NSEI bars exactly as in IS; execution on NIFTYBEES bars
(entry = NIFTYBEES open of the entry bar; stop/target = the index stop distance applied as a %
to the ETF entry; exits checked on NIFTYBEES highs/lows; 15:10 NIFTYBEES close).
Diagnostics: pure ^NSEI pseudo-ETF simulation, pure NIFTYBEES-bar simulation.

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 fresh_test.py
"""
import os
import sys
import json
import warnings
from datetime import time

import numpy as np
import pandas as pd

from orb_common import Cfg, simulate, stats, to_ist_naive, load_is_nifty, v2

HERE = os.path.dirname(os.path.abspath(__file__))
START, END = "2026-09-19", "2026-11-02"          # never the live 2026-11-03 session
LOCK = os.path.join(HERE, "lock.json")
CACHE = os.path.join(HERE, "fresh_yahoo_5m.pkl")

if not os.path.exists(LOCK):
    sys.exit("no lock.json -- run is_grid.py first")
lock = json.load(open(LOCK))
primary = Cfg(**lock["config"])
secondary = Cfg(**lock["fresh_info_secondary"]["config"]) if "fresh_info_secondary" in lock else None

if os.path.exists(CACHE):
    data = pd.read_pickle(CACHE)
else:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        data = v2.yahoo_5m(["NIFTYBEES", "__NIFTY__"], period="60d")   # ONE bulk call
    pd.to_pickle(data, CACHE)

idx = to_ist_naive(data["__NIFTY__"])
etf = to_ist_naive(data["NIFTYBEES"])
for nm, df in (("^NSEI", idx), ("NIFTYBEES", etf)):
    days = sorted(set(df.index.normalize()))
    bpd = df.groupby(df.index.normalize()).size()
    print(f"{nm}: {df.index[0]} .. {df.index[-1]}  sessions={len(days)}  bars/day min={bpd.min()} "
          f"median={int(bpd.median())}")

# ---- data-quality check on the IS overlap (Yahoo ^NSEI vs Angel cache) -----------------
ang = load_is_nifty()
ov = sorted(set(ang.index.normalize()) & set(idx.index.normalize()))
if ov:
    a = ang[ang.index.normalize().isin(ov)]
    y = idx[idx.index.normalize().isin(ov)]
    j = a.join(y, lsuffix="_a", rsuffix="_y", how="inner")
    o_a = a.groupby(a.index.normalize())["Open"].first()
    o_y = y.groupby(y.index.normalize())["Open"].first()
    print(f"overlap sessions {len(ov)} ({ov[0].date()}..{ov[-1].date()}): 5m close diff median "
          f"{(np.abs(j.Close_y / j.Close_a - 1) * 1e4).median():.2f}bp, p95 "
          f"{(np.abs(j.Close_y / j.Close_a - 1) * 1e4).quantile(.95):.2f}bp; 09:15 open diff bp: "
          f"{((o_y / o_a - 1) * 1e4).round(1).tolist()}")
# ETF vs index tracking inside the fresh window
both = idx.join(etf, lsuffix="_i", rsuffix="_e", how="inner")
both = both[(both.index.normalize() >= pd.Timestamp(START)) & (both.index.normalize() <= pd.Timestamp(END))]
ri, re_ = both.Close_i.pct_change(), both.Close_e.pct_change()
same_day = both.index.normalize().to_series().diff().dt.days.fillna(1).values == 0
print(f"fresh 5m return corr ETF vs index (intraday bars): {np.corrcoef(ri[same_day], re_[same_day])[0, 1]:.3f}; "
      f"ratio idx/etf median {np.median(both.Close_i / both.Close_e):.2f}")

out = {"lock_sha_check": lock.get("config_sha256"), "window": [START, END]}


def show(label, t):
    s = stats(t, periods=[])
    s.pop("periods", None)
    s.pop("periods_pos", None)
    print(f"{label:58s} {json.dumps(s, default=str)}")
    return s


for tag, cfg in (("PRIMARY(locked)", primary), ("SECONDARY(info)", secondary)):
    if cfg is None:
        continue
    t_main = simulate(idx, cfg, START, END, exe=etf)
    t_idx = simulate(idx, cfg, START, END)
    t_etf = simulate(etf, cfg, START, END, exe=etf)
    print(f"\n{tag}: {cfg.name()}")
    out[tag] = {"config": cfg.name(),
                "index_signal_NIFTYBEES_exec": show("  index signal -> NIFTYBEES execution [DECISION]", t_main),
                "pure_index_pseudoETF": show("  pure ^NSEI pseudo-ETF (diagnostic)", t_idx),
                "pure_NIFTYBEES_bars": show("  pure NIFTYBEES bars (diagnostic)", t_etf)}
    t_main.to_csv(os.path.join(HERE, f"trades_FRESH_{cfg.name()}.csv"), index=False)
    if not t_main.empty:
        print(t_main[["date", "entry_time", "idx_entry", "entry", "stop", "target", "exit", "reason",
                      "stop_bp", "ret_bp", "gross", "net"]].round(2).to_string(index=False))

s = out["PRIMARY(locked)"]["index_signal_NIFTYBEES_exec"]
fresh_pass = s.get("trades", 0) > 0 and s["net"] > 0 and s["pf"] > 1.05
out["fresh_gate_pass"] = bool(fresh_pass)
out["is_gate_pass"] = bool(lock["is_gates_and_plateau_pass"])
out["verdict"] = "PASS" if (fresh_pass and lock["is_gates_and_plateau_pass"]) else "FAIL"
json.dump(out, open(os.path.join(HERE, "fresh_result.json"), "w"), indent=1, default=str)
print("\nfresh gate pass:", fresh_pass, "| IS gate pass:", lock["is_gates_and_plateau_pass"],
      "| VERDICT:", out["verdict"])
