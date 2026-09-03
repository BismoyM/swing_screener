"""
options_paper_engine.py — Self-contained OPTIONS paper-trading ledger.

DATA TIER. Deliberately isolated, exactly like intraday_paper_engine.py:
it owns its OWN SQLite database (~/options_paper_trading.db) and its OWN
capital pool (OPTIONS_CAPITAL), so neither the swing book
(~/swing_paper_trading.db) nor the intraday book (~/intraday_paper_trading.db)
is ever touched. Nothing here reads or writes live trading configuration.

Multi-leg by design: a "position" is a strategy (LONG_PUT, BULL_CALL_SPREAD,
...) made of one or more legs stored in ``opt_legs``. P&L, charges and cash
are always computed from the legs, never assumed.

Accounting rule — NET DEBIT ONLY
    Every strategy must cost money to put on (net debit > 0). Naked/net-credit
    shorts need SPAN+exposure margin, which this paper engine does not model;
    pretending otherwise would silently understate risk. Short legs are allowed
    ONLY inside a debit spread, where max loss is bounded by the debit paid.

Public API
    ensure_db()
    get_portfolio_state()             -> dict
    get_open_positions()              -> list[dict]
    get_position(pid)                 -> dict | None
    open_strategy(...)                -> int position_id | None
    close_position(pid, exit_premiums, reason) -> dict | None
    mark_to_market(price_map)         -> list[dict]
    get_closed_trades(limit)          -> list[dict]
    calculate_option_charges(legs)    -> dict
    reset(confirm=True)
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from typing import Dict, List, Optional, Sequence

DB_PATH = os.path.expanduser("~/options_paper_trading.db")

# Separate paper capital pool for options (kept apart from swing + intraday).
#
# Sized deliberately: Indian option lots are large (NIFTY = 65, BANKNIFTY = 35),
# so an ATM debit spread on NIFTY costs roughly Rs 5,000 and a naked ATM call
# roughly Rs 8,000. A pool much smaller than this cannot take a single lot
# without breaching a sane per-trade risk budget, which would make the paper
# book untradeable rather than merely conservative.
OPTIONS_CAPITAL = 200_000.0

_DB_INITIALIZED = False

BUY, SELL = "BUY", "SELL"
STATUS_OPEN, STATUS_CLOSED = "OPEN", "CLOSED"

# ── NSE F&O OPTIONS charge rates (2026) ────────────────────────────────────
# Options charges differ sharply from equity intraday:
#   * brokerage is a FLAT rupee amount per order (not a percentage)
#   * STT is 0.10% of SELL-side PREMIUM (raised from 0.0625% in Oct 2024)
#   * exchange txn charge is ~0.03503% of premium — an order of magnitude
#     larger than the equity 0.00325%, which is why over-trading options is
#     so much more expensive than over-trading cash.
_OPT_BROKERAGE_PER_ORDER = 20.0        # Rs 20 flat per executed order
_OPT_STT_PCT             = 0.001       # 0.10% on sell premium turnover
_OPT_EXCHANGE_PCT        = 0.0003503   # 0.03503% of premium turnover (NSE FO)
_OPT_SEBI_PCT            = 0.000001    # Rs 10 per crore of premium turnover
_OPT_STAMP_PCT           = 0.00003     # 0.003% on buy premium turnover
_OPT_GST_PCT             = 0.18        # 18% on (brokerage + exchange + sebi)


def calculate_option_charges(legs: Sequence[Dict],
                             include_exit: bool = True) -> Dict:
    """
    Compute NSE F&O option charges for a set of legs.

    Each leg dict needs: side ('BUY'/'SELL'), qty (int), entry_premium (float)
    and — when include_exit is True — exit_premium (float).

    Entry and exit are separate orders, so brokerage is charged per leg per
    side. STT applies to whichever transaction is a SELL: for a long option
    that is the exit, for a short leg it is the entry.
    """
    buy_turnover = 0.0
    sell_turnover = 0.0
    orders = 0

    for leg in legs:
        qty = int(leg.get("qty", 0) or 0)
        if qty <= 0:
            continue
        side = (leg.get("side") or BUY).upper()
        entry = float(leg.get("entry_premium", 0) or 0)
        entry_value = entry * qty
        orders += 1
        if side == BUY:
            buy_turnover += entry_value
        else:
            sell_turnover += entry_value

        if include_exit and leg.get("exit_premium") is not None:
            exit_value = float(leg["exit_premium"]) * qty
            orders += 1
            # Exiting a BUY is a sell; exiting a SELL is a buy-back.
            if side == BUY:
                sell_turnover += exit_value
            else:
                buy_turnover += exit_value

    turnover = buy_turnover + sell_turnover
    brokerage = _OPT_BROKERAGE_PER_ORDER * orders
    stt = _OPT_STT_PCT * sell_turnover
    exchange_charge = _OPT_EXCHANGE_PCT * turnover
    sebi_fee = _OPT_SEBI_PCT * turnover
    stamp_duty = _OPT_STAMP_PCT * buy_turnover
    gst = _OPT_GST_PCT * (brokerage + exchange_charge + sebi_fee)
    total = brokerage + stt + exchange_charge + sebi_fee + stamp_duty + gst

    return {
        "orders":          orders,
        "buy_turnover":    round(buy_turnover, 2),
        "sell_turnover":   round(sell_turnover, 2),
        "turnover":        round(turnover, 2),
        "brokerage":       round(brokerage, 4),
        "stt":             round(stt, 4),
        "exchange_charge": round(exchange_charge, 4),
        "sebi_fee":        round(sebi_fee, 4),
        "stamp_duty":      round(stamp_duty, 4),
        "gst":             round(gst, 4),
        "total":           round(total, 4),
    }


# ── db ─────────────────────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db() -> None:
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS opt_settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS opt_portfolio (
                id           INTEGER PRIMARY KEY CHECK (id = 1),
                cash         REAL NOT NULL,
                realized_pnl REAL NOT NULL DEFAULT 0,
                updated_at   TEXT
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS opt_positions (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                strategy        TEXT    NOT NULL,
                underlying      TEXT    NOT NULL,
                expiry          TEXT    NOT NULL,
                direction       TEXT,
                status          TEXT    NOT NULL DEFAULT 'OPEN',
                lots            INTEGER NOT NULL,
                lot_size        INTEGER NOT NULL,
                net_debit       REAL    NOT NULL,
                net_debit_total REAL    NOT NULL,
                max_loss        REAL,
                max_profit      REAL,
                breakeven       REAL,
                target_premium  REAL,
                stop_premium    REAL,
                entry_time      TEXT,
                entry_date      TEXT,
                entry_spot      REAL,
                entry_reason    TEXT,
                signal_source   TEXT,
                score           INTEGER,
                exit_time       TEXT,
                exit_date       TEXT,
                exit_spot       REAL,
                exit_reason     TEXT,
                gross_pnl       REAL,
                charges_total   REAL,
                net_pnl         REAL,
                pnl_pct         REAL,
                charges_detail  TEXT,
                notes           TEXT
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS opt_legs (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                position_id   INTEGER NOT NULL,
                tradingsymbol TEXT    NOT NULL,
                token         TEXT,
                underlying    TEXT,
                expiry        TEXT,
                strike        REAL,
                option_type   TEXT,
                side          TEXT    NOT NULL,
                lots          INTEGER NOT NULL,
                lot_size      INTEGER NOT NULL,
                qty           INTEGER NOT NULL,
                entry_premium REAL    NOT NULL,
                exit_premium  REAL,
                is_index      INTEGER DEFAULT 0,
                FOREIGN KEY (position_id) REFERENCES opt_positions(id)
            )
            """
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_opt_legs_pos ON opt_legs(position_id)"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_opt_pos_status ON opt_positions(status)"
        )

        cur.execute("SELECT value FROM opt_settings WHERE key = 'initial_capital'")
        if cur.fetchone() is None:
            cur.execute(
                "INSERT INTO opt_settings (key, value) VALUES ('initial_capital', ?)",
                (str(OPTIONS_CAPITAL),),
            )
        cur.execute("SELECT id FROM opt_portfolio WHERE id = 1")
        if cur.fetchone() is None:
            cur.execute(
                "INSERT INTO opt_portfolio (id, cash, realized_pnl, updated_at) "
                "VALUES (1, ?, 0, ?)",
                (OPTIONS_CAPITAL, datetime.now().isoformat(timespec="seconds")),
            )
        conn.commit()
    finally:
        conn.close()


def ensure_db() -> None:
    global _DB_INITIALIZED
    if not _DB_INITIALIZED:
        _init_db()
        _DB_INITIALIZED = True


def _get_initial_capital(conn: sqlite3.Connection) -> float:
    row = conn.execute(
        "SELECT value FROM opt_settings WHERE key = 'initial_capital'"
    ).fetchone()
    try:
        return float(row["value"]) if row else OPTIONS_CAPITAL
    except (TypeError, ValueError):
        return OPTIONS_CAPITAL


# ── reads ──────────────────────────────────────────────────────────────────

def _legs_for(conn: sqlite3.Connection, position_id: int) -> List[Dict]:
    rows = conn.execute(
        "SELECT * FROM opt_legs WHERE position_id = ? ORDER BY id", (position_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def _hydrate(conn: sqlite3.Connection, row: sqlite3.Row) -> Dict:
    pos = dict(row)
    pos["legs"] = _legs_for(conn, pos["id"])
    if pos.get("charges_detail"):
        try:
            pos["charges_detail"] = json.loads(pos["charges_detail"])
        except (TypeError, ValueError):
            pass
    return pos


def get_open_positions() -> List[Dict]:
    ensure_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM opt_positions WHERE status = ? ORDER BY id",
            (STATUS_OPEN,),
        ).fetchall()
        return [_hydrate(conn, r) for r in rows]
    finally:
        conn.close()


def get_position(position_id: int) -> Optional[Dict]:
    ensure_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM opt_positions WHERE id = ?", (position_id,)
        ).fetchone()
        return _hydrate(conn, row) if row else None
    finally:
        conn.close()


def get_closed_trades(limit: int = 100) -> List[Dict]:
    ensure_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM opt_positions WHERE status = ? "
            "ORDER BY exit_time DESC, id DESC LIMIT ?",
            (STATUS_CLOSED, int(limit)),
        ).fetchall()
        return [_hydrate(conn, r) for r in rows]
    finally:
        conn.close()


def position_value(position: Dict, price_map: Dict[str, float]) -> Optional[float]:
    """
    Current liquidation value of a position given {token: premium}.
    Long legs add value, short legs subtract it. None if any leg is unpriced.
    """
    total = 0.0
    for leg in position.get("legs", []):
        px = price_map.get(str(leg.get("token")))
        if px is None:
            px = price_map.get(leg.get("tradingsymbol"))
        if px is None:
            return None
        qty = int(leg.get("qty", 0) or 0)
        sign = 1.0 if (leg.get("side") or BUY).upper() == BUY else -1.0
        total += sign * float(px) * qty
    return round(total, 2)


def get_portfolio_state(price_map: Optional[Dict[str, float]] = None) -> Dict:
    """
    Cash, open exposure and realized P&L. When ``price_map`` is supplied the
    open positions are marked to market; otherwise positions are carried at
    cost so the caller never sees a fabricated live value.
    """
    ensure_db()
    conn = _connect()
    try:
        prow = conn.execute(
            "SELECT cash, realized_pnl FROM opt_portfolio WHERE id = 1"
        ).fetchone()
        cash = float(prow["cash"]) if prow else OPTIONS_CAPITAL
        realized = float(prow["realized_pnl"]) if prow else 0.0
        initial = _get_initial_capital(conn)

        rows = conn.execute(
            "SELECT * FROM opt_positions WHERE status = ?", (STATUS_OPEN,)
        ).fetchall()
        positions = [_hydrate(conn, r) for r in rows]
    finally:
        conn.close()

    cost_basis = sum(float(p.get("net_debit_total") or 0) for p in positions)
    marked = None
    if price_map:
        vals = [position_value(p, price_map) for p in positions]
        if positions and all(v is not None for v in vals):
            marked = round(sum(vals), 2)

    positions_value = marked if marked is not None else cost_basis
    unrealized = round(positions_value - cost_basis, 2) if positions else 0.0

    return {
        "cash": round(cash, 2),
        "initial_capital": round(initial, 2),
        "open_positions": len(positions),
        "cost_basis": round(cost_basis, 2),
        "positions_value": round(positions_value, 2),
        "unrealized_pnl": unrealized,
        "realized_pnl": round(realized, 2),
        "total_value": round(cash + positions_value, 2),
        "total_return_pct": round(
            ((cash + positions_value - initial) / initial * 100.0), 2
        ) if initial else 0.0,
        "marked_to_market": marked is not None,
    }


# ── writes ─────────────────────────────────────────────────────────────────

def _norm_leg(leg: Dict, default_lots: int) -> Optional[Dict]:
    """Normalise a caller-supplied leg into the stored shape."""
    contract = leg.get("contract") or {}
    tradingsymbol = leg.get("tradingsymbol") or contract.get("tradingsymbol")
    if not tradingsymbol:
        return None

    lot_size = int(leg.get("lot_size") or contract.get("lot_size") or 0)
    lots = int(leg.get("lots") or default_lots or 0)
    if lot_size <= 0 or lots <= 0:
        return None

    premium = leg.get("entry_premium", leg.get("premium"))
    if premium is None:
        return None

    side = (leg.get("side") or BUY).upper()
    if side not in (BUY, SELL):
        return None

    return {
        "tradingsymbol": tradingsymbol,
        "token": str(leg.get("token") or contract.get("token") or ""),
        "underlying": (leg.get("underlying") or contract.get("underlying") or "").upper(),
        "expiry": leg.get("expiry") or contract.get("expiry"),
        "strike": float(leg.get("strike") or contract.get("strike") or 0),
        "option_type": (leg.get("option_type")
                        or contract.get("option_type") or "").upper(),
        "side": side,
        "lots": lots,
        "lot_size": lot_size,
        "qty": lots * lot_size,
        "entry_premium": float(premium),
        "exit_premium": None,
        "is_index": 1 if (leg.get("is_index") or contract.get("is_index")) else 0,
    }


def _net_debit_per_unit(legs: Sequence[Dict]) -> float:
    """Premium paid minus premium received, per single unit of the strategy."""
    total = 0.0
    for leg in legs:
        sign = 1.0 if leg["side"] == BUY else -1.0
        total += sign * leg["entry_premium"] * leg["lot_size"] * leg["lots"]
    return total


def _theoretical_max_profit(legs: Sequence[Dict], net_debit_total: float) -> Optional[float]:
    """
    Max profit for vertical debit spreads = (width x qty) - debit.
    Single long options are theoretically unbounded (call) or bounded by the
    strike (put); we return None for 'unbounded' rather than invent a number.
    """
    if len(legs) != 2:
        return None
    a, b = legs[0], legs[1]
    if a["option_type"] != b["option_type"]:
        return None
    if a["side"] == b["side"]:
        return None
    if a["qty"] != b["qty"]:
        return None
    width = abs(a["strike"] - b["strike"])
    return round(width * a["qty"] - net_debit_total, 2)


def _breakeven(strategy: str, legs: Sequence[Dict],
               net_debit_per_unit: float) -> Optional[float]:
    """Breakeven spot for the common single-leg and vertical-spread cases."""
    longs = [l for l in legs if l["side"] == BUY]
    if not longs:
        return None
    anchor = longs[0]
    qty = anchor["qty"] or 1
    debit_per_share = net_debit_per_unit / qty
    if anchor["option_type"] == "CE":
        return round(anchor["strike"] + debit_per_share, 2)
    if anchor["option_type"] == "PE":
        return round(anchor["strike"] - debit_per_share, 2)
    return None


def open_strategy(strategy: str, underlying: str, expiry: str,
                  legs: Sequence[Dict], lots: int = 1,
                  direction: Optional[str] = None,
                  entry_spot: Optional[float] = None,
                  entry_reason: Optional[str] = None,
                  signal_source: Optional[str] = None,
                  score: Optional[int] = None,
                  target_premium: Optional[float] = None,
                  stop_premium: Optional[float] = None,
                  notes: Optional[str] = None) -> Optional[int]:
    """
    Open a multi-leg options paper position.

    Returns the new position id, or None when the trade is rejected
    (bad legs, net credit, or insufficient cash).
    """
    ensure_db()

    norm: List[Dict] = []
    for leg in legs or []:
        n = _norm_leg(leg, lots)
        if n is None:
            return None
        norm.append(n)
    if not norm:
        return None

    net_debit_total = _net_debit_per_unit(norm)
    # Net-credit strategies need SPAN margin we do not model — refuse them.
    if net_debit_total <= 0:
        return None

    entry_charges = calculate_option_charges(norm, include_exit=False)
    cash_needed = net_debit_total + entry_charges["total"]

    conn = _connect()
    try:
        cur = conn.cursor()
        prow = cur.execute(
            "SELECT cash FROM opt_portfolio WHERE id = 1"
        ).fetchone()
        cash = float(prow["cash"]) if prow else OPTIONS_CAPITAL
        if cash_needed > cash:
            return None

        lot_size = norm[0]["lot_size"]
        max_loss = round(net_debit_total + entry_charges["total"], 2)
        max_profit = _theoretical_max_profit(norm, net_debit_total)
        breakeven = _breakeven(strategy, norm, net_debit_total)
        now = datetime.now()

        cur.execute(
            """
            INSERT INTO opt_positions (
                strategy, underlying, expiry, direction, status,
                lots, lot_size, net_debit, net_debit_total,
                max_loss, max_profit, breakeven,
                target_premium, stop_premium,
                entry_time, entry_date, entry_spot, entry_reason,
                signal_source, score, charges_detail, notes
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                strategy, (underlying or "").upper(), expiry, direction,
                STATUS_OPEN, int(lots), int(lot_size),
                round(net_debit_total / max(int(lots), 1), 4),
                round(net_debit_total, 2),
                max_loss, max_profit, breakeven,
                target_premium, stop_premium,
                now.isoformat(timespec="seconds"), now.date().isoformat(),
                entry_spot, entry_reason, signal_source, score,
                json.dumps({"entry": entry_charges}), notes,
            ),
        )
        pid = int(cur.lastrowid)

        for leg in norm:
            cur.execute(
                """
                INSERT INTO opt_legs (
                    position_id, tradingsymbol, token, underlying, expiry,
                    strike, option_type, side, lots, lot_size, qty,
                    entry_premium, exit_premium, is_index
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    pid, leg["tradingsymbol"], leg["token"], leg["underlying"],
                    leg["expiry"], leg["strike"], leg["option_type"], leg["side"],
                    leg["lots"], leg["lot_size"], leg["qty"],
                    leg["entry_premium"], None, leg["is_index"],
                ),
            )

        cur.execute(
            "UPDATE opt_portfolio SET cash = ?, updated_at = ? WHERE id = 1",
            (round(cash - cash_needed, 2), now.isoformat(timespec="seconds")),
        )
        conn.commit()
        return pid
    finally:
        conn.close()


def close_position(position_id: int, exit_premiums: Dict[str, float],
                   reason: str = "manual",
                   exit_spot: Optional[float] = None) -> Optional[Dict]:
    """
    Close every leg of a position.

    ``exit_premiums`` maps token OR tradingsymbol -> exit premium. All legs
    must be priced; a partially-priced close is refused so the ledger can
    never record a half-imaginary P&L.
    """
    ensure_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        row = cur.execute(
            "SELECT * FROM opt_positions WHERE id = ? AND status = ?",
            (position_id, STATUS_OPEN),
        ).fetchone()
        if row is None:
            return None
        pos = dict(row)
        legs = _legs_for(conn, position_id)
        if not legs:
            return None

        priced: List[Dict] = []
        for leg in legs:
            px = exit_premiums.get(str(leg.get("token")))
            if px is None:
                px = exit_premiums.get(leg.get("tradingsymbol"))
            if px is None:
                return None
            leg = dict(leg)
            leg["exit_premium"] = float(px)
            priced.append(leg)

        # Gross P&L: long legs gain when premium rises, shorts when it falls.
        gross = 0.0
        proceeds = 0.0
        for leg in priced:
            qty = int(leg["qty"])
            sign = 1.0 if leg["side"] == BUY else -1.0
            gross += sign * (leg["exit_premium"] - leg["entry_premium"]) * qty
            proceeds += sign * leg["exit_premium"] * qty

        charges = calculate_option_charges(priced, include_exit=True)
        entry_detail = {}
        try:
            entry_detail = json.loads(pos.get("charges_detail") or "{}")
        except (TypeError, ValueError):
            entry_detail = {}
        entry_charge_total = float(
            (entry_detail.get("entry") or {}).get("total", 0.0)
        )
        # ``charges`` covers the full round trip; entry charges were already
        # deducted from cash at open, so only the remainder hits cash now.
        exit_charge_total = round(charges["total"] - entry_charge_total, 4)

        net = round(gross - charges["total"], 2)
        cost = float(pos.get("net_debit_total") or 0)
        pnl_pct = round((net / cost) * 100.0, 2) if cost else 0.0

        now = datetime.now()
        for leg in priced:
            cur.execute(
                "UPDATE opt_legs SET exit_premium = ? WHERE id = ?",
                (leg["exit_premium"], leg["id"]),
            )

        cur.execute(
            """
            UPDATE opt_positions SET
                status = ?, exit_time = ?, exit_date = ?, exit_spot = ?,
                exit_reason = ?, gross_pnl = ?, charges_total = ?,
                net_pnl = ?, pnl_pct = ?, charges_detail = ?
            WHERE id = ?
            """,
            (
                STATUS_CLOSED, now.isoformat(timespec="seconds"),
                now.date().isoformat(), exit_spot, reason,
                round(gross, 2), charges["total"], net, pnl_pct,
                json.dumps({"entry": entry_detail.get("entry"),
                            "round_trip": charges}),
                position_id,
            ),
        )

        prow = cur.execute("SELECT cash, realized_pnl FROM opt_portfolio "
                           "WHERE id = 1").fetchone()
        cash = float(prow["cash"]) if prow else OPTIONS_CAPITAL
        realized = float(prow["realized_pnl"]) if prow else 0.0
        cur.execute(
            "UPDATE opt_portfolio SET cash = ?, realized_pnl = ?, updated_at = ? "
            "WHERE id = 1",
            (
                round(cash + proceeds - exit_charge_total, 2),
                round(realized + net, 2),
                now.isoformat(timespec="seconds"),
            ),
        )
        conn.commit()

        return {
            "position_id": position_id,
            "strategy": pos.get("strategy"),
            "underlying": pos.get("underlying"),
            "gross_pnl": round(gross, 2),
            "charges_total": charges["total"],
            "net_pnl": net,
            "pnl_pct": pnl_pct,
            "reason": reason,
            "legs": priced,
        }
    finally:
        conn.close()


def update_exits(position_id: int, target_premium: Optional[float] = None,
                 stop_premium: Optional[float] = None) -> bool:
    ensure_db()
    conn = _connect()
    try:
        sets, params = [], []
        if target_premium is not None:
            sets.append("target_premium = ?")
            params.append(float(target_premium))
        if stop_premium is not None:
            sets.append("stop_premium = ?")
            params.append(float(stop_premium))
        if not sets:
            return False
        params.append(position_id)
        cur = conn.cursor()
        cur.execute(
            f"UPDATE opt_positions SET {', '.join(sets)} "
            f"WHERE id = ? AND status = '{STATUS_OPEN}'",
            params,
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def mark_to_market(price_map: Dict[str, float]) -> List[Dict]:
    """
    Value every open position against {token|tradingsymbol: premium}.
    Positions whose legs are not fully priced report value None rather than
    a partial (and therefore misleading) number.
    """
    out = []
    for pos in get_open_positions():
        value = position_value(pos, price_map)
        cost = float(pos.get("net_debit_total") or 0)
        unreal = round(value - cost, 2) if value is not None else None
        out.append({
            "position_id": pos["id"],
            "strategy": pos.get("strategy"),
            "underlying": pos.get("underlying"),
            "expiry": pos.get("expiry"),
            "lots": pos.get("lots"),
            "cost_basis": round(cost, 2),
            "current_value": value,
            "unrealized_pnl": unreal,
            "unrealized_pct": round((unreal / cost) * 100.0, 2)
            if (unreal is not None and cost) else None,
            "target_premium": pos.get("target_premium"),
            "stop_premium": pos.get("stop_premium"),
            "legs": pos.get("legs", []),
        })
    return out


def reset(confirm: bool = False) -> None:
    """Wipe the options paper book back to a fresh capital pool."""
    if not confirm:
        raise ValueError("reset() requires confirm=True")
    ensure_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM opt_legs")
        cur.execute("DELETE FROM opt_positions")
        cur.execute(
            "UPDATE opt_portfolio SET cash = ?, realized_pnl = 0, updated_at = ? "
            "WHERE id = 1",
            (OPTIONS_CAPITAL, datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
    finally:
        conn.close()
