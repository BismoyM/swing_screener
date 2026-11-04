"""a3_significance.py -- weekly/monthly breakdown, per-day OOS significance (t, bootstrap,
block bootstrap, sign test), market-drift (beta) decomposition, and a random-pick null that
keeps the exits/costs/universe but replaces the relative-strength ranking with random names."""
import math
import numpy as np
import pandas as pd
import vlib as V

L = V.L
D = V.data()
c = V.cfg()
rng = np.random.default_rng(12345)
pd.set_option("display.width", 200)


def tstat(x):
    x = np.asarray(x, float)
    return x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))


def boot_ci(x, nb=20000, block=1):
    x = np.asarray(x, float)
    n = len(x)
    means = np.empty(nb)
    if block == 1:
        idx = rng.integers(0, n, size=(nb, n))
        means = x[idx].mean(1)
    else:  # circular moving-block bootstrap
        nblk = int(math.ceil(n / block))
        for b in range(nb):
            starts = rng.integers(0, n, size=nblk)
            ii = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n
            means[b] = x[ii].mean()
    return np.percentile(means, [2.5, 97.5]), (means <= 0).mean()


def binom_two_sided(k, n):
    from math import comb
    pmf = [comb(n, i) / 2 ** n for i in range(n + 1)]
    p0 = pmf[k]
    return min(1.0, sum(p for p in pmf if p <= p0 + 1e-15))


for sl in (0.0003, 0.0006):
    print(f"\n#################### slippage {100*sl:.2f}%/side")
    for split in ("IS", "OOS"):
        tr = V.run(c, split, slip=sl)
        ds = V.daily_series(tr, split)
        x = ds.values
        print(f"\n== {split}: {len(x)} trading days, total net {x.sum():,.0f}")
        print(f"   per-day mean {x.mean():,.1f}  sd {x.std(ddof=1):,.1f}  t={tstat(x):.2f}  "
              f"positive days {int((x > 0).sum())}/{len(x)} (sign-test p={binom_two_sided(int((x > 0).sum()), len(x)):.2f})")
        for blk in (1, 5):
            ci, p_le0 = boot_ci(x, block=blk)
            print(f"   bootstrap ({'iid days' if blk == 1 else '5-day blocks'}): 95% CI of mean/day "
                  f"[{ci[0]:,.0f}, {ci[1]:,.0f}]  -> total-P&L CI [{ci[0]*len(x):,.0f}, {ci[1]*len(x):,.0f}]; "
                  f"P(mean<=0)={p_le0:.2f}")
        tn = tr["net"].values
        # trade-level t (overstates n since 3 trades/day are correlated) and day-clustered
        print(f"   trade-level t={tstat(tn):.2f} (n={len(tn)}, ignores within-day correlation)")
        srt = np.sort(x)[::-1]
        print(f"   best 3 days {srt[:3].round(0).tolist()} sum {srt[:3].sum():,.0f}; "
              f"net ex best 3 days {srt[3:].sum():,.0f}; ex best 5 days {srt[5:].sum():,.0f}")
        # annualised Sharpe of the daily series on Rs2L capital
        print(f"   daily Sharpe (annualised, 250d) = {x.mean()/x.std(ddof=1)*math.sqrt(250):.2f}")
        # monthly / weekly
        dd = pd.DataFrame({"date": pd.to_datetime(ds.index), "net": x})
        m = dd.groupby(dd.date.dt.strftime("%Y-%m"))["net"].agg(["sum", "count"])
        print("   by month:", {k: int(v) for k, v in m["sum"].items()}, " days:", m["count"].to_dict())
        wk = dd.groupby(dd.date.dt.to_period("W-FRI"))["net"].sum()
        print(f"   by week ({len(wk)} weeks): positive {int((wk > 0).sum())}, negative {int((wk <= 0).sum())}; "
              f"weekly mean {wk.mean():,.0f} sd {wk.std(ddof=1):,.0f} t={tstat(wk.values):.2f}")
        print("   weekly net:", [int(v) for v in wk.values])
        if sl == 0.0003:
            wk.to_csv(f"a3_weekly_{split}.csv")
            m.to_csv(f"a3_monthly_{split}.csv")

# ---------------------------------------------------------------- market drift (beta) decomposition
print("\n#################### market-drift decomposition (0.03%/side)")
e_slot = L.DEC_SLOTS["1015"] + 1
for split in ("IS", "OOS"):
    tr = V.run(c, split)
    ds = V.daily_series(tr, split)
    di = [D.dates.index(x) for x in ds.index]
    nifty_aft = np.array([D.NC[d, L.SQ_SLOT] / D.NO[d, e_slot] - 1 for d in di])
    # what 3 x Rs66k long in NIFTY from 10:15 to 15:15 would make gross
    nifty_pnl = 3 * 66000 * nifty_aft
    x = ds.values
    X = np.column_stack([np.ones_like(nifty_aft), nifty_aft * 1e4])
    beta, *_ = np.linalg.lstsq(X, x, rcond=None)
    resid = x - X @ beta
    se_a = math.sqrt((resid @ resid) / (len(x) - 2) * np.linalg.inv(X.T @ X)[0, 0])
    r2 = 1 - (resid @ resid) / ((x - x.mean()) @ (x - x.mean()))
    print(f"{split}: NIFTY 10:15->15:15 mean {1e4*nifty_aft.mean():.1f} bps/day, up-days {int((nifty_aft>0).sum())}/{len(x)}; "
          f"3x66k NIFTY-long gross would be {nifty_pnl.sum():,.0f}")
    print(f"   regression daily net = a + b*NIFTY_bps: a={beta[0]:,.1f}/day (t={beta[0]/se_a:.2f}), "
          f"b={beta[1]:.1f} Rs/bps, R2={r2:.2f}; alpha total {beta[0]*len(x):,.0f}")

# ---------------------------------------------------------------- random-pick null
print("\n#################### random-pick null (same universe filters, same exits/costs, 0.03%/side)")


def eligible(d, cfg, need_rel_pos):
    dec = L.DEC_SLOTS[cfg["t"]]
    e = dec + 1
    O0, Cd, pc, Oe = D.O[d, 0], D.C[d, dec], D.pc[d], D.O[d, e]
    if np.isnan(D.npc[d]) or np.isnan(D.NC[d, dec]) or np.isnan(D.NO[d, 0]):
        return np.array([], int)
    n_ret_pc = D.NC[d, dec] / D.npc[d] - 1
    with np.errstate(all="ignore"):
        r_pc = Cd / pc - 1
        gap = O0 / pc - 1
        ok = (~np.isnan(Cd)) & (~np.isnan(O0)) & (~np.isnan(pc)) & (~np.isnan(Oe))
        ok &= pc > L.MIN_PRICE
        ok &= D.med_to[d] >= L.MIN_MED_TURNOVER
        ok &= np.abs(gap) < L.MAX_ABS_GAP
        ok &= r_pc < L.MAX_UP_FROM_PC
        ok &= D.H[d, dec] > D.L[d, dec]
        rel = r_pc - n_ret_pc
        ok &= ~np.isnan(rel)
        if need_rel_pos:
            ok &= rel > 0
    return np.where(ok)[0]


for split in ("IS", "OOS"):
    dl = V.days(split)
    elig_all = {d: eligible(d, c, False) for d in dl}
    elig_pos = {d: eligible(d, c, True) for d in dl}
    # pre-simulate every eligible (day, sym) once
    cache = {}
    for d in dl:
        for s in elig_all[d]:
            t = V.sim(D, d, s, c)
            cache[(d, s)] = None if t is None else t["net"]
    actual = V.run(c, split)["net"].sum()
    mean_all = np.mean([v for v in cache.values() if v is not None])
    for tag, elig in (("random 3 of ALL eligible", elig_all), ("random 3 of rel>0 eligible", elig_pos)):
        sims = []
        for _ in range(2000):
            tot = 0.0
            for d in dl:
                pool = elig[d]
                if len(pool) == 0:
                    continue
                pk = rng.choice(pool, size=min(3, len(pool)), replace=False)
                tot += sum(cache[(d, s)] for s in pk if cache.get((d, s)) is not None)
            sims.append(tot)
        sims = np.array(sims)
        print(f"{split}: actual {actual:,.0f} | {tag}: mean {sims.mean():,.0f}, 5-95% [{np.percentile(sims,5):,.0f}, "
              f"{np.percentile(sims,95):,.0f}], share of random >= actual = {(sims >= actual).mean():.3f}")
    print(f"{split}: avg net per eligible name-day (all eligible, same exits) = {mean_all:,.1f}; "
          f"eligible names/day median {np.median([len(elig_all[d]) for d in dl]):.0f}")
