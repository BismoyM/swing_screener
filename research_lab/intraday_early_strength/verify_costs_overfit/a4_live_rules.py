"""a4_live_rules.py -- quantify how the LIVE runner's exit/sizing rules change the backtest.

live_ratchet: intraday_paper_runner._manage_open_positions tests the CURRENT (possibly ratcheted)
stop against the lowest low of every 15-min bar since ENTRY (bars starting >= entry time, i.e.
from 10:30 for a 10:15 entry). So once the ratchet raises the stop, any earlier dip below the new
level stops the trade out at the new level on the next poll. Modelled on 5-min bars: running low
from the 10:30 bar onward; ratchet on 5-min closes (polls every 5 min); fill at the stop level.
live_sizing: min(Rs2000 / risk-per-share, Rs66k / px) instead of fixed Rs66k.
"""
import numpy as np
import pandas as pd
import vlib as V
from vlib import L, calculate_intraday_charges

D = V.data()
c = V.cfg()


def sim_live(d, s, cfg, slip=0.0003, sizing="fixed", live_ratchet=True):
    dec = L.DEC_SLOTS[cfg["t"]]
    e = dec + 1
    entry_raw = float(D.O[d, e, s])
    a = float(D.atr_pct[d, dec, s])
    if not np.isfinite(a) or a <= 0:
        return None
    k = float(cfg["stop"][3:])
    stop = max(entry_raw * (1 - L.DISASTER_STOP), entry_raw * (1 - k * a))
    if stop >= entry_raw:
        return None
    shares = int(66000 // entry_raw) if sizing == "fixed" else min(int(2000 / (entry_raw - stop)),
                                                                    int(66000 / entry_raw))
    if shares < 1:
        return None
    R = entry_raw - stop
    # first 15-min bar starting at/after the entry time (entry is at the open of 5-min slot e)
    first15 = ((e // 3) + (1 if e % 3 else 0)) * 3
    if e % 3 == 0:
        first15 = e + 3          # entry a few seconds after the 15-min bar start -> that bar excluded
    runlow = np.inf
    exit_raw = reason = last_close = None
    for j in range(e, L.SQ_SLOT + 1):
        o, h, l, cc = D.O[d, j, s], D.H[d, j, s], D.L[d, j, s], D.C[d, j, s]
        if np.isnan(cc):
            continue
        if j >= first15:
            runlow = min(runlow, l)
        test_low = runlow if (live_ratchet and stop > entry_raw * (1 - k * a) + 1e-9 and stop >= entry_raw) else l
        if test_low <= stop:
            exit_raw = (min(stop, o) if test_low == l else stop)
            reason = "stop" if stop < entry_raw else "ratchet_stop"
            break
        last_close = cc
        if cc >= entry_raw + 1.6 * R:
            stop = max(stop, entry_raw + 0.8 * R)
        elif cc >= entry_raw + 1.0 * R:
            stop = max(stop, entry_raw)
    if exit_raw is None:
        if last_close is None:
            return None
        exit_raw, reason = float(last_close), "eod"
    ef, xf = entry_raw * (1 + slip), exit_raw * (1 - slip)
    ch = calculate_intraday_charges(ef, xf, shares)["total"]
    return dict(date=D.dates[d], sym=D.syms[s], gross=shares * (exit_raw - entry_raw),
                net=shares * (xf - ef) - ch, reason=reason, entry=entry_raw, exit=exit_raw)


def run_live(split, **kw):
    rows = []
    for d in V.days(split):
        for s in L.pick(D, d, c):
            t = sim_live(d, s, c, **kw)
            if t is not None:
                rows.append(t)
    return pd.DataFrame(rows)


# sanity: live_ratchet=False & fixed sizing must equal the lab
for split in ("IS", "OOS"):
    base = V.run(c, split)
    chk = run_live(split, live_ratchet=False)
    print(f"{split} sanity (no bug, fixed size) net {chk.net.sum():,.0f} vs lab {base.net.sum():,.0f}")

print()
for sl in (0.0, 0.0003, 0.0006):
    for sizing in ("fixed", "live"):
        for bug in (False, True):
            out = []
            for split in ("IS", "OOS"):
                tr = run_live(split, slip=sl, sizing=sizing, live_ratchet=bug)
                m = V.stats(tr.assign(net=tr.net), split)
                out.append(f"{split} net {m['net']:>8,.0f} pf {m['pf']:.2f} t {m['t_day']:5.2f}")
                if sl == 0.0003 and sizing == "fixed" and bug:
                    rc = tr.reason.value_counts().to_dict()
                    out[-1] += f" reasons {rc}"
            print(f"slip {100*sl:.2f}% sizing={sizing:5s} live_ratchet_rule={str(bug):5s} | " + " | ".join(out))

# how many trades does the live rule cut, and what did they make in the backtest?
print()
for split in ("IS", "OOS"):
    a = run_live(split, live_ratchet=False).set_index(["date", "sym"])
    b = run_live(split, live_ratchet=True).set_index(["date", "sym"])
    diff = (b.net - a.net)
    cut = (b.exit - a.exit).abs() > 1e-9
    print(f"{split}: trades exited early by the live ratchet rule: {int(cut.sum())}; their backtest net "
          f"{a.net[cut].sum():,.0f} -> live {b.net[cut].sum():,.0f} (change {diff[cut].sum():,.0f}); "
          f"backtest top-5 trades net {a.net.sort_values().tail(5).round(0).tolist()} -> live "
          f"{b.net.reindex(a.net.sort_values().tail(5).index).round(0).tolist()}")
