"""
vrp_paper.py -- paper engine for the VRP-gated iron condor (BANKNIFTY).

Rules from vrp_backtest.py, re-checked on cleaned data in
research_lab/vrp_clean_check/ (2026-10-29):
  * nearest expiry with 2-8 calendar days left, at most one open condor per index
  * enter only if ATM implied vol - 20-day realized vol >= 5 vol points
  * short call/put ~1.0 SD from spot, long wings a further ~0.5 SD out
    (SD = expected move to expiry from ATM IV)
  * exit at a loss of 2x the credit received, otherwise hold to expiry

What the clean-data check found, and how this engine responds:
  * the edge is not a bad-print artefact, but it is thin, comes mostly from a few
    high-VRP stress months, and the live instrument (monthly-only BANKNIFTY) has
    only ~8 trades of history -> this book is DATA COLLECTION, judge it slowly
  * the backtest's one bad-print trade bought a wing at a stale 0.10 print ->
    every leg must be tradable (volume, OI, two-sided quote, LTP inside the touch)
    and fills are executable: SELL at min(ltp*0.99, bid), BUY at max(ltp*1.01, ask)
  * a one-day delay costs most of the edge -> enter only inside the scheduled
    14:40-15:10 window, never carry a missed signal to the next session
  * the gate compares calendar-day IV with trading-day RV -> both VRP measures are
    logged on every evaluation (gate still uses the calendar one, as validated)
  * the backtest used end-of-day settles -> an EOD snapshot is logged next to the
    14:45 one so the gap between them can be measured

Fidelity to the validated rule (fixed after the 2026-10-29 code review):
  * stop checked ONCE a day at the close (15:25 run), from the day after entry, never
    on expiry day -- the backtest checked daily settles; intraday runs only mark
  * expiry settles on the index's official close for the expiry date (daily candle),
    not a 15:25 snapshot
  * risk sizing never skips a signal (at least one lot), as in the backtest -- but since
    2026-11-04 the lots are capped by real margin (P5 portfolio, below), which can skip
  * the chain is widened when high IV puts the 1.5 SD wing beyond +/-30 strikes, and
    a trade is skipped if any strike lands far from its SD target
  * no-arb screen is the validated one from research_lab/vrp_clean_check/vcc_lib.py

Separate ledger ~/vrp_paper_trading.db -- the existing debit-spread book is untouched.

Commands
  trade [--force]  look for a new condor (inside the entry window unless --force)
  manage           mark open condors, apply the stop, settle at expiry
  log_eod          record an end-of-day IV/RV/VRP snapshot (no trading)
  status           open and closed condors, recent signal log

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 vrp_lab/vrp_paper.py status
"""
import os
import sys
import json
import math
import sqlite3
import argparse
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import numpy as np

import options_chain as oc
from gamma_lab.costs import option_charges, apply_slippage

DB = os.path.expanduser("~/vrp_paper_trading.db")
# NIFTY removed 2026-10-29: its edge only appears at exactly VRP 0.05 and is not
# significant on cleaned data. BANKNIFTY holds at every gate 0.03-0.10.
UNDERLYINGS = ["BANKNIFTY"]
RATE = 0.065
VRP_MIN = 0.05
DTE_MIN, DTE_MAX = 2, 8
SHORT_SD, WING_SD = 1.0, 0.5
STOP_MULT = 2.0
SLIPPAGE_PCT = 1.0
# P5 portfolio sizing (research_lab/round3/portfolio, owner-approved 2026-11-04). The condor
# sleeve holds Rs2L of cash margin; in a month the momentum book (momentum_lab) holds no stocks,
# its cash is extra margin for a condor that expires within that month (released before the
# next momentum rebalance). Risk RISK_FRAC of that margin capital, then cap the lots so the
# conservative peak margin fits, and SKIP if one lot does not: since Nov-2024 one BANKNIFTY lot
# needs ~Rs1.45-1.8L on expiry day, so the condor mostly trades in momentum-cash months.
# The momentum book's idle cash sits in a liquid fund (it earns LIQUID_YIELD there), so as margin
# it counts after the usual collateral haircut on pledged liquid-fund units.
# DEVIATION from the P5 spec (report section 4): the 50/50 split is NOT restored every January --
# each sleeve compounds on its own (reviewed 2026-11-04: changes no decision until the total
# passes ~Rs2.9L with the gains in the momentum half). Revisit if a sleeve drifts >20% from half.
CONDOR_CAPITAL = 200_000.0   # P5 condor half of Rs4L (was 1L until 2026-11-05)
LIQUID_COLLATERAL_HAIRCUT = 0.10
RISK_FRAC = 0.075
EXPIRY_ELM_FROM = "2024-11-20"   # SEBI: extra 2% exposure margin per short leg on expiry day
MOMENTUM_DB = os.path.expanduser("~/momentum_paper_trading.db")
CHAIN_WIDTH = 30             # strikes each side of ATM to fetch
SETTLE_AFTER = (15, 40)      # on expiry day, settle at the official close after this time
STOP_CHECK_AFTER = (15, 20)  # stop is checked once a day at the close (validated rule)
ENTRY_WINDOW = ((14, 40), (15, 10))
TICK = 0.05
PCP_TOL = 0.01               # strike's put-call-parity spot must be within 1% of the forward
ATM_MAX_DIST = 0.01          # clean ATM strike must be within 1% of spot
ARB_ABS, ARB_REL = 1.0, 0.05  # no-arb tolerance: 1 point + 5% of price
SESSION_MINUTES = 375        # 09:15-15:30


def _connect():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS vrp_positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, underlying TEXT, expiry TEXT,
        status TEXT, lots INTEGER, lot_size INTEGER, units INTEGER,
        net_credit REAL, width REAL, max_loss REAL,
        iv REAL, rv REAL, vrp REAL, spot_entry REAL, entry_time TEXT,
        legs TEXT, exit_time TEXT, exit_reason TEXT, spot_exit REAL,
        gross REAL, charges REAL, net REAL)""")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(vrp_positions)")}
    if "vrp_td" not in cols:
        conn.execute("ALTER TABLE vrp_positions ADD COLUMN vrp_td REAL")
    conn.execute("""CREATE TABLE IF NOT EXISTS vrp_signals (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, phase TEXT, underlying TEXT,
        expiry TEXT, dte INTEGER, spot REAL, atm REAL, iv REAL, iv_td REAL, rv REAL,
        vrp REAL, vrp_td REAL, decision TEXT)""")
    conn.commit()
    return conn


def realized_vol(underlying, n=20):
    c = oc.get_underlying_candles(underlying, days=60, interval="1d")
    if c is None or len(c) < n + 1:
        return None
    r = np.log(c["Close"] / c["Close"].shift(1)).dropna().tail(n)
    return float(r.std() * math.sqrt(252))


def trading_years(expiry_iso, now=None):
    """Time to expiry in trading years (weekdays / 252), the unit RV is measured in."""
    now = now or datetime.now()
    exp = date.fromisoformat(expiry_iso)
    full_days = int(np.busday_count(now.date() + timedelta(days=1), exp + timedelta(days=1)))
    close = now.replace(hour=15, minute=30, second=0, microsecond=0)
    # fraction of today's session still to trade: 1 before the open, 0 after the close
    today_left = min(max((close - now).total_seconds() / 60.0, 0.0) / SESSION_MINUTES, 1.0) \
        if now.weekday() < 5 else 0.0
    return max(full_days + today_left, 1.0 / SESSION_MINUTES) / 252.0


# ── quote hygiene ─────────────────────────────────────────────────────────────

def _q(entry):
    return (entry or {}).get("quote") or {}


def _f(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def tradable(entry, require_touch=True):
    """Traded today, has open interest, a two-sided quote, and an LTP inside the touch.
    require_touch=False (post-close snapshots only) drops the quote requirement,
    because the order book may be cleared after 15:30."""
    q = _q(entry)
    ltp, bid, ask = _f(q.get("ltp")), _f(q.get("bid")), _f(q.get("ask"))
    if not ltp or ltp <= 0 or not _f(q.get("volume")) or not _f(q.get("oi")):
        return False
    if not require_touch:
        return True
    if bid is None or ask is None or not (0 < bid <= ask):
        return False
    return bid - TICK <= ltp <= ask + TICK


# No-arbitrage screen ported from research_lab/vrp_clean_check/vcc_lib.py (noarb_ok),
# the filter the clean-data recheck validated: static bounds, vertical-spread bounds
# and convexity, removing the print with the most violations first and distrusting
# the thinner print on ties.
LB_TOL = 0.003               # static lower-bound tolerance, fraction of spot


def _violations(k, x, disc, sgn):
    n = len(k)
    cnt = np.zeros(n)
    tot = 0
    if n >= 2:
        dk, dx = np.diff(k), np.diff(x)
        tol2 = ARB_ABS + ARB_REL * np.maximum(x[:-1], x[1:])
        bad2 = (sgn * dx > tol2) | ((-sgn * dx - dk * disc) > tol2)
        cnt[:-1] += bad2
        cnt[1:] += bad2
        tot += int(bad2.sum())
    if n >= 3:
        w = (k[2:] - k[1:-1]) / (k[2:] - k[:-2])
        conv = (x[1:-1] - (w * x[:-2] + (1 - w) * x[2:])) > (ARB_ABS + ARB_REL * x[1:-1])
        cnt[:-2] += conv
        cnt[1:-1] += conv
        cnt[2:] += conv
        tot += int(conv.sum())
    return cnt, tot


def noarb_keep(prices, S, disc, otype):
    """prices: {strike: (price, volume)} -> set of strikes that survive the screen."""
    if not prices:
        return set()
    K = np.array(sorted(prices), dtype=float)
    X = np.array([prices[k][0] for k in K], dtype=float)
    V = np.array([prices[k][1] for k in K], dtype=float)
    is_call = otype == "CE"
    if is_call:
        lb, ub = np.maximum(S - K * disc, 0.0) - LB_TOL * S, np.full(len(K), S)
    else:
        lb, ub = np.maximum(K * disc - S, 0.0) - LB_TOL * S, K * disc
    ok = (X >= lb) & (X <= ub + 1e-9)
    sgn = 1.0 if is_call else -1.0
    for _ in range(len(K)):
        idx = np.flatnonzero(ok)
        if len(idx) < 2:
            break
        cnt, tot = _violations(K[idx], X[idx], disc, sgn)
        if tot == 0:
            break
        cand = np.flatnonzero(cnt == cnt.max())
        if len(cand) > 1:
            v = V[idx[cand]]
            cand = cand[v == v.min()]
        if len(cand) > 1:
            left = np.array([_violations(K[np.delete(idx, j)], X[np.delete(idx, j)], disc, sgn)[1]
                             for j in cand])
            cand = cand[left == left.min()]
        ok[idx[cand[0]]] = False
    return {float(k) for k in K[ok]}


def clean_strikes(rows, S, T, require_touch=True):
    """Return (clean_CE, clean_PE, forward) for a build_chain() row map, or a reason string."""
    disc = math.exp(-RATE * T)
    both = [k for k, r in rows.items()
            if tradable(r["CE"], require_touch) and tradable(r["PE"], require_touch)]
    if len(both) < 3:
        return "fewer than 3 two-sided tradable strikes"
    implied = {k: _f(_q(rows[k]["CE"])["ltp"]) - _f(_q(rows[k]["PE"])["ltp"]) + k * disc for k in both}
    near = sorted(both, key=lambda k: abs(_f(_q(rows[k]["CE"])["ltp"]) - _f(_q(rows[k]["PE"])["ltp"])))[:5]
    F = float(np.median([implied[k] for k in near]))
    out = {}
    for ot in ("CE", "PE"):
        ok = {}
        for k, r in rows.items():
            if not tradable(r[ot], require_touch):
                continue
            if k in implied and abs(implied[k] / F - 1) > PCP_TOL:
                continue        # two-sided strike whose parity is off -> one side is stale
            q = _q(r[ot])
            ok[k] = (_f(q["ltp"]), _f(q.get("volume")) or 0.0)
        out[ot] = noarb_keep(ok, S, disc, ot)
    return out["CE"], out["PE"], F


def _nearest(strikes, target):
    return min(strikes, key=lambda k: abs(k - target))


def _beyond(strikes, ref, target, direction):
    cand = [k for k in strikes if (k - ref) * direction > 0]
    return min(cand, key=lambda k: abs(k - target)) if cand else None


def _fill(entry, side):
    """Executable paper fill: SELL at min(ltp*0.99, bid) rounded DOWN to the tick,
    BUY at max(ltp*1.01, ask) rounded UP to the tick."""
    q = _q(entry)
    ltp, bid, ask = _f(q["ltp"]), _f(q["bid"]), _f(q["ask"])
    if side == "SELL":
        px = min(apply_slippage(ltp, SLIPPAGE_PCT, "SELL"), bid)
        return math.floor(px / TICK + 1e-9) * TICK
    px = max(apply_slippage(ltp, SLIPPAGE_PCT, "BUY"), ask)
    return math.ceil(px / TICK - 1e-9) * TICK


# ── signal evaluation (shared by trade and log_eod) ──────────────────────────

def _price_chain(und, exp, width, require_touch):
    """Fetch + clean a chain. Returns (S, rows, cce, cpe, atm) or a reason string."""
    chain = oc.build_chain(und, exp, width=width)
    if not chain.get("quotes_available") or not chain.get("spot"):
        return "no live quotes (broker session?)"
    S = float(chain["spot"])
    rows = {r["strike"]: r for r in chain["rows"]}
    cleaned = clean_strikes(rows, S, oc.years_to_expiry(exp), require_touch)
    if isinstance(cleaned, str):
        return cleaned
    cce, cpe, _F = cleaned
    common = sorted(cce & cpe)
    if not common:
        return "no clean two-sided strike"
    atm = _nearest(common, S)
    if abs(atm / S - 1) > ATM_MAX_DIST:
        return f"clean ATM {atm:.0f} is >1% from spot {S:,.0f}"
    return S, rows, cce, cpe, atm


def evaluate(und, require_touch=True):
    """Price the gate for the nearest eligible expiry. Returns a dict; 'reason' set if unusable."""
    today = date.today()
    exps = [e for e in oc.get_expiries(und)
            if DTE_MIN <= (date.fromisoformat(e) - today).days <= DTE_MAX]
    if not exps:
        return {"reason": f"no expiry {DTE_MIN}-{DTE_MAX} days out"}
    exp = exps[0]
    dte = (date.fromisoformat(exp) - today).days
    base = {"expiry": exp, "dte": dte}
    priced = _price_chain(und, exp, CHAIN_WIDTH, require_touch)
    if isinstance(priced, str):
        return {"reason": priced, **base}
    S, rows, cce, cpe, atm = priced
    T, T_td = oc.years_to_expiry(exp), trading_years(exp)
    px = {ot: _f(_q(rows[atm][ot])["ltp"]) for ot in ("CE", "PE")}
    ivs = [v for v in (oc.implied_vol(px[ot], S, atm, T, RATE, ot) for ot in px) if v]
    ivs_td = [v for v in (oc.implied_vol(px[ot], S, atm, T_td, RATE, ot) for ot in px) if v]
    rv = realized_vol(und)
    if not ivs or rv is None:
        return {"reason": "could not compute IV/RV", **base, "spot": S, "atm": atm}
    iv = float(np.mean(ivs))
    iv_td = float(np.mean(ivs_td)) if ivs_td else None

    # High IV pushes the 1.5 SD wing beyond +/-CHAIN_WIDTH strikes; fetch wider so the
    # strikes picked are the validated ones, not just the furthest ones we happened to fetch.
    sd = S * iv * math.sqrt(max(dte, 1) / 365.0)
    step = oc.strike_step(und, exp) or 100.0
    need = int(math.ceil((SHORT_SD + WING_SD) * sd * 1.2 / step)) + 3
    if need > CHAIN_WIDTH:
        wider = _price_chain(und, exp, need, require_touch)
        if isinstance(wider, str):
            return {"reason": "wider chain: " + wider, **base, "spot": S, "atm": atm}
        S, rows, cce, cpe, atm = wider
    return dict(reason=None, **base, spot=S, atm=atm, rows=rows, cce=cce, cpe=cpe, step=step,
                iv=iv, iv_td=iv_td, rv=rv, vrp=iv - rv, vrp_td=(iv_td - rv) if iv_td else None)


def _log_signal(conn, und, phase, ev, decision):
    conn.execute("""INSERT INTO vrp_signals (ts, phase, underlying, expiry, dte, spot, atm, iv,
        iv_td, rv, vrp, vrp_td, decision) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (datetime.now().isoformat(timespec="seconds"), phase, und, ev.get("expiry"),
                  ev.get("dte"), ev.get("spot"), ev.get("atm"), ev.get("iv"), ev.get("iv_td"),
                  ev.get("rv"), ev.get("vrp"), ev.get("vrp_td"), decision))
    conn.commit()


def margin_peak(width, units, spot, expiry):
    """Conservative peak margin of one defined-risk condor held to expiry: SPAN proxy (wider
    wing width x units, credit not netted) + 2% of notional on each short leg, and another 2%
    per short leg on expiry day for expiries from EXPIRY_ELM_FROM."""
    notional = spot * units
    elm = 0.04 * notional + (0.04 * notional if expiry >= EXPIRY_ELM_FROM else 0.0)
    return width * units + elm


def sleeve_capital(conn):
    """The condor sleeve's margin cash: CONDOR_CAPITAL plus the net P&L of closed condors."""
    pnl = conn.execute("SELECT COALESCE(SUM(net), 0) FROM vrp_positions WHERE status='CLOSED'").fetchone()[0]
    return CONDOR_CAPITAL + float(pnl or 0.0)


def momentum_idle_cash(expiry, today=None):
    """Margin value of the momentum book's cash when it holds no tradeable stocks (frozen
    holdings excluded -- they are not cash and are never sold by a risk-off rebalance) AND the
    condor expires this month, else 0. Cash counts after LIQUID_COLLATERAL_HAIRCUT. Read-only;
    a missing or unreadable momentum ledger counts as 0."""
    today = today or date.today()
    if expiry[:7] != today.isoformat()[:7] or not os.path.exists(MOMENTUM_DB):
        return 0.0
    try:
        con = sqlite3.connect(f"file:{MOMENTUM_DB}?mode=ro", uri=True)
        try:
            held = con.execute("SELECT COUNT(*) FROM mom_holdings WHERE shares > 0 "
                               "AND COALESCE(frozen, 0) = 0").fetchone()[0]
            row = con.execute("SELECT value FROM mom_settings WHERE key='cash'").fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return 0.0
    return 0.0 if held or not row else max(float(row[0]), 0.0) * (1 - LIQUID_COLLATERAL_HAIRCUT)


def p5_lots(capital, max_loss_unit, lot, width, spot, expiry):
    """P5 sizing: risk RISK_FRAC of the margin capital (never below one lot, as validated), then
    step down until the conservative peak margin fits; 0 = one lot does not fit (no trade)."""
    lots = max(1, int(round(RISK_FRAC * capital / (max_loss_unit * lot))))
    while lots > 0 and margin_peak(width, lots * lot, spot, expiry) > capital:
        lots -= 1
    return lots


def _in_window(now=None):
    now = now or datetime.now()
    (h0, m0), (h1, m1) = ENTRY_WINDOW
    return now.weekday() < 5 and (h0, m0) <= (now.hour, now.minute) <= (h1, m1)


def try_open(conn, und, force=False):
    if conn.execute("SELECT 1 FROM vrp_positions WHERE underlying=? AND status='OPEN'",
                    (und,)).fetchone():
        return f"{und}: condor already open"
    if not force and not _in_window():
        return f"{und}: outside entry window {ENTRY_WINDOW} -- not entering (no carry-over)"
    ev = evaluate(und)
    if ev["reason"]:
        _log_signal(conn, und, "ENTRY", ev, "SKIP: " + ev["reason"])
        return f"{und}: skip -- {ev['reason']}"
    vtd = f"{ev['vrp_td']*100:+.1f}" if ev["vrp_td"] is not None else "n/a"
    gate = (f"IV {ev['iv']:.1%} - RV {ev['rv']:.1%} = {ev['vrp']*100:+.1f} pts "
            f"(trading-day basis {vtd})")
    if ev["vrp"] < VRP_MIN:
        _log_signal(conn, und, "ENTRY", ev, "NO_SIGNAL")
        return f"{und}: no signal -- {gate} (< {VRP_MIN*100:.0f})"

    S, iv, dte, rows, cce, cpe = ev["spot"], ev["iv"], ev["dte"], ev["rows"], ev["cce"], ev["cpe"]
    sd = S * iv * math.sqrt(max(dte, 1) / 365.0)
    kcs, kps = _nearest(cce, S + SHORT_SD * sd), _nearest(cpe, S - SHORT_SD * sd)
    reason = None
    if kcs <= S or kps >= S:
        reason = "short strikes too close to spot"
    kcw = _beyond(cce, kcs, kcs + WING_SD * sd, +1)
    kpw = _beyond(cpe, kps, kps - WING_SD * sd, -1)
    if reason is None and (kcw is None or kpw is None):
        reason = "no clean wing strike in fetched chain"
    if reason is None:
        # nearest CLEAN strike may sit far from its target when strikes are filtered out;
        # that would be a different structure from the validated one, so skip instead
        tol = max(1.5 * ev["step"], 0.1 * sd)
        targets = ((kcs, S + SHORT_SD * sd), (kps, S - SHORT_SD * sd),
                   (kcw, kcs + WING_SD * sd), (kpw, kps - WING_SD * sd))
        off = [(k, t) for k, t in targets if abs(k - t) > tol]
        if off:
            reason = "strike too far from target: " + ", ".join(f"{k:.0f} vs {t:.0f}" for k, t in off)
    if reason:
        _log_signal(conn, und, "ENTRY", ev, "SIGNAL_SKIPPED: " + reason)
        return f"{und}: signal but {reason}"

    legs, credit = [], 0.0
    for k, ot, side in ((kcs, "CE", "SELL"), (kps, "PE", "SELL"),
                        (kcw, "CE", "BUY"), (kpw, "PE", "BUY")):
        c = rows[k][ot]
        fill = _fill(c, side)
        credit += fill if side == "SELL" else -fill
        legs.append(dict(token=str(c["token"]), tradingsymbol=c["tradingsymbol"],
                         strike=k, option_type=ot, side=side, entry=round(fill, 2)))
    width = max(kcw - kcs, kps - kpw)
    if credit <= 0 or credit >= width:
        _log_signal(conn, und, "ENTRY", ev, f"SIGNAL_SKIPPED: credit {credit:.2f} vs width {width}")
        return f"{und}: signal but bad credit {credit:.2f} for width {width}"

    lot = int(rows[ev["atm"]]["CE"]["lot_size"])
    max_loss_unit = width - credit
    # risk sizing as validated (never below one lot), then the P5 margin cap: the lots must
    # fit the margin capital; if one lot does not fit, there is no trade
    capital = sleeve_capital(conn) + momentum_idle_cash(ev["expiry"])
    lots = p5_lots(capital, max_loss_unit, lot, width, S, ev["expiry"])
    if lots == 0:
        need = margin_peak(width, lot, S, ev["expiry"])
        _log_signal(conn, und, "ENTRY", ev, f"SIGNAL_SKIPPED: margin -- 1 lot needs Rs{need:,.0f} > Rs{capital:,.0f}")
        return f"{und}: signal but 1 lot needs Rs{need:,.0f} margin, capital Rs{capital:,.0f}"
    units = lots * lot
    conn.execute("""INSERT INTO vrp_positions (underlying, expiry, status, lots, lot_size,
        units, net_credit, width, max_loss, iv, rv, vrp, vrp_td, spot_entry, entry_time, legs)
        VALUES (?,?,'OPEN',?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (und, ev["expiry"], lots, lot, units, credit, width, max_loss_unit * units,
                  iv, ev["rv"], ev["vrp"], ev["vrp_td"], S,
                  datetime.now().isoformat(timespec="seconds"), json.dumps(legs)))
    conn.commit()
    _log_signal(conn, und, "ENTRY", ev, "OPENED")
    return (f"{und}: OPENED condor {ev['expiry']}  {kpw:.0f}/{kps:.0f}P  {kcs:.0f}/{kcw:.0f}C  "
            f"credit {credit:.2f} x {units}  {gate}  max loss Rs{max_loss_unit*units:,.0f}")


def log_eod(conn, und):
    ev = evaluate(und, require_touch=False)     # order book may be cleared after 15:30
    _log_signal(conn, und, "EOD", ev, "EOD_SNAPSHOT" + (": " + ev["reason"] if ev["reason"] else ""))
    if ev["reason"]:
        return f"{und}: EOD snapshot -- {ev['reason']}"
    vtd = f"{ev['vrp_td']*100:+.1f}" if ev["vrp_td"] is not None else "n/a"
    return f"{und}: EOD snapshot IV {ev['iv']:.1%} RV {ev['rv']:.1%} VRP {ev['vrp']*100:+.1f} (td {vtd})"


# ── position management ──────────────────────────────────────────────────────

def _close(conn, pos, exits, reason, spot, executable=False):
    """exits: token -> exit price. executable=True means the prices are already
    bid/ask fills (no extra slippage); otherwise 1% adverse slippage is applied."""
    legs = json.loads(pos["legs"])
    units, gross, charges = pos["units"], 0.0, 0.0
    d_in = pos["entry_time"][:10]
    d_out = date.today().isoformat()
    for leg in legs:
        raw = float(exits[leg["token"]])
        sign = -1 if leg["side"] == "SELL" else 1
        if executable or raw <= 0:
            out = max(raw, 0.0)
        else:
            out = apply_slippage(raw, SLIPPAGE_PCT, "BUY" if sign < 0 else "SELL")
        gross += sign * (out - leg["entry"]) * units
        charges += option_charges(leg["entry"], out, units, d_in, d_out,
                                  side=leg["side"])["total"]
    net = gross - charges
    conn.execute("""UPDATE vrp_positions SET status='CLOSED', exit_time=?, exit_reason=?,
        spot_exit=?, gross=?, charges=?, net=? WHERE id=?""",
                 (datetime.now().isoformat(timespec="seconds"), reason, spot,
                  gross, charges, net, pos["id"]))
    conn.commit()
    return net


def close_prices(legs, quotes):
    """Executable cost to close: buy back shorts at the ask, sell wings at the bid.
    A wing that is quoted but has no bid is worth 0 to us (no buyer) -- that must
    never block a stop. A leg missing from the response entirely is a data failure,
    not a price, so the caller holds and retries."""
    px = {}
    for l in legs:
        if l["token"] not in quotes:
            return None
        q = quotes[l["token"]] or {}
        if l["side"] == "SELL":
            ask = _f(q.get("ask"))
            if not ask or ask <= 0:
                return None
            px[l["token"]] = ask
        else:
            bid = _f(q.get("bid"))
            px[l["token"]] = bid if bid and bid > 0 else 0.0
    return px


def settlement_spot(und, exp):
    """Official close of the index on expiry day, from daily candles (dates normalised
    to IST -- the feed stamps some bars 18:30 UTC, see AGENTS.md trap 13). Falls back
    to the post-close spot only on expiry day itself. Returns (price, source)."""
    c = oc.get_underlying_candles(und, days=30, interval="1d")
    if c is not None and len(c):
        idx = c.index
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_convert("Asia/Kolkata")
        days = [d.isoformat() for d in idx.date]
        if exp.isoformat() in days:
            return float(c["Close"].iloc[days.index(exp.isoformat())]), "candle"
    if date.today() == exp:
        spot = oc.get_spot(und)
        if spot is not None:
            return float(spot), "spot"
    return None, None


def manage(conn, now=None):
    msgs = []
    now = now or datetime.now()
    hm = (now.hour, now.minute)
    for pos in conn.execute("SELECT * FROM vrp_positions WHERE status='OPEN'").fetchall():
        legs = json.loads(pos["legs"])
        exp = date.fromisoformat(pos["expiry"])
        tag = f"#{pos['id']} {pos['underlying']} {pos['expiry']}"
        if now.date() > exp or (now.date() == exp and hm >= SETTLE_AFTER):
            spot, src = settlement_spot(pos["underlying"], exp)
            if spot is None:
                msgs.append(f"{tag}: expired but no settlement price yet -- retry next run"); continue
            exits = {l["token"]: max(spot - l["strike"], 0.0) if l["option_type"] == "CE"
                     else max(l["strike"] - spot, 0.0) for l in legs}
            net = _close(conn, pos, exits, f"EXPIRY({src})", spot)
            msgs.append(f"{tag}: settled at expiry close {spot:,.0f} ({src}) net Rs{net:+,.0f}")
            continue
        quotes = oc.get_quotes([{"token": l["token"], "tradingsymbol": l["tradingsymbol"]}
                                for l in legs])
        px = close_prices(legs, quotes)
        if px is None:
            msgs.append(f"{tag}: legs not quoted -- hold"); continue
        to_close = sum(px[l["token"]] if l["side"] == "SELL" else -px[l["token"]] for l in legs)
        loss = to_close - pos["net_credit"]
        pnl = f"open P&L Rs{-loss * pos['units']:+,.0f} at executable prices (before charges)"
        # The validated rule checks the stop once a day at the close, from the day after
        # entry, and never on expiry day (expiry settles instead). Intraday runs only mark.
        stop_window = hm >= STOP_CHECK_AFTER and now.date() != exp and \
            pos["entry_time"][:10] < now.date().isoformat()
        if stop_window and loss >= STOP_MULT * pos["net_credit"]:
            net = _close(conn, pos, px, "STOP", oc.get_spot(pos["underlying"]), executable=True)
            msgs.append(f"{tag}: STOP hit, net Rs{net:+,.0f}")
        else:
            msgs.append(f"{tag}: HOLD  {pnl}" + ("" if stop_window else "  [stop checked at the 15:25 run]"))
    return msgs or ["no open condors"]


def status(conn):
    rows = conn.execute("SELECT * FROM vrp_positions ORDER BY id").fetchall()
    closed = [r for r in rows if r["status"] == "CLOSED"]
    for r in rows:
        tail = f"net Rs{r['net']:+,.0f} ({r['exit_reason']})" if r["status"] == "CLOSED" else "OPEN"
        print(f"#{r['id']} {r['underlying']:9} {r['expiry']}  credit {r['net_credit']:.2f} x {r['units']}  "
              f"VRP {r['vrp']*100:+.1f}  {tail}")
    if closed:
        net = sum(r["net"] for r in closed)
        wins = sum(r["net"] > 0 for r in closed)
        print(f"closed {len(closed)}  wins {wins}  net Rs{net:+,.0f}")
    elif not rows:
        print("no condors yet")
    sig = conn.execute("SELECT * FROM vrp_signals ORDER BY id DESC LIMIT 10").fetchall()
    if sig:
        print("recent evaluations:")
        for s in sig:
            v = f"{s['vrp']*100:+.1f}" if s["vrp"] is not None else "  -  "
            vt = f"{s['vrp_td']*100:+.1f}" if s["vrp_td"] is not None else "  -  "
            print(f"  {s['ts']} {s['phase']:5} {s['underlying']} VRP {v} (td {vt})  {s['decision']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["trade", "manage", "log_eod", "status"])
    ap.add_argument("--force", action="store_true", help="trade outside the entry window (testing)")
    a = ap.parse_args()
    conn = _connect()
    print(datetime.now().strftime("%Y-%m-%d %H:%M"), a.cmd)
    if a.cmd in ("trade", "log_eod"):
        for und in UNDERLYINGS:
            try:
                print(" ", try_open(conn, und, a.force) if a.cmd == "trade" else log_eod(conn, und))
            except Exception as exc:  # keep the other index going
                print(f"  {und}: error {exc}")
    elif a.cmd == "manage":
        for m in manage(conn):
            print(" ", m)
    else:
        status(conn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
