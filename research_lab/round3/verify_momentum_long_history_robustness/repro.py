"""
repro.py -- step 1 of the adversarial review: re-run the researcher's own engine (imported read-only from
../momentum_long_history/momlib.py, no bytecode written there) and compare with the files they shipped.
Writes only into this folder.

  cd research_lab/round3/verify_momentum_long_history_robustness
  PYTHONDONTWRITEBYTECODE=1 HOME=/root/Bismoy_new/bismoy ../../../venv/bin/python3 repro.py
"""
import os
import sys
import pickle

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "momentum_long_history")
sys.dont_write_bytecode = True
sys.path.insert(0, SRC)
import momlib as ml  # noqa: E402

OOS = ("2010-01", "2020-12")
INS = ("2021-01", "2026-10")

Y = ml.load_yahoo(clean=True)
S = ml.Signals(Y["close"], Y["nifty"])
mon, dly, tr, pk = ml.simulate(S, universe=Y["fo"])

ref = pd.read_csv(os.path.join(SRC, "monthly.csv"), index_col=0)
ref.index = ref.index.astype(str)
j = mon[["ret", "picks", "winners", "names"]].join(ref[["ret", "picks", "winners", "names"]], rsuffix="_ref",
                                                    how="outer")
print("months mine", len(mon), "ref", len(ref), "max |ret diff|", float((j.ret - j.ret_ref).abs().max()),
      "names identical", bool((j.names.fillna("") == j.names_ref.fillna("")).all()))
for name, (a, b) in (("OOS", OOS), ("INS", INS)):
    t = ml.period(mon, a, b)
    s = ml.stats(t)
    print(name, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in s.items()})
    print(name, "daily maxdd", round(ml.daily_maxdd(dly, pd.Timestamp(t["rebalance"].iloc[0]),
                                                    pd.Period(t.index[-1]).end_time), 4))
    y = ml.yearly(t)
    print(y[["months", "invested", "picks", "win_picks%", "return%", "nifty%", "2L_becomes", "pnl_on_2L"]].to_string())
    print(name, "net (sum of yearly pnl on fresh 2L)", float(y["pnl_on_2L"].sum()))

with open(os.path.join(HERE, "repro_main.pkl"), "wb") as f:
    pickle.dump(dict(mon=mon, dly=dly, tr=tr, pk=pk), f)
