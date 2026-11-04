"""
02_backtest.py -- Long-only expression of NIFTY market-intraday-momentum through the
3 most index-like liquid large caps, chosen by ROLLING stats (no hindsight).

Selection (per day D, using only days strictly before D):
  window = previous L sessions (expanding, min 10 sessions)
  liquid universe = top N_LIQ symbols by mean daily turnover (sum Close*Volume)
  rank by 'corr' (5-min intraday return correlation with NIFTY) or
          'beta' (5-min beta to NIFTY, among names with corr >= 0.5)
  buy the top 3 (skip a name whose entry bar is missing -> next ranked name)

Signal: computed from NIFTY bars whose CLOSE is <= decision time; entry at the OPEN
of the next 5-min bar.  Exit: stop (if any; bar low <= stop -> exit at min(stop, bar open);
stop wins if the same bar touches target), target (if any), else square-off at the
15:15 price (= Close of the 15:10 bar).

Costs per trade: engine calculate_intraday_charges(entry_fill, exit_fill, shares)
+ 0.03% adverse slippage on each side.  Notional ~Rs 66,000 per position.
"""
import os
import sys
import json
import glob
import time

import numpy as np
import pandas as pd

HERE = "/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_index_momentum"
sys.path.insert(0, HERE)
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
from intraday_paper_engine import calculate_intraday_charges  # noqa: E402
from common import (load_grid, prev_session_close, in_range, slot_of,  # noqa: E402
                    IS_RANGE, OOS_RANGE, CACHE, NSLOT)

NOTIONAL = 66_000.0
SLIP = 0.0003
K = 3
S_EXIT = slot_of(15, 10)  # Close of 15:10 bar == 15:15 price
NPZ = os.path.join(HERE, "grid_cache.npz")


# ----------------------------------------------------------------------------- data
def build_cache():
    days, nf = load_grid("__NIFTY50__")
    syms = sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(CACHE, "*.pkl"))
                  if not os.path.basename(p).startswith("__"))
    yC = nf["Close"]
    ylog = np.diff(np.log(yC), axis=1)  # [D, 74] NIFTY 5-min intraday log returns
    nS, nD = len(syms), len(days)
    O = np.full((nS, nD, NSLOT), np.nan, dtype=np.float32)
    H = np.full_like(O, np.nan); L = np.full_like(O, np.nan); C = np.full_like(O, np.nan)
    turn = np.full((nS, nD), np.nan)
    st = np.zeros((6, nS, nD))  # n, sx, sy, sxx, syy, sxy
    for k, s in enumerate(syms):
        _, g = load_grid(s, days_index=days)
        O[k], H[k], L[k], C[k] = g["Open"], g["High"], g["Low"], g["Close"]
        tv = np.nansum(g["Close"] * g["Volume"], axis=1)
        tv[np.all(np.isnan(g["Close"]), axis=1)] = np.nan
        turn[k] = tv
        x = np.diff(np.log(g["Close"]), axis=1)
        m = np.isfinite(x) & np.isfinite(ylog)
        xm = np.where(m, x, 0.0); ym = np.where(m, ylog, 0.0)
        st[0, k] = m.sum(1); st[1, k] = xm.sum(1); st[2, k] = ym.sum(1)
        st[3, k] = (xm * xm).sum(1); st[4, k] = (ym * ym).sum(1); st[5, k] = (xm * ym).sum(1)
    np.savez_compressed(NPZ, syms=np.array(syms), days=np.array([str(d) for d in days]),
                        O=O, H=H, L=L, C=C, turn=turn, st=st,
                        nO=nf["Open"], nH=nf["High"], nL=nf["Low"], nC=nf["Close"])


def load_cache():
    if not os.path.exists(NPZ):
        t0 = time.time()
        build_cache()
        print(f"[cache built in {time.time() - t0:.0f}s]")
    z = np.load(NPZ, allow_pickle=False)
    days = [pd.Timestamp(str(d)).date() for d in z["days"]]
    return z, days


# ----------------------------------------------------------------------------- selection
def make_selector(z, days, L, n_liq, rule):
    st = z["st"]; turn = np.nan_to_num(z["turn"], nan=0.0)
    cs = np.concatenate([np.zeros(st.shape[:2] + (1,)), np.cumsum(st, axis=2)], axis=2)
    ct = np.concatenate([np.zeros((turn.shape[0], 1)), np.cumsum(turn, axis=1)], axis=1)
    cnt = np.concatenate([np.zeros((turn.shape[0], 1)),
                          np.cumsum(np.isfinite(z["turn"]), axis=1)], axis=1)
    nD = len(days)
    ranks = {}
    for i in range(nD):
        a = max(0, i - L)
        if i - a < 10:
            ranks[i] = None
            continue
        w = cs[:, :, i] - cs[:, :, a]           # window = days a..i-1
        n, sx, sy, sxx, syy, sxy = w
        cov = n * sxy - sx * sy
        vx = n * sxx - sx * sx
        vy = n * syy - sy * sy
        with np.errstate(invalid="ignore", divide="ignore"):
            corr = cov / np.sqrt(vx * vy)
            beta = cov / vy
        days_present = cnt[:, i] - cnt[:, a]
        mturn = (ct[:, i] - ct[:, a]) / np.maximum(days_present, 1)
        ok = (days_present >= 0.9 * (i - a)) & np.isfinite(corr)
        liq_idx = np.where(ok)[0]
        liq_idx = liq_idx[np.argsort(-mturn[liq_idx])][:n_liq]
        if rule == "corr":
            order = liq_idx[np.argsort(-corr[liq_idx])]
        elif rule == "beta":
            cand = liq_idx[corr[liq_idx] >= 0.5]
            order = cand[np.argsort(-beta[cand])]
        else:
            raise ValueError(rule)
        ranks[i] = (order, corr, beta)
    return ranks


# ----------------------------------------------------------------------------- signals
def nifty_features(z, days):
    O, C = z["nO"], z["nC"]
    prev, _ = prev_session_close(C)
    s = slot_of
    f = pd.DataFrame(index=range(len(days)))
    f["prev"] = prev
    f["r1"] = C[:, s(9, 40)] / prev - 1            # known at 09:45
    f["r1x"] = C[:, s(9, 40)] / O[:, 0] - 1        # known at 09:45
    f["r45"] = C[:, s(9, 55)] / prev - 1           # known at 10:00
    f["sofar1425"] = C[:, s(14, 25)] / prev - 1     # known at 14:30
    f["sofar1440"] = C[:, s(14, 40)] / prev - 1     # known at 14:45
    f["valid"] = np.isfinite(C[:, S_EXIT]) & np.isfinite(prev)
    return f


def signal_mask(f, sig, entry_slot):
    """Boolean per day; uses only NIFTY info with bar close <= entry time."""
    if sig == "always":
        m = np.ones(len(f), bool)
    elif sig.startswith("r1>"):
        m = f["r1"].to_numpy() > float(sig[3:])
    elif sig.startswith("r1x>"):
        m = f["r1x"].to_numpy() > float(sig[4:])
    elif sig.startswith("r45>"):
        m = f["r45"].to_numpy() > float(sig[4:])
    elif sig == "r1&sofar":
        so = f["sofar1425"] if entry_slot <= slot_of(14, 30) else f["sofar1440"]
        m = (f["r1"].to_numpy() > 0) & (so.to_numpy() > 0)
    elif sig.startswith("r1<"):  # contrarian diagnostic only
        m = f["r1"].to_numpy() < float(sig[3:])
    else:
        raise ValueError(sig)
    if entry_slot <= slot_of(9, 45) and sig not in ("always",):
        raise ValueError("signal not known yet")
    return m & f["valid"].to_numpy() & np.isfinite(f["r1"].to_numpy())


# ----------------------------------------------------------------------------- simulate
def simulate(z, days, f, ranks, cfg, cost=True):
    O, H, Lo, C = z["O"], z["H"], z["L"], z["C"]
    syms = z["syms"]
    e = slot_of(*cfg["entry"])
    sig = signal_mask(f, cfg["signal"], e)
    stop_pct, tgt_pct = cfg.get("stop"), cfg.get("target")
    rows = []
    for i in range(len(days)):
        if not sig[i] or ranks[i] is None:
            continue
        order, corr, beta = ranks[i]
        taken = 0
        for k in order:
            if taken >= K:
                break
            ent = float(O[k, i, e])
            if not np.isfinite(ent) or ent <= 0:
                continue
            taken += 1
            efill = ent * (1 + SLIP) if cost else ent
            sh = int(NOTIONAL // efill)
            stop = efill * (1 - stop_pct) if stop_pct else None
            tgt = efill * (1 + tgt_pct) if tgt_pct else None
            exit_px, reason = None, "eod"
            last_c = ent
            for j in range(e, S_EXIT + 1):
                lo, hi, op, cl = Lo[k, i, j], H[k, i, j], O[k, i, j], C[k, i, j]
                if not np.isfinite(cl):
                    continue
                if stop is not None and lo <= stop:
                    exit_px = min(stop, op) if j > e else stop
                    reason = "stop"
                    break
                if tgt is not None and hi >= tgt:
                    exit_px = max(tgt, op) if j > e else tgt
                    reason = "target"
                    break
                last_c = cl
            if exit_px is None:
                exit_px = float(last_c)
            xfill = exit_px * (1 - SLIP) if cost else exit_px
            ch = calculate_intraday_charges(efill, xfill, sh)["total"] if cost else 0.0
            net = (xfill - efill) * sh - ch
            rows.append(dict(date=days[i], sym=str(syms[k]), corr=round(float(corr[k]), 3),
                             beta=round(float(beta[k]), 3), entry=round(ent, 2),
                             exit=round(float(exit_px), 2), shares=sh, reason=reason,
                             ret_pct=round((exit_px / ent - 1) * 100, 4),
                             charges=round(ch, 2), net=round(net, 2)))
    return pd.DataFrame(rows)


def metrics(t):
    if t is None or len(t) == 0:
        return dict(trades=0, win=np.nan, pf=np.nan, net=0.0, avg=np.nan, maxdd=0.0, days=0)
    w = t.loc[t.net > 0, "net"].sum(); l = -t.loc[t.net <= 0, "net"].sum()
    daily = t.groupby("date")["net"].sum().sort_index()
    eq = daily.cumsum()
    dd = float((eq - np.maximum.accumulate(np.r_[0.0, eq.to_numpy()])[1:]).min())
    return dict(trades=len(t), win=round(float((t.net > 0).mean()) * 100, 1),
                pf=round(float(w / l), 3) if l > 0 else np.inf, net=round(float(t.net.sum()), 0),
                avg=round(float(t.net.mean()), 1), maxdd=round(min(dd, 0.0), 0),
                days=int(daily.size), avg_ret_bp=round(float(t.ret_pct.mean()) * 100, 1))


def split(t, rng):
    if len(t) == 0:
        return t
    d = pd.to_datetime(t["date"]).dt.date
    return t[(d >= rng[0]) & (d <= rng[1])]


def run(z, days, f, cfg, rank_cache):
    key = (cfg["L"], cfg["nliq"], cfg["rule"])
    if key not in rank_cache:
        rank_cache[key] = make_selector(z, days, *key)
    ranks = rank_cache[key]
    t_net = simulate(z, days, f, ranks, cfg, cost=True)
    t_gross = simulate(z, days, f, ranks, cfg, cost=False)
    out = dict(name=cfg["name"])
    for half, rng in (("IS", IS_RANGE), ("OOS", OOS_RANGE)):
        mn = metrics(split(t_net, rng)); mg = metrics(split(t_gross, rng))
        for kk, v in mn.items():
            out[f"{half}_{kk}"] = v
        out[f"{half}_gross"] = mg["net"]
    return out, t_net, t_gross


BASE = dict(L=20, nliq=50, rule="corr", stop=None, target=None)


def C_(name, entry, signal, **kw):
    c = dict(BASE); c.update(name=name, entry=entry, signal=signal); c.update(kw)
    return c


GRID = [
    # late window (Gao): decision at bar close, entry next bar open, hold to 15:15
    C_("L1430_r1>0", (14, 30), "r1>0"),
    C_("L1430_r1>0.002", (14, 30), "r1>0.002"),
    C_("L1430_r1x>0", (14, 30), "r1x>0"),
    C_("L1430_r1&sofar", (14, 30), "r1&sofar"),
    C_("L1445_r1>0", (14, 45), "r1>0"),
    C_("L1445_r1>0.002", (14, 45), "r1>0.002"),
    C_("L1445_r1x>0", (14, 45), "r1x>0"),
    C_("L1445_r1&sofar", (14, 45), "r1&sofar"),
    # early variant: enter 10:00, hold to 15:15
    C_("E1000_r1>0", (10, 0), "r1>0"),
    C_("E1000_r1>0.002", (10, 0), "r1>0.002"),
    C_("E1000_r1x>0", (10, 0), "r1x>0"),
    C_("E1000_r45>0", (10, 0), "r45>0"),
    C_("E1000_r1>0_stop0.75", (10, 0), "r1>0", stop=0.0075),
    C_("E1000_r1>0_stop0.75_tgt1.5", (10, 0), "r1>0", stop=0.0075, target=0.015),
    C_("E1000_r1x>0_stop0.75", (10, 0), "r1x>0", stop=0.0075),
    # unconditional references (is the signal adding anything?)
    C_("REF_always_1430", (14, 30), "always"),
    C_("REF_always_1000", (10, 0), "always"),
    # selection-rule variants on the Gao core config
    C_("L1430_r1>0_beta", (14, 30), "r1>0", rule="beta"),
    C_("E1000_r1>0_beta", (10, 0), "r1>0", rule="beta"),
]


def neighbours(cfg):
    """Plateau set for a chosen config: lookback, liquidity, rule, threshold, entry time."""
    out = []
    for L in (10, 40):
        c = dict(cfg); c.update(L=L, name=cfg["name"] + f"|L{L}"); out.append(c)
    for nl in (30, 100):
        c = dict(cfg); c.update(nliq=nl, name=cfg["name"] + f"|liq{nl}"); out.append(c)
    return out


if __name__ == "__main__":
    t0 = time.time()
    z, days = load_cache()
    f = nifty_features(z, days)
    print(f"loaded {len(z['syms'])} symbols x {len(days)} days in {time.time() - t0:.0f}s")
    rank_cache = {}
    res, trades = [], {}
    for cfg in GRID:
        r, tn, tg = run(z, days, f, cfg, rank_cache)
        res.append(r); trades[cfg["name"]] = tn
        print(f"{cfg['name']:<30} IS n={r['IS_trades']:>3} win={r['IS_win']} pf={r['IS_pf']} "
              f"net={r['IS_net']:>8} gross={r['IS_gross']:>8} avgbp={r.get('IS_avg_ret_bp')}", flush=True)
    df = pd.DataFrame(res)
    df.to_csv(os.path.join(HERE, "grid_is_oos.csv"), index=False)

    # ---- choose on IS only (exclude unconditional references), require >= 40 IS trades
    cand = df[(~df.name.str.startswith("REF")) & (df.IS_trades >= 40)]
    best = cand.sort_values("IS_net", ascending=False).iloc[0]
    print("\nCHOSEN on IS:", best["name"])
    bcfg = [c for c in GRID if c["name"] == best["name"]][0]
    nb = []
    for c in neighbours(bcfg):
        r, _, _ = run(z, days, f, c, rank_cache)
        nb.append(r)
    nbdf = pd.DataFrame(nb)
    nbdf.to_csv(os.path.join(HERE, "neighbours.csv"), index=False)
    cols = ["name", "IS_trades", "IS_win", "IS_pf", "IS_net", "IS_gross", "IS_avg",
            "OOS_trades", "OOS_win", "OOS_pf", "OOS_net", "OOS_gross", "OOS_avg"]
    pd.set_option("display.width", 250)
    print("\nFULL GRID (IS used for choice; OOS shown for transparency):")
    print(df[cols + ["IS_maxdd", "OOS_maxdd", "IS_avg_ret_bp", "OOS_avg_ret_bp"]].to_string(index=False))
    print("\nNEIGHBOURS of chosen:")
    print(nbdf[cols].to_string(index=False))

    tb = trades[best["name"]].copy()
    tb.to_csv(os.path.join(HERE, "chosen_trades.csv"), index=False)
    tb["month"] = pd.to_datetime(tb["date"]).dt.strftime("%Y-%m")
    monthly = tb.groupby("month")["net"].sum().round(0)
    print("\nMONTHLY net (chosen):"); print(monthly.to_string())
    top3 = {}
    for half, rng in (("IS", IS_RANGE), ("OOS", OOS_RANGE)):
        s = split(tb, rng)
        top3[half] = round(float(s.net.sum() - s.net.nlargest(3).sum()), 0) if len(s) else 0.0
    print("net ex top-3 trades:", top3)
    print("symbols picked (chosen):", tb.sym.value_counts().head(12).to_dict())
    summary = dict(chosen=best.to_dict(), monthly=monthly.to_dict(), ex_top3=top3,
                   neighbours=nbdf[cols].to_dict("records"), configs_tried=len(GRID) + len(nb))
    with open(os.path.join(HERE, "summary.json"), "w") as fh:
        json.dump(summary, fh, indent=1, default=str)
    print(f"\nconfigs tried: {len(GRID) + len(nb)}   runtime {time.time() - t0:.0f}s")
