"""
bmc_engine.py -- multi-entry, margin-capped engine for the monthly VRP iron condor.

ai_assisted: true

One run = one config over one date window [d_from, d_last]:
  * every trading day: (a) fill pending t+1 signals (sensitivity only), (b) manage open
    condors entered BEFORE today (expiry -> settle at FSP; otherwise stop check at the close
    on clean marks: loss >= stop_mult x credit -> exit at marks with adverse slippage),
    (c) entries (never on the last day of the window), (d) on the last day force-close
    whatever is still open at that day's marks ("split_end" / "data_end"), (e) record the
    daily mark-to-market equity.
  * entry windows are DTE ranges of the FRONT MONTHLY expiry; each window allows at most
    `per_window` entries per expiry (None = unlimited while flat: the live rule's behaviour);
    mode "single" = at most one open condor per index, "overlap" = several, margin permitting.
  * sizing (rupees): lots = max(1, round(budget / max_loss_per_lot)), then reduced until
    lots x max_loss_per_lot <= cap; 0 lots -> skip. Margin per condor = SPAN proxy (worst
    side's width x units, credit NOT netted) + exposure margin 2% of notional per short leg
    (exposure_legs = 2 -> both short legs; sensitivity 1). Total margin of open condors
    <= capital (lots reduced to fit; 0 -> skip, retried on later days of the window).
"""
import math
from collections import Counter

import numpy as np
import pandas as pd

import bmc_lib as L

CAPITAL = 200_000.0
WINDOWS = {"W1": (22, 35), "W2": (15, 21), "W3": (9, 14), "W4": (2, 8)}


def _window(n, wins):
    for w in wins:
        lo, hi = WINDOWS[w]
        if lo <= n <= hi:
            return w
    return None


def run(datas, cfg, d_from, d_last, slip, entry_lag=0, exposure_legs=2, sizing="budget",
        end_label="split_end", no_reentry_on_stop_day=False):
    # no_reentry_on_stop_day (post-hoc diagnostic, default off = the pre-registered behaviour):
    # the live engine checks stops at 15:25, after its 14:40-15:10 entry window, so it cannot
    # re-open an index on the day a stop closed it.
    syms = cfg["syms"]
    wins = cfg["windows"]
    per_window = cfg.get("per_window", 1)
    mode = cfg["mode"]
    gate = cfg["gate"]
    short_sd, wing_sd = cfg.get("short_sd", 1.0), cfg.get("wing_sd", 0.5)
    stop_mult = cfg.get("stop_mult", 2.0)
    budget, cap = cfg.get("budget", 20_000.0), cfg.get("cap", 25_000.0)
    min_vol, min_oi = cfg.get("min_vol", 50.0), cfg.get("min_oi_lots", 50.0)

    common = None
    for s in syms:
        common = set(datas[s].dates) if common is None else common & set(datas[s].dates)
    dates = sorted(d for d in common if d_from <= d <= d_last)
    last_day = dates[-1]
    open_pos, trades, pending = [], [], []
    used = Counter()
    skips = Counter()
    equity = {}
    realized = 0.0
    peak_margin, max_open = 0.0, 0
    stopped_today = set()

    def margin_used():
        return sum(p["margin"] for p in open_pos)

    def signal(D, d, e, n):
        S = float(D.spot[d])
        rv = D.rv.get(d, np.nan)
        if not np.isfinite(rv):
            skips["no_rv"] += 1
            return None
        a = D.atm(d, e)
        if a is None:
            skips["no_atm"] += 1
            return None
        iv, katm = a
        vrp = iv - rv
        if vrp < gate:
            skips["gate"] += 1
            return None
        sd = S * iv * math.sqrt(max(n, 1) / 365.0)
        legs, why = D.build(d, e, S, sd, short_sd, wing_sd, min_vol, min_oi)
        if legs is None:
            skips["build:" + why] += 1
            return None
        px, lot = [], None
        for k, o, side in legs:
            lg = D.leg(d, e, k, o)
            px.append(lg[0])
            lot = D.lot_for(e, lg[3])
        return dict(sym=D.sym, d=d, e=e, dte=n, S=S, iv=iv, rv=rv, vrp=vrp, sd=sd,
                    legs=legs, px=px, lot=lot)

    def open_from(sig, d, D):
        if d != sig["d"]:                         # t+1 fill: same strikes, next settle
            px = []
            for k, o, side in sig["legs"]:
                lg = D.leg(d, sig["e"], k, o)
                if lg is None or not lg[4]:
                    skips["fill_fail_t1"] += 1
                    return None
                px.append(lg[0])
        else:
            px = sig["px"]
        fills = [L.slip_fill(p, slip, "SELL" if side < 0 else "BUY")
                 for (k, o, side), p in zip(sig["legs"], px)]
        credit = sum((-side) * f for (k, o, side), f in zip(sig["legs"], fills))
        legs = sig["legs"]
        width = max(legs[2][0] - legs[0][0], legs[1][0] - legs[3][0])
        if credit <= 0 or credit >= width:
            skips["bad_credit"] += 1
            return None
        lot = sig["lot"]
        ml_lot = (width - credit) * lot
        if sizing == "paper":                     # vrp_paper.py: Rs15k, never skip
            lots = max(1, int(round(15_000.0 / ml_lot)))
        else:
            lots = max(1, int(round(budget / ml_lot)))
            while lots > 0 and lots * ml_lot > cap:
                lots -= 1
            if lots == 0:
                skips["one_lot_over_cap"] += 1
                return None
        S_now = float(D.spot[d])
        m_lot = width * lot + 0.02 * S_now * lot * exposure_legs
        free = CAPITAL - margin_used()
        if lots * m_lot > free:
            lots = int(free // m_lot)
            if lots <= 0:
                skips["margin_cap"] += 1
                return None
        units = int(round(lots * lot))
        ent_chg = sum(L.order_charges(f, units, d, "SELL" if side < 0 else "BUY")
                      for (k, o, side), f in zip(legs, fills))
        return dict(sym=sig["sym"], D=D, signal_date=sig["d"], entry_date=d, e=sig["e"],
                    dte=L.dte(d, sig["e"]), win=sig.get("win"), S=S_now, iv=sig["iv"],
                    rv=sig["rv"], vrp=sig["vrp"], legs=legs, raw=list(px), fills=fills,
                    last=list(px), credit=credit, width=width, lot=lot, lots=lots,
                    units=units, ml=(width - credit) * units, margin=lots * m_lot,
                    ent_chg=ent_chg, missing=0, checks=0)

    def close(pos, d, prices, reason, settle=False, ST=None, st_src=""):
        nonlocal realized
        u = pos["units"]
        gross, chg = 0.0, pos["ent_chg"]
        for (k, o, side), ef, xp in zip(pos["legs"], pos["fills"], prices):
            if settle:
                xf = xp
                chg += L.exercise_charges(xp, u, d, side > 0)
            else:
                xf = L.slip_fill(xp, slip, "BUY" if side < 0 else "SELL")
                chg += L.order_charges(xf, u, d, "BUY" if side < 0 else "SELL")
            gross += side * (xf - ef) * u
        net = gross - chg
        realized += net
        lg = ";".join(f"{'S' if s < 0 else 'L'}{'C' if o == 0 else 'P'}{k:g}@{p:.2f}"
                      for (k, o, s), p in zip(pos["legs"], pos["raw"]))
        trades.append(dict(
            symbol=pos["sym"], signal_date=pos["signal_date"], entry_date=pos["entry_date"],
            exit_date=d, expiry=pos["e"], window=pos["win"], dte_entry=pos["dte"],
            reason=reason, lots=pos["lots"], lot_size=pos["lot"], units=u,
            spot_entry=round(pos["S"], 2), spot_exit=round(ST, 2) if ST is not None else np.nan,
            settle_src=st_src, iv=round(pos["iv"], 4), rv=round(pos["rv"], 4),
            vrp=round(pos["vrp"], 4), legs=lg, width=pos["width"],
            credit=round(pos["credit"], 2), max_loss=round(pos["ml"], 0),
            margin=round(pos["margin"], 0), gross=round(gross, 0), charges=round(chg, 0),
            net=round(net, 0), net_raw=net, missing_marks=pos["missing"],
            stop_checks=pos["checks"]))
        open_pos.remove(pos)

    def manage(pos, d):
        D, e = pos["D"], pos["e"]
        if d >= e:
            ST, src = D.settlement(e, d)
            close(pos, d, [max(ST - k, 0.0) if o == 0 else max(k - ST, 0.0)
                           for k, o, s in pos["legs"]], "expiry", settle=True, ST=ST, st_src=src)
            return
        cur = [D.mark(d, e, k, o) for k, o, s in pos["legs"]]
        for j, v in enumerate(cur):
            if v is not None:
                pos["last"][j] = v
        if any(v is None for v in cur):
            pos["missing"] += 1
            return
        pos["checks"] += 1
        cost = sum((-s) * v for (k, o, s), v in zip(pos["legs"], cur))
        if cost - pos["credit"] >= stop_mult * pos["credit"]:
            stopped_today.add(pos["sym"])
            close(pos, d, cur, "stop", ST=float(D.spot[d]))

    for d in dates:
        # (a) t+1 fills
        if pending:
            for sig in pending:
                D = datas[sig["sym"]]
                if d >= sig["e"]:
                    continue
                pos = open_from(sig, d, D)
                if pos is not None:
                    pos["win"] = sig["win"]
                    open_pos.append(pos)
                    used[(sig["sym"], sig["e"], sig["win"])] += 1
            pending = []
        # (b) manage
        stopped_today.clear()
        for pos in list(open_pos):
            if pos["entry_date"] < d:
                manage(pos, d)
        # (c) entries
        if d < last_day:
            for s in syms:
                D = datas[s]
                e = D.front.get(d)
                if e is None:
                    continue
                n = L.dte(d, e)
                w = _window(n, wins)
                if w is None:
                    continue
                key = (s, e, w)
                if per_window is not None and used[key] >= per_window:
                    continue
                if mode == "single" and any(p["sym"] == s for p in open_pos):
                    continue
                if no_reentry_on_stop_day and s in stopped_today:
                    continue
                sig = signal(D, d, e, n)
                if sig is None:
                    continue
                sig["win"] = w
                if entry_lag:
                    pending.append(sig)
                    continue
                pos = open_from(sig, d, D)
                if pos is not None:
                    pos["win"] = w
                    open_pos.append(pos)
                    used[key] += 1
        # (d) force-close on the last day
        if d == last_day:
            for pos in list(open_pos):
                D = pos["D"]
                cur = [D.mark(d, pos["e"], k, o) for k, o, s in pos["legs"]]
                prices = [v if v is not None else pos["last"][j] for j, v in enumerate(cur)]
                close(pos, d, prices, end_label, ST=float(D.spot[d]))
        # (e) equity
        peak_margin = max(peak_margin, margin_used())
        max_open = max(max_open, len(open_pos))
        # open condors at today's marks (manage() refreshed pos["last"]; a condor opened
        # today is carried at its entry prices, i.e. minus slippage and entry charges)
        unreal = sum(sum(s * (pos["last"][j] - pos["fills"][j]) * pos["units"]
                         for j, (k, o, s) in enumerate(pos["legs"])) - pos["ent_chg"]
                     for pos in open_pos)
        equity[d] = realized + unreal

    tr = pd.DataFrame(trades)
    eq = pd.Series(equity, dtype=float)
    return tr, eq, dict(skips=dict(skips), peak_margin=peak_margin, max_open=max_open)


# --------------------------------------------------------------------------- stats

def stats(tr, eq, d_from, d_last):
    out = dict(trades=0, win=0.0, pf=0.0, net=0.0, return_pct=0.0, max_dd=0.0,
               worst_month=0.0, months_pos_pct=0.0, months_pos_all_pct=0.0, worst_trade=0.0,
               avg_trade=0.0, stops=0, years={})
    if eq is not None and len(eq):
        out["max_dd"] = round(float((eq - np.maximum.accumulate(np.maximum(eq.values, 0.0))).min()), 0)
    if tr is None or tr.empty:
        return out
    w = tr.loc[tr["net"] > 0, "net"].sum()
    l_ = -tr.loc[tr["net"] < 0, "net"].sum()
    m = tr.groupby(tr["exit_date"].str[:7])["net"].sum()
    all_months = pd.period_range(d_from[:7], d_last[:7], freq="M").astype(str)
    out.update(trades=int(len(tr)), win=round(100.0 * float((tr["net"] > 0).mean()), 1),
               pf=round(float(w / l_), 2) if l_ > 0 else float("inf"),
               net=float(tr["net"].sum()),
               return_pct=round(100.0 * float(tr["net"].sum()) / CAPITAL, 1),
               worst_month=float(m.min()),
               months_pos_pct=round(100.0 * float((m > 0).mean()), 1),
               months_pos_all_pct=round(100.0 * float((m > 0).sum()) / len(all_months), 1),
               worst_trade=float(tr["net"].min()), avg_trade=round(float(tr["net"].mean()), 0),
               stops=int((tr["reason"] == "stop").sum()))
    yrs = {}
    for y, g in tr.groupby(tr["exit_date"].str[:4]):
        yrs[y] = dict(trades=int(len(g)), win=round(100.0 * float((g["net"] > 0).mean()), 1),
                      net=float(g["net"].sum()))
    out["years"] = yrs
    return out
