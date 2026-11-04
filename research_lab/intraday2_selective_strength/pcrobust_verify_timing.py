"""pcrobust_verify_timing.py -- data-robustness of the LOCKED config to the prior-close definition.
Late-session bars (15:15-15:25) are missing/inconsistent across Angel and Yahoo (closing-auction
pattern from Aug-2026), so 'last 5-min close' is source-dependent. Variant: prior close = previous
session's 15:10 bar close (present ~100% in both sources) for stocks AND NIFTY. sel_core is imported
read-only; only Data.pc / Data.npc are replaced in memory."""
import os, sys, json, numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import sel_core as sc
cfg = json.load(open(os.path.join(HERE, "lock.json")))["config"]
def variant(data, mode):
    D, S = data.D, data.S
    if mode == "c1510":
        last = data.C[:, sc.SQ_SLOT, :]                       # 15:10 bar close
        nlast = data.NC[:, sc.SQ_SLOT]
    elif mode == "c1510_ffill":                                  # 15:10, else last bar <= 15:10
        last = np.vstack([sc._last_valid(data.C[d, :sc.SQ_SLOT + 1])[None, :] for d in range(D)])
        nlast = np.array([sc._last_valid(data.NC[d, :sc.SQ_SLOT + 1][:, None])[0] for d in range(D)])
    data.pc = np.vstack([np.full((1, S), np.nan), last[:-1]])
    data.npc = np.concatenate([[np.nan], nlast[:-1]])
    return data
for tag, pan, w in (("IS", "panel_is.npz", ("2026-03-18", "2026-09-17")), ("FRESH", "panel_fresh.npz", ("2026-09-19", "2026-11-02"))):
    p = sc.load_panel(os.path.join(HERE, pan))
    base = sc.Data(p)
    days = [i for i, d in enumerate(base.dates) if w[0] <= d <= w[1]]
    tb = sc.run(base, cfg, days); mb = sc.metrics(tb)
    print(f"{tag} locked (last-bar prior close): n={mb['n']} net={mb['net']:.0f} pf={mb['pf']} net2x={mb['net_2x']:.0f} ex3={mb['net_ex_top3']:.0f}")
    for mode in ("c1510_ffill",):
        dv = variant(sc.Data(p), mode)
        tv = sc.run(dv, cfg, days); mv = sc.metrics(tv)
        same = len(set(zip(tb.date, tb.sym)) & set(zip(tv.date, tv.sym)))
        print(f"{tag} prior close = prev 15:10 close: n={mv['n']} net={mv['net']:.0f} pf={mv['pf']} net2x={mv['net_2x']:.0f} "
              f"ex3={mv['net_ex_top3']:.0f} same picks={same}")
        if tag == "FRESH":
            print("   dropped:", sorted(set(zip(tb.date, tb.sym)) - set(zip(tv.date, tv.sym))))
            print("   added  :", sorted(set(zip(tv.date, tv.sym)) - set(zip(tb.date, tb.sym))))
