"""
condor_engine.py -- replica of vrp_lab/vrp_backtest.simulate('BANKNIFTY', 'iron_condor', ...) with optional
realism switches for portfolio construction.  ai_assisted: true

Reference mode (C0): lot = data-wide mode lot (25), panel close at expiry, no volume screen, no exercise STT,
size = max(1, round(risk_rs / (max_loss_unit * lot))), no margin cap.  Must equal simulate() trade by trade.

Realism switches (C1, see prereg.json):
  lot_mode='real'     the traded contract's own lot (mode of plausible values 15/25/30/35 on that day/expiry)
  settle_src='fsp'    expiring legs settle at the official final settlement price (expiring rows' settle)
  vol_screen=True     every entry leg must have traded volume > 0 that day
  ex_stt=True         STT 0.125% on intrinsic of long legs finishing in the money at expiry
  capacity_fn         callback(d, e, S, closed_trades) -> (margin_capital, risk_target) or None (no entry);
                      lots are cut until peak margin <= margin_capital; 0 lots -> no entry that day
  margin_model        'conservative' | 'light'  (formulas in margin_peak)

Read-only imports from vrp_lab / gamma_lab; writes nothing.
"""
import math
import os
import sys
from datetime import date

import numpy as np
import pandas as pd

SS = "/root/Bismoy_new/bismoy/swing_screener"
for p in (SS, os.path.join(SS, "vrp_lab")):
    if p not in sys.path:
        sys.path.insert(0, p)

import vrp_backtest as vb                                  # noqa: E402
from gamma_lab.costs import option_charges, apply_slippage  # noqa: E402

PLAUSIBLE_LOTS = (15, 25, 30, 35)
EXPIRY_ELM_FROM = "2024-11-20"
EX_STT = 0.00125


def lot_schedule(d):
    """Fallback lot by calendar (only used when no plausible lot is in the data for that day/expiry)."""
    if d < "2023-07-01":
        return 25
    if d < "2025-01-01":
        return 15
    if d < "2025-07-01":
        return 30
    if d < "2026-01-01":
        return 35
    return 30


def margin_peak(width, units, S, expiry, model):
    """Peak margin (Rs) of one iron condor held to expiry."""
    notional = S * units
    span = width * units
    if model == "conservative":
        elm = 0.04 * notional                          # 2% on each of the two short legs
        if expiry >= EXPIRY_ELM_FROM:
            elm += 0.04 * notional                     # expiry-day extra 2% on each short leg
    elif model == "light":
        elm = 0.02 * notional
    else:
        raise ValueError(model)
    return span + elm


class CondorData:
    def __init__(self, symbol="BANKNIFTY"):
        self.symbol = symbol
        self.close, self.rv = vb.load_spot(symbol)
        path = os.path.join(vb.PARQUET, "by_symbol", f"{symbol}.parquet")
        df = pd.read_parquet(path, columns=["trade_date", "expiry", "strike", "option_type", "settle",
                                            "volume_lots", "oi_shares", "lot_size"])
        df = df[df["option_type"].isin(["CE", "PE"])].copy()
        df["d"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y-%m-%d")
        df["e"] = pd.to_datetime(df["expiry"]).dt.strftime("%Y-%m-%d")
        df["settle"] = df["settle"].astype(float)
        df["oi_shares"] = df["oi_shares"].fillna(0).astype(float)
        df["volume_lots"] = df["volume_lots"].fillna(0).astype(float)
        ex = df[(df["d"] == df["e"]) & (df["settle"] > 0)]
        self.fsp = ex.groupby("e")["settle"].median().to_dict()
        df = df[(df["settle"] > 0) & (df["oi_shares"] > 0)]
        self.lot_mode = int(df["lot_size"].dropna().mode().iloc[0])
        # identical construction to vb.load_options (row order, last duplicate wins)
        keys = list(zip(df["d"], df["e"], df["strike"].astype(float), df["option_type"]))
        self.settle = dict(zip(keys, df["settle"].astype(float)))
        self.vol = dict(zip(keys, df["volume_lots"].astype(float)))
        chain = {}
        grp = df.groupby(["d", "e", "strike"])["option_type"].nunique()
        for (d, e, k), n in grp.items():
            if n >= 2:
                chain.setdefault((d, e), []).append(float(k))
        for key in chain:
            chain[key].sort()
        self.chain = chain
        exp_by_date = {}
        for (d, e) in chain:
            exp_by_date.setdefault(d, set()).add(e)
        self.exp_by_date = {d: sorted(v) for d, v in exp_by_date.items()}
        pl = df[df["lot_size"].isin(PLAUSIBLE_LOTS)]
        self.lot_de = pl.groupby(["d", "e"])["lot_size"].agg(lambda s: int(s.mode().iloc[0])).to_dict()
        option_dates = {k[0] for k in chain}
        self.dates = sorted(d for d in self.close.index if d in option_dates)

    def lot_real(self, d, e):
        v = self.lot_de.get((d, e))
        return int(v) if v is not None else lot_schedule(d)


def _build(data, d, e, S, sd, short_k, wing_k, vol_screen):
    """vb.build_structure, optionally restricting each leg to strikes that traded that day."""
    strikes = data.chain.get((d, e))
    if not strikes or len(strikes) < 5:
        return None
    if not vol_screen:
        return vb.build_structure(data.settle, data.chain, d, e, S, sd, short_k, wing_k)
    calls = [k for k in strikes if data.vol.get((d, e, k, "CE"), 0) > 0]
    puts = [k for k in strikes if data.vol.get((d, e, k, "PE"), 0) > 0]
    if not calls or not puts:
        return None
    move, wmove = short_k * sd, wing_k * sd
    kcs = vb.nearest_strike(calls, S + move)
    kps = vb.nearest_strike(puts, S - move)
    if kcs <= S or kps >= S or kcs == kps:
        return None
    kcw = vb.strike_beyond(calls, kcs, kcs + wmove, +1)
    kpw = vb.strike_beyond(puts, kps, kps - wmove, -1)
    if kcw is None or kpw is None:
        return None
    out = []
    for k, ot, side in ((kcs, "CE", -1), (kps, "PE", -1), (kcw, "CE", +1), (kpw, "PE", +1)):
        px = data.settle.get((d, e, k, ot))
        if px is None or px <= 0:
            return None
        out.append([k, ot, side, px])
    return out, max(kcw - kcs, kps - kpw)


def run(data, date_from, date_to, vrp_min=0.05, stop_mult=2.0, slippage=1.0, risk_rs=15000.0,
        lot_mode="mode", settle_src="panel", vol_screen=False, ex_stt=False, capacity_fn=None,
        margin_model="conservative", keep_daily=False, struct="iron_condor"):
    short_k, wing_k = vb.STRUCTS[struct]
    close, rv = data.close, data.rv
    dates = [d for d in data.dates if date_from <= d < date_to]
    trades, skipped, daily = [], [], []
    pos = None
    for d in dates:
        S = float(close.loc[d])
        realized_today = 0.0
        # ---- manage --------------------------------------------------------------------------------
        if pos is not None:
            e, legs, credit = pos["expiry"], pos["legs"], pos["net_credit"]
            exit_now, reason, exit_px, ST = False, None, {}, None
            if d >= e:
                ST = float(close.loc[e]) if e in close.index else S
                src = "panel"
                if settle_src == "fsp" and e in data.fsp:
                    ST, src = float(data.fsp[e]), "fsp"
                for k, ot, side, _ in legs:
                    exit_px[(k, ot)] = vb.intrinsic(k, ot, ST)
                exit_now, reason = True, "expiry"
                pos["settle_used"] = src
            else:
                cur, ok = {}, True
                for k, ot, side, _ in legs:
                    px = data.settle.get((d, e, k, ot))
                    if px is None:
                        ok = False
                        break
                    cur[(k, ot)] = px
                if ok:
                    cur_val = sum(-side * cur[(k, ot)] for k, ot, side, _ in legs)
                    pos["last_mtm"] = (credit - cur_val) * pos["units"]
                    if cur_val - credit >= stop_mult * credit:
                        exit_px, exit_now, reason, ST = cur, True, "stop", S
            if exit_now:
                t = _close(pos, d, exit_px, reason, ST, slippage, ex_stt)
                trades.append(t)
                realized_today += t["net"]
                pos = None
        # ---- enter ---------------------------------------------------------------------------------
        if pos is None:
            cand = [e for e in data.exp_by_date.get(d, ()) if vb.ENTRY_DTE_MIN <= vb.dte(d, e) <= vb.ENTRY_DTE_MAX]
            cand.sort(key=lambda e: vb.dte(d, e))
            if cand:
                e = cand[0]
                T = max(vb.dte(d, e), 1) / 365.0
                iv = vb.atm_iv(data.settle, data.chain, d, e, S, T)
                realized = rv.loc[d] if d in rv.index else np.nan
                if iv is not None and np.isfinite(realized) and iv - realized >= vrp_min:
                    vrp = iv - realized
                    sd = S * iv * math.sqrt(max(vb.dte(d, e), 1) / 365.0)
                    built = _build(data, d, e, S, sd, short_k, wing_k, vol_screen)
                    if built is not None:
                        legs, width = built
                        net_credit = 0.0
                        for k, ot, side, px in legs:
                            fill = apply_slippage(px, slippage, "SELL" if side < 0 else "BUY")
                            net_credit += (-side) * fill
                        if net_credit > 0 and width > net_credit:
                            mlu = width - net_credit
                            lot = data.lot_mode if lot_mode == "mode" else data.lot_real(d, e)
                            mcap, rtarget, mpk = np.nan, risk_rs, np.nan
                            if capacity_fn is None:
                                lots = max(1, round(risk_rs / (mlu * lot)))
                            else:
                                cap = capacity_fn(d, e, S, trades)
                                if cap is None:
                                    lots = 0
                                    skipped.append(dict(date=d, expiry=e, why="not allowed (regime/expiry rule)"))
                                else:
                                    mcap, rtarget = cap
                                    lots = max(1, round(rtarget / (mlu * lot)))
                                    while lots > 0 and margin_peak(width, lots * lot, S, e, margin_model) > mcap:
                                        lots -= 1
                                    if lots == 0:
                                        skipped.append(dict(date=d, expiry=e, why="1 lot exceeds margin capital",
                                                            margin_1lot=round(margin_peak(width, lot, S, e, margin_model)),
                                                            capital=round(mcap)))
                            if lots > 0:
                                units = lots * lot
                                mpk = margin_peak(width, units, S, e, margin_model)
                                pos = dict(entry_date=d, expiry=e, legs=legs, width=width, net_credit=net_credit,
                                           max_loss_unit=mlu, units=units, lots=lots, lot=lot, iv=iv, rv=realized,
                                           vrp=vrp, spot_entry=S, margin_cap=mcap, risk_target=rtarget,
                                           margin_peak=mpk, last_mtm=0.0)
                                ent = sum(-side * px for k, ot, side, px in legs)
                                pos["last_mtm"] = (net_credit - ent) * units
        if keep_daily:
            daily.append((d, realized_today, pos["last_mtm"] if pos is not None else 0.0))
    tr = pd.DataFrame(trades)
    sk = pd.DataFrame(skipped)
    dl = pd.DataFrame(daily, columns=["date", "realized", "open_mtm"]) if keep_daily else None
    return tr, sk, dl


def _close(pos, exit_date, exit_px, reason, ST, slippage, ex_stt):
    legs, units = pos["legs"], pos["units"]
    gross = charges = 0.0
    for k, ot, side, entry_px in legs:
        entry_fill = apply_slippage(entry_px, slippage, "SELL" if side < 0 else "BUY")
        raw_exit = exit_px[(k, ot)]
        exit_fill = apply_slippage(raw_exit, slippage, "BUY" if side < 0 else "SELL")
        gross += side * (exit_fill - entry_fill) * units
        charges += option_charges(entry_px, raw_exit, units, pos["entry_date"], exit_date,
                                  side="SELL" if side < 0 else "BUY")["total"]
        if ex_stt and reason == "expiry" and side > 0 and raw_exit > 0:
            charges += EX_STT * raw_exit * units
    net = gross - charges
    max_loss = pos["max_loss_unit"] * units
    legs_s = ";".join(f"{'S' if s < 0 else 'L'}{ot[0]}{int(k)}@{px:.2f}" for k, ot, s, px in legs)
    return dict(entry_date=pos["entry_date"], exit_date=exit_date, expiry=pos["expiry"], reason=reason,
                iv=round(pos["iv"], 4), rv=round(pos["rv"], 4), vrp=round(pos["vrp"], 4),
                spot_entry=round(pos["spot_entry"], 1), spot_exit=round(ST, 1) if ST is not None else np.nan,
                lots=pos["lots"], lot=pos["lot"], units=units, net_credit=round(pos["net_credit"], 2),
                width=pos["width"], max_loss=round(max_loss, 0), gross=round(gross, 0), charges=round(charges, 0),
                net=round(net, 0), R=round(net / max_loss, 3) if max_loss else 0.0,
                margin_peak=round(pos["margin_peak"], 0) if np.isfinite(pos["margin_peak"]) else np.nan,
                margin_cap=round(pos["margin_cap"], 0) if np.isfinite(pos["margin_cap"]) else np.nan,
                risk_target=round(pos["risk_target"], 0), settle_used=pos.get("settle_used", ""), legs=legs_s)
