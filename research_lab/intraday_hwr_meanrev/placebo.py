"""
placebo.py -- how often does a coin flip beat the signal?

The walk-forward gave a candidate worth taking seriously: 74.6% win, +Rs62,371 over
125 sessions, +37.5 bps of alpha after the equal-weight benchmark is removed, sitting
on a smooth slot-decay ridge rather than a lone lucky cell.

But the day-bootstrap 95% CI was [-15,313 , +138,687] -- it includes zero. With one
trade per session and 122 trades, a t of 1.57 cannot separate a real +38 bps from
noise.

A t-statistic is the wrong tool for a ranked-selection strategy anyway. The right null
is: keep the entry slot, the target, the stop, the scale-out and the full cost model
EXACTLY as they are, and replace only the stock-picking rule with a random draw from
the same tradeable universe. Run it hundreds of times. The percentile of the real
strategy in that distribution is the honest significance, and it needs no distributional
assumptions at all.

If random picking reproduces these numbers often, the 'edge' is the exit structure and
the signal is worthless. If it almost never does, the signal is carrying real
information.
"""
import os

import numpy as np
import pandas as pd

from common import Data, DISASTER_STOP
from final import book_side
from scaled import simulate_scaled
from scan import features

HERE = os.path.dirname(os.path.abspath(__file__))
N_ITER = 400

CFG = dict(slot=11, sig="ropen", dir=1, side=1, k=1, notional=200_000.0,
           t1=0.25, stop=0.8, frac=0.5, name="s11_ropen_k1_t0.25_st0.8_f0.5")


def run_picks(d, days, c, rng=None):
    """Identical machinery to final.run_cfg; `rng` swaps the signal for a random draw."""
    nets, wins = [], []
    for day in days:
        idx, f = features(d, day, c["slot"])
        if len(idx) == 0:
            continue
        sc = f[c["sig"]] * c["dir"]
        good = ~np.isnan(sc)
        idx, sc = idx[good], sc[good]
        if len(idx) == 0:
            continue
        if rng is None:
            pick = idx[np.argsort(-sc)[: c["k"]]]
        else:
            pick = rng.choice(idx, size=min(c["k"], len(idx)), replace=False)
        entry = d.C[day, c["slot"], pick]
        scale = d.prevRange[day, pick]
        ok = ~np.isnan(entry) & ~np.isnan(scale) & (scale > 0)
        pick, entry, scale = pick[ok], entry[ok], scale[ok]
        if len(pick) == 0:
            continue
        H = d.H[day][:, pick].T
        L = d.L[day][:, pick].T
        O = d.O[day][:, pick].T
        C = d.C[day][:, pick].T
        t1 = entry * (1 + c["t1"] * scale)
        stop0 = np.maximum(entry * (1 - c["stop"] * scale),
                           entry * (1 - DISASTER_STOP))
        px1, rest, t1done = simulate_scaled(H, L, O, C, c["slot"], entry, t1, stop0,
                                            c["frac"])
        keep = ~np.isnan(rest)
        if not keep.any():
            continue
        net, _ = book_side(entry[keep], px1[keep], rest[keep], t1done[keep],
                           c["frac"], c["notional"], c["side"])
        nets.extend(net.tolist())
    nets = np.array(nets)
    return nets.sum(), 100.0 * (nets > 0).mean(), len(nets)


def main():
    d = Data()
    alld = list(range(len(d.dates)))
    print(f"placebo test -- {N_ITER} random-pick runs, {len(alld)} sessions")
    print(f"config held fixed: slot {CFG['slot']} (10:10 IST), target {CFG['t1']} ATR, "
          f"stop {CFG['stop']} ATR, scale {CFG['frac']}, Rs{CFG['notional']:,.0f}\n")

    real_net, real_win, n = run_picks(d, alld, CFG)
    print(f"REAL signal (ropen+, top-1): net = Rs{real_net:>10,.0f}   "
          f"win = {real_win:.2f}%   n = {n}\n")

    rng = np.random.default_rng(7)
    rows = []
    for i in range(N_ITER):
        nt, wn, _ = run_picks(d, alld, CFG, rng=rng)
        rows.append((nt, wn))
        if (i + 1) % 100 == 0:
            print(f"  ... {i+1}/{N_ITER}")
    pl = pd.DataFrame(rows, columns=["net", "win"])
    pl.to_csv(os.path.join(HERE, "placebo.csv"), index=False)

    pn, pw = pl["net"].values, pl["win"].values
    print(f"\n{'='*70}\nRANDOM-PICK NULL DISTRIBUTION ({N_ITER} runs)\n{'='*70}")
    print(f"  net  : mean Rs{pn.mean():>10,.0f}   sd Rs{pn.std():>9,.0f}   "
          f"p5 Rs{np.percentile(pn,5):>9,.0f}   p95 Rs{np.percentile(pn,95):>9,.0f}")
    print(f"  win %: mean {pw.mean():6.2f}      sd {pw.std():5.2f}      "
          f"p5 {np.percentile(pw,5):5.2f}      p95 {np.percentile(pw,95):5.2f}")
    print(f"  fraction of random runs that are profitable: {100*(pn>0).mean():.1f}%")

    p_net = (pn >= real_net).mean()
    p_win = (pw >= real_win).mean()
    print(f"\n{'='*70}\nSIGNIFICANCE OF THE SIGNAL\n{'='*70}")
    print(f"  random runs matching or beating net Rs{real_net:,.0f} : "
          f"{100*p_net:5.2f}%   -> p = {p_net:.4f}")
    print(f"  random runs matching or beating win {real_win:.2f}%      : "
          f"{100*p_win:5.2f}%   -> p = {p_win:.4f}")
    z = (real_net - pn.mean()) / pn.std() if pn.std() > 0 else float("nan")
    print(f"  the signal sits {z:+.2f} sd above the random-pick mean")
    verdict = ("SIGNAL CARRIES INFORMATION" if p_net < 0.05
               else "NOT DISTINGUISHABLE FROM RANDOM PICKING")
    print(f"\n  verdict: {verdict}")

    print(f"\n  NOTE: the exit structure alone (random picks) wins "
          f"{pw.mean():.1f}% of trades.")
    print(f"  That is where the headline win rate comes from -- not from the signal.")


if __name__ == "__main__":
    main()
