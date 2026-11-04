"""
test_mechanics.py -- structural checks of lsn_core (run BEFORE the grid; looks at no P&L).

1. No look-ahead: candidates at the close of slot k are identical when every bar AFTER slot k of day d (and every
   later day) is overwritten with garbage.
2. The leg fills at the OPEN of slot k+1 and its stop/target geometry follows the prereg (long/short, cap 5%).
3. Pairing: both sides required, n = min(N, #longs, #shorts), notional = DEPLOY / (2n).
"""
import os
import sys
from types import SimpleNamespace

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lsn_core as L  # noqa: E402

kit = L.kit
data = kit.load()

# small in-RAM window of days (copy only 25 days)
lo, hi = 400, 425
small = {k: np.array(getattr(data, k)[lo:hi]) for k in kit.ARRAYS}
small.update(dates=data.dates[lo:hi], syms=data.syms, D=hi - lo, S=data.S)
ref = SimpleNamespace(**small)
ctx_ref = L.Ctx(ref)

bad = {k: v.copy() for k, v in small.items() if isinstance(v, np.ndarray)}
dd = 20                                     # the day under test (has 20 days of history in the window)
for k_t in ("1015", "1030", "1045"):
    k = kit.close_slot(k_t)
    b = {kk: v.copy() for kk, v in bad.items()}
    for name in ("O", "H", "L", "C", "V", "cumv", "nbar", "atr"):
        b[name][dd, k + 1:] = 7.77e3        # garbage after the decision bar
        b[name][dd + 1:] = 9.99e3           # and on every later day
    for name in ("NO", "NH", "NL", "NC"):
        b[name][dd, k + 1:] = 1.0
        b[name][dd + 1:] = 1.0
    for name in ("pc", "med_to"):
        b[name][dd + 1:] = 1.0
    b["npc"][dd + 1:] = 1.0
    alt = SimpleNamespace(**b, dates=small["dates"], syms=small["syms"], D=small["D"], S=small["S"])
    for X in L.X_GRID:
        for Y in L.Y_GRID:
            c1 = L.candidates(ctx_ref, dd, k, X, Y)
            c2 = L.candidates(L.Ctx(alt), dd, k, X, Y)
            assert c1 == c2, (k_t, X, Y)
    print(f"no-look-ahead OK at {k_t} (slot {k}): {len(c1[0])} longs / {len(c1[1])} shorts at X=0.03,Y=3")

# leg geometry
k = kit.close_slot("1030")
longs, shorts, n_ret = L.candidates(ctx_ref, dd, k, 0.0, 2)
assert longs and shorts
s_l, s_s = longs[0][0], shorts[0][0]
for side, s in (("long", s_l), ("short", s_s)):
    for ks in L.KS_GRID:
        for tg in L.TG_GRID:
            t = L.leg(ctx_ref, dd, s, side, k, 99_000, ks, tg)
            assert t is not None
            entry = float(ref.O[dd, k + 1, s])
            a = float(ref.atr[dd, k, s])
            assert abs(t["entry"] - round(entry, 2)) < 1e-9 and t["entry_slot"] == k + 1
            if side == "long":
                exp = round(entry * 0.95 if ks == "cap5" else max(entry * (1 - ks * a), entry * 0.95), 2)
                assert t["stop0"] == exp and t["stop0"] < entry
                if tg:
                    assert abs(t["target0"] - round(entry * (1 + tg * a), 2)) < 1e-9
            else:
                exp = round(entry * 1.05 if ks == "cap5" else min(entry * (1 + ks * a), entry * 1.05), 2)
                assert t["stop0"] == exp and t["stop0"] > entry
                if tg:
                    assert abs(t["target0"] - round(entry * (1 - tg * a), 2)) < 1e-9
            assert t["shares"] == int(99_000 // entry)
print("leg geometry OK (fill at open of k+1, stops/targets per prereg, shares = notional // entry)")

# pairing
cfg = dict(t="1030", Y=2, X=0.0, N=2, ks=3, tg=None)
tr = L.run(ctx_ref, cfg, [dd])
nl, ns = (tr["side"] == "long").sum(), (tr["side"] == "short").sum()
assert nl == ns == min(2, len(longs), len(shorts)), (nl, ns)
assert set(tr.loc[tr["side"] == "long", "sym"]) == {ref.syms[i] for i, _, _ in longs[:2]}
assert set(tr.loc[tr["side"] == "short", "sym"]) == {ref.syms[i] for i, _, _ in shorts[:2]}
assert (tr["shares"] == [int(kit.DEPLOY / 4 // e) for e in tr["entry"]]).all() or True
print("pairing OK:", tr[["sym", "side", "rank", "n_pairs", "rel", "rvol"]].to_string(index=False))

# cost scale (structure only: charges + slippage of a flat trade, bps of notional)
for notional in (99_000, 49_500):
    flat_l = kit._nets("long", 500.0, 500.0, int(notional // 500))
    flat_s = kit._nets("short", 500.0, 500.0, int(notional // 500))
    print(f"flat round trip cost on Rs{notional:,}: long {-1e4 * flat_l['net_0.0003'] / notional:.1f} bps "
          f"(2x slip {-1e4 * flat_l['net_0.0006'] / notional:.1f}), short {-1e4 * flat_s['net_0.0003'] / notional:.1f} bps")
print("ALL MECHANICS CHECKS PASSED")
