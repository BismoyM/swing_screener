"""
index_dip_paper.py -- NIFTY dip-buying swing, paper only (added 2026-11-06 at the owner's request).
ai_assisted: true

Rules (research_lab/swing_r6b/swing_index_meanrev, chosen config, NEAR_MISS -- see report.md):
  * signal on the last cached daily close: NIFTY RSI(2) < 5 (Wilder, alpha 0.5) AND NIFTY > its 200-day average
  * buy NIFTY exposure (NIFTYBEES-style ETF, unlevered) with the whole sleeve
  * exit when NIFTY closes above its 5-day average, or after 10 trading days
  * one position at a time; 0.2%/side costs (ETF/delivery-like -- the research says the edge is ~0 at this cost)
Fills are simulated at the signal-day NIFTY close (the research found entering a day later did not hurt).
Backtest OOS 2024-26: +1.65%/yr on notional, 69% wins, 13 trades -- expect few trades and small P&L.

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 index_dip/index_dip_paper.py run|status
"""
import argparse
import os
import sqlite3
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "momentum_lab"))
import momentum_paper as mp  # noqa: E402  (reuse the price-cache loader)

DB_PATH = os.path.expanduser("~/index_dip_paper.db")
CAPITAL = 200_000.0
COST = 0.002
RSI_MAX = 5.0
MA_TREND, MA_EXIT, MAX_HOLD = 200, 5, 10


def rsi2(c):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, 1e-12))


def _connect(path=None):
    c = sqlite3.connect(path or DB_PATH)
    c.execute("CREATE TABLE IF NOT EXISTS dip_positions (id INTEGER PRIMARY KEY AUTOINCREMENT, status TEXT,"
              " entry_date TEXT, entry_px REAL, units REAL, exit_date TEXT, exit_px REAL, exit_reason TEXT,"
              " gross REAL, costs REAL, net REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS dip_signals (day TEXT PRIMARY KEY, close REAL, rsi2 REAL, ma200 REAL,"
              " ma5 REAL, decision TEXT)")
    return c


def capital(conn):
    pnl = conn.execute("SELECT COALESCE(SUM(net),0) FROM dip_positions WHERE status='CLOSED'").fetchone()[0]
    return CAPITAL + float(pnl or 0)


def decide(conn, nifty):
    """Apply the rules to the last bar of `nifty` (a daily close Series). Returns the decision text."""
    nifty = nifty.dropna()
    day = str(nifty.index[-1].date())
    close = float(nifty.iloc[-1])
    r = float(rsi2(nifty).iloc[-1])
    ma200 = float(nifty.rolling(MA_TREND).mean().iloc[-1])
    ma5 = float(nifty.rolling(MA_EXIT).mean().iloc[-1])
    if conn.execute("SELECT 1 FROM dip_signals WHERE day=?", (day,)).fetchone():
        return f"{day}: already processed"
    pos = conn.execute("SELECT id, entry_date, entry_px, units FROM dip_positions WHERE status='OPEN'").fetchone()
    if pos:
        pid, edate, epx, units = pos
        held = int((nifty.index > pd.Timestamp(edate)).sum())
        reason = "close above 5-day average" if close > ma5 else ("10-day time stop" if held >= MAX_HOLD else None)
        if reason:
            gross = units * (close - epx)
            costs = COST * units * (close + epx)
            conn.execute("UPDATE dip_positions SET status='CLOSED', exit_date=?, exit_px=?, exit_reason=?, gross=?,"
                         " costs=?, net=? WHERE id=?", (day, close, reason, gross, costs, gross - costs, pid))
            decision = f"SELL ({reason}) net {gross - costs:+,.0f}"
        else:
            decision = f"HOLD (day {held}/{MAX_HOLD})"
    elif r < RSI_MAX and close > ma200:
        units = capital(conn) / close
        conn.execute("INSERT INTO dip_positions (status, entry_date, entry_px, units) VALUES ('OPEN',?,?,?)",
                     (day, close, units))
        decision = f"BUY (RSI2 {r:.1f} < {RSI_MAX:.0f}, above 200-day)"
    else:
        why = "below 200-day average" if close <= ma200 else f"RSI2 {r:.1f} not < {RSI_MAX:.0f}"
        decision = f"WAIT ({why})"
    conn.execute("INSERT INTO dip_signals VALUES (?,?,?,?,?,?)", (day, close, r, ma200, ma5, decision))
    conn.commit()
    return f"{day}: NIFTY {close:,.0f}  RSI2 {r:.1f}  200d {ma200:,.0f}  5d {ma5:,.0f} -> {decision}"


def cmd_run(_):
    _, _, nifty, src = mp.load_prices()
    if nifty.dropna().size < MA_TREND + 5:
        raise SystemExit("not enough NIFTY history in the cache")
    print(f"source {src}")
    print(decide(_connect(), nifty))


def cmd_status(_):
    c = _connect()
    print(f"INDEX DIP BOOK  capital {CAPITAL:,.0f}  now {capital(c):,.0f}")
    for r in c.execute("SELECT status, entry_date, entry_px, exit_date, exit_px, exit_reason, net FROM dip_positions"
                       " ORDER BY id DESC LIMIT 10"):
        print("  ", r)
    for r in c.execute("SELECT day, decision FROM dip_signals ORDER BY day DESC LIMIT 5"):
        print("  ", r)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("status")
    a = p.parse_args()
    {"run": cmd_run, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    main()
