"""Mechanics check of overnight_lib (features, fills, delivery costs) against direct panel reads. No P&L aggregates."""
import numpy as np, resource, sys
import overnight_lib as ol
kit = ol.kit
data = kit.load()
F = ol.build_features(data, force="--force" in sys.argv)
rng = np.random.default_rng(7)
D, S, k = data.D, data.S, ol.K_DEC
bad = 0
for _ in range(400):
    d = int(rng.integers(15, D - 2)); s = int(rng.integers(0, S))
    c, pc = float(data.C[d, k, s]), float(data.pc[d, s])
    if not (np.isfinite(c) and np.isfinite(pc)):
        continue
    nret = float(data.NC[d, k]) / float(data.npc[d]) - 1
    H = np.asarray(data.H[d, :k + 1, s], dtype=float); L = np.asarray(data.L[d, :k + 1, s], dtype=float)
    hi, lo = np.nanmax(H), np.nanmin(L)
    clv = (c - lo) / (hi - lo) if hi > lo else np.nan
    hist = [float(data.cumv[x, k, s]) for x in range(max(0, d - 10), d) if data.nbar[x, k, s] >= 36]
    rv = float(data.cumv[d, k, s]) / np.mean(hist) if len(hist) >= 5 and np.mean(hist) > 0 else np.nan
    rel = c / pc - 1 - nret
    for name, a, b in (("rel", rel, F["rel"][d, s]), ("clv", clv, F["clv"][d, s]), ("rv", rv, F["rv"][d, s])):
        if not ((np.isnan(a) and np.isnan(b)) or abs(a - b) < 1e-4 * max(1, abs(a))):
            bad += 1; print("MISMATCH", name, data.dates[d], data.syms[s], a, b)
    # exits on session d+1
    e = d + 1
    O = np.asarray(data.O[e, :, s], dtype=float); C = np.asarray(data.C[e, :, s], dtype=float)
    ok = np.isfinite(O) & np.isfinite(C)
    if ok.any():
        j0 = int(np.argmax(ok))
        p, xe, xs = ol.exit_fill(F, d, s, "X0915", D)
        if not (xe == e and abs(p - O[j0]) < 1e-3 and xs == j0):
            bad += 1; print("X0915 mismatch", data.dates[d], data.syms[s], p, O[j0], xs, j0)
        for mode, kk in (("X0930", 2), ("X1030", 14)):
            p, xe, xs = ol.exit_fill(F, d, s, mode, D)
            okk = np.where(ok[:kk + 1])[0]
            want = C[okk[-1]] if len(okk) else O[np.where(ok[kk + 1:])[0][0] + kk + 1]
            if abs(p - want) > 1e-3:
                bad += 1; print(mode, "mismatch", data.dates[d], data.syms[s], p, want)
print("feature/exit mismatches:", bad)
# entry fill: first two-sided bar of 72..74
cnt = {72: 0, 73: 0, 74: 0, None: 0}
for _ in range(2000):
    d = int(rng.integers(15, D - 2)); s = int(rng.integers(0, S))
    p, j = ol.entry_fill(F, d, s)
    cnt[j] += 1
    if j is not None:
        assert abs(p - float(data.O[d, j, s])) < 1e-3 and float(data.H[d, j, s]) > float(data.L[d, j, s])
print("entry slot usage on random (d,s):", cnt)
# delivery cost check: Rs99,000 at Rs1,000 -> 99 shares, flat price
n = kit._nets("long", 1000.0, 1000.0, 99, overnight=True)
b, s_ = 1000 * 1.0003, 1000 * 0.9997
man = 99 * (s_ - b) - kit.delivery_charges(b, s_, 99)
print("flat round trip on Rs99k: net_0.0003 = %.2f (manual %.2f), net_0.0006 = %.2f -> cost %.1f / %.1f bps"
      % (n["net_0.0003"], man, n["net_0.0006"], -1e4 * n["net_0.0003"] / 99000, -1e4 * n["net_0.0006"] / 99000))
print("special sessions (nifty bars<60):", [data.dates[i] for i in range(D) if F["nifty_bars"][i] < 60])
print("max RSS MB: %.0f" % (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024))
