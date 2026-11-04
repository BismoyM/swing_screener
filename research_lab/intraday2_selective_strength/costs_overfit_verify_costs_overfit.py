"""
costs_overfit_verify_costs_overfit.py -- SKEPTIC re-check (lens: COSTS / OVERFIT) of the locked
selective-strength config t1030_rs4_rv3_k2_atr3_up.

Read-only use of sel_core.py, panel_is.npz, panel_fresh.npz, lock.json (nothing there is modified;
module constants are monkeypatched in memory only). No network. Output files carry the suffix
_verify_costs_overfit.

Sections
  A  costs: charge legs audit, slippage sweep 0..0.25%/side (incl. 2x, 3x), break-even slippage
  B  config count vs strength: White reality check (max over the searched configs), deflated
     Sharpe, CSCV probability of backtest overfitting (18 Stage-A configs)
  C  perturbation: half-step one-at-a-time + structural constants (IS = decision, FRESH = info)
  D  splits: calendar months, month-boundary sensitivity, ISO weeks (IS + FRESH)
  E  concentration: drop top 1..10 trades / top 1..5 days (IS + FRESH, 0.03 and 0.06)
  F  FRESH bootstrap: day / trade bootstrap, null pass-rate of the fresh gate, sign test
  G  FRESH benchmark: picks vs NIFTY and vs liquid-universe drift over the same holding window;
     NIFTY-up gate contribution IS vs FRESH

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 \
      costs_overfit_verify_costs_overfit.py
"""
import os
import sys
import json
import math
import time
import itertools

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sel_core as sc   # noqa: E402
from intraday_paper_engine import calculate_intraday_charges   # noqa: E402  (path set by sel_core)

SUF = "_verify_costs_overfit"
IS_RANGE = ("2026-03-18", "2026-09-17")
FR_RANGE = ("2026-09-19", "2026-11-02")
SLIPS = (0.0, 0.0003, 0.0006, 0.0009, 0.0012, 0.0015, 0.002, 0.0025)
RNG = np.random.default_rng(20261103)
OUT = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    OUT.append(s)


def ncdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def ninv(p):
    lo, hi = -10.0, 10.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if ncdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def net_col(tr, sl):
    return tr[f"net_{sl}"]


def tot(tr, sl):
    return float(net_col(tr, sl).sum()) if len(tr) else 0.0


def pf(x):
    x = np.asarray(x, float)
    neg = -x[x < 0].sum()
    return float(x[x > 0].sum() / neg) if neg > 0 else float("inf")


def daily(tr, sl, dates):
    """net per session over `dates` (zero on sessions without a trade)."""
    s = pd.Series(0.0, index=list(dates))
    if len(tr):
        g = tr.groupby("date")[f"net_{sl}"].sum()
        s.loc[g.index] = g.values
    return s


def recompute_net(tr, sl):
    """net at an arbitrary slippage from the trade rows (entry/exit/shares)."""
    out = 0.0
    for e, x, n in zip(tr["entry"].values, tr["exit"].values, tr["shares"].values):
        ef, xf = e * (1 + sl), x * (1 - sl)
        out += n * (xf - ef) - calculate_intraday_charges(ef, xf, int(n))["total"]
    return out


def breakeven_slip(tr):
    lo, hi = 0.0, 0.05
    if recompute_net(tr, 0.0) <= 0:
        return 0.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if recompute_net(tr, mid) > 0:
            lo = mid
        else:
            hi = mid
    return lo


def tstat(x):
    x = np.asarray(x, float)
    if len(x) < 2 or x.std(ddof=1) == 0:
        return 0.0
    return float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x))))


def with_consts(**kw):
    """context manager to monkeypatch sel_core module constants (in memory only)."""
    class _C:
        def __enter__(self):
            self.old = {k: getattr(sc, k) for k in kw}
            for k, v in kw.items():
                setattr(sc, k, v)

        def __exit__(self, *a):
            for k, v in self.old.items():
                setattr(sc, k, v)
    return _C()


def main():
    t0 = time.time()
    lock = json.load(open(os.path.join(HERE, "lock.json")))
    base = dict(lock["config"])
    say(f"locked config {lock['chosen']}: {base}")
    dis = sc.Data(sc.load_panel(os.path.join(HERE, "panel_is.npz")))
    dfr = sc.Data(sc.load_panel(os.path.join(HERE, "panel_fresh.npz")))
    is_days = [i for i, d in enumerate(dis.dates) if IS_RANGE[0] <= d <= IS_RANGE[1]]
    fr_days = [i for i, d in enumerate(dfr.dates) if FR_RANGE[0] <= d <= FR_RANGE[1]]
    is_dates = [dis.dates[i] for i in is_days]
    fr_dates = [dfr.dates[i] for i in fr_days]
    say(f"IS sessions {len(is_days)} {is_dates[0]}..{is_dates[-1]} | FRESH sessions {len(fr_days)} "
        f"{fr_dates[0]}..{fr_dates[-1]} | load {time.time()-t0:.1f}s")

    tri = sc.run(dis, base, is_days, slips=SLIPS)
    trf = sc.run(dfr, base, fr_days, slips=SLIPS)
    tri.to_csv(os.path.join(HERE, f"trades_IS{SUF}.csv"), index=False)
    trf.to_csv(os.path.join(HERE, f"trades_FRESH{SUF}.csv"), index=False)

    # ================================================================ A. costs
    say("\n" + "=" * 100 + "\nA. COSTS")
    r = tri.iloc[0]
    ef, xf = r["entry"] * 1.0003, r["exit"] * 0.9997
    ch = calculate_intraday_charges(ef, xf, int(r["shares"]))
    say(f"  charge-leg audit, IS trade #1 {r['date']} {r['sym']} {int(r['shares'])} sh entry {r['entry']} exit {r['exit']}:")
    say("   ", {k: ch[k] for k in ("brokerage_buy", "brokerage_sell", "stt", "exchange_charge", "sebi_fee",
                                  "stamp_duty", "gst", "total")})
    say("    -> brokerage on BOTH legs, STT on sell, stamp on buy, exchange/SEBI on turnover, GST; slippage "
        "applied as entry*(1+s) and exit*(1-s) (adverse on both legs) in sel_core.sim_trade")
    for tag, tr in (("IS", tri), ("FRESH", trf)):
        notional = tr["notional"].sum()
        chg = sum(calculate_intraday_charges(e, x, int(n))["total"]
                  for e, x, n in zip(tr["entry"], tr["exit"], tr["shares"]))
        say(f"  {tag}: n={len(tr)} gross(0-cost)={tr['gross'].sum():,.0f} ({1e4*tr['gross'].sum()/notional:.1f} bps of notional, "
            f"mean {tr['ret_bps'].mean():.1f} bps/trade, median {tr['ret_bps'].median():.1f}) | statutory+brokerage charges "
            f"(no slip) = {1e4*chg/notional:.1f} bps")
        row = []
        for sl in SLIPS:
            x = net_col(tr, sl).values
            row.append(f"{sl*100:.2f}%: net={x.sum():>8,.0f} PF={pf(x):.2f}")
        say("     slippage/side sweep: " + " | ".join(row))
        be = breakeven_slip(tr)
        say(f"     break-even adverse slippage = {be*100:.3f}%/side ({be*1e4:.1f} bps/side, "
            f"{be/0.0003:.1f}x the assumed 0.03%)")
        for mult in (1, 2, 3):
            sl = round(0.0003 * mult, 6)
            x = net_col(tr, sl).values
            srt = np.sort(x)
            say(f"     {mult}x slip ({sl*100:.2f}%/side): net={x.sum():,.0f} PF={pf(x):.2f} ex-top3={srt[:-3].sum():,.0f} "
                f"ex-top5={srt[:-5].sum():,.0f}")

    # ================================================================ B. config count vs strength
    say("\n" + "=" * 100 + "\nB. CONFIG COUNT vs RESULT STRENGTH (IS only)")
    grid = []
    for t in ["1015", "1030", "1045"]:
        for rs in [0.02, 0.03, 0.04]:
            for rv in [2, 3]:
                grid.append(dict(mode="fixed", k=2, atr=3, mkt="up", tgt=None, size="split", t=t, rs=rs, rvol=rv))
    stageb = [dict(base, k=1), dict(base, atr=2), dict(base, atr=4), dict(base, rs=0.05), dict(base, rvol=4),
              dict(base, mkt="all"), dict(base, mode="scan", t0="1015", t1="1045")]
    names, D03, D06 = [], [], []
    for c in grid + stageb:
        tr = sc.run(dis, c, is_days, slips=(0.0003, 0.0006))
        names.append(sc.cfg_name(c))
        D03.append(daily(tr, 0.0003, is_dates).values)
        D06.append(daily(tr, 0.0006, is_dates).values)
    D03, D06 = np.array(D03), np.array(D06)          # (configs, sessions)
    ci = names.index(lock["chosen"])
    nA = len(grid)
    say(f"  configs searched in this folder: {len(names)} (18 Stage-A grid + 7 Stage-B/info); chosen = {names[ci]}")
    say(f"  chosen per-session (n={D03.shape[1]} incl. no-trade days) mean@0.03={D03[ci].mean():.0f} t={tstat(D03[ci]):.2f}; "
        f"@0.06 mean={D06[ci].mean():.0f} t={tstat(D06[ci]):.2f}")
    rank06 = int((D06[:nA].sum(1) > D06[ci].sum()).sum()) + 1
    say(f"  Stage-A grid: median net@0.03 = {np.median(D03[:nA].sum(1)):,.0f}; min {D03[:nA].sum(1).min():,.0f}; "
        f"max {D03[:nA].sum(1).max():,.0f}; chosen rank at 0.06 (selection criterion) = {rank06} of {nA}; "
        f"chosen net@0.03 = {D03[ci].sum():,.0f} = {D03[ci].sum()/np.median(D03[:nA].sum(1)):.1f}x the grid median")

    # White reality check (stationary bootstrap, mean block 5 sessions), statistic = max t over configs
    def stat_bootstrap_idx(n, B, L=5.0):
        p = 1.0 / L
        idx = np.empty((B, n), dtype=int)
        start = RNG.integers(0, n, size=B)
        idx[:, 0] = start
        for j in range(1, n):
            new = RNG.random(B) < p
            nxt = (idx[:, j - 1] + 1) % n
            idx[:, j] = np.where(new, RNG.integers(0, n, size=B), nxt)
        return idx

    for label, M, pool in (("Stage-A 18 @0.06", D06[:nA], nA), ("all 25 @0.06", D06, len(names)),
                           ("Stage-A 18 @0.03", D03[:nA], nA)):
        n = M.shape[1]
        mu = M.mean(1)
        sd = M.std(1, ddof=1)
        obs_t = mu / (sd / math.sqrt(n))
        obs = obs_t.max()
        B = 4000
        idx = stat_bootstrap_idx(n, B)
        cnt = 0
        mx = np.empty(B)
        for b in range(B):
            Mb = M[:, idx[b]]
            mub = Mb.mean(1) - mu                      # re-centred: null of zero mean for every config
            sdb = Mb.std(1, ddof=1)
            tb = mub / (sdb / math.sqrt(n))
            mx[b] = tb.max()
        p = float((mx >= obs).mean())
        say(f"  White reality check [{label}]: best per-session t = {obs:.2f}; null max-t 50/90/95% = "
            f"{np.percentile(mx,50):.2f}/{np.percentile(mx,90):.2f}/{np.percentile(mx,95):.2f}; p = {p:.3f}")

    # Deflated Sharpe ratio (Bailey & Lopez de Prado) on the chosen per-session series @0.06
    x = D06[ci]
    T = len(x)
    sr = x.mean() / x.std(ddof=1)
    sk = float(((x - x.mean()) ** 3).mean() / x.std(ddof=0) ** 3)
    ku = float(((x - x.mean()) ** 4).mean() / x.std(ddof=0) ** 4)
    srs = D06.mean(1) / D06.std(1, ddof=1)
    vsr = float(np.var(srs[:nA], ddof=1))
    corr = np.corrcoef(D06[:nA])
    avg_corr = float(corr[np.triu_indices(nA, 1)].mean())
    g = 0.5772156649
    say(f"  per-session SR@0.06 = {sr:.3f} (ann. {sr*math.sqrt(250):.2f}), skew {sk:.2f}, kurt {ku:.2f}; "
        f"var of SR across the 18 = {vsr:.5f}; avg pairwise corr of the 18 daily series = {avg_corr:.2f}")
    for N in (18, 25, 50, 125):
        emax = math.sqrt(vsr) * ((1 - g) * ninv(1 - 1.0 / N) + g * ninv(1 - 1.0 / (N * math.e)))
        z = (sr - emax) * math.sqrt(T - 1) / math.sqrt(1 - sk * sr + (ku - 1) / 4 * sr ** 2)
        say(f"    DSR with N={N:3d} trials: E[max SR|null]={emax:.3f} -> DSR = P(true SR>0) = {ncdf(z):.2f}")
    z0 = sr * math.sqrt(T - 1) / math.sqrt(1 - sk * sr + (ku - 1) / 4 * sr ** 2)
    say(f"    PSR(SR>0), chosen config alone, no haircut: {ncdf(z0):.2f}")
    say("    (N=50/125 = counting the parent early-strength search on this same IS window: 25 lab configs "
        "+ 75-config skeptic grid + 25 here)")

    # CSCV probability of backtest overfitting over the 18 Stage-A configs, criterion = net@0.06
    S = 8
    blocks = np.array_split(np.arange(D06.shape[1]), S)
    combos = list(itertools.combinations(range(S), S // 2))
    below, ranks, oos_loss = 0, [], 0
    for cmb in combos:
        ins = np.concatenate([blocks[i] for i in cmb])
        oos = np.concatenate([blocks[i] for i in range(S) if i not in cmb])
        isv = D06[:nA][:, ins].sum(1)
        oov = D06[:nA][:, oos].sum(1)
        b = int(np.argmax(isv))
        rk = (oov < oov[b]).sum() / (nA - 1)              # 0 = worst OOS, 1 = best OOS
        ranks.append(rk)
        below += rk < 0.5
        oos_loss += oov[b] <= 0
    say(f"  CSCV/PBO (18 Stage-A configs, {S} blocks, {len(combos)} splits): P(IS-best below OOS median) = "
        f"{below/len(combos):.2f}; median OOS rel. rank of IS-best = {np.median(ranks):.2f}; "
        f"P(IS-best loses OOS half) = {oos_loss/len(combos):.2f}")

    # ================================================================ C. perturbations
    say("\n" + "=" * 100 + "\nC. PERTURBATIONS (decision = IS; FRESH shown for information only, post-verdict)")
    variants = [
        ("LOCKED", base, {}),
        ("t1020", dict(base, t="1020"), {}), ("t1025", dict(base, t="1025"), {}),
        ("t1035", dict(base, t="1035"), {}), ("t1040", dict(base, t="1040"), {}),
        ("rs3.5", dict(base, rs=0.035), {}), ("rs4.5", dict(base, rs=0.045), {}),
        ("rv2.5", dict(base, rvol=2.5), {}), ("rv3.5", dict(base, rvol=3.5), {}),
        ("atr2.5", dict(base, atr=2.5), {}), ("atr3.5", dict(base, atr=3.5), {}),
        ("k3", dict(base, k=3), {}), ("size_fixedk", dict(base, size="fixedk"), {}),
        ("turnover>=25L", base, dict(MIN_MED_TURNOVER=25e5)), ("turnover>=1cr", base, dict(MIN_MED_TURNOVER=100e5)),
        ("price>50", base, dict(MIN_PRICE=50.0)), ("price>200", base, dict(MIN_PRICE=200.0)),
        ("stopcap3%", base, dict(MAX_STOP_FRAC=0.03)), ("stopcap8%", base, dict(MAX_STOP_FRAC=0.08)),
        ("rvol_lb5", base, dict(RVOL_LOOKBACK=5, RVOL_MIN_SESS=3)),
        ("rvol_lb20", base, dict(RVOL_LOOKBACK=20, RVOL_MIN_SESS=10)),
        ("maxdayret12%", base, dict(MAX_DAY_RET=0.12)), ("no_dayret_cap", base, dict(MAX_DAY_RET=9.9)),
    ]
    rows = []
    for nm, c, consts in variants:
        with with_consts(**consts):
            dis._rvol_cache, dfr._rvol_cache = {}, {}
            a = sc.run(dis, c, is_days, slips=(0.0003, 0.0006, 0.0009))
            b = sc.run(dfr, c, fr_days, slips=(0.0003, 0.0006, 0.0009))
        dis._rvol_cache, dfr._rvol_cache = {}, {}
        ma = sc.metrics(a, slip=0.0003, months=sc.IS_MONTHS)
        mb = sc.metrics(b, slip=0.0003)
        rows.append(dict(variant=nm, IS_n=ma["n"], IS_net=ma["net"], IS_net2x=ma["net_2x"],
                         IS_net3x=round(tot(a, 0.0009)), IS_pf=ma["pf"], IS_ex3=ma["net_ex_top3"],
                         IS_mpos=ma["months_pos"], IS_t=ma["t_day"],
                         FR_n=mb["n"], FR_net=mb["net"], FR_net2x=mb["net_2x"], FR_pf=mb["pf"]))
    pt = pd.DataFrame(rows).set_index("variant")
    pt.to_csv(os.path.join(HERE, f"perturb{SUF}.csv"))
    say(pt.to_string())
    pv = pt.drop(index="LOCKED")
    say(f"  {len(pv)} perturbations: IS net>0 {int((pv.IS_net>0).sum())}/{len(pv)}; IS net2x>0 {int((pv.IS_net2x>0).sum())}/{len(pv)}; "
        f"IS passes ALL IS gates (n>=60, PF>1.1, mpos>=4, 2x>0, ex3>0) "
        f"{int(((pv.IS_n>=60)&(pv.IS_pf>1.1)&(pv.IS_mpos>=4)&(pv.IS_net2x>0)&(pv.IS_ex3>0)&(pv.IS_net>0)).sum())}/{len(pv)}; "
        f"median IS net {pv.IS_net.median():,.0f} vs locked {pt.loc['LOCKED','IS_net']:,.0f}; FRESH net>0 {int((pv.FR_net>0).sum())}/{len(pv)}")

    # ================================================================ D. splits
    say("\n" + "=" * 100 + "\nD. SPLITS")
    for tag, tr in (("IS", tri), ("FRESH", trf)):
        cm = tr.assign(m=tr["date"].str[:7]).groupby("m")["net_0.0003"].sum().round(0)
        say(f"  {tag} calendar months @0.03: {cm.to_dict()}  positive {int((cm>0).sum())}/{len(cm)}")
        cm6 = tr.assign(m=tr["date"].str[:7]).groupby("m")["net_0.0006"].sum().round(0)
        say(f"  {tag} calendar months @0.06: {cm6.to_dict()}  positive {int((cm6>0).sum())}/{len(cm6)}")
    # month-boundary sensitivity (IS): month label of (date - offset days)
    dts = pd.to_datetime(tri["date"])
    res = []
    for off in range(0, 28):
        lab = (dts - pd.Timedelta(days=off)).dt.strftime("%Y-%m")
        g = tri.groupby(lab.values)["net_0.0003"].sum()
        res.append((off, int((g > 0).sum()), len(g)))
    fr_pos = [p / n for _, p, n in res]
    say("  IS month-boundary sensitivity (window starts on day off+1 of each month, 0.03%): "
        + ", ".join(f"d{off+1}:{p}/{n}" for off, p, n in res))
    say(f"    -> boundaries giving >=4 positive of the windows: {sum(p>=4 for _,p,_ in res)}/28; "
        f"median share of positive windows {np.median(fr_pos):.2f}; the pre-registered day-18 start gives "
        f"{[f'{p}/{n}' for off,p,n in res if off==17][0]}")
    for tag, tr, dates in (("IS", tri, is_dates), ("FRESH", trf, fr_dates)):
        d = daily(tr, 0.0003, dates)
        wk = d.groupby(pd.to_datetime(d.index).to_period("W-FRI")).sum()
        say(f"  {tag} ISO weeks (W-FRI) @0.03: {len(wk)} weeks, positive {int((wk>0).sum())}, negative {int((wk<0).sum())}, "
            f"zero {int((wk==0).sum())}; weekly t={tstat(wk.values):.2f}")
        say(f"     weekly net: {[int(v) for v in wk.values]}")
        top = wk.sort_values(ascending=False)
        say(f"     best 2 weeks = {int(top.iloc[:2].sum()):,} of total {int(wk.sum()):,}; ex best 2 weeks {int(wk.sum()-top.iloc[:2].sum()):,}")

    # ================================================================ E. concentration
    say("\n" + "=" * 100 + "\nE. CONCENTRATION (drop best trades / days)")
    for tag, tr, dates in (("IS", tri, is_dates), ("FRESH", trf, fr_dates)):
        for sl in (0.0003, 0.0006, 0.0009):
            x = np.sort(net_col(tr, sl).values)[::-1]
            dd = np.sort(daily(tr, sl, dates).values)[::-1]
            say(f"  {tag} @{sl*100:.2f}%: total {x.sum():,.0f} | ex top-k trades: "
                + " ".join(f"k{k}={x[k:].sum():,.0f}" for k in (1, 2, 3, 4, 5, 7, 10) if k < len(x))
                + " | ex top-k days: " + " ".join(f"k{k}={dd[k:].sum():,.0f}" for k in (1, 2, 3, 5)))
        x = net_col(tr, 0.0003).values
        k_flip = next((k for k in range(1, len(x)) if np.sort(x)[::-1][k:].sum() <= 0), None)
        say(f"  {tag}: removing the best {k_flip} trades ({100*k_flip/len(x):.0f}% of trades) turns net@0.03 <= 0")

    # ================================================================ F. fresh bootstrap
    say("\n" + "=" * 100 + "\nF. FRESH-WINDOW BOOTSTRAP / DISTINGUISHABLE FROM ZERO?")
    B = 20000
    for sl in (0.0003, 0.0006):
        dtr = trf.groupby("date")[f"net_{sl}"].sum().values           # 11 trade days
        dall = daily(trf, sl, fr_dates).values                        # 29 sessions
        x = net_col(trf, sl).values
        bd = RNG.choice(dtr, size=(B, len(dtr)), replace=True).sum(1)
        ba = RNG.choice(dall, size=(B, len(dall)), replace=True).sum(1)
        bt = RNG.choice(x, size=(B, len(x)), replace=True).sum(1)
        say(f"  @{sl*100:.2f}%/side: total {x.sum():,.0f}; trade-day t={tstat(dtr):.2f} (n={len(dtr)}), "
            f"all-session t={tstat(dall):.2f} (n={len(dall)}), trade-level t={tstat(x):.2f} (n={len(x)})")
        for nm, bb in (("trade-day", bd), ("all-session", ba), ("trade", bt)):
            say(f"     {nm:11s} bootstrap: P(total<=0) = {(bb<=0).mean():.3f}; 90% CI [{np.percentile(bb,5):,.0f}, "
                f"{np.percentile(bb,95):,.0f}]; 95% CI [{np.percentile(bb,2.5):,.0f}, {np.percentile(bb,97.5):,.0f}]")
        pos_days = int((dtr > 0).sum())
        from math import comb
        p_sign = sum(comb(len(dtr), k) for k in range(pos_days, len(dtr) + 1)) / 2 ** len(dtr)
        say(f"     sign test: {pos_days}/{len(dtr)} trade days positive, one-sided p = {p_sign:.3f}")

    # null pass-rate of the FRESH gate (net>0 & PF>1.05) for a ZERO-gross-edge strategy with the same
    # trade dispersion, sizes and costs (gross returns demeaned), drawing 18 trades
    for tag, tr in (("FRESH-trade dispersion", trf), ("IS-trade dispersion", tri)):
        rb = tr["ret_bps"].values / 1e4
        no = tr["notional"].values
        cost = (tr["gross"].values - tr["net_0.0003"].values) / no         # charges+slip as a return
        r0 = rb - rb.mean()
        nn = 18
        ii = RNG.integers(0, len(rb), size=(B, nn))
        net = no[ii] * (r0[ii] - cost[ii])
        tot0 = net.sum(1)
        posx = np.where(net > 0, net, 0).sum(1)
        negx = -np.where(net < 0, net, 0).sum(1)
        pf0 = np.where(negx > 0, posx / np.maximum(negx, 1e-9), np.inf)
        p_pass = float(((tot0 > 0) & (pf0 > 1.05)).mean())
        p_obs = float((tot0 >= trf["net_0.0003"].sum()).mean())
        say(f"  null (zero gross edge, {tag}, 18 trades): P(passes fresh gate net>0 & PF>1.05) = {p_pass:.2f}; "
            f"P(net >= observed {trf['net_0.0003'].sum():,.0f}) = {p_obs:.3f}")
    say("  -> with 4 sibling families evaluated on the same fresh window (nifty_orb, nifty_reversion, "
        "nifty_trend_day, selective_strength), and the parent rule already failed on it, P(>=1 family passes "
        "by luck) = 1-(1-p)^4 for the null pass-rate p above")

    # ================================================================ G. benchmark + gate stability
    say("\n" + "=" * 100 + "\nG. WHERE THE FRESH P&L COMES FROM (benchmarks over the same holding window)")
    for tag, data, tr, days in (("IS", dis, tri, is_days), ("FRESH", dfr, trf, fr_days)):
        di = {data.dates[i]: i for i in days}
        sidx = {s: j for j, s in enumerate(data.syms)}
        exc_n, exc_u, picks_r, nret, uret = [], [], [], [], []
        for _, row in tr.iterrows():
            d = di[row["date"]]
            e = int(row["entry_slot"])
            n0, n1 = data.NO[d, e], data.NC[d, sc.SQ_SLOT]
            if not (np.isfinite(n0) and np.isfinite(n1)):
                continue
            nr = n1 / n0 - 1
            O = data.O[d, e]
            C = data.C[d, sc.SQ_SLOT]
            with np.errstate(all="ignore"):
                ok = (np.isfinite(O) & np.isfinite(C) & (data.pc[d] > sc.MIN_PRICE)
                      & (data.med_to[d] >= sc.MIN_MED_TURNOVER))
                ur = float(np.nanmean((C / O - 1)[ok]))
            pr = row["exit"] / row["entry"] - 1
            picks_r.append(pr)
            nret.append(nr)
            uret.append(ur)
            exc_n.append(pr - nr)
            exc_u.append(pr - ur)
        picks_r, nret, uret = np.array(picks_r), np.array(nret), np.array(uret)
        say(f"  {tag}: picks mean {1e4*picks_r.mean():.1f} bps | NIFTY same window {1e4*nret.mean():.1f} bps | "
            f"liquid-universe avg same window {1e4*uret.mean():.1f} bps | excess vs NIFTY {1e4*np.mean(exc_n):.1f} bps "
            f"(t={tstat(exc_n):.2f}) | excess vs universe {1e4*np.mean(exc_u):.1f} bps (t={tstat(exc_u):.2f}) "
            f"| corr(pick ret, NIFTY ret) {np.corrcoef(picks_r, nret)[0,1]:.2f}")
    # NIFTY-up gate contribution
    for tag, data, days in (("IS", dis, is_days), ("FRESH", dfr, fr_days)):
        a = sc.run(data, dict(base, mkt="all"), days, slips=(0.0003,))
        u = sc.run(data, base, days, slips=(0.0003,))
        if len(a):
            na, nu = a["net_0.0003"].sum(), u["net_0.0003"].sum()
            say(f"  {tag} mkt=all: n={len(a)} net={na:,.0f} | locked (NIFTY-up gate) n={len(u)} net={nu:,.0f} | "
                f"NIFTY-down days (all - locked) n={len(a)-len(u)} net={na-nu:,.0f}")
    say(f"\ntotal runtime {time.time()-t0:.1f}s")
    with open(os.path.join(HERE, f"costs_overfit{SUF}.out"), "w") as fh:
        fh.write("\n".join(OUT) + "\n")


if __name__ == "__main__":
    main()
