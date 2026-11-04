"""
explore.py -- where do high win rates actually live?

For several decision slots, bucket every tradeable (day, symbol) by a feature and
measure (a) P(EOD close > entry) and (b) P(target before stop) for a few payoffs.
IS DAYS ONLY -- the OOS window is never touched here.
"""
import numpy as np

from common import Data, IS_RANGE, SQ_SLOT, first_touch

SLOTS = {"09:45": 5, "10:15": 11, "11:15": 23, "12:15": 35, "13:15": 47, "14:15": 59}


def gather(d, slot, days):
    """Candidate (day, sym) pairs tradeable at `slot`, with features and paths."""
    ds, ss = [], []
    for day in days:
        ok = d.tradeable(day) & ~np.isnan(d.C[day, slot]) & ~np.isnan(d.VWAP[day, slot])
        idx = np.where(ok)[0]
        ds.append(np.full(len(idx), day))
        ss.append(idx)
    ds, ss = np.concatenate(ds), np.concatenate(ss)
    px = d.C[ds, slot, ss]
    f = {
        "r_pc": 1e4 * (px / d.prevC[ds, ss] - 1.0),
        "r_open": 1e4 * (px / d.dayO[ds, ss] - 1.0),
        "vwap_dev": 1e4 * (px / d.VWAP[ds, slot, ss] - 1.0),
        "drop_hi": 1e4 * (px / d.runH[ds, slot, ss] - 1.0),
        "rise_lo": 1e4 * (px / d.runL[ds, slot, ss] - 1.0),
    }
    scale = d.prevRange[ds, ss]
    f["vwap_atr"] = f["vwap_dev"] / np.maximum(1e4 * scale, 1.0)
    f["drop_atr"] = f["drop_hi"] / np.maximum(1e4 * scale, 1.0)
    return ds, ss, px, f, scale


def decile_table(name, feat, px, eod_ret, tp_res, nq=10):
    ok = ~np.isnan(feat)
    q = np.quantile(feat[ok], np.linspace(0, 1, nq + 1))
    q[0], q[-1] = -np.inf, np.inf
    b = np.digitize(feat, q[1:-1], right=True)
    print(f"\n  --- {name} (decile -> outcomes) ---")
    hdr = "   bucket      range            n    EOD_win%  EOD_bps"
    for lbl in tp_res:
        hdr += f"   {lbl}_win%"
    print(hdr)
    for i in range(nq):
        m = ok & (b == i)
        if m.sum() < 50:
            continue
        lo, hi = feat[m].min(), feat[m].max()
        row = (f"   d{i}  {lo:9.0f}..{hi:<9.0f} {m.sum():6d}   "
               f"{100*(eod_ret[m]>0).mean():7.1f} {np.mean(eod_ret[m])*1e4:8.1f}")
        for lbl, won in tp_res.items():
            row += f"   {100*won[m].mean():7.1f}"
        print(row)


def main():
    d = Data()
    days = d.day_range(IS_RANGE)
    print(f"IS days {len(days)}  {d.dates[days[0]]} -> {d.dates[days[-1]]}")
    payoffs = [("T60/S80", 0.0060, 0.0080), ("T50/S60", 0.0050, 0.0060),
               ("T40/S100", 0.0040, 0.0100)]

    for lbl, slot in SLOTS.items():
        ds, ss, px, f, scale = gather(d, slot, days)
        H = d.H[ds, :, ss]
        L = d.L[ds, :, ss]
        O = d.O[ds, :, ss]
        C = d.C[ds, :, ss]
        eod_ret = C[:, SQ_SLOT] / px - 1.0
        tp_res = {}
        for plbl, tg, st in payoffs:
            xp, _, rsn = first_touch(H, L, O, C, slot, px * (1 + tg), px * (1 - st))
            tp_res[plbl] = (xp / px - 1.0) > 0
        print(f"\n================ decision {lbl} (slot {slot})  n={len(px)} "
              f"base EOD_win={100*(eod_ret>0).mean():.1f}% ================")
        for fname in ["r_pc", "vwap_dev", "drop_hi", "rise_lo", "vwap_atr"]:
            decile_table(fname, f[fname], px, eod_ret, tp_res)


if __name__ == "__main__":
    main()
