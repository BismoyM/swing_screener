"""
holdout_reuse_verify_costs_overfit.py -- SKEPTIC check, part 2 (lens: OVERFIT).

Q1. The fresh window 2026-09-19..11-02 was already used (earlier today) to test and reject the PARENT
    rule (base early strength: top-3 RS at 10:15, all days); its trade list was on disk before this
    family was pre-registered. Would that already-seen holdout trade list have 'taught' the three
    new filters (NIFTY-up gate, RS >= 4%, RVOL >= 3)? Compare the same splits on the parent's IS trades.
Q2. Day-clustered excess return of the locked picks vs the liquid universe (IS, FRESH).
Q3. Ungated (mkt=all) gross edge per trade, IS vs FRESH (does the selection edge itself decay?).

Read-only inputs; no network; writes only *_verify_costs_overfit.* files here.
  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 \
      holdout_reuse_verify_costs_overfit.py
"""
import os
import sys
import json
import math

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sel_core as sc   # noqa: E402

PARENT = "/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength/fresh_oos/"
OUT = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    OUT.append(s)


def tstat(x):
    x = np.asarray(x, float)
    if len(x) < 2 or x.std(ddof=1) == 0:
        return 0.0
    return float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x))))


def annotate(tr, data, k):
    """add NIFTY return and RVOL at decision slot k for each (date, sym)."""
    di = {d: i for i, d in enumerate(data.dates)}
    si = {s: j for j, s in enumerate(data.syms)}
    rv = data.rvol(k)
    nr, rvs = [], []
    for d, s in zip(tr["date"], tr["sym"]):
        i = di.get(d)
        j = si.get(s)
        if i is None or j is None:
            nr.append(np.nan)
            rvs.append(np.nan)
            continue
        nr.append(data.NC[i, k] / data.npc[i] - 1)
        rvs.append(rv[i, j])
    return tr.assign(n_ret=nr, rvol=rvs)


def splits(tag, tr, col="net"):
    say(f"  {tag}: n={len(tr)} net={tr[col].sum():,.0f} ({tr[col].mean():,.0f}/trade)")
    for nm, m in (("NIFTY up at 10:15", tr["n_ret"] > 0), ("NIFTY down at 10:15", ~(tr["n_ret"] > 0)),
                  ("RS >= 4%", tr["rel"] >= 0.04), ("RS < 4%", tr["rel"] < 0.04),
                  ("RVOL >= 3", tr["rvol"] >= 3), ("RVOL < 3", ~(tr["rvol"] >= 3)),
                  ("up & RS>=4% & RVOL>=3", (tr["n_ret"] > 0) & (tr["rel"] >= 0.04) & (tr["rvol"] >= 3)),
                  ("everything else", ~((tr["n_ret"] > 0) & (tr["rel"] >= 0.04) & (tr["rvol"] >= 3)))):
        s = tr[m]
        say(f"     {nm:24s} n={len(s):3d} net={s[col].sum():>9,.0f}  per trade {s[col].mean() if len(s) else 0:>7,.0f}"
            f"  win {100*(s[col]>0).mean() if len(s) else 0:5.1f}%")


def main():
    dis = sc.Data(sc.load_panel(os.path.join(HERE, "panel_is.npz")))
    dfr = sc.Data(sc.load_panel(os.path.join(HERE, "panel_fresh.npz")))
    k1015 = sc.hhmm_to_dec_slot("1015")

    say("Q1. Parent rule (top-3 RS at 10:15, all days, Rs66k each, 0.03%/side) -- would its already-seen "
        "FRESH trade list have revealed the new filters?")
    pf_ = pd.read_csv(PARENT + "trades_yahoo_2026-09-19_2026-11-02.csv")
    pf_ = pf_[pf_.slip == 0.0003].copy()
    pf_ = annotate(pf_, dfr, k1015)
    splits("PARENT on FRESH window (seen before this family's prereg)", pf_)
    pi_ = pd.read_csv(PARENT + "trades_angel_2026-03-18_2026-09-17.csv")
    pi_ = pi_[pi_.slip == 0.0003].copy()
    pi_ = annotate(pi_, dis, k1015)
    splits("PARENT on IS window (comparison)", pi_)

    say("\nQ2. Locked picks: excess vs liquid universe over the same holding window, clustered by day")
    lock = json.load(open(os.path.join(HERE, "lock.json")))
    cfg = lock["config"]
    for tag, data, rng in (("IS", dis, ("2026-03-18", "2026-09-17")), ("FRESH", dfr, ("2026-09-19", "2026-11-02"))):
        days = [i for i, d in enumerate(data.dates) if rng[0] <= d <= rng[1]]
        tr = sc.run(data, cfg, days, slips=(0.0003,))
        di = {data.dates[i]: i for i in days}
        per_day = {}
        for _, row in tr.iterrows():
            d = di[row["date"]]
            e = int(row["entry_slot"])
            O, C = data.O[d, e], data.C[d, sc.SQ_SLOT]
            with np.errstate(all="ignore"):
                ok = (np.isfinite(O) & np.isfinite(C) & (data.pc[d] > sc.MIN_PRICE)
                      & (data.med_to[d] >= sc.MIN_MED_TURNOVER))
                ur = float(np.nanmean((C / O - 1)[ok]))
            per_day.setdefault(row["date"], []).append(row["exit"] / row["entry"] - 1 - ur)
        ex = np.array([np.mean(v) for v in per_day.values()])
        say(f"  {tag}: {len(ex)} trade days, mean daily excess vs universe {1e4*ex.mean():.1f} bps, day-clustered "
            f"t={tstat(ex):.2f}, positive days {int((ex>0).sum())}/{len(ex)}")

    say("\nQ3. Ungated variant (mkt=all) gross per trade IS vs FRESH, vs the locked (gated) config")
    for tag, data, rng in (("IS", dis, ("2026-03-18", "2026-09-17")), ("FRESH", dfr, ("2026-09-19", "2026-11-02"))):
        days = [i for i, d in enumerate(data.dates) if rng[0] <= d <= rng[1]]
        for nm, c in (("locked (NIFTY-up)", cfg), ("ungated mkt=all", dict(cfg, mkt="all"))):
            tr = sc.run(data, c, days, slips=(0.0003, 0.0006))
            gb = 1e4 * tr["gross"].sum() / tr["notional"].sum()
            dn = tr.groupby("date")["net_0.0003"].sum()
            say(f"  {tag:5s} {nm:18s} n={len(tr):3d} gross {gb:6.1f} bps of notional | net@0.03 {tr['net_0.0003'].sum():>8,.0f} "
                f"| net@0.06 {tr['net_0.0006'].sum():>8,.0f} | per-day t {tstat(dn.values):.2f}")
    say("\nQ4. Ungated picks split by the NIFTY gate at the decision: raw return, universe drift, excess "
        "(bps, equal-weight per trade); bootstrap P(net<=0) for the ungated FRESH run")
    rng = np.random.default_rng(7)
    for tag, data, rg in (("IS", dis, ("2026-03-18", "2026-09-17")), ("FRESH", dfr, ("2026-09-19", "2026-11-02"))):
        days = [i for i, d in enumerate(data.dates) if rg[0] <= d <= rg[1]]
        tr = sc.run(data, dict(cfg, mkt="all"), days, slips=(0.0003, 0.0006))
        di = {data.dates[i]: i for i in days}
        k = sc.hhmm_to_dec_slot(cfg["t"])
        rows = []
        for _, row in tr.iterrows():
            d = di[row["date"]]
            e = int(row["entry_slot"])
            O, C = data.O[d, e], data.C[d, sc.SQ_SLOT]
            with np.errstate(all="ignore"):
                ok = (np.isfinite(O) & np.isfinite(C) & (data.pc[d] > sc.MIN_PRICE)
                      & (data.med_to[d] >= sc.MIN_MED_TURNOVER))
                ur = float(np.nanmean((C / O - 1)[ok]))
            up = bool(data.NC[d, k] / data.npc[d] - 1 > 0)
            pr = row["exit"] / row["entry"] - 1
            rows.append((up, pr, ur, row["net_0.0003"], row["date"]))
        x = pd.DataFrame(rows, columns=["up", "pr", "ur", "net", "date"])
        for nm, s in (("NIFTY-up", x[x.up]), ("NIFTY-down", x[~x.up])):
            ex_day = s.assign(ex=s.pr - s.ur).groupby("date")["ex"].mean()
            say(f"  {tag:5s} {nm:10s} n={len(s):3d} raw {1e4*s.pr.mean():7.1f} | universe {1e4*s.ur.mean():6.1f} | "
                f"excess {1e4*(s.pr-s.ur).mean():7.1f} bps (day-clustered t={tstat(ex_day.values):.2f}, days={len(ex_day)}) "
                f"| net {s.net.sum():>9,.0f}")
        if tag == "FRESH":
            dn = tr.groupby("date")["net_0.0003"].sum().values
            bb = rng.choice(dn, size=(20000, len(dn)), replace=True).sum(1)
            say(f"  FRESH ungated: total {dn.sum():,.0f}; trade-day bootstrap P(total<=0) = {(bb<=0).mean():.2f}; "
                f"95% CI [{np.percentile(bb,2.5):,.0f}, {np.percentile(bb,97.5):,.0f}]")
    with open(os.path.join(HERE, "holdout_reuse_verify_costs_overfit.out"), "w") as fh:
        fh.write("\n".join(OUT) + "\n")


if __name__ == "__main__":
    main()
