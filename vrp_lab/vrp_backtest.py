"""
vrp_backtest.py -- Phase 1 Volatility-Risk-Premium (VRP) backtest for NIFTY / BANKNIFTY.

Thesis under test: index-option implied vol persistently exceeds realized vol, so a
DEFINED-RISK short-vol structure held into expiry should harvest that premium -- IF it
survives realistic charges and the left-tail (gap/event) days.

This is a DAILY / OVERNIGHT-horizon test (there is no intraday options history locally):
prices come from EOD `settle`, positions are opened once per weekly cycle and held to
expiry (or a stop), and the underlying at expiry comes from the spot panel.

Two structures are compared side-by-side, both defined-risk (wings always on):
  * iron_condor    -- short strikes ~1.0 SD from spot, wings +0.5 SD  (nearer, richer credit)
  * winged_strangle-- short strikes ~1.5 SD from spot, wings +0.5 SD  (further OTM, safer)
"SD" = 1 standard-deviation move over the life of the trade, sized off ATM IV.

Data:
  gamma_lab_data/parquet/by_symbol/{NIFTY,BANKNIFTY}.parquet  -- daily option settle rows
  gamma_lab_data/parquet/underlying_panel.parquet             -- daily spot (RV + expiry settle)

Reuses:
  options_chain.implied_vol / bs_price   -- BS IV inversion & pricing
  gamma_lab.costs.option_charges/apply_slippage -- date-aware charges + slippage

Run (HOME override is mandatory -- all data paths resolve via ~):
  HOME=/root/Bismoy_new/bismoy \
  /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 \
    vrp_lab/vrp_backtest.py [--index NIFTY|BANKNIFTY|both] [--vrp-min 0.0]
                            [--stop-mult 2.0] [--slippage 1.0] [--risk 5000]
"""
import os
import sys
import math
import argparse
from datetime import date

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))  # swing_screener/ on path

import numpy as np
import pandas as pd

from options_chain import implied_vol, bs_price
from gamma_lab.costs import option_charges, apply_slippage

PARQUET = os.path.expanduser("~/gamma_lab_data/parquet")
RATE = 0.065                 # risk-free for BS
RV_LOOKBACK = 20            # trading days for realized vol
TRADING_DAYS = 252

SPLITS = {
    "is":   ("2021-01-01", "2024-01-01"),
    "oos":  ("2024-01-01", "2026-09-19"),
    "full": ("2021-01-01", "2026-09-19"),
}

# entry cadence: enter when the nearest tradable expiry has DTE in this band
ENTRY_DTE_MIN = 2
ENTRY_DTE_MAX = 8

STRUCTS = {
    #                short_k  wing_k
    "iron_condor":      (1.0,   0.5),
    "winged_strangle":  (1.5,   0.5),
}


# --------------------------------------------------------------------------- data

def _to_iso(x):
    return pd.Timestamp(x).strftime("%Y-%m-%d")


def load_spot(symbol):
    """Return {iso_date: close}, sorted iso date list, and a Series of log-ret RV."""
    u = pd.read_parquet(os.path.join(PARQUET, "underlying_panel.parquet"))
    u = u[u["symbol"] == symbol].copy()
    u["d"] = u["trade_date"].map(_to_iso)
    u = u.sort_values("d").drop_duplicates("d")
    close = u.set_index("d")["close"].astype(float)
    logret = np.log(close / close.shift(1))
    rv = logret.rolling(RV_LOOKBACK).std() * math.sqrt(TRADING_DAYS)
    return close, rv


def load_options(symbol):
    """Return option rows keyed for fast lookup.

    settle[(date, expiry, strike, otype)] = settle price
    chain[(date, expiry)] = sorted list of strikes with BOTH CE&PE liquid
    """
    df = pd.read_parquet(os.path.join(PARQUET, "by_symbol", f"{symbol}.parquet"))
    df = df[df["option_type"].isin(["CE", "PE"])].copy()
    df["d"] = df["trade_date"].map(_to_iso)
    df["e"] = df["expiry"].map(_to_iso)
    df["settle"] = df["settle"].astype(float)
    df["oi_shares"] = df["oi_shares"].fillna(0).astype(float)
    df = df[(df["settle"] > 0) & (df["oi_shares"] > 0)]

    lot = int(df["lot_size"].dropna().mode().iloc[0])

    settle = {}
    for row in df.itertuples(index=False):
        settle[(row.d, row.e, float(row.strike), row.option_type)] = float(row.settle)

    # strikes tradable on (date, expiry): present as BOTH CE and PE
    chain = {}
    grp = df.groupby(["d", "e", "strike"])["option_type"].nunique()
    for (d, e, k), n in grp.items():
        if n >= 2:
            chain.setdefault((d, e), []).append(float(k))
    for key in chain:
        chain[key].sort()
    return settle, chain, lot


# --------------------------------------------------------------------------- helpers

def dte(d_iso, e_iso):
    return (date.fromisoformat(e_iso) - date.fromisoformat(d_iso)).days


def nearest_strike(strikes, target):
    return min(strikes, key=lambda k: abs(k - target))


def strike_beyond(strikes, ref, target, direction):
    """Nearest strike to `target` that is strictly beyond `ref` in `direction` (+1/-1)."""
    cand = [k for k in strikes if (k - ref) * direction > 0]
    if not cand:
        return None
    return min(cand, key=lambda k: abs(k - target))


def atm_iv(settle, chain, d, e, S, T):
    """Average of CE & PE IV at the ATM strike; None if not invertible."""
    strikes = chain.get((d, e))
    if not strikes:
        return None
    k = nearest_strike(strikes, S)
    ce = settle.get((d, e, k, "CE"))
    pe = settle.get((d, e, k, "PE"))
    ivs = []
    for px, ot in ((ce, "CE"), (pe, "PE")):
        if px is not None:
            iv = implied_vol(px, S, k, T, RATE, ot)
            if iv is not None:
                ivs.append(iv)
    return float(np.mean(ivs)) if ivs else None


def build_structure(settle, chain, d, e, S, sd, short_k, wing_k):
    """Return the 4 legs [(strike, otype, side, entry_px), ...] or None.

    side: -1 short (sell), +1 long (buy wing).
    """
    strikes = chain.get((d, e))
    if not strikes or len(strikes) < 5:
        return None
    move = short_k * sd
    wmove = wing_k * sd

    kcs = nearest_strike(strikes, S + move)              # short call
    kps = nearest_strike(strikes, S - move)              # short put
    if kcs <= S or kps >= S or kcs == kps:
        return None
    kcw = strike_beyond(strikes, kcs, kcs + wmove, +1)   # long call wing (further OTM)
    kpw = strike_beyond(strikes, kps, kps - wmove, -1)   # long put wing (further OTM)
    if kcw is None or kpw is None:
        return None

    legs = [(kcs, "CE", -1), (kps, "PE", -1), (kcw, "CE", +1), (kpw, "PE", +1)]
    out = []
    for k, ot, side in legs:
        px = settle.get((d, e, k, ot))
        if px is None or px <= 0:
            return None
        out.append([k, ot, side, px])
    call_w = kcw - kcs
    put_w = kps - kpw
    return out, max(call_w, put_w)


def intrinsic(k, ot, ST):
    return max(ST - k, 0.0) if ot == "CE" else max(k - ST, 0.0)


# --------------------------------------------------------------------------- engine

def simulate(symbol, struct_name, cfg):
    short_k, wing_k = STRUCTS[struct_name]
    close, rv = load_spot(symbol)
    settle, chain, lot = load_options(symbol)

    option_dates = {k[0] for k in chain}
    dates = sorted(d for d in close.index if d in option_dates)

    d0, d1 = cfg["date_from"], cfg["date_to"]
    dates = [d for d in dates if d0 <= d < d1]

    trades = []
    open_pos = None

    for d in dates:
        S = float(close.loc[d])

        # ---- manage open position ------------------------------------------
        if open_pos is not None:
            e = open_pos["expiry"]
            legs = open_pos["legs"]
            units = open_pos["units"]
            credit = open_pos["net_credit"]

            exit_now = False
            exit_reason = None
            exit_px = {}          # (k,ot)->price
            ST = None

            if d >= e:
                # settle at expiry intrinsic using spot on/after expiry
                ST = float(close.loc[e]) if e in close.index else S
                for k, ot, side, _ in legs:
                    exit_px[(k, ot)] = intrinsic(k, ot, ST)
                exit_now, exit_reason = True, "expiry"
            else:
                # mark-to-market on today's settles; check stop
                cur = {}
                ok = True
                for k, ot, side, _ in legs:
                    px = settle.get((d, e, k, ot))
                    if px is None:
                        ok = False
                        break
                    cur[(k, ot)] = px
                if ok:
                    cur_val = sum(-side * cur[(k, ot)] for k, ot, side, _ in legs)
                    # cur_val = cost to close (buy back shorts, sell wings)
                    loss = cur_val - credit
                    if loss >= cfg["stop_mult"] * credit:
                        exit_px = cur
                        exit_now, exit_reason = True, "stop"
                        ST = S

            if exit_now:
                trades.append(_close_trade(open_pos, d, exit_px, exit_reason, ST,
                                           lot, cfg))
                open_pos = None

        # ---- try to enter (only when flat) ---------------------------------
        if open_pos is None:
            cand_exp = sorted({e for (dd, e) in chain if dd == d
                               and ENTRY_DTE_MIN <= dte(d, e) <= ENTRY_DTE_MAX},
                              key=lambda e: dte(d, e))
            if not cand_exp:
                continue
            e = cand_exp[0]
            T = max(dte(d, e), 1) / 365.0

            iv = atm_iv(settle, chain, d, e, S, T)
            if iv is None:
                continue
            realized = rv.loc[d] if d in rv.index else np.nan
            if not np.isfinite(realized):
                continue
            vrp = iv - realized
            if vrp < cfg["vrp_min"]:
                continue

            sd = S * iv * math.sqrt(max(dte(d, e), 1) / 365.0)
            built = build_structure(settle, chain, d, e, S, sd, short_k, wing_k)
            if built is None:
                continue
            legs, width = built

            # net credit per unit, after entry slippage
            net_credit = 0.0
            for k, ot, side, px in legs:
                fill = apply_slippage(px, cfg["slippage"], "SELL" if side < 0 else "BUY")
                net_credit += (-side) * fill        # +credit for shorts, -debit for wings
            if net_credit <= 0 or width <= net_credit:
                continue                            # no edge / bad data

            max_loss_unit = width - net_credit
            lots = max(1, round(cfg["risk_rs"] / (max_loss_unit * lot)))
            units = lots * lot

            open_pos = dict(entry_date=d, expiry=e, legs=legs, width=width,
                            net_credit=net_credit, max_loss_unit=max_loss_unit,
                            units=units, lots=lots, iv=iv, rv=realized, vrp=vrp,
                            spot_entry=S)

    return pd.DataFrame(trades)


def _close_trade(pos, exit_date, exit_px, reason, ST, lot, cfg):
    legs = pos["legs"]
    units = pos["units"]
    gross = 0.0
    charges = 0.0
    for k, ot, side, entry_px in legs:
        # slippage: shorts entered as SELL / exit BUY; wings entered BUY / exit SELL
        entry_fill = apply_slippage(entry_px, cfg["slippage"], "SELL" if side < 0 else "BUY")
        raw_exit = exit_px[(k, ot)]
        exit_fill = apply_slippage(raw_exit, cfg["slippage"], "BUY" if side < 0 else "SELL")
        gross += side * (exit_fill - entry_fill) * units
        chg = option_charges(entry_px, raw_exit, units, pos["entry_date"], exit_date,
                             side="SELL" if side < 0 else "BUY")
        charges += chg["total"]

    net = gross - charges
    max_loss = pos["max_loss_unit"] * units
    return dict(
        entry_date=pos["entry_date"], exit_date=exit_date, expiry=pos["expiry"],
        reason=reason, iv=round(pos["iv"], 4), rv=round(pos["rv"], 4),
        vrp=round(pos["vrp"], 4), spot_entry=round(pos["spot_entry"], 1),
        spot_exit=round(ST, 1) if ST is not None else np.nan,
        lots=pos["lots"], units=units, net_credit=round(pos["net_credit"], 2),
        max_loss=round(max_loss, 0), gross=round(gross, 0),
        charges=round(charges, 0), net=round(net, 0),
        R=round(net / max_loss, 3) if max_loss else 0.0,
    )


# --------------------------------------------------------------------------- stats

def stats(t):
    if t.empty:
        return dict(trades=0, win=0.0, pf=0.0, avgR=0.0, net=0.0, maxdd=0.0)
    wins = t[t["net"] > 0]["net"].sum()
    losses = -t[t["net"] < 0]["net"].sum()
    eq = t.sort_values("exit_date")["net"].cumsum()
    dd = (eq - eq.cummax()).min()
    return dict(
        trades=len(t),
        win=round(100.0 * (t["net"] > 0).mean(), 1),
        pf=round(wins / losses, 2) if losses > 0 else float("inf"),
        avgR=round(t["R"].mean(), 3),
        net=float(t["net"].sum()),
        maxdd=round(float(dd), 0),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="both",
                    choices=["NIFTY", "BANKNIFTY", "both"])
    ap.add_argument("--vrp-min", type=float, default=0.0)
    ap.add_argument("--stop-mult", type=float, default=2.0)
    ap.add_argument("--slippage", type=float, default=1.0, help="%% of premium per fill")
    ap.add_argument("--risk", type=float, default=5000.0)
    a = ap.parse_args()

    indices = ["NIFTY", "BANKNIFTY"] if a.index == "both" else [a.index]
    print(f"VRP short-vol backtest  vrp_min={a.vrp_min}  stop={a.stop_mult}xcredit  "
          f"slippage={a.slippage}%/fill  risk=Rs{a.risk:.0f}/trade\n")

    header = ("| Index | Structure | Split | Trades | Win% | PF | avgR | "
              "Net P&L (Rs) | MaxDD (Rs) |")
    print(header)
    print("|" + "---|" * 9)

    for idx in indices:
        for struct in STRUCTS:
            for split in ("is", "oos", "full"):
                d0, d1 = SPLITS[split]
                cfg = dict(date_from=d0, date_to=d1, vrp_min=a.vrp_min,
                           stop_mult=a.stop_mult, slippage=a.slippage,
                           risk_rs=a.risk)
                t = simulate(idx, struct, cfg)
                s = stats(t)
                print(f"| {idx} | {struct} | {split} | {s['trades']} | {s['win']} | "
                      f"{s['pf']} | {s['avgR']} | {int(s['net']):,} | "
                      f"{int(s['maxdd']):,} |")
        print("|" + "   |" * 9)


if __name__ == "__main__":
    main()
