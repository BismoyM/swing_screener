"""
probe_decision.py -- DESCRIPTIVE ONLY, decision-time information (slots <= 14), NO outcomes / future bars.
Used to calibrate the pre-registered grid to sensible scales (candidate counts, ATR%, distances to VWAP/high).
Also caches the decision features to feat_k14.npz for the backtests.
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pb_core as pb  # noqa: E402
kit = pb.kit


def load_feat(data):
    path = os.path.join(HERE, "feat_k14.npz")
    if os.path.exists(path):
        z = np.load(path)
        return {k: z[k] for k in z.files}
    f = pb.decision_features(data)
    np.savez(path, **f)
    return f


def main():
    data = kit.load()
    feat = load_feat(data)
    dev = kit.days(data, "DEV")
    cache = pb.DayCache(data)
    print(f"DEV sessions: {len(dev)}")
    for gate in ("all", "up"):
        for rs, rv in ((0.02, 2), (0.025, 2), (0.03, 2), (0.03, 3), (0.04, 2), (0.04, 3)):
            n_days, n_names, atrs, dv, dh, ret = 0, 0, [], [], [], []
            for d in dev:
                if gate == "up" and not (np.isfinite(feat["n_ret"][d]) and feat["n_ret"][d] > 0):
                    continue
                with np.errstate(invalid="ignore"):
                    m = feat["ok"][d] & (feat["rel"][d] >= rs) & (feat["rv"][d] >= rv)
                idx = np.where(m)[0]
                if len(idx) == 0:
                    continue
                n_days += 1
                n_names += len(idx)
                idx = idx[np.argsort(-feat["rel"][d][idx])][:2]
                for s in idx:
                    a = float(data.atr[d, pb.K_DEC, s])
                    b = cache.get(d, int(s))
                    c = b["c"][pb.K_DEC]
                    atrs.append(a)
                    dv.append((c - b["vwap"][pb.K_DEC]) / c / a)
                    dh.append((b["hod"][pb.K_DEC] - c) / c / a)
                    ret.append(feat["r_pc"][d, s])
            cache.clear()
            q = lambda x: np.nanpercentile(x, [25, 50, 75]).round(2) if len(x) else []
            print(f"gate={gate:3s} rs>={rs:.3f} rv>={rv}: days {n_days:3d}  names/day {n_names / max(n_days, 1):5.1f}  "
                  f"top2 picks {len(atrs):4d} | ATR% q {q(np.array(atrs) * 100)} | (C-VWAP)/ATR q {q(dv)} | "
                  f"(HOD-C)/ATR q {q(dh)} | day ret% q {q(np.array(ret) * 100)}")


if __name__ == "__main__":
    main()
