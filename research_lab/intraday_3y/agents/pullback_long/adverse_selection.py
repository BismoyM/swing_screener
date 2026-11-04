"""
adverse_selection.py -- DEV ONLY, descriptive (no new configs, no selection).  For the orders placed by the grid's
entry rules, compare the raw path of names whose limit FILLED vs names whose limit never filled:
  r_dec_eod  = 15:15 close / 10:30 decision close - 1     (what buying at the decision would have made, gross)
  r_fill_eod = 15:15 close / fill - 1                       (what the filled limit made if simply held, gross)
Writes adverse_selection_dev.csv.
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pb_core as pb  # noqa: E402
from probe_decision import load_feat  # noqa: E402
kit = pb.kit


def main():
    data = kit.load()
    feat = load_feat(data)
    dev = kit.days(data, "DEV")
    cache = pb.DayCache(data)
    out = []
    for tier, (rs, rv) in (("A", (0.02, 2)), ("B", (0.04, 3))):
        for gate in ("all", "up"):
            for lim, z in (("hod", 1.5), ("vwap", 0.0), ("hod", 3.0)):
                cfg = dict(rs=rs, rvol=rv, gate=gate, lim=lim, z=z, tgt=None, stop=3.0, k=2)
                rec = []
                for d in dev:
                    for (s, a) in pb.pick_names(feat, d, cfg, cache):
                        b = cache.get(d, s)
                        c_eod = b["c"][pb.EXIT_SLOT]
                        if not np.isfinite(c_eod):
                            continue
                        c_dec = b["c"][pb.K_DEC]
                        f = pb.find_fill(b, pb.limit_series(b, lim, z, a))
                        rec.append(dict(filled=f is not None, r_dec_eod=c_eod / c_dec - 1,
                                        r_fill_eod=(c_eod / f[1] - 1) if f else np.nan))
                r = pd.DataFrame(rec)
                fl, nf = r[r["filled"]], r[~r["filled"]]
                out.append(dict(tier=tier, gate=gate, lim="vwap" if lim == "vwap" else f"hod{z:g}", orders=len(r),
                                fill_rate=round(100 * r["filled"].mean(), 1),
                                filled_dec_to_eod_bps=round(1e4 * fl["r_dec_eod"].mean(), 1),
                                unfilled_dec_to_eod_bps=round(1e4 * nf["r_dec_eod"].mean(), 1),
                                all_dec_to_eod_bps=round(1e4 * r["r_dec_eod"].mean(), 1),
                                filled_fill_to_eod_bps=round(1e4 * fl["r_fill_eod"].mean(), 1),
                                filled_fill_to_eod_win=round(100 * (fl["r_fill_eod"] > 0).mean(), 1)))
                cache.clear()
                print(out[-1], flush=True)
    pd.DataFrame(out).to_csv(os.path.join(HERE, "adverse_selection_dev.csv"), index=False)


if __name__ == "__main__":
    main()
