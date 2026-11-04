"""Check 2: look-ahead audit.
For random days, rebuild EVERY input from RAW O/H/L/C/V (+ NIFTY NC) truncated at the decision bar:
day d keeps slots 0..k only (later slots set to NaN), no day > d is passed in. Nothing precomputed
(pc, npc, med_to, atr, cumv, nbar) is used. Re-decide and compare with the full-data decision.
Also compare the precomputed panel features at (d, k) with the truncated recomputation, for ALL days."""
import json
import os
import random
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
K, X, Y, KATR, TGT = 11, 0.03, 3.0, 2.0, 1.0
HIST = 25          # prior sessions passed in (needs >= 10 for med_to/RVOL, >= a few for ATR's 14 bars)


def truncated_inputs(dt, d, k):
    """Copies of raw arrays for days [d-HIST, d], with day d truncated after slot k."""
    lo = max(0, d - HIST)
    raw = {}
    for nm in ("O", "H", "L", "C", "V"):
        a = np.array(dt.__dict__[nm][lo:d + 1], dtype=np.float64)      # (h, 75, S) small copy
        a[-1, k + 1:, :] = np.nan
        raw[nm] = a
    nc = np.array(dt.NC[lo:d + 1], dtype=np.float64)
    nc[-1, k + 1:] = np.nan
    raw["NC"] = nc
    return raw


def last_valid(x2d):
    ok = ~np.isnan(x2d)
    T = x2d.shape[0]
    idx = np.where(ok.any(0), T - 1 - np.argmax(ok[::-1], axis=0), -1)
    return np.where(idx >= 0, x2d[np.clip(idx, 0, T - 1), np.arange(x2d.shape[1])], np.nan)


def features_from_raw(raw, k):
    O, H, L, C, V, NC = raw["O"], raw["H"], raw["L"], raw["C"], raw["V"], raw["NC"]
    h, T, S = C.shape
    pc = last_valid(C[-2])                         # previous session's last 5-min close
    nlast = NC[-2][~np.isnan(NC[-2])]
    npc = nlast[-1] if len(nlast) else np.nan
    with np.errstate(all="ignore"):
        TO = (C[-11:-1] * V[-11:-1]).reshape(-1, S)       # prior 10 sessions
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            med_to = np.nanmedian(TO, axis=0)
        cumv_hist = np.nansum(V[-11:-1, :k + 1, :], axis=1)          # (10, S)
        nbar_hist = (~np.isnan(C[-11:-1, :k + 1, :])).sum(axis=1)
        present = nbar_hist >= (k + 1) / 2.0
        cnt = present.sum(0)
        avg = np.where(cnt > 0, np.where(present, cumv_hist, 0).sum(0) / np.maximum(cnt, 1), np.nan)
        cumv_today = np.nansum(V[-1, :k + 1, :], axis=0)
        nbar_today = (~np.isnan(C[-1, :k + 1, :])).sum(0)
        okrv = (cnt >= 5) & (avg > 0)
        rvol = np.where(okrv, cumv_today / np.where(okrv, avg, 1), np.nan)
        rng = ((H - L) / C).reshape(h * T, S)                  # day d rows after slot k are NaN already
    atr = np.full(S, np.nan)
    for s in range(S):
        col = rng[:, s]
        col = col[~np.isnan(col)]
        if len(col) >= 14:
            atr[s] = col[-14:].mean()
    return dict(pc=pc, npc=npc, med_to=med_to, rvol=rvol, atr=atr, cumv=cumv_today, nbar=nbar_today,
                Ck=C[-1, k], Hk=H[-1, k], Lk=L[-1, k], O0=O[-1, 0], NCk=NC[-1, k])


def decide_from_raw(f):
    if not (np.isfinite(f["npc"]) and np.isfinite(f["NCk"])):
        return None, []
    n_ret = f["NCk"] / f["npc"] - 1
    if not n_ret < 0:
        return None, []
    with np.errstate(all="ignore"):
        r = f["Ck"] / f["pc"] - 1
        gap = f["O0"] / f["pc"] - 1
        rel = r - n_ret
        ok = (np.isfinite(f["Ck"]) & np.isfinite(f["pc"]) & np.isfinite(f["O0"]) & np.isfinite(f["rvol"])
              & (f["pc"] > 100) & (f["med_to"] >= 50e5) & (np.abs(gap) < 0.2) & (r > -0.18)
              & (f["Hk"] > f["Lk"]) & (rel <= -X) & (f["rvol"] >= Y))
    idx = sorted(np.where(ok)[0].tolist(), key=lambda i: rel[i])
    return (idx[0] if idx else None), idx


def main():
    dt = v.data()
    days = v.period("DEV") + v.period("HOLDOUT") + v.period("SEEN")
    mine = pd.read_csv(os.path.join(HERE, "my_final_trades.csv"))
    trade_days = set(mine["date"])
    tdi = [d for d in days if dt.dates[d] in trade_days]
    ntd = [d for d in days if dt.dates[d] not in trade_days]
    rng = random.Random(20261104)
    sample = rng.sample(tdi, 20) + rng.sample(ntd, 20)
    res, bad = [], []
    for d in sample:
        raw = truncated_inputs(dt, d, K)
        f = features_from_raw(raw, K)
        pick_t, cands_t = decide_from_raw(f)
        full = v.candidates(d, K, X, Y)
        pick_f = full[0][0] if full else None
        same = (pick_t == pick_f) and (cands_t == [c[0] for c in full])
        rec = dict(date=dt.dates[d], traded=dt.dates[d] in trade_days, pick_trunc=(dt.syms[pick_t] if pick_t is not None else None),
                   pick_full=(dt.syms[pick_f] if pick_f is not None else None), n_cand_trunc=len(cands_t),
                   n_cand_full=len(full), identical=bool(same))
        if pick_t is not None:
            s = pick_t
            e = float(dt.O[d, K + 1, s])
            a_t = f["atr"][s]
            stop_t = round(min(e * (1 + KATR * a_t), e * 1.05), 2)
            tgt_t = e * (1 - TGT * a_t)
            row = mine[mine["date"] == dt.dates[d]]
            if len(row):
                rec.update(stop_trunc=stop_t, stop_used=float(row["stop0"].iloc[0]),
                           tgt_trunc=round(tgt_t, 2), tgt_used=float(row["target0"].iloc[0]),
                           atr_trunc=round(float(a_t), 6), atr_used=float(row["atr_pct"].iloc[0]))
        res.append(rec)
        if not same:
            bad.append(rec)
    df = pd.DataFrame(res)
    print(df.to_string())
    print("\nmismatches:", len(bad))
    # stop/target equality on traded sample days
    t = df.dropna(subset=["stop_trunc"]) if "stop_trunc" in df else df.iloc[0:0]
    if len(t):
        print("stop max |diff|:", float((t["stop_trunc"] - t["stop_used"]).abs().max()),
              " target max |diff|:", float((t["tgt_trunc"] - t["tgt_used"]).abs().max()))

    # ---- feature-level comparison on ALL days of the three periods (precomputed panel vs truncated raw)
    worst = dict(pc=0.0, npc=0.0, med_to=0.0, atr=0.0, cumv=0.0, nbar=0.0, rvol=0.0)
    ndiff = dict.fromkeys(worst, 0)
    for d in days:
        raw = truncated_inputs(dt, d, K)
        f = features_from_raw(raw, K)
        comp = dict(pc=(f["pc"], np.asarray(dt.pc[d], float)),
                    npc=(np.array([f["npc"]]), np.array([float(dt.npc[d])])),
                    med_to=(f["med_to"], np.asarray(dt.med_to[d], float)),
                    atr=(f["atr"], np.asarray(dt.atr[d, K], float)),
                    cumv=(f["cumv"], np.asarray(dt.cumv[d, K], float)),
                    nbar=(f["nbar"].astype(float), np.asarray(dt.nbar[d, K], float)),
                    rvol=(f["rvol"], v.rvol_table(K)[d]))
        for nm, (a, b) in comp.items():
            both = np.isfinite(a) & np.isfinite(b)
            onlyone = np.isfinite(a) ^ np.isfinite(b)
            rel = np.abs(a[both] - b[both]) / np.maximum(np.abs(b[both]), 1e-9)
            if rel.size:
                worst[nm] = max(worst[nm], float(rel.max()))
                ndiff[nm] += int((rel > 1e-4).sum())
            ndiff[nm] += int(onlyone.sum())
    print("\nfeature check over", len(days), "days: worst relative diff", json.dumps(worst))
    print("count of (day,sym) cells differing >1e-4 or NaN-mismatch:", json.dumps(ndiff))
    df.to_csv(os.path.join(HERE, "check2_lookahead_sample.csv"), index=False)
    json.dump(dict(mismatches=len(bad), worst=worst, ndiff=ndiff), open(os.path.join(HERE, "check2_summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
