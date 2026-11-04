#!/usr/bin/env python3
"""
gamma_lab/backtest.py — event-driven backtest of the Gamma Move setup.

RESEARCH TIER. Isolated from production. Reads only ``~/gamma_lab_data``.

EXECUTION TIMELINE (the honesty contract)
-----------------------------------------
    day D    close   bhavcopy for D is published. ONLY now can we see D's OI,
                     volume and close. Signal is computed here.
    day D+1  open    the first executable price. Entry fills here, penalised
                     by slippage.
    day D+1..D+N     exits: stop checked against each day's LOW; time exit at
                     the close of the Nth day.

``entry_delay = 1`` is what enforces this. The ``lookahead_probe`` switch in
the config deliberately breaks it (fills at D's close) so the audit can
measure how much return that single error manufactures.

WHAT IS AND IS NOT THE SOURCE'S STRATEGY
----------------------------------------
The source describes a 15-MINUTE option chart. Historical intraday option OI
does not exist (see GAMMA_RESEARCH.md); NSE publishes OI once per day. This
engine therefore runs the same LOGIC at DAILY resolution. That is a genuine
deviation and is labelled as such everywhere. It is not presented as a
faithful reproduction of the intraday strategy.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
from dataclasses import replace
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

import costs as C
import data as D
import regime as R
import signals as S
from config import GammaConfig


# ── per-symbol preparation ─────────────────────────────────────────────────
def prepare_symbol(df: pd.DataFrame) -> pd.DataFrame:
    """Attach per-contract lagged OI and volume baselines.

    Every derived column uses only PAST bars of the same contract:
      oi_prev  = OI of the contract's previous session
      vol_ma   = mean volume over the prior `vol_lookback` sessions (shifted)
    """
    d = df.copy()
    d["lot_size"] = pd.to_numeric(d["lot_size"], errors="coerce")
    d["oi_lots"] = np.where(d["lot_size"] > 0,
                            d["oi_shares"] / d["lot_size"], np.nan)
    d = d.sort_values(["expiry", "strike", "option_type", "trade_date"])
    g = d.groupby(["expiry", "strike", "option_type"], sort=False)
    d["oi_prev"] = g["oi_lots"].shift(1)
    d["vol_prev_ma"] = g["volume_lots"].transform(
        lambda s: s.shift(1).rolling(20, min_periods=3).mean())
    d["next_open"] = g["open"].shift(-1)
    d["next_date"] = g["trade_date"].shift(-1)
    return d


def _contract_key(r) -> Tuple:
    return (r["expiry"], float(r["strike"]), r["option_type"])


def _pivots_for_symbol(und: pd.DataFrame, k: int
                       ) -> Tuple[np.ndarray, np.ndarray]:
    hi, lo = S.swing_levels(und["high"].values, und["low"].values, k)
    return np.asarray(hi, dtype=int), np.asarray(lo, dtype=int)


def _levels_from_pivots(und: pd.DataFrame, idx: int,
                        hi_idx: np.ndarray, lo_idx: np.ndarray,
                        cfg: GammaConfig) -> Dict:
    """Levels visible at bar idx, reusing pivots precomputed for the symbol.

    Confirmation lag is applied here: a pivot at j is admitted only when
    j + pivot_k <= idx, so no future bar can influence the level set.
    """
    k = cfg.pivot_k
    lo_bound = max(0, idx - cfg.level_lookback + 1)
    hs = hi_idx[(hi_idx + k <= idx) & (hi_idx >= lo_bound)]
    ls = lo_idx[(lo_idx + k <= idx) & (lo_idx >= lo_bound)]
    spot = float(und["close"].values[idx])
    if not np.isfinite(spot) or spot <= 0:
        return {"support": [], "resistance": [], "spot": None}

    res = S._cluster(und["high"].values[hs], cfg.level_cluster_pct)
    sup = S._cluster(und["low"].values[ls], cfg.level_cluster_pct)

    def _keep(c, side):
        out = []
        for x in c:
            lv = x["level"]
            dist = (lv - spot) / spot * 100.0
            if abs(dist) > cfg.level_band_pct or x["touches"] < cfg.level_min_touches:
                continue
            if side == "R" and dist < 0:
                continue
            if side == "S" and dist > 0:
                continue
            out.append({"level": lv, "touches": x["touches"], "dist_pct": dist})
        return sorted(out, key=lambda z: abs(z["dist_pct"]))

    return {"support": _keep(sup, "S"), "resistance": _keep(res, "R"),
            "spot": spot}


# ── signal generation for one symbol ───────────────────────────────────────
def signals_for_symbol(symbol: str, opt: pd.DataFrame, und: pd.DataFrame,
                       cfg: GammaConfig, rng: np.random.Generator) -> List[Dict]:
    if opt.empty or und.empty or len(und) < cfg.level_lookback // 2:
        return []

    und = und.sort_values("trade_date").reset_index(drop=True)
    date_to_i = {d: i for i, d in enumerate(und["trade_date"].values)}
    hi_idx, lo_idx = _pivots_for_symbol(und, cfg.pivot_k)

    opt = opt[opt["trade_date"].isin(date_to_i)]
    if opt.empty:
        return []

    out: List[Dict] = []
    for d, day in opt.groupby("trade_date", sort=True):
        i = date_to_i.get(d)
        if i is None or i < cfg.level_lookback // 2 or i == 0:
            continue

        spot = float(und["close"].values[i])
        spot_prev = float(und["close"].values[i - 1])
        if not (np.isfinite(spot) and np.isfinite(spot_prev)) or spot <= 0:
            continue

        # Expiry window: nearest expiry inside [min_dte, max_dte].
        dte = (pd.to_datetime(day["expiry"]) - pd.Timestamp(d)).dt.days
        day = day.assign(dte=dte.values)
        elig = day[(day["dte"] >= cfg.min_dte) & (day["dte"] <= cfg.max_dte)]
        if elig.empty:
            continue
        if cfg.use_nearest_expiry:
            elig = elig[elig["expiry"] == elig["expiry"].min()]

        lv = _levels_from_pivots(und, i, hi_idx, lo_idx, cfg)

        for otype, side in (("CE", "resistance"), ("PE", "support")):
            cands = lv[side]
            if not cands:
                continue
            # "the stock should be near that support/resistance"
            near = [c for c in cands
                    if abs(c["level"] - spot) / spot * 100.0 <= cfg.near_level_pct]
            if not near:
                continue
            level = near[0]["level"]

            ok_price, move = S.confirm_price(spot, spot_prev, otype, cfg)
            if not ok_price:
                continue

            chain = elig[elig["option_type"] == otype]
            if chain.empty:
                continue

            if cfg.placebo_random_strike:
                # Placebo: ignore OI entirely, take a random near-the-level strike.
                pool = chain[(chain["strike"] - level).abs() / level * 100.0
                             <= cfg.wall_search_pct]
                if pool.empty:
                    continue
                walls = [{"strike": float(pool["strike"].iloc[
                    int(rng.integers(len(pool)))]), "ratio": np.nan,
                    "oi_lots": np.nan}]
            else:
                walls = S.oi_walls(chain, otype, cfg, around=level)
            if not walls:
                continue

            # Scan every wall strike around the level, strongest first, and
            # take the first that passes the full confirmation triad. The
            # source is explicit that the important OI sits AROUND the level
            # and "does not necessarily have to be exactly one strike", so
            # restricting to the single largest strike would be a narrower
            # rule than the one described.
            for w in walls[:cfg.max_walls_scanned]:
                row = chain[chain["strike"] == w["strike"]]
                if row.empty:
                    continue
                r = row.iloc[0]

                if not cfg.disable_oi_condition and not cfg.placebo_random_strike:
                    ok_oi, oi_chg = S.confirm_oi_decline(
                        float(r["oi_lots"]) if np.isfinite(r["oi_lots"]) else np.nan,
                        float(r["oi_prev"]) if np.isfinite(r["oi_prev"]) else np.nan,
                        cfg)
                    if not ok_oi:
                        continue
                else:
                    oi_chg = float("nan")

                ok_vol, vmult = S.confirm_volume_vs_baseline(
                    float(r["volume_lots"] or 0), float(r["vol_prev_ma"]), cfg)
                if not ok_vol:
                    continue

                # Liquidity / executability gates.
                if not np.isfinite(r["close"]) or r["close"] < cfg.min_option_price:
                    continue
                if (r["volume_lots"] or 0) < cfg.min_volume_lots:
                    continue
                if not np.isfinite(r["oi_lots"]) or r["oi_lots"] < cfg.min_oi_lots:
                    continue

                out.append({
                    "symbol": symbol, "signal_date": d, "option_type": otype,
                    "expiry": r["expiry"], "strike": float(r["strike"]),
                    "dte": int(r["dte"]), "level": float(level),
                    "spot": spot, "spot_move_pct": move,
                    "oi_lots": float(r["oi_lots"]),
                    "oi_change_pct": oi_chg,
                    "wall_ratio": float(w.get("ratio") or np.nan),
                    "volume_lots": float(r["volume_lots"] or 0),
                    "volume_mult": vmult,
                    "signal_close": float(r["close"]),
                    "lot_size": float(r["lot_size"]) if np.isfinite(r["lot_size"]) else np.nan,
                    "entry_date": r["next_date"],
                    "entry_open": float(r["next_open"]) if np.isfinite(r["next_open"]) else np.nan,
                })
                break
    return out


# ── trade simulation ───────────────────────────────────────────────────────
def _expiry_value(bar, s: Dict, cfg: GammaConfig,
                  und_close: Optional[Dict[str, float]]) -> float:
    """Value a contract on its expiry session.

    The bhavcopy ``close`` on expiry day is the last TRADED premium, which for
    an illiquid strike can be hours stale and wildly off intrinsic value. NSE
    settles on intrinsic value against the underlying settlement price, so that
    is what a held-to-expiry position is actually worth.

    ``expiry_settle_mode="close"`` keeps the old (optimistic, stale) behaviour
    so the difference can be reported rather than asserted.
    """
    if cfg.expiry_settle_mode == "close":
        return float(bar["close"])
    spot = (und_close or {}).get(bar["trade_date"])
    if spot is None or not np.isfinite(spot) or spot <= 0:
        return float(bar["close"])               # no settlement price available
    k = float(s["strike"])
    intr = (spot - k) if s["option_type"] == "CE" else (k - spot)
    return float(max(0.0, intr))


def simulate_trades(sigs: List[Dict], opt_by_contract: Dict, cfg: GammaConfig,
                    sessions: List[str], regime_map: Optional[Dict[str, str]] = None,
                    und_close: Optional[Dict[str, float]] = None
                    ) -> List[Dict]:
    """Turn signals into un-sized candidate trades with stops and exits.

    The regime filter is applied later, in ``run``, so one cached candidate set
    serves both the filtered and unfiltered comparison.
    """
    trades: List[Dict] = []
    skips: Dict[str, int] = {}
    sess_i = {d: i for i, d in enumerate(sessions)}

    for s in sigs:
        key = (s["expiry"], s["strike"], s["option_type"])
        ser = opt_by_contract.get(key)
        if ser is None or ser.empty:
            continue

        sig_i = sess_i.get(s["signal_date"])
        if sig_i is None:
            continue

        if cfg.lookahead_probe:
            # DELIBERATE BIAS PROBE: fill at the signal bar's own close.
            entry_date = s["signal_date"]
            raw_entry = s["signal_close"]
        else:
            entry_date = s["entry_date"]
            raw_entry = s["entry_open"]
            # The fill must be the very next session; a contract that did not
            # trade the next day cannot be entered.
            if entry_date is None or not isinstance(entry_date, str):
                continue
            if sess_i.get(entry_date, -1) != sig_i + 1:
                continue

        if not np.isfinite(raw_entry) or raw_entry < cfg.min_option_price:
            continue

        lot = s["lot_size"]
        if not np.isfinite(lot) or lot <= 0:
            continue

        # Stop from the option's OWN prior swing low (bars strictly before entry).
        prior = ser[ser["trade_date"] < entry_date]
        swing = S.option_swing_low(prior, cfg)
        entry_fill = C.apply_slippage(raw_entry, cfg.slippage_pct, "BUY")

        max_stop = entry_fill * (1.0 - cfg.stop_min_pct / 100.0)
        min_stop = entry_fill * (1.0 - cfg.stop_max_pct / 100.0)

        if swing is None or not np.isfinite(swing) or swing <= 0:
            # No confirmed swing low yet -> the source's stop is undefined.
            if cfg.skip_if_stop_above_entry:
                skips["no_swing"] = skips.get("no_swing", 0) + 1
                continue
            stop = min_stop
        elif swing >= raw_entry and cfg.skip_if_stop_above_entry:
            # The option already trades at/below its prior swing low. The level
            # the source names as the stop has already broken, so the setup is
            # void. AUDIT FINDING 9: this test is against the RAW next-day open,
            # not against entry_fill * (1 - stop_min_pct). The old form also
            # discarded setups whose swing low sat a perfectly valid 1-5% below
            # entry, which is a broader exclusion than the justification
            # supports and biased the result upward.
            skips["swing_above_entry"] = skips.get("swing_above_entry", 0) + 1
            continue
        else:
            stop = min(max(float(swing), min_stop), max_stop)

        risk_per_unit = entry_fill - stop
        if risk_per_unit <= 0:
            continue

        # Forward bars, bounded by the variant's holding limit.
        fwd = ser[ser["trade_date"] >= entry_date].reset_index(drop=True)
        if fwd.empty:
            continue
        if cfg.exit_variant == "stop_1d":
            hold = 1
        elif cfg.exit_variant == "stop_2d":
            hold = 2
        else:                                     # stop_only: stop/expiry only
            hold = None

        exit_price = None
        exit_date = None
        reason = None
        for j in range(len(fwd)):
            bar = fwd.iloc[j]
            # Stop is live from the entry bar onward. With ``stop_trigger=low``
            # the bar's LOW arms it (conservative); with ``close`` only the
            # settlement close does (optimistic bound on intrabar ordering).
            trig = bar["low"] if cfg.stop_trigger == "low" else bar["close"]
            if np.isfinite(trig) and trig <= stop:
                if cfg.stop_trigger == "low":
                    # A gap straight through the stop fills at the OPEN, not at
                    # the stop price (audit finding 10).
                    op = float(bar["open"]) if np.isfinite(bar["open"]) else stop
                    exit_price = min(stop, op)
                else:
                    exit_price = float(bar["close"])
                exit_date = bar["trade_date"]
                reason = "stop"
                break
            # EXPIRY IS TESTED BEFORE THE TIME EXIT (audit finding 5): when
            # both fall on the same bar the contract's last session dominates,
            # and the bhavcopy close on expiry day may be a stale last-traded
            # premium rather than the settlement value.
            if bar["trade_date"] >= s["expiry"]:
                exit_price = _expiry_value(bar, s, cfg, und_close)
                exit_date = bar["trade_date"]
                reason = "expiry"
                break
            # Entry bar is j=0 and counts as the first session held, so an
            # N-session hold exits at j = N-1 (audit finding 4).
            if hold is not None and j + 1 >= hold:
                exit_price = float(bar["close"])
                exit_date = bar["trade_date"]
                reason = "time_%dd" % hold
                break
        if exit_price is None:
            bar = fwd.iloc[-1]
            exit_price = float(bar["close"])
            exit_date = bar["trade_date"]
            reason = "eod_last"

        if not np.isfinite(exit_price):
            continue
        # Every exit crosses the spread, including a stop. AUDIT FINDING 10:
        # the old code filled low-triggered stops at EXACTLY the stop price with
        # no slippage, which is optimistic even before considering gaps (gaps
        # are handled above by filling at the open when it prints below stop).
        exit_fill = C.apply_slippage(exit_price, cfg.slippage_pct, "SELL")

        # MAE/MFE over the bars actually held, for the distribution audit.
        held = fwd[fwd["trade_date"] <= exit_date]
        mae = mfe = float("nan")
        if len(held):
            lo_min, hi_max = held["low"].min(), held["high"].max()
            if np.isfinite(lo_min):
                mae = (float(lo_min) / entry_fill - 1.0) * 100.0
            if np.isfinite(hi_max):
                mfe = (float(hi_max) / entry_fill - 1.0) * 100.0

        # Per-session marks while the position is open, so the portfolio pass
        # can build a genuine daily NAV instead of a realised-only pseudo-path
        # (audit finding 6). The final session is carried at the exit fill.
        mtm = []
        for _, b in held.iterrows():
            px = (exit_fill if b["trade_date"] == exit_date
                  else float(b["close"]))
            if np.isfinite(px):
                mtm.append((b["trade_date"], float(px)))

        trades.append({
            **{k: s[k] for k in ("symbol", "signal_date", "option_type",
                                 "expiry", "strike", "dte", "level", "spot",
                                 "oi_lots", "oi_change_pct", "wall_ratio",
                                 "volume_lots", "volume_mult", "spot_move_pct")},
            "entry_date": entry_date, "exit_date": exit_date,
            "entry_price": entry_fill, "exit_price": exit_fill,
            "raw_entry": raw_entry, "stop": stop,
            "risk_per_unit": risk_per_unit, "lot_size": lot,
            "exit_reason": reason, "mae_pct": mae, "mfe_pct": mfe,
            "signal_volume_lots": s["volume_lots"],
            "mtm": mtm,
        })
    return trades


# ── portfolio pass (sizing, concurrency, capital) ──────────────────────────
def _entry_order(t: pd.DataFrame, cfg: GammaConfig) -> pd.DataFrame:
    """Order candidates within a session using ONLY entry-time information.

    Audit finding 2: the previous code sorted by ``symbol``, so whenever a
    daily or concurrency cap bound, alphabetically earlier symbols were taken.
    That is an arbitrary, economically meaningless selection rule, and the
    randomised-order study showed the capital result's *sign* depended on it.

    ``entry_rank`` is pre-registered and uses only data known before the fill:
      ``volume``    - most liquid contract first (the defensible default)
      ``wall``      - strongest OI wall first
      ``oi_drop``   - fastest unwinding first
      ``random``    - seeded shuffle, used to bound the ordering sensitivity
      ``symbol``    - the old alphabetical behaviour, kept only for comparison
    """
    if cfg.entry_rank == "random":
        rng = np.random.default_rng(cfg.seed)
        t = t.assign(_k=rng.random(len(t)))
        return t.sort_values(["entry_date", "_k"]).drop(columns="_k")
    if cfg.entry_rank == "symbol":
        return t.sort_values(["entry_date", "symbol", "strike"])
    col = {"volume": "signal_volume_lots", "wall": "wall_ratio",
           "oi_drop": "oi_change_pct"}.get(cfg.entry_rank, "signal_volume_lots")
    if col not in t.columns:
        return t.sort_values(["entry_date", "symbol", "strike"])
    asc = (col == "oi_change_pct")            # most negative OI change first
    return t.sort_values(["entry_date", col, "symbol"],
                         ascending=[True, asc, True])


def run_portfolio(trades: List[Dict], cfg: GammaConfig
                  ) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """Event-driven portfolio pass: sizing, concurrency, cash and NAV.

    AUDIT FINDING 1 (the reason this is an event loop and not a row loop).
    ----------------------------------------------------------------------
    The previous implementation did ``equity += net`` at the moment a trade was
    *entered*, using that trade's eventual exit P&L. Every later candidate --
    including ones entering the same session, before the first had closed --
    was then sized from an equity figure that embedded an outcome not yet
    known. That is straightforward look-ahead in the capital path.

    This version processes one session at a time:

      1. settle every position whose exit date is strictly BEFORE this session
         (their P&L is genuinely known at this session's open);
      2. compute NAV = cash + mark of still-open positions at the last close;
      3. size and fill every entry for this session against that one frozen
         pre-entry NAV, debiting premium from cash as each fill is taken;
      4. record end-of-session NAV for the drawdown series.

    A position whose exit date IS this session is still open at this session's
    open, so it continues to consume a concurrency slot (the old code released
    it a session early).
    """
    rej: Dict[str, int] = {}

    def _rej(k):
        rej[k] = rej.get(k, 0) + 1

    if not trades:
        return pd.DataFrame(), rej, pd.DataFrame()

    t = _entry_order(pd.DataFrame(trades), cfg)
    if "mtm" not in t.columns:
        t["mtm"] = [[] for _ in range(len(t))]
    t["mtm"] = t["mtm"].apply(lambda m: m if isinstance(m, list) else [])
    unit = (cfg.sizing == "unit")

    cash = float(cfg.starting_capital)
    realised = 0.0
    open_pos: List[Dict] = []
    rows: List[Dict] = []
    nav_rows: List[Dict] = []

    by_date = [(d, g) for d, g in t.groupby("entry_date", sort=True)]
    entries = dict(by_date)
    # The NAV series must cover EVERY session a position is open, not just
    # entry and exit sessions, or a position that collapses mid-hold and
    # recovers would be invisible to the drawdown calculation.
    all_dates = set(entries.keys())
    all_dates.update(t["exit_date"].tolist())
    for m in t["mtm"]:
        for d, _px in (m or []):
            all_dates.add(d)
    all_dates = sorted(all_dates)

    def mark(pos: Dict, on: str) -> float:
        """Last known mark for an open position at or before session ``on``."""
        px = pos["entry_price"]
        for d, p in pos["mtm"]:
            if d <= on:
                px = p
            else:
                break
        return px * pos["qty"]

    ruined = False
    for day in all_dates:
        if ruined:
            break
        # 1. settle exits that completed strictly before this session
        still = []
        for pos in open_pos:
            if pos["exit_date"] < day:
                cash += pos["exit_price"] * pos["qty"] - pos["charges"]
                realised += pos["net_pnl"]
            else:
                still.append(pos)
        open_pos = still

        # 2. one frozen pre-entry NAV for every fill in this session
        nav = cash + sum(mark(p, day) for p in open_pos)

        n_today = 0
        for _, r in entries.get(day, pd.DataFrame()).iterrows():
            if len(open_pos) >= cfg.max_concurrent:
                _rej("max_concurrent")
                continue
            if n_today >= cfg.max_trades_per_day:
                _rej("max_trades_per_day")
                continue

            lot = float(r["lot_size"])
            entry = float(r["entry_price"])
            risk_u = float(r["risk_per_unit"])
            cost_per_lot = entry * lot
            risk_per_lot = risk_u * lot
            if cost_per_lot <= 0 or risk_per_lot <= 0:
                _rej("bad_lot")
                continue

            notional_cap = int((nav * cfg.max_position_pct / 100.0) // cost_per_lot)

            if unit:
                lots = 1
            elif cfg.sizing == "fixed_capital":
                lots = min(int(cfg.fixed_notional // cost_per_lot), notional_cap)
            elif cfg.sizing == "compounding":
                lots = notional_cap
            else:                                 # fixed_risk
                lots = int((nav * cfg.risk_pct / 100.0) // risk_per_lot)
                lots = min(lots, notional_cap)

            # Indivisible lots. AUDIT FINDING 3: allowing one lot up to
            # ``max_trade_risk_pct`` means this is NOT a strict risk_pct model,
            # so it is reported under its own name and can be switched off.
            over_budget = False
            if lots < 1 and not unit:
                if (cfg.allow_single_lot
                        and risk_per_lot <= nav * cfg.max_trade_risk_pct / 100.0
                        and cost_per_lot <= nav * cfg.max_position_pct / 100.0):
                    lots = 1
                    over_budget = True
                else:
                    _rej("lot_unaffordable")
                    continue

            vol_cap = int(float(r["signal_volume_lots"]) *
                          cfg.max_volume_participation / 100.0)
            if vol_cap < 1:
                _rej("illiquid_vol_cap")
                continue
            lots = min(lots, vol_cap)
            if lots < 1:
                _rej("zero_lots")
                continue

            qty = int(lots * lot)
            premium = entry * qty
            # Long option premium is paid from CASH at entry. In "unit" mode
            # the cash CHECK is skipped (capital must never bind, by design)
            # but the accounting still runs, so the NAV series stays coherent.
            if not unit and premium > cash:
                _rej("insufficient_cash")
                continue

            gross = (float(r["exit_price"]) - entry) * qty
            ch = (C.option_charges(entry, float(r["exit_price"]), qty,
                                   day, r["exit_date"])["total"]
                  if cfg.apply_costs else 0.0)
            net = gross - ch

            cash -= premium
            pos = {"exit_date": r["exit_date"], "qty": qty,
                   "entry_price": entry, "exit_price": float(r["exit_price"]),
                   "charges": ch, "net_pnl": net, "mtm": r.get("mtm") or []}
            open_pos.append(pos)
            n_today += 1

            rows.append({**{k: v for k, v in r.items() if k != "mtm"},
                         "lots": lots, "qty": qty, "gross_pnl": gross,
                         "charges": ch, "net_pnl": net,
                         "risk_pct_of_nav": round(100.0 * risk_per_lot * lots /
                                                  nav, 4) if nav > 0 else None,
                         "over_risk_budget": over_budget,
                         "nav_at_entry": nav})

        # 4. end-of-session NAV for the drawdown series
        eod = cash + sum(mark(p, day) for p in open_pos)
        nav_rows.append({"date": day, "cash": cash, "nav": eod,
                         "open_positions": len(open_pos),
                         "realised": realised})
        if not unit and eod <= 0:
            ruined = True
            _rej("ruin")

    # settle whatever is still open at the end of the run
    for pos in open_pos:
        cash += pos["exit_price"] * pos["qty"] - pos["charges"]
        realised += pos["net_pnl"]
    if nav_rows:
        nav_rows[-1].update({"cash": cash, "nav": cash, "open_positions": 0,
                             "realised": realised})

    out = pd.DataFrame(rows)
    if len(out):
        # equity_after must follow EXIT chronology, since that is when P&L is
        # actually realised (audit finding 6).
        out = out.sort_values("exit_date").reset_index(drop=True)
        out["equity_after"] = cfg.starting_capital + out["net_pnl"].cumsum()
    return out, rej, pd.DataFrame(nav_rows)


# ── driver ─────────────────────────────────────────────────────────────────
def universe_symbols(cfg: GammaConfig, panel: pd.DataFrame) -> List[str]:
    if cfg.symbols:
        return list(cfg.symbols)
    p = panel
    if cfg.universe == "index":
        p = p[p["is_index"]]
    elif cfg.universe == "stock":
        p = p[~p["is_index"]]
    return sorted(p["symbol"].unique().tolist())


# Signal-stage parameters. Two configs sharing these produce identical
# candidate trades, so the expensive stage can be cached and reused across
# sizing models, regime filters and IS/OOS splits.
_SIGNAL_KEYS = (
    "start", "end", "pivot_k", "level_lookback", "level_cluster_pct",
    "level_min_touches", "level_band_pct", "near_level_pct", "wall_ratio",
    "wall_search_pct", "max_walls_scanned", "chain_width", "oi_decline_pct",
    "volume_mult", "vol_lookback", "price_move_pct", "min_dte", "max_dte",
    "use_nearest_expiry", "min_option_price", "min_volume_lots", "min_oi_lots",
    "stop_swing_k", "stop_swing_lookback", "stop_max_pct", "stop_min_pct",
    "skip_if_stop_above_entry", "stop_trigger", "exit_variant",
    "max_hold_days", "expiry_settle_mode", "slippage_pct",
    "placebo_random_strike", "disable_oi_condition", "lookahead_probe", "seed",
)

CACHE_DIR = os.path.join(D.DATA_DIR, "cache")


def signal_fingerprint(cfg: GammaConfig) -> str:
    """Cache key covering EVERYTHING that can change the candidate set.

    AUDIT FINDING 14: hashing config fields alone let a result silently reuse
    candidates produced by older signal/exit code, and identified custom
    universes only as "sym<N>", so two different symbol lists of the same
    length collided. The key now also covers the source of the modules that
    actually generate candidates, plus the explicit symbol list.
    """
    import hashlib
    d = cfg.to_dict()
    blob = {k: d[k] for k in _SIGNAL_KEYS}
    blob["symbols"] = sorted(cfg.symbols) if cfg.symbols else None
    blob["universe"] = cfg.universe
    h = hashlib.md5()
    for mod in ("signals.py", "backtest.py", "data.py"):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), mod)
        try:
            with open(p, "rb") as f:
                h.update(f.read())
        except OSError:
            pass
    blob["code"] = h.hexdigest()[:12]
    return hashlib.md5(json.dumps(blob, sort_keys=True).encode()).hexdigest()[:16]


_W: Dict = {}


def _init_worker(cfg_d: Dict, panel_path: str) -> None:
    _W["cfg"] = GammaConfig(**cfg_d)
    _W["panel"] = pd.read_parquet(panel_path)
    _W["sessions"] = sorted(_W["panel"]["trade_date"].unique().tolist())


def _symbol_worker(sym: str) -> List[Dict]:
    """Signals + un-sized candidate trades for one symbol (parallel-safe)."""
    cfg = _W["cfg"]
    panel = _W["panel"]
    try:
        opt = D.load_symbol(sym)
        if opt.empty:
            return []
        opt = opt[(opt["trade_date"] >= cfg.start) & (opt["trade_date"] <= cfg.end)]
        und = panel[panel["symbol"] == sym]
        if opt.empty or und.empty:
            return []
        opt = prepare_symbol(opt)
        # Stable across processes: Python's hash() is salted per interpreter,
        # which made the placebo runs non-reproducible (audit finding 14).
        import hashlib as _hl
        _sh = int(_hl.md5(sym.encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(_sh ^ cfg.seed)
        sigs = signals_for_symbol(sym, opt, und, cfg, rng)
        if not sigs:
            return []
        by_c = {k: g.sort_values("trade_date") for k, g in
                opt.groupby(["expiry", "strike", "option_type"], sort=False)}
        return simulate_trades(sigs, by_c, cfg, _W["sessions"], {},
                               und_close=dict(zip(und["trade_date"],
                                                  und["close"])))
    except Exception as exc:                      # keep one bad symbol local
        print("  !! %s: %s" % (sym, exc), flush=True)
        return []


def _mtm_encode(df: pd.DataFrame) -> pd.DataFrame:
    """Serialise the per-session mark list so parquet can store it."""
    if "mtm" not in df.columns:
        return df
    out = df.copy()
    out["mtm"] = out["mtm"].apply(
        lambda m: json.dumps([[d, float(p)] for d, p in (m or [])]))
    return out


def _mtm_decode(df: pd.DataFrame) -> pd.DataFrame:
    if "mtm" not in df.columns:
        return df
    def _d(v):
        if isinstance(v, list):
            return [tuple(x) for x in v]
        if isinstance(v, str) and v:
            return [tuple(x) for x in json.loads(v)]
        return []
    df["mtm"] = df["mtm"].apply(_d)
    return df


def candidate_trades(cfg: GammaConfig, workers: int = 7,
                     use_cache: bool = True, verbose: bool = True) -> pd.DataFrame:
    """Un-sized candidate trades for the whole universe (regime-agnostic).

    The regime filter is deliberately NOT applied here so that filtered and
    unfiltered results can be compared from one cached candidate set.
    """
    os.makedirs(CACHE_DIR, exist_ok=True)
    fp = signal_fingerprint(cfg)
    uni = cfg.universe if not cfg.symbols else "sym%d" % len(cfg.symbols)
    path = os.path.join(CACHE_DIR, "cand_%s_%s.parquet" % (uni, fp))
    if use_cache and os.path.exists(path):
        if verbose:
            print("  [cache] %s" % os.path.basename(path), flush=True)
        return _mtm_decode(pd.read_parquet(path))

    panel_path = os.path.join(D.PARQ, "underlying_panel.parquet")
    panel = pd.read_parquet(panel_path)
    panel = panel[(panel["trade_date"] >= cfg.start) & (panel["trade_date"] <= cfg.end)]
    syms = universe_symbols(cfg, panel)
    if verbose:
        print("  scanning %d symbols on %d workers" % (len(syms), workers), flush=True)

    rows: List[Dict] = []
    if workers <= 1:
        _init_worker(cfg.to_dict(), panel_path)
        for n, s in enumerate(syms, 1):
            rows.extend(_symbol_worker(s))
            if verbose and n % 50 == 0:
                print("    %d/%d  cand=%d" % (n, len(syms), len(rows)), flush=True)
    else:
        import multiprocessing as mp
        ctx = mp.get_context("fork")
        with ctx.Pool(workers, initializer=_init_worker,
                      initargs=(cfg.to_dict(), panel_path)) as pool:
            for n, res in enumerate(pool.imap_unordered(_symbol_worker, syms, 4), 1):
                rows.extend(res)
                if verbose and n % 50 == 0:
                    print("    %d/%d  cand=%d" % (n, len(syms), len(rows)), flush=True)

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values(["entry_date", "symbol", "strike"]).reset_index(drop=True)
    _mtm_encode(df).to_parquet(path, index=False)
    if verbose:
        print("  cached %d candidates -> %s" % (len(df), os.path.basename(path)),
              flush=True)
    return df


def run(cfg: GammaConfig, verbose: bool = True, workers: int = 7,
        cand: Optional[pd.DataFrame] = None) -> Dict:
    if cand is None:
        cand = candidate_trades(cfg, workers=workers, verbose=verbose)
    panel = pd.read_parquet(os.path.join(D.PARQ, "underlying_panel.parquet"))
    panel = panel[(panel["trade_date"] >= cfg.start) & (panel["trade_date"] <= cfg.end)]
    sessions = sorted(panel["trade_date"].unique().tolist())

    c = cand
    if not c.empty:
        c = c[(c["entry_date"] >= cfg.start) & (c["entry_date"] <= cfg.end)]
    if cfg.regime_filter and not c.empty:
        rmap = R.build_regime_map(panel, cfg.regime_symbol,
                                  cfg.supertrend_period, cfg.supertrend_mult)
        keep = [R.aligned(rmap.get(sd), ot)
                for sd, ot in zip(c["signal_date"], c["option_type"])]
        c = c[pd.Series(keep, index=c.index)]

    df, rej, nav = run_portfolio(c.to_dict("records"), cfg)
    return {"config": cfg.to_dict(), "candidate_trades": int(len(c)),
            "trades": df, "rejections": rej, "sessions": len(sessions),
            "nav": nav}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="all")
    ap.add_argument("--start", default="2021-01-01")
    ap.add_argument("--end", default="2026-09-18")
    ap.add_argument("--exit-variant", default="stop_2d")
    ap.add_argument("--sizing", default="fixed_risk")
    ap.add_argument("--regime", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--symbols", default=None)
    a = ap.parse_args()
    cfg = GammaConfig(universe=a.universe, start=a.start, end=a.end,
                      exit_variant=a.exit_variant, sizing=a.sizing,
                      regime_filter=a.regime,
                      symbols=a.symbols.split(",") if a.symbols else None)
    res = run(cfg)
    import metrics as M
    st = M.summarise(res["trades"], cfg.starting_capital)
    print(json.dumps({k: v for k, v in st.items()
                      if not isinstance(v, dict)}, indent=2, default=str))
    if a.out:
        res["trades"].to_csv(a.out, index=False)
        print("wrote", a.out)


if __name__ == "__main__":
    main()
