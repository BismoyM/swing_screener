"""
its_engine.py -- margin-capped engine for trend-conditioned NIFTY / BANKNIFTY monthly credit
spreads (research_lab/options_r5/idx_trend_spreads).

ai_assisted: true

One run = one config over one date window [d_from, d_last] (both indices share the account):
  every trading day d
    (a) t+1 fills of yesterday's signals (sensitivity only)
    (b) manage positions entered BEFORE d:
          d >= expiry -> cash-settle both legs at FSP intrinsic (no exit order; exercise STT on
                         a long leg finishing in the money)
          else, only if BOTH legs have a clean mark (bmc_lib screens) that day:
            stop  : cost-to-close - credit >= stop x credit   -> exit at marks, adverse slippage
            profit: cost-to-close <= (1 - pt) x credit (pt set) -> exit at marks, adverse slippage
          a leg without a clean mark -> no check that day (next clean day decides)
    (c) entries (never on the last day of the window): for each index whose front-monthly
        expiry is inside the config's window (sessions to expiry), the side(s) wanted by the
        config (trend rule or control), if that index (control 'B': index x side) has no open
        position and did not exit one today, the gate passes (if set) and the pre-built spread
        exists; fill at day-d settle with adverse slippage.  Re-entry while flat is allowed on
        later days of the window.
        sizing: lots = floor(Rs15,000 / ((width - credit) x lot)); 0 -> skip.  Margin per lot =
        width x lot + 2% of notional (+2% for expiries from 2024-11-20, reserved for expiry day);
        total margin of open positions <= Rs1,80,000 (lots reduced; 0 -> skip).
    (d) last day of the window: close everything still open at that day's marks (last clean
        mark if missing), adverse slippage ('split_end' / 'data_end')
    (e) daily mark-to-market equity = realized + open positions at last clean marks - entry
        charges (a position opened today shows minus slippage and entry charges)
"""
import math
from collections import Counter
from datetime import date

import numpy as np
import pandas as pd

import its_lib as L

CAPITAL = 200_000.0
MARGIN_CAP = 180_000.0
MAX_LOSS_CAP = 15_000.0
WINDOWS = {"9-21": (9, 21), "4-8": (4, 8)}


def desired_sides(cfg, row, own=False):
    ctrl = cfg.get("ctrl")
    if ctrl == "P":
        return ["P"]
    if ctrl == "B":
        return ["P", "C"]
    st = (row["state_own"] if own else row["state"])[cfg["state"]]
    if st > 0:
        return ["P"]
    if st < 0 and cfg["side"] == "TS":
        return ["C"]
    return []


def run(mkt, table, cfg, d_from, d_last, slip=1.0, entry_lag=0, margin_mode="peak",
        end_label="split_end", bn_own_history=False, syms=None):
    syms = tuple(syms or mkt.syms)
    lo, hi = WINDOWS[cfg["win"]]
    k_sd = cfg["k"]
    pt = cfg.get("pt")
    gate = cfg.get("gate")
    stop_mult = cfg.get("stop", 2.0)
    ctrl = cfg.get("ctrl")

    dset = set()
    for s in syms:
        dset |= set(mkt.D[s].dates)
    dates = sorted(d for d in dset if d_from <= d <= d_last)
    last_day = dates[-1]
    open_pos, trades, pending = [], [], []
    skips = Counter()
    equity = {}
    realized = 0.0
    peak_margin, max_open = 0.0, 0
    exited_today = set()
    st = dict(realized=0.0)

    def slot_of(sym, side):
        return (sym, side) if ctrl == "B" else sym

    def margin_used():
        return sum(p["margin"] for p in open_pos)

    def open_position(sig, d, px):
        legs, row = sig["cand"]["legs"], sig["row"]
        lot = sig["cand"]["lot"]
        fills = [L.slip_fill(p, "SELL" if sg < 0 else "BUY", slip) for (k, o, sg), p in zip(legs, px)]
        credit = fills[0] - fills[1]
        width = abs(legs[1][0] - legs[0][0])
        if credit <= 0 or credit >= width:
            skips["bad_credit"] += 1
            return None
        ml_lot = (width - credit) * lot
        lots = int(math.floor(MAX_LOSS_CAP / ml_lot + 1e-12))
        if lots < 1:
            skips["one_lot_over_cap"] += 1
            return None
        S_not = row["close"] if np.isfinite(row["close"]) else row["S"]
        m_lot = L.margin_per_lot(width, lot, S_not, row["e"], margin_mode)
        free = MARGIN_CAP - margin_used()
        if lots * m_lot > free + 1e-9:
            lots = int(math.floor(free / m_lot + 1e-12))
            if lots < 1:
                skips["margin_cap"] += 1
                return None
        units = int(round(lots * lot))
        ent_chg = sum(L.entry_charges(f, units, d, "SELL" if sg < 0 else "BUY")
                      for (k, o, sg), f in zip(legs, fills))
        return dict(sym=sig["sym"], side=sig["side"], slot=sig["slot"], signal_date=sig["d"],
                    entry_date=d, e=row["e"], n=mkt.sessions(d, row["e"]), dte=L.B.dte(d, row["e"]),
                    state=dict(row["state"]), close=row["close"], S=row["S"], iv=row["iv"],
                    rv=row["rv20"], sd=row["sd"], legs=legs, raw=list(px), fills=fills,
                    last=list(px), credit=credit, credit_raw=px[0] - px[1], width=width, lot=lot,
                    lots=lots, units=units, ml=(width - credit) * units, margin=lots * m_lot,
                    ent_chg=ent_chg, missing=0, checks=0,
                    min_vol=min(sig["cand"]["vol"]), min_oi_lots=min(sig["cand"]["oi_lots"]))

    def close(pos, d, prices, reason, settle=False, ST=None):
        u = pos["units"]
        gross, chg, xfs = 0.0, 0.0, []
        for (k, o, sg), ef, xp in zip(pos["legs"], pos["fills"], prices):
            side_open = "SELL" if sg < 0 else "BUY"
            if settle:
                xf = xp
                chg += L.leg_charges(ef, 0.0, u, pos["entry_date"], d, side_open, settled=True)
                chg += L.exercise_stt(xp, u, d, sg > 0)
            else:
                xf = L.slip_fill(xp, "BUY" if sg < 0 else "SELL", slip)
                chg += L.leg_charges(ef, xf, u, pos["entry_date"], d, side_open, settled=False)
            gross += sg * (xf - ef) * u
            xfs.append(xf)
        net = gross - chg
        st["realized"] += net
        legs_s = ";".join(f"{'S' if s < 0 else 'L'}{'C' if o == 0 else 'P'}{k:g}@{p:.2f}"
                          for (k, o, s), p in zip(pos["legs"], pos["raw"]))
        trend_side = {k: (1 if pos["side"] == "P" else -1) == v for k, v in pos["state"].items()}
        trades.append(dict(
            config=cfg["id"], symbol=pos["sym"], side=pos["side"], signal_date=pos["signal_date"],
            entry_date=pos["entry_date"], exit_date=d, expiry=pos["e"], window=cfg["win"],
            sessions_entry=pos["n"], dte_entry=pos["dte"], reason=reason,
            lots=pos["lots"], lot_size=pos["lot"], units=u,
            spot_entry=round(pos["close"], 2), S_ref=round(pos["S"], 2),
            spot_exit=round(ST, 2) if ST is not None else np.nan,
            iv_td=round(pos["iv"], 4), rv20=round(pos["rv"], 4), vrp_td=round(pos["iv"] - pos["rv"], 4),
            sd_pts=round(pos["sd"], 1),
            st_T200=pos["state"]["T200"], st_S50=pos["state"]["S50"], st_BOTH=pos["state"]["BOTH"],
            with_T200=trend_side["T200"], with_S50=trend_side["S50"], with_BOTH=trend_side["BOTH"],
            short_strike=pos["legs"][0][0], long_strike=pos["legs"][1][0], legs=legs_s,
            width=pos["width"], credit_raw=round(pos["credit_raw"], 2), credit=round(pos["credit"], 2),
            exit_cost=round(xfs[0] - xfs[1], 2), max_loss=round(pos["ml"], 0),
            margin=round(pos["margin"], 0), min_leg_vol=pos["min_vol"],
            min_leg_oi_lots=round(pos["min_oi_lots"], 0),
            gross=round(gross, 2), charges=round(chg, 2), net=round(net, 2),
            missing_marks=pos["missing"], checks=pos["checks"]))
        open_pos.remove(pos)
        exited_today.add(pos["slot"])

    def manage(pos, d):
        sym, e = pos["sym"], pos["e"]
        if d >= e:
            ST, src = mkt.settlement(sym, e, d)
            prices = [max(ST - k, 0.0) if o == 0 else max(k - ST, 0.0) for k, o, sg in pos["legs"]]
            close(pos, d, prices, "expiry", settle=True, ST=ST)
            return
        if d not in mkt.D[sym].spot:
            pos["missing"] += 1
            return
        cur = [mkt.mark(sym, d, e, k, o) for k, o, sg in pos["legs"]]
        for j, v in enumerate(cur):
            if v is not None:
                pos["last"][j] = v
        if any(v is None for v in cur):
            pos["missing"] += 1
            return
        pos["checks"] += 1
        cost = cur[0] - cur[1]
        if cost - pos["credit"] >= stop_mult * pos["credit"]:
            close(pos, d, cur, "stop", ST=float(mkt.D[sym].spot[d]))
            return
        if pt is not None and cost <= (1.0 - pt) * pos["credit"]:
            close(pos, d, cur, "pt", ST=float(mkt.D[sym].spot[d]))

    for d in dates:
        exited_today.clear()
        # (a) t+1 fills
        if pending:
            for sig in pending:
                s, e = sig["sym"], sig["row"]["e"]
                if d >= e or d not in mkt.D[s].spot:
                    skips["fill_fail_t1"] += 1
                    continue
                if any(p["slot"] == sig["slot"] for p in open_pos):
                    continue
                infos = [mkt.liquid_now(s, d, e, k, o) for k, o, sg in sig["cand"]["legs"]]
                if any(x is None for x in infos):
                    skips["fill_fail_t1"] += 1
                    continue
                pos = open_position(sig, d, [x[0] for x in infos])
                if pos is not None:
                    open_pos.append(pos)
            pending = []
        # (b) manage
        for pos in list(open_pos):
            if pos["entry_date"] < d:
                manage(pos, d)
        # (c) entries
        if d < last_day:
            for s in syms:
                row = table[s].get(d)
                if row is None:
                    continue
                n = row["n"]
                if n < lo or n > hi:
                    continue
                for side in desired_sides(cfg, row, own=(bn_own_history and s == "BANKNIFTY")):
                    slot = slot_of(s, side)
                    if any(p["slot"] == slot for p in open_pos):
                        continue
                    if slot in exited_today:
                        skips["no_same_day_reentry"] += 1
                        continue
                    if any(q["slot"] == slot for q in pending):
                        continue
                    if not np.isfinite(row["iv"]):
                        skips["no_atm"] += 1
                        continue
                    if gate is not None:
                        if not np.isfinite(row["rv20"]):
                            skips["no_rv"] += 1
                            continue
                        if row["iv"] - row["rv20"] < gate:
                            skips["gate"] += 1
                            continue
                    cand = row["cand"].get((side, k_sd))
                    if cand is None or cand["legs"] is None:
                        skips["build:" + (cand["why"] if cand else "none")] += 1
                        continue
                    sig = dict(sym=s, side=side, slot=slot, d=d, row=row, cand=cand)
                    if entry_lag:
                        pending.append(sig)
                        continue
                    pos = open_position(sig, d, cand["px"])
                    if pos is not None:
                        open_pos.append(pos)
        # (d) force-close on the last day
        if d == last_day:
            for pos in list(open_pos):
                cur = [mkt.mark(pos["sym"], d, pos["e"], k, o) for k, o, sg in pos["legs"]]
                prices = [v if v is not None else pos["last"][j] for j, v in enumerate(cur)]
                close(pos, d, prices, end_label, ST=float(mkt.D[pos["sym"]].spot.get(d, np.nan)))
        # (e) equity
        peak_margin = max(peak_margin, margin_used())
        max_open = max(max_open, len(open_pos))
        unreal = sum(sum(sg * (pos["last"][j] - pos["fills"][j]) * pos["units"]
                         for j, (k, o, sg) in enumerate(pos["legs"])) - pos["ent_chg"]
                     for pos in open_pos)
        equity[d] = st["realized"] + unreal

    tr = pd.DataFrame(trades)
    eq = pd.Series(equity, dtype=float)
    return tr, eq, dict(skips=dict(skips), peak_margin=peak_margin, max_open=max_open)


# --------------------------------------------------------------------------- stats

def period_years(d_from, d_last):
    return ((date.fromisoformat(d_last) - date.fromisoformat(d_from)).days + 1) / 365.25


def stats(tr, eq, d_from, d_last):
    yrs = period_years(d_from, d_last)
    months = list(pd.period_range(d_from[:7], d_last[:7], freq="M").astype(str))
    out = dict(trades=0, wins=0, win=0.0, net=0.0, pct_per_year=0.0, trades_per_year=0.0,
               max_dd=0.0, worst_month=0.0, worst_month_realized=0.0, worst_month_mtm=0.0,
               pf=0.0, avg_win=0.0, avg_loss=0.0, worst_trade=0.0, stops=0, pts=0,
               years={}, pos_months=0, active_months=0, years_len=yrs)
    if eq is not None and len(eq):
        e = eq.to_numpy(float)
        peak = np.maximum.accumulate(np.maximum(e, 0.0))
        out["max_dd"] = float((e - peak).min())
        eom = eq.groupby(eq.index.str[:7]).last().reindex(months).ffill().fillna(0.0)
        mtm = eom.diff()
        mtm.iloc[0] = eom.iloc[0]
        out["worst_month_mtm"] = float(min(mtm.min(), 0.0))
    if tr is None or tr.empty:
        out["worst_month"] = out["worst_month_mtm"]
        return out
    net = tr["net"].astype(float)
    w = net[net > 0].sum()
    lo = -net[net < 0].sum()
    mreal = net.groupby(tr["exit_date"].str[:7]).sum().reindex(months, fill_value=0.0)
    out.update(trades=int(len(tr)), wins=int((net > 0).sum()),
               win=round(100.0 * float((net > 0).mean()), 2), net=float(net.sum()),
               pct_per_year=round(100.0 * float(net.sum()) / CAPITAL / yrs, 2),
               trades_per_year=round(len(tr) / yrs, 2),
               pf=round(float(w / lo), 3) if lo > 0 else float("inf"),
               avg_win=round(float(net[net > 0].mean()), 0) if (net > 0).any() else 0.0,
               avg_loss=round(float(net[net <= 0].mean()), 0) if (net <= 0).any() else 0.0,
               worst_trade=float(net.min()), stops=int((tr["reason"] == "stop").sum()),
               pts=int((tr["reason"] == "pt").sum()),
               worst_month_realized=float(min(mreal.min(), 0.0)),
               pos_months=int((mreal > 0).sum()), active_months=int((mreal != 0).sum()))
    out["worst_month"] = min(out["worst_month_realized"], out["worst_month_mtm"])
    yrs_d = {}
    for y, g in tr.groupby(tr["exit_date"].str[:4]):
        gn = g["net"].astype(float)
        yrs_d[y] = dict(trades=int(len(g)), wins=int((gn > 0).sum()),
                        win=round(100.0 * float((gn > 0).mean()), 2), net=float(gn.sum()))
    out["years"] = yrs_d
    return out
