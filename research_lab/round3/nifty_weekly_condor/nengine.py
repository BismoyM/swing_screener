"""
nengine.py -- NIFTY weekly VRP-gated iron condor engine (round3/nifty_weekly_condor).

ai_assisted: true

Implements exactly the rules frozen in prereg.json (see that file for the wording):
  entry E5/E3/EF, gates G0/GL/T0/T1/T2/R2/X2/X3/X4/P50, structure short k SD / wing +w SD,
  exits X1 (2x credit stop) / X0 (hold) / XP (50% profit-take + 2x stop) / XS (spot through a short strike),
  optional pre-announced event skip, Rs20k risk budget with integer lots, FSP cash settlement,
  costs.py dated charges with correct order counts + exercise STT, 1% (or 2%) slippage per fill,
  optional one-day delay (lag=1).
"""
import math
import os
import sys
from datetime import date

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SS = os.path.abspath(os.path.join(HERE, "..", "..", ".."))       # swing_screener/
if SS not in sys.path:
    sys.path.insert(0, SS)
from gamma_lab.costs import rates_for, BROKERAGE_PER_ORDER, GST_PCT   # noqa: E402

import ncore  # noqa: E402

RISK_RS = 20_000.0
VOL_MIN = 100.0          # lots traded on the entry day for every leg
STEP_TOL_PTS = 75.0      # 1.5 x the 50-pt strike step
EXPOSURE_PCT = 0.02
IS_EXP = ("2021-01-14", "2023-12-28")
OOS_EXP = ("2024-01-04", "2026-09-15")
STT_HIKE_DATE = "2026-04-01"

BASE = dict(entry="E5", gate="G0", short_sd=1.0, wing_sd=0.5, exit="X1", events=False,
            slip=1.0, lag=0, risk=RISK_RS)


def cfg_name(c):
    s = f"{c['entry']}|{c['gate']}|k{c['short_sd']}|w{c['wing_sd']}|{c['exit']}"
    if c.get("events"):
        s += "|ev"
    if c.get("slip", 1.0) != 1.0:
        s += f"|slip{c['slip']}"
    if c.get("lag", 0):
        s += f"|lag{c['lag']}"
    return s


# --------------------------------------------------------------------------- charges

def stt_sell_rate(d):
    return 0.0015 if d >= STT_HIKE_DATE else rates_for(d)["stt_sell"]


def exercise_stt_rate(d):
    return 0.0015 if d >= STT_HIKE_DATE else 0.00125


def _order_charges(px, units, d, side):
    """Statutory charges + brokerage of ONE executed order (side 'BUY'/'SELL')."""
    r = rates_for(d)
    v = px * units
    stt = stt_sell_rate(d) * v if side == "SELL" else 0.0
    stamp = r["stamp_buy"] * v if side == "BUY" else 0.0
    exch = r["exch"] * v
    sebi = r["sebi"] * v
    brk = BROKERAGE_PER_ORDER
    return stt + stamp + exch + sebi + brk + GST_PCT * (brk + exch + sebi)


def leg_charges(entry_fill, exit_fill, units, d_in, d_out, short, at_expiry, intrinsic):
    total = _order_charges(entry_fill, units, d_in, "SELL" if short else "BUY")
    if at_expiry:
        if (not short) and intrinsic > 0:                       # long leg exercised ITM
            total += exercise_stt_rate(d_out) * intrinsic * units
    else:
        total += _order_charges(exit_fill, units, d_out, "BUY" if short else "SELL")
    return total


def slip_fill(px, slip, side):
    s = slip / 100.0
    return px * (1.0 + s) if side == "BUY" else max(px * (1.0 - s), 0.0)


# --------------------------------------------------------------------------- engine

class Engine:
    def __init__(self, book=None):
        self.b = book or ncore.Book()
        b = self.b
        self.cycles = [(b.expiries[i - 1], b.expiries[i]) for i in range(1, len(b.expiries))]
        self.dset = set(b.dates)
        self.events = ncore.EVENTS

    # ---------------------------------------------------------------- features
    def feats(self, d, e):
        b = self.b
        a = b.atm.get((d, e))
        if a is None:
            return None
        ivc, ivt, S, katm = a[0], a[1], a[2], a[3]
        rv20, rv10 = b.rv[20].get(d), b.rv[10].get(d)
        vx, vp = b.vix.get(d), b.vixpct.get(d)
        f = dict(ivc=ivc, ivt=ivt, S=S, katm=katm, rv20=rv20, rv10=rv10, vix=vx, vixpct=vp,
                 ns=b.sessions(d, e), days=(date.fromisoformat(e) - date.fromisoformat(d)).days)
        nan = float("nan")
        f["vc20"] = (ivc - rv20) * 100 if rv20 is not None else nan
        f["vt20"] = (ivt - rv20) * 100 if (rv20 is not None and np.isfinite(ivt)) else nan
        f["vt10"] = (ivt - rv10) * 100 if (rv10 is not None and np.isfinite(ivt)) else nan
        f["vx20"] = (vx - rv20) * 100 if (vx is not None and rv20 is not None) else nan
        return f

    @staticmethod
    def gate_pass(g, f):
        if g == "G0":
            return True
        v = {"GL": ("vc20", 5.0), "T0": ("vt20", 0.0), "T1": ("vt20", 1.0), "T2": ("vt20", 2.0),
             "R2": ("vt10", 2.0), "X2": ("vx20", 2.0), "X3": ("vx20", 3.0), "X4": ("vx20", 4.0)}
        if g in v:
            key, thr = v[g]
            x = f.get(key)
            return x is not None and np.isfinite(x) and x >= thr
        if g == "P50":
            x = f.get("vixpct")
            return x is not None and np.isfinite(x) and x >= 0.5
        raise ValueError(g)

    def event_in(self, d, e):
        return any(d < x <= e for x in self.events)

    # ---------------------------------------------------------------- structure
    def _liquid(self, d, e, o):
        K, P, C, V, OI, L = self.b.leg_arrays(d, e, o)
        m = (V >= VOL_MIN) & (OI > 0) & (P > 0)
        return K[m], P[m], V[m], L[m]

    def build(self, d, e, cfg, f):
        """Legs chosen and priced on day d. Returns (dict, None) or (None, reason)."""
        S, ivc = f["S"], f["ivc"]
        sd = S * ivc * math.sqrt(f["days"] / 365.0)
        kc, pc, vc, lc = self._liquid(d, e, 0)
        kp, pp, vp, lp = self._liquid(d, e, 1)
        if len(kc) < 3 or len(kp) < 3:
            return None, "few liquid strikes"
        tol = max(STEP_TOL_PTS, 0.1 * sd)
        k, w = cfg["short_sd"], cfg["wing_sd"]

        def pick(ks, target, cond):
            m = cond(ks)
            if not m.any():
                return None
            cand = ks[m]
            return float(cand[np.argmin(np.abs(cand - target))])

        kcs = pick(kc, S + k * sd, lambda x: x > S)
        kps = pick(kp, S - k * sd, lambda x: x < S)
        if kcs is None or kps is None:
            return None, "no OTM short"
        kcw = pick(kc, kcs + w * sd, lambda x: x > kcs)
        kpw = pick(kp, kps - w * sd, lambda x: x < kps)
        if kcw is None or kpw is None:
            return None, "no wing"
        for kk, t in ((kcs, S + k * sd), (kps, S - k * sd), (kcw, kcs + w * sd), (kpw, kps - w * sd)):
            if abs(kk - t) > tol:
                return None, "strike far from target"

        def px(ks, ps, kk):
            return float(ps[int(np.searchsorted(ks, kk))])

        def vol(ks, vs, kk):
            return float(vs[int(np.searchsorted(ks, kk))])

        lot = float(lc[int(np.searchsorted(kc, kcs))])
        slip = cfg.get("slip", 1.0)
        capped = False
        while True:
            legs = [dict(k=kcs, o=0, short=True, px=px(kc, pc, kcs), vol=vol(kc, vc, kcs)),
                    dict(k=kps, o=1, short=True, px=px(kp, pp, kps), vol=vol(kp, vp, kps)),
                    dict(k=kcw, o=0, short=False, px=px(kc, pc, kcw), vol=vol(kc, vc, kcw)),
                    dict(k=kpw, o=1, short=False, px=px(kp, pp, kpw), vol=vol(kp, vp, kpw))]
            if not (legs[0]["px"] > legs[2]["px"] > 0 and legs[1]["px"] > legs[3]["px"] > 0):
                return None, "wing not cheaper than short (bad print)"
            for L_ in legs:
                L_["fill"] = slip_fill(L_["px"], slip, "SELL" if L_["short"] else "BUY")
            credit = sum(L_["fill"] if L_["short"] else -L_["fill"] for L_ in legs)
            cw, pw = kcw - kcs, kps - kpw
            width = max(cw, pw)
            if credit <= 0 or width <= credit:
                return None, "credit <= 0 or >= width"
            ml_unit = width - credit
            lots = int(math.floor(cfg.get("risk", RISK_RS) / (ml_unit * lot)))
            if lots >= 1:
                break
            # move the wider wing(s) one liquid strike inward
            capped = True
            moved = False
            if cw >= pw:
                inner = kc[(kc > kcs) & (kc < kcw)]
                if len(inner):
                    kcw = float(inner.max()); moved = True
            if pw >= cw:
                inner = kp[(kp < kps) & (kp > kpw)]
                if len(inner):
                    kpw = float(inner.min()); moved = True
            if not moved:
                return None, "one lot exceeds risk budget"
        units = lots * lot
        return dict(legs=legs, credit=credit, width=width, cw=cw, pw=pw, ml_unit=ml_unit, lots=lots,
                    lot=lot, units=units, sd=sd, S=S, capped=capped,
                    kcs=kcs, kps=kps, kcw=kcw, kpw=kpw,
                    minvol=min(L_["vol"] for L_ in legs)), None

    # ---------------------------------------------------------------- entry day
    def entry_candidates(self, prev, e, cfg):
        """Ordered candidate signal days in the cycle for the entry rule."""
        b = self.b
        days = [d for d in b.dates if prev <= d < e]
        if not days:
            return []
        if cfg["entry"] == "E5":
            return days[:1]
        if cfg["entry"] == "E3":
            return [d for d in days if b.sessions(d, e) == 3][:1]
        if cfg["entry"] == "EF":
            return [d for d in days if 2 <= (b.sessions(d, e) or 0) <= 5]
        raise ValueError(cfg["entry"])

    # ---------------------------------------------------------------- simulate
    def run(self, cfg, exp_from, exp_to, log_skips=False):
        b = self.b
        trades, skips = [], []
        lag = cfg.get("lag", 0)
        slip = cfg.get("slip", 1.0)
        for prev, e in self.cycles:
            if not (exp_from <= e <= exp_to):
                continue
            signal = None
            sig_f = None
            no_iv = 0
            cands = self.entry_candidates(prev, e, cfg)
            for d in cands:
                f = self.feats(d, e)
                if f is None:
                    no_iv += 1
                    continue
                if self.gate_pass(cfg["gate"], f):
                    signal, sig_f = d, f
                    break
            if signal is None:
                skips.append((e, "no ATM IV" if (cands and no_iv == len(cands)) else
                              ("no entry day" if not cands else "gate")))
                continue
            d_in = signal
            f_in = sig_f
            if lag:
                i = b.didx[signal]
                if i + 1 >= len(b.dates) or b.dates[i + 1] >= e:
                    skips.append((e, "lag: no session before expiry"))
                    continue
                d_in = b.dates[i + 1]
                f_in = self.feats(d_in, e)
                if f_in is None:
                    skips.append((e, "lag: no ATM IV on fill day"))
                    continue
            if cfg.get("events") and self.event_in(d_in, e):
                # a pre-announced event falls in (entry date, expiry] -> no trade this cycle
                skips.append((e, "event"))
                continue
            pos, why = self.build(d_in, e, cfg, f_in)
            if pos is None:
                skips.append((e, why))
                continue
            trades.append(self._manage(cfg, prev, e, signal, d_in, sig_f, f_in, pos, slip))
        t = pd.DataFrame(trades)
        if log_skips:
            return t, pd.DataFrame(skips, columns=["expiry", "reason"])
        return t

    def _manage(self, cfg, prev, e, signal, d_in, sig_f, f_in, pos, slip):
        b = self.b
        legs = pos["legs"]
        credit = pos["credit"]
        ex = cfg["exit"]
        exit_d, reason, marks = e, "expiry", None
        for d in b.dates[b.didx[d_in] + 1:]:
            if d >= e:
                break
            cur = []
            ok = True
            for L_ in legs:
                r = b.row(d, e, L_["k"], L_["o"])
                if r is None:
                    ok = False
                    break
                cur.append(r[0])
            if not ok:
                continue
            ctc = sum(c if L_["short"] else -c for c, L_ in zip(cur, legs))
            hit = None
            if ex in ("X1", "XP") and ctc - credit >= 2.0 * credit:
                hit = "stop"
            elif ex == "XP" and ctc <= 0.5 * credit:
                hit = "target"
            elif ex == "XS":
                s = b.spot.get(d)
                if s is not None and (s >= pos["kcs"] or s <= pos["kps"]):
                    hit = "spot_stop"
            if hit:
                exit_d, reason, marks = d, hit, cur
                break
        units = pos["units"]
        gross = charges = 0.0
        fsp = b.fsp.get(e) if reason == "expiry" else None
        for i, L_ in enumerate(legs):
            if reason == "expiry":
                intr = max(fsp - L_["k"], 0.0) if L_["o"] == 0 else max(L_["k"] - fsp, 0.0)
                xf = intr
                at_exp = True
            else:
                intr = 0.0
                xf = slip_fill(marks[i], slip, "BUY" if L_["short"] else "SELL")
                at_exp = False
            sign = -1.0 if L_["short"] else 1.0
            gross += sign * (xf - L_["fill"]) * units
            charges += leg_charges(L_["fill"], xf, units, d_in, exit_d, L_["short"], at_exp, intr)
        net = gross - charges
        ml_rs = pos["ml_unit"] * units
        margin = ml_rs + EXPOSURE_PCT * pos["S"] * units
        f = f_in
        return dict(
            expiry=e, cycle_start=prev, signal_date=signal, entry_date=d_in, exit_date=exit_d,
            reason=reason, ns=f["ns"], spot_entry=round(pos["S"], 1),
            spot_exit=round(fsp if fsp is not None else b.spot.get(exit_d, np.nan), 1),
            iv_cal=round(f["ivc"], 4), iv_td=round(f["ivt"], 4),
            rv20=round(f["rv20"], 4) if f["rv20"] is not None else np.nan,
            vix=round(f["vix"], 4) if f["vix"] is not None else np.nan,
            vc20=round(sig_f["vc20"], 2), vt20=round(sig_f["vt20"], 2), vt10=round(sig_f["vt10"], 2),
            vx20=round(sig_f["vx20"], 2),
            vixpct=round(sig_f["vixpct"], 3) if sig_f["vixpct"] is not None else np.nan,
            sd=round(pos["sd"], 1), kpw=pos["kpw"], kps=pos["kps"], kcs=pos["kcs"], kcw=pos["kcw"],
            px_kpw=legs[3]["px"], px_kps=legs[1]["px"], px_kcs=legs[0]["px"], px_kcw=legs[2]["px"],
            credit=round(credit, 2), width=pos["width"], lots=pos["lots"], lot_size=int(pos["lot"]),
            units=int(units), max_loss_rs=round(ml_rs, 0), margin_est_rs=round(margin, 0),
            wing_capped=pos["capped"], min_entry_vol_lots=pos["minvol"],
            gross=round(gross, 0), charges=round(charges, 0), net=round(net, 0),
            R=round(net / ml_rs, 3) if ml_rs else 0.0,
        )


# --------------------------------------------------------------------------- stats

def stats(t, years=None):
    out = dict(trades=0, win=0.0, pf=0.0, net=0.0, maxdd=0.0, worst_month=0.0, months_pos_pct=0.0,
               avgR=0.0)
    if years:
        for y in years:
            out[f"n{y}"] = 0
            out[f"net{y}"] = 0.0
    if t is None or len(t) == 0:
        return out
    t = t.sort_values(["exit_date", "entry_date"])
    w = t.loc[t.net > 0, "net"].sum()
    l = -t.loc[t.net < 0, "net"].sum()
    eq = t["net"].cumsum()
    dd = float((eq - np.maximum(eq.cummax(), 0.0)).min())
    m = t.groupby(t.exit_date.str[:7])["net"].sum()
    out.update(trades=int(len(t)), win=round(100.0 * (t.net > 0).mean(), 1),
               pf=round(w / l, 2) if l > 0 else float("inf"), net=float(t.net.sum()),
               maxdd=round(min(dd, 0.0), 0), worst_month=float(m.min()),
               months_pos_pct=round(100.0 * (m > 0).mean(), 1), avgR=round(float(t.R.mean()), 3))
    if years:
        yy = t.exit_date.str[:4]
        for y in years:
            sub = t[yy == y]
            out[f"n{y}"] = int(len(sub))
            out[f"net{y}"] = float(sub.net.sum())
            out[f"win{y}"] = round(100.0 * (sub.net > 0).mean(), 1) if len(sub) else 0.0
    return out
