"""vrp_sweep.py -- is the 5-point VRP gate a plateau or a lucky spike? Iron condor only."""
import sys, os, functools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vrp_backtest as vb

vb.load_spot = functools.lru_cache(None)(vb.load_spot)
vb.load_options = functools.lru_cache(None)(vb.load_options)

print("| Index | VRP min | IS trades | IS PF | IS net | OOS trades | OOS PF | OOS net |")
print("|---|---|---|---|---|---|---|---|")
for idx in ("NIFTY", "BANKNIFTY"):
    for vmin in (0.0, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.10):
        cells = []
        for split in ("is", "oos"):
            d0, d1 = vb.SPLITS[split]
            cfg = dict(date_from=d0, date_to=d1, vrp_min=vmin, stop_mult=2.0,
                       slippage=1.0, risk_rs=5000.0)
            s = vb.stats(vb.simulate(idx, "iron_condor", cfg))
            cells += [s["trades"], s["pf"], f"{int(s['net']):,}"]
        print(f"| {idx} | {vmin:.2f} | " + " | ".join(map(str, cells)) + " |", flush=True)
