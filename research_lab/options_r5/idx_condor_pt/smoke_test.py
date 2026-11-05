"""
smoke_test.py -- runs the r5 engine on the IN-SAMPLE window for 6 configs and prints ONLY structural
facts (entries per index and year, skip reasons, lots, max loss, margin, open positions). No P&L, no win
rate, no exit reasons are printed or stored. Also times one run and reports peak memory.

ai_assisted: true
"""
import os
import resource
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import configs as C  # noqa: E402
import icp_engine as E  # noqa: E402
import icp_lib as IL  # noqa: E402

IS_FROM, IS_LAST = "2021-01-01", "2023-12-31"
SAMPLE = None  # chosen below: every 10th grid config + the live-rule analogue


def main():
    t0 = time.time()
    datas, sess = IL.load_all("r5")
    for D in datas.values():                      # hard guard: nothing after the IS end is visible
        D.dates = [d for d in D.dates if d <= IS_LAST]
        D.dates_set = set(D.dates)
    print(f"data loaded in {time.time() - t0:.0f}s; maxrss {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB")
    G = C.grid()
    sample = ["H-L-g4-s1-k0-t2"] + list(G)[::10]
    for cid in sample:
        t1 = time.time()
        tr, eq, meta = E.run(datas, G[cid], IS_FROM, IS_LAST, sess=sess, slip=C.SLIP_1X, end_label="split_end")
        dt = time.time() - t1
        print("=" * 100)
        print(f"{cid}: {len(tr)} entries in IS ({dt:.1f}s); max open {meta['max_open']}; peak reserved margin "
              f"{meta['peak_margin']:,.0f}")
        if len(tr):
            tr["yr"] = tr["entry_date"].str[:4]
            print("  entries by index x year:")
            print(tr.groupby(["symbol", "yr"]).size().unstack(fill_value=0).to_string())
            print(f"  lots median {tr['lots'].median():.0f} (min {tr['lots'].min()}, max {tr['lots'].max()}); "
                  f"max loss median {tr['max_loss'].median():,.0f} (max {tr['max_loss'].max():,.0f}); "
                  f"margin median {tr['margin'].median():,.0f} (max {tr['margin'].max():,.0f}); "
                  f"sessions-to-expiry at entry median {tr['sess_entry'].median():.0f}; "
                  f"re-entries (entry_no>1): {(tr['entry_no'] > 1).sum()}")
        print("  attempts:", meta["attempts"])
        for s, sk in meta["skips"].items():
            print(f"  skips {s}: {sk}")
    print(f"\nmaxrss {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB; total {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
