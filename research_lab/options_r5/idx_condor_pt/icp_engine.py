"""
icp_engine.py -- engine for the round-5 index MONTHLY iron-condor book with profit-taking.

ai_assisted: true

One run = one config over one date window [d_from, d_last]. Every trading day, in this order:
  (a) t+1 fills (sensitivity only);
  (b) manage open condors entered BEFORE today: on/after expiry -> cash-settle at FSP (no orders,
      exercise STT on in-the-money long legs); otherwise, if all four legs have clean marks
      (bmc_lib no-arb + put-call-parity screens), check at the CLOSE:
        profit-take : credit - cost_to_close >= pt x credit      -> exit "pt"
        stop        : cost_to_close - credit >= stop x credit     -> exit "stop"
      exits fill at that day's settle with adverse slippage per leg; no clean mark -> no check that
      day (the next clean day decides). Never on the entry day, never on expiry day;
  (c) entries (never on the last day of the window), indices in a FIXED priority order
      NIFTY > BANKNIFTY > FINNIFTY > MIDCPNIFTY, at most one open condor per index;
  (d) last day: force-close what is open at that day's marks (last clean marks if missing);
  (e) daily mark-to-market equity (open condors at last clean marks, net of entry charges).

Modes
  compat : bmc_engine.run semantics (round 3): calendar-DTE windows, bmc_lib ATM IV (calendar clock,
           panel spot), panel RV, budget sizing 20k/25k, margin <= Rs2L with 2% exposure per short leg,
           re-entry while flat (also on a stop day), date loop = days with data for every index.
  r5     : trading-session windows; Black-76 ATM IV on sessions/252; gap-aware RV20; skew-aware put
           short; profit-take; re-entry only after a profit-take (policy 'after_pt', from the next
           session) or one entry per index per monthly cycle (policy 'once'); after a stop no new entry
           on that index in that cycle; sizing lots = floor(Rs15,000 / max loss per lot), skip if one lot
           exceeds; margin per condor = worst-side width x units + 2% of notional per short leg, + 2% per
           short leg on its expiry day for expiries from 2024-11-20; the PROJECTED PEAK of all open
           condors (sum of base margins + the largest same-expiry-day add-on) must stay <= Rs1,80,000
           (lots reduced to fit; 0 -> skip, retried on later days of the window). Date loop = trading
           calendar; an index without data (or without a spot close) on a day is "dark" that day.
"""
import math
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

import icp_lib as IL

CAPITAL = 200_000.0
EXPIRY_ELM_FROM = "2024-11-20"


def _in_window(n, windows):
    for lab, lo, hi in windows:
        if lo <= n <= hi:
            return lab
    return None


def attempt(D, d, e, n, cfg, slip):
    """Signal + structure for (index D, day d, monthly e, n = sessions (r5) or calendar DTE (compat)).
    Returns (sig or None, reason). No P&L."""
    mode = cfg.get("mode", "r5")
    S = float(D.spot[d])
    if mode == "compat":
        rv = D.rv.get(d, np.nan)
        if not np.isfinite(rv):
            return None, "no_rv"
        a = D.atm(d, e)
        if a is None:
            return None, "no_atm"
        iv, katm = a
        fwd = np.nan
        vrp = iv - rv
        if vrp < cfg["gate"]:
            return None, "gate"
        sd = S * iv * math.sqrt(max(n, 1) / 365.0)
        legs, why = D.build(d, e, S, sd, cfg.get("short_sd", 1.0), cfg.get("wing_sd", 0.5),
                            cfg.get("min_vol", 50.0), cfg.get("min_oi_lots", 50.0))
        if legs is None:
            return None, "build:" + why
        px, lot = [], None
        for k, o, side in legs:
            lg = D.leg(d, e, k, o)
            px.append(lg[0])
            lot = D.lot_for(e, lg[3])
    else:
        rv = D.rv_td.get(d, np.nan)
        if not np.isfinite(rv):
            return None, "no_rv"
        a = D.atm_td(d, e, n)
        if a is None:
            return None, "no_atm"
        iv, katm, fwd = a
        vrp = iv - rv
        if vrp < cfg["gate"]:
            return None, "gate"
        sd = S * iv * math.sqrt(n / IL.TD)
        args = (cfg.get("short_sd", 1.0), cfg.get("wing_sd", 0.5))
        legs, why = D.build2(d, e, S, sd, *args, cfg.get("min_vol", 50.0), cfg.get("min_oi_lots", 50.0),
                             put_extra=cfg.get("put_extra", 0.0))
        if legs is None:
            # classify the drop: 'liquidity' = only the vol>=50 / OI>=50-lot floor blocks it;
            # 'screens' = the clean-price screens (no-arb, parity, vol>0) block it but the raw chain has
            # the strikes; otherwise a structural build failure (strikes absent / far from target)
            legs0, _ = D.build2(d, e, S, sd, *args, 0.0, 0.0, put_extra=cfg.get("put_extra", 0.0))
            if legs0 is not None:
                return None, "liquidity"
            legs1, _ = D.build2(d, e, S, sd, *args, cfg.get("min_vol", 50.0), cfg.get("min_oi_lots", 50.0),
                                put_extra=cfg.get("put_extra", 0.0), screens=False)
            return None, ("screens" if legs1 is not None else "build:" + why)
        px = [D.leg(d, e, k, o)[0] for k, o, side in legs]
        lot = D.lot_robust(d, e, legs)
        if lot is None or not np.isfinite(lot) or lot <= 0:
            return None, "no_lot"
    return dict(sym=D.sym, d=d, e=e, n=n, S=S, iv=iv, rv=rv, vrp=vrp, sd=sd, fwd=fwd, katm=katm,
                legs=legs, px=px, lot=lot), None


def structure(sig, cfg, slip):
    """Credit / width / max loss per lot / margin per lot of a signal at the given slippage (no P&L)."""
    pct, mabs = slip
    fills = [IL.slip(p, pct, mabs, "SELL" if side < 0 else "BUY") for (k, o, side), p in zip(sig["legs"], sig["px"])]
    credit = sum((-side) * f for (k, o, side), f in zip(sig["legs"], fills))
    legs = sig["legs"]
    width = max(legs[2][0] - legs[0][0], legs[1][0] - legs[3][0])
    lot = sig["lot"]
    expo = cfg.get("exposure_pct", 0.02)
    base_lot = width * lot + 2 * expo * sig["S"] * lot
    extra_lot = 2 * expo * sig["S"] * lot if (cfg.get("expiry_extra", True) and sig["e"] >= EXPIRY_ELM_FROM) else 0.0
    return dict(fills=fills, credit=credit, width=width, ml_lot=(width - credit) * lot,
                base_lot=base_lot, extra_lot=extra_lot)


def run(datas, cfg, d_from, d_last, sess=None, slip=(1.0, 0.05), end_label="split_end", entry_lag=0):
    mode = cfg.get("mode", "r5")
    syms = cfg["syms"]
    windows = cfg["windows"]
    policy = cfg.get("policy", "once")
    pt = cfg.get("pt")
    stop_mult = cfg.get("stop_mult", 2.0)
    sizing = cfg.get("sizing", "cap")
    budget, cap = cfg.get("budget", 20_000.0), cfg.get("cap", 15_000.0)
    margin_cap = cfg.get("margin_cap", 180_000.0)
    pct, mabs = slip

    if mode == "compat":
        common = None
        for s in syms:
            common = set(datas[s].dates) if common is None else common & set(datas[s].dates)
        dates = sorted(d for d in common if d_from <= d <= d_last)
    else:
        end = min(D.data_end for D in datas.values())
        dates = [d for d in sess.cal if d_from <= d <= d_last and d <= end]
    last_day = dates[-1]
    open_pos, trades, pending = [], [], []
    skips = defaultdict(Counter)
    attempts = Counter()
    equity, margin_ser = {}, {}
    realized = 0.0
    peak_margin, max_open = 0.0, 0
    cyc = defaultdict(lambda: dict(n=0, last_reason=None, last_exit=None))
    max_date_touched = [""]

    def reserved(extra_pos=None):
        if mode == "compat":
            return sum(p["margin"] for p in open_pos)
        base = sum(p["m_base"] for p in open_pos)
        xs = defaultdict(float)
        for p in open_pos:
            xs[p["e"]] += p["m_extra"]
        if extra_pos is not None:
            base += extra_pos[0]
            xs[extra_pos[2]] += extra_pos[1]
        return base + (max(xs.values()) if xs else 0.0)

    def open_from(sig, d, D):
        if d != sig["d"]:                                  # t+1 fill: same strikes, next settle
            px = []
            for k, o, side in sig["legs"]:
                lg = D.leg(d, sig["e"], k, o)
                if lg is None or not lg[4]:
                    skips[sig["sym"]]["fill_fail_t1"] += 1
                    return None
                px.append(lg[0])
            sig = dict(sig, px=px)
        st = structure(sig, cfg, slip)
        credit, width, ml_lot = st["credit"], st["width"], st["ml_lot"]
        if credit <= 0 or credit >= width:
            skips[sig["sym"]]["bad_credit"] += 1
            return None
        lot = sig["lot"]
        if sizing == "budget":                             # round 3
            lots = max(1, int(round(budget / ml_lot)))
            while lots > 0 and lots * ml_lot > cfg.get("budget_cap", 25_000.0):
                lots -= 1
        else:                                              # round 5: max loss <= cap
            lots = int(math.floor(cap / ml_lot + 1e-9))
        if lots <= 0:
            skips[sig["sym"]]["one_lot_over_cap"] += 1
            return None
        S_now = float(D.spot[d])
        if mode == "compat":
            m_lot = width * lot + 0.02 * S_now * lot * 2
            free = margin_cap - reserved()
            if lots * m_lot > free:
                lots = int(free // m_lot)
            m_base, m_extra = lots * m_lot, 0.0
        else:
            st = structure(dict(sig, S=S_now), cfg, slip)
            while lots > 0 and reserved((lots * st["base_lot"], lots * st["extra_lot"], sig["e"])) > margin_cap + 1e-6:
                lots -= 1
            m_base, m_extra = lots * st["base_lot"], lots * st["extra_lot"]
        if lots <= 0:
            skips[sig["sym"]]["margin_cap"] += 1
            return None
        units = int(round(lots * lot))
        fills = st["fills"] if mode != "compat" else [IL.slip(p, pct, mabs, "SELL" if side < 0 else "BUY")
                                                      for (k, o, side), p in zip(sig["legs"], sig["px"])]
        ent_chg = sum(IL.order_charges(f, units, d, "SELL" if side < 0 else "BUY")
                      for (k, o, side), f in zip(sig["legs"], fills))
        n_now = sess.count(d, sig["e"]) if mode != "compat" else IL.dte(d, sig["e"])
        return dict(sym=sig["sym"], D=D, signal_date=sig["d"], entry_date=d, e=sig["e"], n=n_now,
                    dte=IL.dte(d, sig["e"]), win=sig.get("win"), S=S_now, iv=sig["iv"], rv=sig["rv"],
                    vrp=sig["vrp"], legs=sig["legs"], raw=list(sig["px"]), fills=fills, last=list(sig["px"]),
                    credit=credit, width=width, lot=lot, lots=lots, units=units, ml=(width - credit) * units,
                    m_base=m_base, m_extra=m_extra, margin=m_base + m_extra, ent_chg=ent_chg, missing=0,
                    checks=0, entry_no=cyc[(sig["sym"], sig["e"])]["n"] + 1)

    def close(pos, d, prices, reason, settle=False, ST=None, st_src=""):
        nonlocal realized
        u = pos["units"]
        gross, chg = 0.0, pos["ent_chg"]
        exit_cost = 0.0
        for (k, o, side), ef, xp in zip(pos["legs"], pos["fills"], prices):
            if settle:
                xf = xp
                chg += IL.exercise_charges(xp, u, d, side > 0)
            else:
                xf = IL.slip(xp, pct, mabs, "BUY" if side < 0 else "SELL")
                chg += IL.order_charges(xf, u, d, "BUY" if side < 0 else "SELL")
            gross += side * (xf - ef) * u
            exit_cost += (-side) * xf
        net = gross - chg
        realized += net
        lg = ";".join(f"{'S' if s < 0 else 'L'}{'C' if o == 0 else 'P'}{k:g}@{p:.2f}"
                      for (k, o, s), p in zip(pos["legs"], pos["raw"]))
        trades.append(dict(
            symbol=pos["sym"], signal_date=pos["signal_date"], entry_date=pos["entry_date"], exit_date=d,
            expiry=pos["e"], window=pos["win"], entry_no=pos["entry_no"], sess_entry=pos["n"],
            dte_entry=pos["dte"], reason=reason, lots=pos["lots"], lot_size=pos["lot"], units=u,
            spot_entry=round(pos["S"], 2), spot_exit=round(ST, 2) if ST is not None else np.nan,
            settle_src=st_src, iv=round(pos["iv"], 4), rv=round(pos["rv"], 4), vrp=round(pos["vrp"], 4),
            legs=lg, width=pos["width"], credit=round(pos["credit"], 2), exit_cost=round(exit_cost, 2),
            credit_rs=round(pos["credit"] * u, 0), exit_cost_rs=round(exit_cost * u, 0),
            max_loss=round(pos["ml"], 0), margin=round(pos["margin"], 0), margin_base=round(pos["m_base"], 0),
            gross=round(gross, 0), charges=round(chg, 0), net=round(net, 0), net_raw=net,
            missing_marks=pos["missing"], stop_checks=pos["checks"]))
        c = cyc[(pos["sym"], pos["e"])]
        c["last_reason"], c["last_exit"] = reason, d
        open_pos.remove(pos)

    def manage(pos, d):
        D, e = pos["D"], pos["e"]
        if d >= e:
            sv = D.settle_value(e, d) if hasattr(D, "settle_value") else D.settlement(e, d)
            if sv is None:
                pos["missing"] += 1
                return
            ST, src = sv
            close(pos, d, [max(ST - k, 0.0) if o == 0 else max(k - ST, 0.0) for k, o, s in pos["legs"]],
                  "expiry", settle=True, ST=ST, st_src=src)
            return
        if mode != "compat" and d not in D.dates_set:
            pos["missing"] += 1
            return
        max_date_touched[0] = max(max_date_touched[0], d)
        cur = [D.mark(d, e, k, o) for k, o, s in pos["legs"]]
        for j, v in enumerate(cur):
            if v is not None:
                pos["last"][j] = v
        if any(v is None for v in cur):
            pos["missing"] += 1
            return
        pos["checks"] += 1
        cost = sum((-s) * v for (k, o, s), v in zip(pos["legs"], cur))
        if pt is not None and pos["credit"] - cost >= pt * pos["credit"]:
            close(pos, d, cur, "pt", ST=float(D.spot[d]))
        elif cost - pos["credit"] >= stop_mult * pos["credit"]:
            close(pos, d, cur, "stop", ST=float(D.spot[d]))

    def may_enter(s, e, d):
        if any(p["sym"] == s for p in open_pos):
            return False
        c = cyc[(s, e)]
        if policy == "while_flat":
            return True
        if policy == "once":
            return c["n"] == 0
        if policy == "after_pt":
            return c["n"] == 0 or (c["last_reason"] == "pt" and c["last_exit"] < d)
        raise ValueError(policy)

    for d in dates:
        # (a) t+1 fills
        if pending:
            for sig in pending:
                D = datas[sig["sym"]]
                if d >= sig["e"] or (mode != "compat" and d not in D.dates_set):
                    skips[sig["sym"]]["fill_fail_t1"] += 1
                    continue
                if not may_enter(sig["sym"], sig["e"], d):
                    continue
                pos = open_from(sig, d, D)
                if pos is not None:
                    open_pos.append(pos)
                    cyc[(sig["sym"], sig["e"])]["n"] += 1
            pending = []
        # (b) manage
        for pos in list(open_pos):
            if pos["entry_date"] < d:
                manage(pos, d)
        # (c) entries
        if d < last_day:
            for s in syms:
                D = datas[s]
                if mode != "compat" and d not in D.dates_set:
                    continue
                e = D.front.get(d)
                if e is None:
                    continue
                n = IL.dte(d, e) if cfg.get("win_unit", "sess") == "dte" else sess.count(d, e)
                w = _in_window(n, windows)
                if w is None:
                    continue
                if not may_enter(s, e, d):
                    continue
                attempts[s] += 1
                sig, why = attempt(D, d, e, n, cfg, slip)
                if sig is None:
                    skips[s][why] += 1
                    continue
                max_date_touched[0] = max(max_date_touched[0], d)
                sig["win"] = w
                if entry_lag:
                    pending.append(sig)
                    continue
                pos = open_from(sig, d, D)
                if pos is not None:
                    open_pos.append(pos)
                    cyc[(s, e)]["n"] += 1
        # (d) force-close on the last day
        if d == last_day:
            for pos in list(open_pos):
                D = pos["D"]
                ok = mode == "compat" or d in D.dates_set
                cur = [D.mark(d, pos["e"], k, o) if ok else None for k, o, s in pos["legs"]]
                prices = [v if v is not None else pos["last"][j] for j, v in enumerate(cur)]
                close(pos, d, prices, end_label, ST=float(D.spot.get(d, np.nan)))
        # (e) equity
        rm = reserved()
        margin_ser[d] = rm
        peak_margin = max(peak_margin, rm)
        max_open = max(max_open, len(open_pos))
        unreal = sum(sum(s * (pos["last"][j] - pos["fills"][j]) * pos["units"]
                         for j, (k, o, s) in enumerate(pos["legs"])) - pos["ent_chg"] for pos in open_pos)
        equity[d] = realized + unreal

    assert max_date_touched[0] <= d_last, "price data after the window end was touched"
    tr = pd.DataFrame(trades)
    eq = pd.Series(equity, dtype=float)
    meta = dict(skips={s: dict(c) for s, c in skips.items()}, attempts=dict(attempts),
                peak_margin=peak_margin, max_open=max_open, margin=pd.Series(margin_ser, dtype=float))
    return tr, eq, meta


# --------------------------------------------------------------------------- stats

def stats(tr, eq, p_from, p_to):
    """p_from/p_to: period bounds used for the per-year conversion ((p_to - p_from).days / 365.25)."""
    years = (pd.Timestamp(p_to) - pd.Timestamp(p_from)).days / 365.25
    out = dict(trades=0, win=0.0, pf=0.0, net=0.0, pct_per_year=0.0, trades_per_year=0.0, max_dd=0.0,
               worst_month=0.0, worst_month_closed=0.0, worst_month_mtm=0.0, worst_trade=0.0, avg_trade=0.0,
               avg_win=0.0, avg_loss=0.0, stops=0, pts=0, expiries=0, years={}, years_span=years,
               months_pos_closed=0, months_neg_closed=0)
    if eq is not None and len(eq):
        out["max_dd"] = round(float((eq - np.maximum.accumulate(np.maximum(eq.values, 0.0))).min()), 0)
        me = eq.groupby(eq.index.str[:7]).last()
        mchg = me.diff()
        mchg.iloc[0] = me.iloc[0]
        out["worst_month_mtm"] = float(mchg.min())
    if tr is None or tr.empty:
        out["worst_month"] = min(0.0, out["worst_month_mtm"])
        return out
    w = tr.loc[tr["net"] > 0, "net"].sum()
    l_ = -tr.loc[tr["net"] < 0, "net"].sum()
    m = tr.groupby(tr["exit_date"].str[:7])["net"].sum()
    out.update(trades=int(len(tr)), win=round(100.0 * float((tr["net"] > 0).mean()), 1),
               pf=round(float(w / l_), 2) if l_ > 0 else float("inf"), net=float(tr["net"].sum()),
               pct_per_year=round(100.0 * float(tr["net"].sum()) / CAPITAL / years, 2),
               trades_per_year=round(len(tr) / years, 1),
               worst_month_closed=float(m.min()), worst_trade=float(tr["net"].min()),
               avg_trade=round(float(tr["net"].mean()), 0),
               avg_win=round(float(tr.loc[tr["net"] > 0, "net"].mean()), 0) if (tr["net"] > 0).any() else 0.0,
               avg_loss=round(float(tr.loc[tr["net"] <= 0, "net"].mean()), 0) if (tr["net"] <= 0).any() else 0.0,
               stops=int((tr["reason"] == "stop").sum()), pts=int((tr["reason"] == "pt").sum()),
               expiries=int((tr["reason"] == "expiry").sum()),
               months_pos_closed=int((m > 0).sum()), months_neg_closed=int((m < 0).sum()))
    out["worst_month"] = min(out["worst_month_closed"], out["worst_month_mtm"])
    yrs = {}
    for y, g in tr.groupby(tr["exit_date"].str[:4]):
        yrs[y] = dict(trades=int(len(g)), wins=int((g["net"] > 0).sum()),
                      win=round(100.0 * float((g["net"] > 0).mean()), 1), net=float(g["net"].sum()))
    out["years"] = yrs
    return out
