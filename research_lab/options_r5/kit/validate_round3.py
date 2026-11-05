"""
validate_round3.py -- validation (a): the kit's INDEX path reproduces round-3 BN-L-g5-s1
(research_lab/round3/banknifty_monthly_condor/trades_baseline.csv) using only kit code:
  optkit.build_chain(profile="round3")   cleaning / lots / FSP / re-dating
  optkit.simulate                         entry fills, stop at the close, FSP cash settlement, charges inputs
  optkit.allocate(sizing="round3")        one position per underlying, Rs20k/Rs25k sizing, margin cap Rs2L
  optkit.report / stats                   IS / OOS statistics
The round-3 SIGNAL (VRP gate, 1.0/0.5 SD strike choice, W4 window) is strategy logic and is ported
here from bmc_lib.py / bmc_engine.py (read-only reference; not imported).

Reproduces already-published numbers only -- no new strategy P&L.

ai_assisted: true
"""
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)
import optkit as ok                                          # noqa: E402

OUT = os.path.join(KIT, "validation")
BASE = os.path.join(ok.SS, "research_lab", "round3", "banknifty_monthly_condor", "trades_baseline.csv")
WINDOWS = [("IS", "2021-01-01", "2023-12-29"), ("OOS", "2024-01-01", "2026-09-18")]
GATE, SHORT_SD, WING_SD, MIN_VOL, MIN_OI = 0.05, 1.0, 0.5, 50.0, 50.0
RULES = dict(stop_mult=2.0, pt=None, time_exit=None, slip_mult=1.0, min_vol=MIN_VOL, min_oi_lots=MIN_OI,
             entry_screen="trade", require_credit=True, expiry_day_addon=False, margin_spot="panel")


def _nearest(ks, target):
    return float(ks[int(np.argmin(np.abs(ks - target)))])


def _beyond(ks, ref, target, direction):
    cand = ks[(ks - ref) * direction > 0]
    if len(cand) == 0:
        return None
    return float(cand[int(np.argmin(np.abs(cand - target)))])


def round3_rv(symbol):
    pc = ok.panel_close(symbol)
    close = pc["close"].astype(float).sort_index()
    lr = np.log(close / close.shift(1))
    return (lr.rolling(20).std() * math.sqrt(252)).to_dict()


def signal(ch, d, e, n, rv):
    """bmc_engine.run.signal + bmc_lib.MonthlyData.atm/build, on a kit round3 chain."""
    S = float(ch.spot[d])
    if not np.isfinite(rv.get(d, np.nan)):
        return None, "no_rv"
    day = ch.day(d, e)
    c = day[day["o"] == 0]
    p = day[day["o"] == 1]
    ks = np.intersect1d(c.loc[c["trade"], "K"].values, p.loc[p["trade"], "K"].values)
    if len(ks) == 0:
        return None, "no_atm"
    k = _nearest(ks, S)
    if abs(k / S - 1.0) > 0.01:
        return None, "no_atm"
    ivs = [v for v in (c.loc[c["K"] == k, "iv"].values[0], p.loc[p["K"] == k, "iv"].values[0]) if np.isfinite(v)]
    if not ivs:
        return None, "no_atm"
    iv = float(np.mean(ivs))
    if iv - rv[d] < GATE:
        return None, "gate"
    sd = S * iv * math.sqrt(max(n, 1) / 365.0)
    pcp = np.intersect1d(c.loc[c["pcp_ok"], "K"].values, p.loc[p["pcp_ok"], "K"].values)
    if len(pcp) < 5:
        return None, "chain<5 pcp strikes"
    cc = c.loc[c["trade"] & (c["vol"] >= MIN_VOL) & (c["oi_lots"] >= MIN_OI), "K"].values
    cp = p.loc[p["trade"] & (p["vol"] >= MIN_VOL) & (p["oi_lots"] >= MIN_OI), "K"].values
    if len(cc) == 0 or len(cp) == 0:
        return None, "no tradable strikes"
    tc, tp = S + SHORT_SD * sd, S - SHORT_SD * sd
    kcs, kps = _nearest(cc, tc), _nearest(cp, tp)
    if kcs <= S or kps >= S or kcs == kps:
        return None, "short strikes too close"
    twc, twp = kcs + WING_SD * sd, kps - WING_SD * sd
    kcw, kpw = _beyond(cc, kcs, twc, +1), _beyond(cp, kps, twp, -1)
    if kcw is None or kpw is None:
        return None, "no wing strike"
    allk = np.union1d(c["K"].values, p["K"].values)
    near = allk[np.abs(allk - S) <= 0.1 * S]
    if len(near) < 2:
        near = allk
    step = float(np.min(np.diff(near))) if len(allk) >= 2 else 100.0
    tol = max(1.5 * step, 0.1 * sd)
    for kk, t in ((kcs, tc), (kps, tp), (kcw, twc), (kpw, twp)):
        if abs(kk - t) > tol:
            return None, "strike far from target"
    legs = [(e, kcs, "CE", -1), (e, kps, "PE", -1), (e, kcw, "CE", +1), (e, kpw, "PE", +1)]
    return dict(entry_date=d, legs=legs, priority=0.0, meta=dict(iv=round(iv, 4), rv=round(rv[d], 4),
                                                                   vrp=round(iv - rv[d], 4))), None


def main():
    os.makedirs(OUT, exist_ok=True)
    t0 = time.time()
    chain, meta = ok.build_chain("BANKNIFTY", profile="round3")
    ch = ok.Chain("BANKNIFTY", chain, meta)
    del chain
    rv = round3_rv("BANKNIFTY")
    mon = ch.monthly
    lines = []
    all_tr, all_daily = [], []
    skips_total = {}
    for split, a, b in WINDOWS:
        dates = [d for d in ch.dates if a <= d <= b and d in ch.spot]
        cands = []
        skips = {}
        for d in dates[:-1]:                                   # never enter on the window's last day
            i = np.searchsorted(mon, d, side="left")
            if i >= len(mon):
                continue
            e = mon[i]                                         # front monthly >= d (bmc)
            n = ok.dte(d, e)
            if not (2 <= n <= 8):                              # W4
                continue
            sig, why = signal(ch, d, e, n, rv)
            if sig is None:
                skips[why] = skips.get(why, 0) + 1
                continue
            sig["meta"].update(window="W4", dte_signal=n)
            cands.append(sig)
        sims = ok.simulate(ch, cands, dict(RULES, end_date=b))
        bad = {}
        for s_ in sims:
            if not s_["ok"]:
                bad[s_["reason"]] = bad.get(s_["reason"], 0) + 1
        tr, daily, log = ok.allocate(sims, calendar=dates, capital=200_000.0, margin_cap=200_000.0,
                                     max_loss_cap=25_000.0, sizing="round3", risk_budget=20_000.0,
                                     one_per_underlying=True, no_entry_on_last_day=True)
        tr["split"] = split
        daily["split"] = split
        all_tr.append(tr)
        all_daily.append(daily)
        skips_total[split] = dict(signal_skips=skips, sim_rejects=bad, alloc=log, candidates=len(cands))
    tr = pd.concat(all_tr, ignore_index=True)
    # daily equity: OOS continues from the IS end (round-3 convention for the full curve)
    d_is, d_oos = all_daily
    d_oos = d_oos.copy()
    for c in ("realized", "equity"):
        d_oos[c] = d_oos[c] + (d_is["equity"].iloc[-1] - 200_000.0 if c == "equity" else d_is["realized"].iloc[-1])
    daily = pd.concat([d_is, d_oos], ignore_index=True)
    tr.to_csv(os.path.join(OUT, "round3_repro_trades.csv"), index=False)

    base = pd.read_csv(BASE)
    lines.append("VALIDATION (a): kit index path vs round-3 BN-L-g5-s1 (trades_baseline.csv)")
    lines.append(f"ai_assisted: true   built in {time.time() - t0:.0f}s")
    lines.append(f"baseline trades {len(base)}  kit trades {len(tr)}")
    lines.append(f"signal/sim/alloc skips: {json.dumps(skips_total)}")
    # match on (entry_date)
    m = base.merge(tr, on="entry_date", how="outer", suffixes=("_r3", "_kit"), indicator=True)
    only_r3 = m[m["_merge"] == "left_only"]["entry_date"].tolist()
    only_kit = m[m["_merge"] == "right_only"]["entry_date"].tolist()
    both = m[m["_merge"] == "both"].copy()
    lines.append(f"entry dates matched {len(both)}; only in round3 {only_r3}; only in kit {only_kit}")

    def legs_r3(x):          # 'SC34900@100.70;...' -> sorted strike/type list + prices
        out = []
        for part in x.split(";"):
            k, px = part.split("@")
            out.append((k[:2], float(k[2:]), float(px)))
        return sorted(out)

    def legs_kit(x):
        out = []
        for part in x.split(";"):
            k, px = part.split("@")
            out.append((k[:2], float(k[2:]), float(px)))
        return sorted(out)

    both["legs_equal"] = [legs_r3(a_) == legs_kit(b_) for a_, b_ in zip(both["legs_r3"], both["legs_kit"])]
    both["exit_equal"] = both["exit_date_r3"] == both["exit_date_kit"]
    both["lots_equal"] = both["lots_r3"] == both["lots_kit"]
    both["lot_equal"] = both["lot_size"] == both["lot"]
    both["net_diff"] = both["net_kit"] - both["net_r3"]
    both["charges_diff"] = both["charges_kit"] - both["charges_r3"]
    both["credit_diff"] = both["credit_kit"] - both["credit_r3"]
    both["margin_diff"] = both["margin_kit"] - both["margin_r3"]
    both["reason_equal"] = both["reason"] == both["exit_reason"]
    lines.append(f"legs (strikes, types, entry settles) equal: {int(both['legs_equal'].sum())}/{len(both)}")
    lines.append(f"exit dates equal: {int(both['exit_equal'].sum())}/{len(both)}   exit reasons equal: "
                 f"{int(both['reason_equal'].sum())}/{len(both)}")
    lines.append(f"lots equal: {int(both['lots_equal'].sum())}/{len(both)}   lot sizes equal: {int(both['lot_equal'].sum())}/{len(both)}")
    lines.append(f"|net diff| max Rs{both['net_diff'].abs().max():.2f}  (round-3 rounds net to Rs1)   "
                 f"sum diff Rs{both['net_diff'].sum():.2f}")
    lines.append(f"|charges diff| max Rs{both['charges_diff'].abs().max():.2f}   |credit diff| max "
                 f"{both['credit_diff'].abs().max():.4f}   |margin diff| max Rs{both['margin_diff'].abs().max():.2f}")
    cols = ["entry_date", "exit_date_r3", "exit_date_kit", "lots_r3", "lots_kit", "net_r3", "net_kit", "net_diff",
            "charges_r3", "charges_kit", "legs_equal"]
    lines.append(both[cols].to_string(index=False))
    # aggregate stats vs the published report numbers
    for split, a, b in WINDOWS:
        st = ok.stats(tr[tr["split"] == split], daily, a, b, capital=200_000.0)
        bs = base[base["split"] == split]
        lines.append(f"{split}: kit trades {st['trades']} win {st['win_pct']}% net {st['net']:,.0f} maxDD {st['max_dd']:,.0f} | "
                     f"round3 trades {len(bs)} win {100 * (bs['net'] > 0).mean():.1f}% net {bs['net'].sum():,.0f}")
    lines.append("published round-3 report: IS net -6.8k maxDD -49.1k; OOS net +32.5k maxDD -12.2k; full +25.8k")
    ok_all = (len(only_r3) == 0 and len(only_kit) == 0 and both["legs_equal"].all() and both["exit_equal"].all()
              and both["lots_equal"].all() and both["net_diff"].abs().max() <= 1.0)
    lines.append(f"RESULT: {'REPRODUCED (all trades, strikes, exits, lots; net within Rs1)' if ok_all else 'MISMATCH -- see above'}")
    txt = "\n".join(lines)
    with open(os.path.join(OUT, "round3_repro.txt"), "w") as fh:
        fh.write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()
