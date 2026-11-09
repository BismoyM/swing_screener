"""
momentum_paper.py -- paper engine for the monthly momentum rotation.

Rules (validated in momentum_backtest.py, IS 2021-23 + OOS 2024-26; re-checked on a
split-adjusted panel in research_lab/momentum_enhance/: IS 25.2% / OOS 16.0% CAGR):
  * universe: F&O stocks (momentum_lab/fo_universe.txt)
  * once a month: rank by trailing 12-month return, hold the top 10 EQUAL-WEIGHT
    (kept names are trimmed / topped up back to equal weight every month)
  * if NIFTY is below its 200-day average, hold cash instead
  * cost 0.20% per side on what is actually traded
  * idle cash sits in a liquid fund: LIQUID_YIELD accrues on cash at every run
    (research_lab/round4/crash_overlays: ~+2 pts/yr, far more positive months)
  * capital Rs1L = the momentum half of the owner's P5 portfolio (2026-11-04); while this
    book holds no tradeable stocks, vrp_lab/vrp_paper.py may use its cash (after a liquid-fund
    collateral haircut) as margin for a condor expiring that month. The P5 50/50 split is NOT
    restored each January (documented deviation, see vrp_paper.py)

Data hygiene (the price cache is a yfinance feed that is not reliably adjusted):
  * corporate actions on HELD names are reconciled every run. Each holding keeps a
    reference date and close. If the cache later rewrites that close (back-adjusted
    split/bonus/demerger), shares and entry price are rescaled by the same factor so
    value is preserved. If the series instead shows an unadjusted one-day jump that
    matches a standard split/bonus ratio, the same rescaling is applied. Any other
    jump beyond +/-25% (a demerger, or a genuine crash) FREEZES the holding: it is
    valued at market but not traded until a human runs `resolve`.
  * a held name with no price for more than 5 sessions is frozen the same way.
  * ranking ignores only one-day moves that look like splits/bonuses; genuine large
    moves count, as they did in the backtest.

Isolated ledger: ~/momentum_paper_trading.db (does not touch swing/intraday/options).

Commands
  rebalance [--force]          rebalance if this month has not been rebalanced yet
  status                       holdings marked to the latest cached close, open alerts
  history                      all fills, adjustments and alerts
  resolve SYMBOL --ratio R     apply a corporate-action price factor R (e.g. 0.5 for a
                               1:1 bonus) to a frozen holding and unfreeze it
  resolve SYMBOL --genuine     accept the frozen move as a real price move and unfreeze
  rebase --capital C           one-time capital change; refuses once the book has traded

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 momentum_lab/momentum_paper.py status
"""
import os
import sys
import glob
import sqlite3
import argparse
from datetime import date, datetime

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(os.path.dirname(HERE), "ohlcv_cache")
DB = os.path.expanduser("~/momentum_paper_trading.db")
UNIVERSE_FILE = os.path.join(HERE, "fo_universe.txt")

INITIAL_CAPITAL = 200_000.0   # P5: the momentum half of Rs4L (Rs10L -> 1L on 2026-11-04, -> 2L on 2026-11-05)
LIQUID_YIELD = 0.06           # liquid fund on idle cash, net of fees, before tax
LOOKBACK_DAYS = 252          # ~12 months
TOP_N = 10
REGIME_MA = 200
COST_PCT = 0.20
MAX_STALE_DAYS = 4
JUMP_LIMIT = 0.25            # one-day moves beyond this need an explanation
ADJ_TOL = 0.05               # a rewritten reference close beyond this = back-adjustment
# price factor on the ex-date for common Indian splits and bonuses:
# bonus 1:1 0.5, 2:1 1/3, 1:2 2/3, 3:1 0.25, 3:2 0.4, 2:3 0.6; split 2-for-1 0.5,
# 5-for-1 0.2, 10-for-1 0.1
CA_RATIOS = (0.5, 1 / 3, 2 / 3, 0.25, 0.4, 0.6, 0.2, 0.1)
CA_SNAP = 0.03               # relative tolerance for matching a jump to a ratio
REWEIGHT_BAND = 0.05         # only re-weight a kept name if it is >5% off its target
STALE_HOLDING_SESSIONS = 5


def _connect():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS mom_settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS mom_holdings (symbol TEXT PRIMARY KEY, shares REAL,
            entry_price REAL, entry_date TEXT);
        CREATE TABLE IF NOT EXISTS mom_fills (id INTEGER PRIMARY KEY AUTOINCREMENT,
            fill_date TEXT, symbol TEXT, side TEXT, shares REAL, price REAL,
            cost REAL, pnl REAL, note TEXT);
        CREATE TABLE IF NOT EXISTS mom_rebalances (month TEXT PRIMARY KEY, run_at TEXT,
            regime TEXT, nifty REAL, nifty_ma REAL, targets TEXT, equity REAL);
    """)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(mom_holdings)")}
    for name, typ in (("ref_date", "TEXT"), ("ref_close", "REAL"),
                      ("frozen", "INTEGER DEFAULT 0"), ("frozen_reason", "TEXT")):
        if name not in cols:
            conn.execute(f"ALTER TABLE mom_holdings ADD COLUMN {name} {typ}")
    conn.execute("UPDATE mom_holdings SET ref_date = entry_date, ref_close = entry_price "
                 "WHERE ref_date IS NULL")
    conn.execute("INSERT OR IGNORE INTO mom_settings VALUES ('cash', ?)", (str(INITIAL_CAPITAL),))
    conn.commit()
    return conn


def _capital(conn):
    """The book's starting capital: the last `rebase` value, else INITIAL_CAPITAL."""
    row = conn.execute("SELECT value FROM mom_settings WHERE key='capital'").fetchone()
    return float(row[0]) if row else INITIAL_CAPITAL


def _cash(conn):
    return float(conn.execute("SELECT value FROM mom_settings WHERE key='cash'").fetchone()[0])


def _set_cash(conn, v):
    conn.execute("UPDATE mom_settings SET value=? WHERE key='cash'", (str(v),))


def accrue_interest(conn, today=None):
    """Credit liquid-fund interest on the cash balance since the last accrual and return it.
    The first call only starts the clock; repeated calls on one day add nothing."""
    today = today or date.today()
    row = conn.execute("SELECT value FROM mom_settings WHERE key='last_accrual'").fetchone()
    conn.execute("INSERT OR REPLACE INTO mom_settings VALUES ('last_accrual', ?)", (today.isoformat(),))
    interest = 0.0
    if row is not None:
        days = (today - date.fromisoformat(row[0])).days
        cash = _cash(conn)
        if days > 0 and cash > 0:
            interest = cash * ((1 + LIQUID_YIELD) ** (days / 365.0) - 1)
            _set_cash(conn, cash + interest)
            _log(conn, today.isoformat(), "CASH", "INTEREST", 0.0, 0.0, 0.0, round(interest, 2),
                 f"liquid fund {LIQUID_YIELD:.0%}/yr on idle cash, {days} days")
    conn.commit()
    return interest


def _log(conn, day, sym, side, shares, price, cost=0.0, pnl=None, note=""):
    conn.execute("INSERT INTO mom_fills (fill_date,symbol,side,shares,price,cost,pnl,note) "
                 "VALUES (?,?,?,?,?,?,?,?)", (day, sym, side, shares, price, cost, pnl, note))


# ── prices ────────────────────────────────────────────────────────────────────

def load_prices(extra_symbols=()):
    """Returns (px, raw, nifty, source).

    raw: aligned closes, NOT filled (for valuation and corporate-action checks)
    px:  raw with gaps filled up to 3 sessions (for ranking and trading)
    extra_symbols: held names to load even if they left the universe file."""
    files = sorted(glob.glob(os.path.join(CACHE_DIR, "ohlcv_450d_1d_*.pkl")))
    if not files:
        raise SystemExit("no ohlcv_450d cache file found")
    data = pd.read_pickle(files[-1])
    universe = [s.strip() for s in open(UNIVERSE_FILE) if s.strip()]
    closes = {}
    for s in list(dict.fromkeys(universe + list(extra_symbols) + ["^NSEI"])):
        df = data.get(s)
        if df is None or df.empty:
            continue
        c = df["Close"].dropna()
        idx = c.index
        if idx.tz is not None:      # some symbols are stored as 18:30 UTC = midnight IST next day
            idx = idx.tz_convert("Asia/Kolkata")
        c.index = pd.to_datetime(idx.strftime("%Y-%m-%d"))
        c = c[~c.index.duplicated(keep="last")]
        closes[s] = c
    raw = pd.DataFrame(closes).sort_index()
    # drop sessions only a few symbols have (e.g. the 2026-02-01 Sunday budget session)
    raw = raw[raw.notna().mean(axis=1) >= 0.5]
    last = raw.index[-1].date()
    if (date.today() - last).days > MAX_STALE_DAYS:
        raise SystemExit(f"price cache is stale (last bar {last}) -- refusing to trade")
    px = raw.ffill(limit=3)
    nifty = px.pop("^NSEI") if "^NSEI" in px else pd.Series(dtype=float)
    raw = raw.drop(columns=["^NSEI"], errors="ignore")
    return px, raw, nifty, os.path.basename(files[-1])


def snap_ratio(r):
    """The standard split/bonus price factor a one-day ratio matches, or None."""
    for f in CA_RATIOS:
        if abs(r / f - 1) <= CA_SNAP:
            return f
    return None


def pick_targets(px, nifty):
    """Return (targets, regime, nifty_now, nifty_ma) as of the last cached bar."""
    nifty = nifty.dropna()
    ma = nifty.rolling(REGIME_MA).mean().iloc[-1]
    now = nifty.iloc[-1]
    if not (now > ma):
        return [], "RISK_OFF", now, ma
    if len(px) <= LOOKBACK_DAYS:
        raise SystemExit("not enough history for the 12-month lookback")
    window = px.iloc[-1 - LOOKBACK_DAYS:]
    rets = window.pct_change(fill_method=None).iloc[1:]
    # neutralise one-day moves that look like unadjusted splits/bonuses; keep genuine moves
    ca = pd.DataFrame(False, index=rets.index, columns=rets.columns)
    # The cache is back-adjusted, so a confirmed split/bonus does not show up as a jump. A jump that still
    # matches a standard ratio is ambiguous (unadjusted split OR a genuine crash of that size): we cannot tell,
    # so the name is left out of this month's ranking rather than guessed either way (2026-11-10 review fix).
    ambiguous = set()
    for (d, sym), r in rets[rets.abs() > JUMP_LIMIT].stack().items():
        if snap_ratio(1 + r):
            ambiguous.add(sym)
            print(f"  NOTE {sym} {d.date()} one-day move {r:+.0%} matches a split/bonus ratio but the cache has not "
                  f"adjusted it -- left out of this month's ranking (could be a real crash)")
        else:
            print(f"  WARNING {sym} {d.date()} one-day move {r:+.0%} kept as a real move (check if it was a demerger)")
    mom = (1 + rets.fillna(0)).prod() - 1
    eligible = (window.notna().mean() >= 0.95) & px.iloc[-1].notna()   # full year AND a current price
    eligible &= ~eligible.index.isin(list(ambiguous))
    mom = mom[eligible]
    return list(mom.nlargest(TOP_N).index), "RISK_ON", now, ma


# ── corporate-action reconciliation for held names ───────────────────────────

def _freeze(conn, day, sym, reason):
    conn.execute("UPDATE mom_holdings SET frozen=1, frozen_reason=? WHERE symbol=?", (reason, sym))
    _log(conn, day, sym, "ALERT", 0, 0, note=reason)
    print(f"  ALERT {sym}: {reason} -- frozen until `resolve {sym}`")


def _rescale(conn, day, h, f, why):
    """Apply a price factor f (new = old * f): shares / f, prices * f. Value unchanged."""
    shares, entry = h["shares"] / f, h["entry_price"] * f
    conn.execute("UPDATE mom_holdings SET shares=?, entry_price=? WHERE symbol=?",
                 (shares, entry, h["symbol"]))
    _log(conn, day, h["symbol"], "ADJUST", shares, entry, note=f"factor {f:.4f}: {why}")
    print(f"  ADJUST {h['symbol']}: factor {f:.4f} ({why}) -> {shares:.2f} shares @ {entry:,.2f}")
    h["shares"], h["entry_price"] = shares, entry


PENDING_SPLIT = "possible split/bonus ratio"


def confirm_pending_splits(conn, raw, day):
    """Unfreeze holdings frozen as a possible split once the cache has back-adjusted their history by the
    same ratio (a genuine crash is never back-adjusted, so it stays frozen for a human)."""
    for row in conn.execute("SELECT * FROM mom_holdings WHERE frozen=1 AND frozen_reason LIKE ?",
                            (PENDING_SPLIT + "%",)).fetchall():
        h = dict(row)
        sym = h["symbol"]
        try:
            f = float(h["frozen_reason"][len(PENDING_SPLIT):].split(":")[0])
        except ValueError:
            continue
        s = raw[sym].dropna() if sym in raw else pd.Series(dtype=float)
        prior = s[s.index <= pd.Timestamp(h["ref_date"])]
        if prior.empty or not h["ref_close"]:
            continue
        g = float(prior.iloc[-1]) / float(h["ref_close"])
        if abs(g / f - 1) <= ADJ_TOL:
            _rescale(conn, day, h, g, f"cache back-adjusted {sym} by {g:.4f} -- split/bonus confirmed")
            conn.execute("UPDATE mom_holdings SET frozen=0, frozen_reason=NULL, ref_date=?, ref_close=? "
                         "WHERE symbol=?", (s.index[-1].date().isoformat(), float(s.iloc[-1]), sym))
            _log(conn, day, sym, "RESOLVE", h["shares"], h["entry_price"], note=f"auto: split confirmed by cache ({g:.4f})")
            print(f"  RESOLVED {sym}: split/bonus confirmed by the back-adjusted cache")


def reconcile(conn, raw, day):
    """Bring every unfrozen holding's share count in line with the cache's price basis."""
    confirm_pending_splits(conn, raw, day)
    for row in conn.execute("SELECT * FROM mom_holdings WHERE COALESCE(frozen,0)=0").fetchall():
        h = dict(row)
        sym = h["symbol"]
        s = raw[sym].dropna() if sym in raw else pd.Series(dtype=float)
        if s.empty:
            _freeze(conn, day, sym, "no price data in cache")
            continue
        sessions_since = int((raw.index > s.index[-1]).sum())
        if sessions_since > STALE_HOLDING_SESSIONS:
            _freeze(conn, day, sym, f"no price since {s.index[-1].date()} ({sessions_since} sessions)")
            continue
        ref_d = pd.Timestamp(h["ref_date"])
        prior = s[s.index <= ref_d]
        if not prior.empty and h["ref_close"]:
            f = float(prior.iloc[-1]) / float(h["ref_close"])
            if abs(f - 1) > ADJ_TOL:          # the cache rewrote history: back-adjusted
                _rescale(conn, day, h, f, f"cache back-adjusted {sym} close on {prior.index[-1].date()}")
        after = s[s.index > ref_d]
        seg = pd.concat([prior.iloc[-1:], after]) if not prior.empty else after
        frozen = False
        for d, r in seg.pct_change().dropna().items():
            if abs(r) <= JUMP_LIMIT:
                continue
            f = snap_ratio(1 + r)
            if f:   # could be an unadjusted split/bonus OR a genuine crash of that size: never guess (it
                # would hide a real loss). Freeze; confirm_pending_splits() unfreezes it once the back-adjusted
                # cache rewrites the history by this ratio, otherwise a human resolves it.
                _freeze(conn, day, sym, f"{PENDING_SPLIT} {f:.6f}: {r:+.0%} on {d.date()} -- waiting for the cache to "
                                        f"back-adjust (or `resolve {sym} --ratio {f:.3f}` / `--genuine`)")
                frozen = True
                break
            else:
                _freeze(conn, day, sym, f"unexplained {r:+.0%} on {d.date()} (demerger or real crash?)")
                frozen = True
                break
        if not frozen:
            conn.execute("UPDATE mom_holdings SET ref_date=?, ref_close=? WHERE symbol=?",
                         (s.index[-1].date().isoformat(), float(s.iloc[-1]), sym))


def _last_price(raw, sym):
    s = raw[sym].dropna() if sym in raw else pd.Series(dtype=float)
    return float(s.iloc[-1]) if not s.empty else None


def _equity(conn, raw):
    eq = _cash(conn)
    for h in conn.execute("SELECT * FROM mom_holdings"):
        p = _last_price(raw, h["symbol"])
        eq += h["shares"] * (p if p is not None else h["entry_price"])
    return eq


# ── rebalance ────────────────────────────────────────────────────────────────

def cmd_rebalance(args):
    conn = _connect()
    accrue_interest(conn)
    month = date.today().strftime("%Y-%m")
    if not args.force and conn.execute(
            "SELECT 1 FROM mom_rebalances WHERE month=?", (month,)).fetchone():
        print(f"already rebalanced for {month}")
        return 0

    held_syms = [r[0] for r in conn.execute("SELECT symbol FROM mom_holdings")]
    px, raw, nifty, src = load_prices(held_syms)
    today = date.today().isoformat()
    reconcile(conn, raw, today)
    targets, regime, n_now, n_ma = pick_targets(px, nifty)
    print(f"source {src}  NIFTY {n_now:,.0f} vs 200d {n_ma:,.0f} -> {regime}")

    held = {h["symbol"]: dict(h) for h in conn.execute("SELECT * FROM mom_holdings")}
    frozen = {s for s, h in held.items() if h.get("frozen")}
    cash = _cash(conn)
    price = {s: _last_price(raw, s) for s in set(held) | set(targets)}

    # 1. exits: unfrozen holdings that are no longer targets
    for sym, h in held.items():
        if sym in targets or sym in frozen:
            continue
        p = price[sym]
        value = h["shares"] * p
        cost = value * COST_PCT / 100
        pnl = (p - h["entry_price"]) * h["shares"] - cost
        cash += value - cost
        conn.execute("DELETE FROM mom_holdings WHERE symbol=?", (sym,))
        _log(conn, today, sym, "SELL", h["shares"], p, cost, pnl, regime)
        print(f"  SELL {sym:12} {h['shares']:.0f} @ {p:,.2f}  pnl {pnl:+,.0f}")

    # 2. equal weight: every unfrozen target sized to equity / TOP_N
    _set_cash(conn, cash)
    equity = _equity(conn, raw)
    slot = equity / TOP_N if targets else 0.0
    buys = []
    for sym in targets:
        if sym in frozen:
            continue
        p = price[sym]
        have = held[sym]["shares"] if sym in held else 0.0
        delta_value = slot - have * p
        if sym in held and abs(delta_value) <= REWEIGHT_BAND * slot:
            continue
        if delta_value < 0:                                   # trim an overweight winner
            sh = int(-delta_value / p)
            if sh <= 0:
                continue
            cost = sh * p * COST_PCT / 100
            pnl = (p - held[sym]["entry_price"]) * sh - cost
            cash += sh * p - cost
            conn.execute("UPDATE mom_holdings SET shares=shares-? WHERE symbol=?", (sh, sym))
            _log(conn, today, sym, "TRIM", sh, p, cost, pnl, regime)
            print(f"  TRIM {sym:12} {sh} @ {p:,.2f}")
        else:
            buys.append((sym, p, delta_value))

    # 3. buys / top-ups, scaled down together if cash is short (never silently skipped)
    need = sum(v * (1 + COST_PCT / 100) for _, _, v in buys)
    scale = min(1.0, cash / need) if need > 0 else 1.0
    if scale < 1.0:
        print(f"  NOTE cash {cash:,.0f} < needed {need:,.0f}: scaling all buys to {scale:.1%}")
    for sym, p, v in buys:
        sh = int(v * scale / (p * (1 + COST_PCT / 100)))
        if sh <= 0:
            print(f"  SKIP {sym}: slot too small for one share at {p:,.2f}")
            continue
        cost = sh * p * COST_PCT / 100
        cash -= sh * p + cost
        if sym in held:
            h = held[sym]
            new_sh = h["shares"] + sh
            new_entry = (h["shares"] * h["entry_price"] + sh * p) / new_sh
            conn.execute("UPDATE mom_holdings SET shares=?, entry_price=? WHERE symbol=?",
                         (new_sh, new_entry, sym))
            _log(conn, today, sym, "TOPUP", sh, p, cost, None, regime)
            print(f"  TOPUP {sym:11} {sh} @ {p:,.2f}")
        else:
            conn.execute("INSERT INTO mom_holdings (symbol, shares, entry_price, entry_date, ref_date, "
                         "ref_close, frozen) VALUES (?,?,?,?,?,?,0)", (sym, sh, p, today,
                         raw[sym].dropna().index[-1].date().isoformat(), p))
            _log(conn, today, sym, "BUY", sh, p, cost, None, regime)
            print(f"  BUY  {sym:12} {sh} @ {p:,.2f}")

    _set_cash(conn, cash)
    equity = _equity(conn, raw)
    conn.execute("INSERT OR REPLACE INTO mom_rebalances VALUES (?,?,?,?,?,?,?)",
                 (month, datetime.now().isoformat(timespec="seconds"), regime,
                  float(n_now), float(n_ma), ",".join(targets), equity))
    conn.commit()
    if frozen:
        print(f"  frozen (not traded): {', '.join(sorted(frozen))}")
    print(f"rebalanced {month}: {len(targets)} targets, cash {cash:,.0f}, equity {equity:,.0f}")
    return 0


def cmd_status(args):
    conn = _connect()
    held_syms = [r[0] for r in conn.execute("SELECT symbol FROM mom_holdings")]
    px, raw, nifty, src = load_prices(held_syms)
    rows = list(conn.execute("SELECT * FROM mom_holdings ORDER BY symbol"))
    print(f"MOMENTUM PAPER BOOK  (prices: {src}, bar {raw.index[-1].date()})")
    for h in rows:
        p = _last_price(raw, h["symbol"])
        p = p if p is not None else h["entry_price"]
        flag = f"  FROZEN: {h['frozen_reason']}" if h["frozen"] else ""
        print(f"  {h['symbol']:12} {h['shares']:>8.2f}  entry {h['entry_price']:>9,.2f}  "
              f"now {p:>9,.2f}  {100 * (p / h['entry_price'] - 1):+6.1f}%{flag}")
    eq = _equity(conn, raw)
    print(f"  cash {_cash(conn):,.0f}   equity {eq:,.0f}   "
          f"return {100 * (eq / _capital(conn) - 1):+.2f}%")
    return 0


def cmd_history(args):
    conn = _connect()
    for f in conn.execute("SELECT * FROM mom_fills ORDER BY id"):
        pnl = "" if f["pnl"] is None else f"pnl {f['pnl']:+,.0f}"
        print(f"{f['fill_date']} {f['side']:6} {f['symbol']:12} {f['shares']:>8.2f} @ {f['price']:,.2f} "
              f"{pnl} {f['note'] or ''}")
    return 0


def cmd_resolve(args):
    conn = _connect()
    row = conn.execute("SELECT * FROM mom_holdings WHERE symbol=?", (args.symbol,)).fetchone()
    if row is None or not row["frozen"]:
        print(f"{args.symbol} is not a frozen holding")
        return 1
    h = dict(row)
    day = date.today().isoformat()
    _, raw, _, _ = load_prices([args.symbol])
    if args.ratio:
        _rescale(conn, day, h, args.ratio, "resolved by hand")
    s = raw[args.symbol].dropna() if args.symbol in raw else pd.Series(dtype=float)
    ref_d, ref_c = (s.index[-1].date().isoformat(), float(s.iloc[-1])) if not s.empty \
        else (h["ref_date"], h["ref_close"])
    conn.execute("UPDATE mom_holdings SET frozen=0, frozen_reason=NULL, ref_date=?, ref_close=? "
                 "WHERE symbol=?", (ref_d, ref_c, args.symbol))
    _log(conn, day, args.symbol, "RESOLVE", h["shares"], h["entry_price"],
         note=f"ratio {args.ratio}" if args.ratio else "accepted as genuine move")
    conn.commit()
    print(f"{args.symbol} unfrozen")
    return 0


def cmd_rebase(args):
    """One-time capital change (P5 split, 2026-11-04). Refuses once the book has traded,
    because it would rewrite real paper history."""
    conn = _connect()
    held = conn.execute("SELECT COUNT(*) FROM mom_holdings WHERE shares > 0").fetchone()[0]
    traded = conn.execute("SELECT COUNT(*) FROM mom_fills WHERE side IN ('BUY', 'SELL')").fetchone()[0]
    if held or traded:
        raise SystemExit("refusing to rebase: the book holds stocks or has traded")
    old = _cash(conn)
    _set_cash(conn, float(args.capital))
    conn.execute("INSERT OR REPLACE INTO mom_settings VALUES ('capital', ?)", (str(float(args.capital)),))
    conn.execute("INSERT OR REPLACE INTO mom_settings VALUES ('rebased', ?)",
                 (f"{date.today().isoformat()} {old:,.0f} -> {float(args.capital):,.0f}",))
    # restart the interest clock on the new balance (no interest on money that was not there)
    conn.execute("INSERT OR REPLACE INTO mom_settings VALUES ('last_accrual', ?)", (date.today().isoformat(),))
    conn.commit()
    print(f"cash {old:,.0f} -> {float(args.capital):,.0f}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rebalance"); r.add_argument("--force", action="store_true")
    sub.add_parser("status"); sub.add_parser("history")
    rb = sub.add_parser("rebase"); rb.add_argument("--capital", type=float, required=True)
    rs = sub.add_parser("resolve"); rs.add_argument("symbol")
    g = rs.add_mutually_exclusive_group(required=True)
    g.add_argument("--ratio", type=float); g.add_argument("--genuine", action="store_true")
    a = ap.parse_args()
    return {"rebalance": cmd_rebalance, "status": cmd_status, "history": cmd_history,
            "resolve": cmd_resolve, "rebase": cmd_rebase}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
