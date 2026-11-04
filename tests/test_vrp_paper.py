"""Offline tests for vrp_lab/vrp_paper.py -- synthetic chains, temp DB, no broker calls."""
import os
import sys
import json
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "vrp_lab"))
sys.path.insert(0, os.path.dirname(HERE))

import options_chain as oc  # noqa: E402
import vrp_paper as vp  # noqa: E402

SPOT = 50_000.0
STEP = 100.0
IV = 0.20
LOT = 30


def _expiry(days=7):
    return (date.today() + timedelta(days=days)).isoformat()


def _quote(px, vol=1000.0, oi=5000.0, spread=0.5, ltp=None):
    return {"ltp": px if ltp is None else ltp, "bid": max(px - spread, 0.05), "ask": px + spread,
            "volume": vol, "oi": oi}


def make_chain(expiry, width=30, overrides=None, iv=IV):
    """BS-priced chain around SPOT. overrides: {(strike, 'CE'|'PE'): quote dict or None}."""
    overrides = overrides or {}
    T = oc.years_to_expiry(expiry)
    atm = round(SPOT / STEP) * STEP
    rows = []
    for i in range(-width, width + 1):
        k = atm + i * STEP
        row = {"strike": k}
        for ot in ("CE", "PE"):
            px = round(oc.bs_price(SPOT, k, T, vp.RATE, iv, ot), 2)
            q = overrides[(k, ot)] if (k, ot) in overrides else _quote(max(px, 0.05))
            row[ot] = {"token": f"{int(k)}{ot}", "tradingsymbol": f"BN{int(k)}{ot}",
                       "strike": k, "option_type": ot, "lot_size": LOT, "quote": q}
        rows.append(row)
    return {"spot": SPOT, "atm": atm, "rows": rows, "quotes_available": True}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(vp, "DB", str(tmp_path / "vrp.db"))
    # the P5 margin cap is tested on its own below; here the sleeve is large enough never to
    # bind, and the real momentum ledger is never read
    monkeypatch.setattr(vp, "CONDOR_CAPITAL", 10_000_000.0)
    monkeypatch.setattr(vp, "MOMENTUM_DB", str(tmp_path / "no_momentum.db"))
    exp = _expiry(7)
    state = {"rv": 0.10, "iv": IV, "overrides": {}, "widths": []}

    def fake_chain(u, e, width=30):
        state["widths"].append(width)
        return make_chain(e, width=width, overrides=state["overrides"], iv=state["iv"])

    monkeypatch.setattr(oc, "get_expiries", lambda u: [exp])
    monkeypatch.setattr(oc, "build_chain", fake_chain)
    monkeypatch.setattr(oc, "strike_step", lambda u, e: STEP)
    monkeypatch.setattr(vp, "realized_vol", lambda u, n=20: state["rv"])
    monkeypatch.setattr(oc, "get_spot", lambda u: SPOT)
    monkeypatch.setattr(oc, "get_underlying_candles", lambda u, days=30, interval="1d": None)
    return {"exp": exp, "state": state, "conn": vp._connect()}


def _open(env):
    msg = vp.try_open(env["conn"], "BANKNIFTY", force=True)
    assert "OPENED" in msg, msg
    return env["conn"].execute("SELECT * FROM vrp_positions").fetchone()


def _backdate_entry(env, days=1):
    d = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    env["conn"].execute("UPDATE vrp_positions SET entry_time=?", (d,))
    env["conn"].commit()


def _at(hour, minute, day=None):
    day = day or date.today()
    return datetime(day.year, day.month, day.day, hour, minute)


# ── leg hygiene ──────────────────────────────────────────────────────────────

def test_tradable_rejects_stale_and_out_of_touch():
    assert vp.tradable({"quote": _quote(100)})
    assert not vp.tradable({"quote": _quote(0.10, vol=0)})            # untraded theoretical print
    assert not vp.tradable({"quote": _quote(100, ltp=120)})           # LTP above the ask
    assert not vp.tradable({"quote": {"ltp": 100, "volume": 5, "oi": 5}})  # no two-sided quote
    assert vp.tradable({"quote": {"ltp": 100, "volume": 5, "oi": 5}}, require_touch=False)


def test_stale_wing_print_is_never_bought(env):
    sd = SPOT * IV * (7 / 365.0) ** 0.5
    kps = round((SPOT - sd) / STEP) * STEP
    kpw = round((kps - 0.5 * sd) / STEP) * STEP
    env["state"]["overrides"] = {(kpw, "PE"): _quote(0.10, vol=0.0)}
    pos = _open(env)
    wing = [l for l in json.loads(pos["legs"]) if l["side"] == "BUY" and l["option_type"] == "PE"][0]
    assert wing["strike"] != kpw and wing["entry"] > 1.0


def test_fills_are_executable_and_on_tick(env):
    pos = _open(env)
    rows = {r["strike"]: r for r in make_chain(env["exp"])["rows"]}
    for l in json.loads(pos["legs"]):
        q = rows[l["strike"]][l["option_type"]]["quote"]
        assert abs(l["entry"] / vp.TICK - round(l["entry"] / vp.TICK)) < 1e-6
        if l["side"] == "SELL":
            assert l["entry"] <= q["bid"] + 1e-9 and l["entry"] <= q["ltp"] * 0.99 + 1e-9
        else:
            assert l["entry"] >= q["ask"] - 1e-9 and l["entry"] >= q["ltp"] * 1.01 - 1e-9


def test_pcp_drops_both_sides_of_a_parity_broken_strike(env):
    """Calls quoted off a stale spot break put-call parity. Parity says one side of
    the strike is wrong but not which, so both the call and the put are dropped.
    (No-arb alone also removes these calls, but would keep the puts.)"""
    exp = env["exp"]
    T = oc.years_to_expiry(exp)
    atm = round(SPOT / STEP) * STEP
    block = [atm + i * STEP for i in range(6, 11)]
    stale = {(k, "CE"): _quote(round(oc.bs_price(SPOT * 1.06, k, T, vp.RATE, IV, "CE"), 2))
             for k in block}
    rows = {r["strike"]: r for r in make_chain(exp, overrides=stale)["rows"]}
    cce, cpe, F = vp.clean_strikes(rows, SPOT, T)
    assert abs(F / SPOT - 1) < 0.01
    assert not (set(block) & cce)
    assert not (set(block) & cpe)
    assert {atm - STEP, atm, atm + STEP} <= cce & cpe


def test_noarb_removes_convexity_violator_and_keeps_clean_chain(env):
    exp = env["exp"]
    T = oc.years_to_expiry(exp)
    rows = {r["strike"]: r for r in make_chain(exp)["rows"]}
    cce, cpe, _ = vp.clean_strikes(rows, SPOT, T)
    assert len(cce) == len(rows) and len(cpe) == len(rows)          # clean BS chain survives intact
    atm = round(SPOT / STEP) * STEP
    k = atm - 8 * STEP                                               # OTM put, below parity range
    good = oc.bs_price(SPOT, k, T, vp.RATE, IV, "PE")
    rows[k]["PE"]["quote"] = _quote(round(good + 40.0, 2), vol=10.0)  # bump breaks convexity
    cce2, cpe2, _ = vp.clean_strikes(rows, SPOT, T)
    assert k not in cpe2 and (cpe - cpe2) == {k}


# ── gate, sizing, strike placement ───────────────────────────────────────────

def test_no_signal_below_gate_is_logged(env):
    env["state"]["rv"] = 0.19
    msg = vp.try_open(env["conn"], "BANKNIFTY", force=True)
    assert "no signal" in msg
    row = env["conn"].execute("SELECT decision, vrp, vrp_td FROM vrp_signals").fetchone()
    assert row["decision"] == "NO_SIGNAL" and row["vrp"] < vp.VRP_MIN and row["vrp_td"] is not None


def test_high_iv_widens_chain_and_never_skips_on_size(env):
    env["state"]["iv"], env["state"]["rv"] = 0.45, 0.25            # stress regime: big VRP, wide SD
    pos = _open(env)
    assert max(env["state"]["widths"]) > vp.CHAIN_WIDTH           # fetched beyond +/-30 strikes
    assert pos["lots"] >= 1                                        # risk sizing never skips
    sd = SPOT * 0.45 * (7 / 365.0) ** 0.5
    legs = {(l["side"], l["option_type"]): l["strike"] for l in json.loads(pos["legs"])}
    assert abs(legs[("BUY", "CE")] - (SPOT + 1.5 * sd)) <= max(1.5 * STEP, 0.1 * sd)


def test_strike_far_from_target_is_skipped(env):
    sd = SPOT * IV * (7 / 365.0) ** 0.5
    target = SPOT + sd
    # remove every call within 400 points of the short-call target -> nearest clean is far off
    env["state"]["overrides"] = {(k, "CE"): None for k in
                                 [round(target / STEP) * STEP + i * STEP for i in range(-4, 5)]}
    msg = vp.try_open(env["conn"], "BANKNIFTY", force=True)
    assert "too far from target" in msg
    assert env["conn"].execute("SELECT COUNT(*) FROM vrp_positions").fetchone()[0] == 0


def test_outside_window_never_enters(env, monkeypatch):
    monkeypatch.setattr(vp, "_in_window", lambda now=None: False)
    assert "outside entry window" in vp.try_open(env["conn"], "BANKNIFTY")
    assert env["conn"].execute("SELECT COUNT(*) FROM vrp_positions").fetchone()[0] == 0


def test_window_bounds():
    d = datetime(2026, 10, 27)  # a Tuesday
    assert vp._in_window(d.replace(hour=14, minute=45))
    assert not vp._in_window(d.replace(hour=14, minute=39))
    assert not vp._in_window(d.replace(hour=15, minute=11))
    assert not vp._in_window(datetime(2026, 10, 25, 14, 45))  # Sunday


def test_log_eod_works_without_bid_ask(env):
    exp = env["exp"]
    T = oc.years_to_expiry(exp)
    no_book = {}
    atm = round(SPOT / STEP) * STEP
    for i in range(-30, 31):
        k = atm + i * STEP
        for ot in ("CE", "PE"):
            px = max(round(oc.bs_price(SPOT, k, T, vp.RATE, IV, ot), 2), 0.05)
            no_book[(k, ot)] = {"ltp": px, "volume": 100.0, "oi": 100.0, "bid": None, "ask": None}
    env["state"]["overrides"] = no_book
    msg = vp.log_eod(env["conn"], "BANKNIFTY")
    assert "EOD snapshot IV" in msg
    row = env["conn"].execute("SELECT phase, iv FROM vrp_signals").fetchone()
    assert row["phase"] == "EOD" and row["iv"] == pytest.approx(IV, abs=0.01)


# ── management ───────────────────────────────────────────────────────────────

def _stressed_quotes(pos, factor=3):
    big = pos["net_credit"] * factor
    return {l["token"]: ({"ask": big, "bid": big - 1} if l["side"] == "SELL" else {"bid": 1.0, "ask": 2.0})
            for l in json.loads(pos["legs"])}, big


def test_stop_only_at_close_from_the_day_after_entry(env, monkeypatch):
    pos = _open(env)
    quotes, _ = _stressed_quotes(pos)
    monkeypatch.setattr(oc, "get_quotes", lambda contracts: quotes)
    assert "STOP" not in vp.manage(env["conn"], now=_at(15, 25))[0]   # entry day: never
    _backdate_entry(env)
    assert "STOP" not in vp.manage(env["conn"], now=_at(11, 0))[0]    # intraday: mark only
    assert "STOP" in vp.manage(env["conn"], now=_at(15, 25))[0]       # next day at the close


def test_stop_closes_at_executable_prices(env, monkeypatch):
    pos = _open(env)
    _backdate_entry(env)
    quotes, big = _stressed_quotes(pos)
    monkeypatch.setattr(oc, "get_quotes", lambda contracts: quotes)
    assert "STOP" in vp.manage(env["conn"], now=_at(15, 25))[0]
    row = env["conn"].execute("SELECT * FROM vrp_positions").fetchone()
    assert row["status"] == "CLOSED" and row["exit_reason"] == "STOP" and row["net"] < 0
    legs = json.loads(pos["legs"])
    expect = sum((-1 if l["side"] == "SELL" else 1) *
                 ((big if l["side"] == "SELL" else 1.0) - l["entry"]) for l in legs) * row["units"]
    assert row["gross"] == pytest.approx(expect, rel=1e-9)


def test_close_prices_wing_rules():
    legs = [{"token": "a", "side": "SELL"}, {"token": "b", "side": "SELL"},
            {"token": "c", "side": "BUY"}, {"token": "d", "side": "BUY"}]
    q = {"a": {"ask": 50}, "b": {"ask": 40}, "c": {"bid": None}, "d": {}}
    assert vp.close_prices(legs, q) == {"a": 50.0, "b": 40.0, "c": 0.0, "d": 0.0}  # no buyer -> 0
    assert vp.close_prices(legs, {"a": {"ask": 50}, "b": {"ask": 40}, "c": {"bid": 3}}) is None  # d missing
    assert vp.close_prices(legs, {"a": {"ask": 50}, "b": {}, "c": {}, "d": {}}) is None    # short unquoted


def test_expiry_settles_on_official_close_with_utc_stamped_candles(env, monkeypatch):
    _open(env)
    exp = date.today() - timedelta(days=1)
    env["conn"].execute("UPDATE vrp_positions SET expiry=?", (exp.isoformat(),))
    env["conn"].commit()
    # the feed stamps the expiry-day bar 18:30 UTC of the PREVIOUS calendar day (trap 13);
    # a decoy bar for the day before carries a different close
    idx = pd.DatetimeIndex([pd.Timestamp(exp - timedelta(days=2)).replace(hour=18, minute=30),
                            pd.Timestamp(exp - timedelta(days=1)).replace(hour=18, minute=30)], tz="UTC")
    candles = pd.DataFrame({"Close": [SPOT * 1.5, SPOT]}, index=idx)
    monkeypatch.setattr(oc, "get_underlying_candles", lambda u, days=30, interval="1d": candles)
    msgs = vp.manage(env["conn"])
    assert "settled at expiry close 50,000 (candle)" in msgs[0]
    row = env["conn"].execute("SELECT * FROM vrp_positions").fetchone()
    assert row["exit_reason"] == "EXPIRY(candle)" and row["gross"] > 0


def test_expiry_waits_for_a_settlement_price(env):
    _open(env)
    env["conn"].execute("UPDATE vrp_positions SET expiry=?", ((date.today() - timedelta(days=1)).isoformat(),))
    env["conn"].commit()
    assert "no settlement price yet" in vp.manage(env["conn"])[0]       # candles None, not expiry day
    assert env["conn"].execute("SELECT status FROM vrp_positions").fetchone()[0] == "OPEN"


# ── time ─────────────────────────────────────────────────────────────────────

def test_trading_years_counts_weekdays_only():
    ty = vp.trading_years("2026-10-27", datetime(2026, 10, 23, 14, 45))   # Fri 14:45 -> Tue
    assert ty * 252 == pytest.approx(2 + 45 / 375, rel=1e-9)


def test_trading_years_today_is_at_most_one_session():
    exp = "2026-10-27"
    assert vp.trading_years(exp, datetime(2026, 10, 23, 2, 16)) * 252 == pytest.approx(3.0)
    assert vp.trading_years(exp, datetime(2026, 10, 23, 16, 0)) * 252 == pytest.approx(2.0)
    assert vp.trading_years(exp, datetime(2026, 10, 24, 11, 0)) * 252 == pytest.approx(2.0)



# ── P5 portfolio margin (owner-approved 2026-11-04) ──────────────────────────

def _momentum_db(path, cash, holdings=()):
    """holdings: (symbol, shares, frozen) rows, as in momentum_paper's ledger."""
    import sqlite3
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE mom_settings (key TEXT PRIMARY KEY, value TEXT)")
    con.execute("CREATE TABLE mom_holdings (symbol TEXT PRIMARY KEY, shares REAL, frozen INTEGER DEFAULT 0)")
    con.execute("INSERT INTO mom_settings VALUES ('cash', ?)", (str(cash),))
    con.executemany("INSERT INTO mom_holdings VALUES (?, ?, ?)", holdings)
    con.commit()
    con.close()


def test_margin_peak_adds_expiry_day_elm_from_nov_2024():
    assert vp.margin_peak(1000, 30, 55_000, "2024-11-19") == pytest.approx(1000 * 30 + 0.04 * 55_000 * 30)
    assert vp.margin_peak(1000, 30, 55_000, "2026-11-25") == pytest.approx(1000 * 30 + 0.08 * 55_000 * 30)


def test_momentum_cash_backs_condors_only_when_idle_and_expiring_this_month(tmp_path, monkeypatch):
    path = str(tmp_path / "mom.db")
    monkeypatch.setattr(vp, "MOMENTUM_DB", path)
    today = date(2026, 11, 4)
    assert vp.momentum_idle_cash("2026-11-25", today) == 0.0           # no momentum ledger
    _momentum_db(path, 100_000.0)
    assert vp.momentum_idle_cash("2026-11-25", today) == pytest.approx(90_000.0)   # cash after the 10% haircut
    assert vp.momentum_idle_cash("2026-12-01", today) == 0.0           # would tie up next month's cash
    os.remove(path)
    _momentum_db(path, 3_000.0, holdings=[("ABC", 10.0, 0)])
    assert vp.momentum_idle_cash("2026-11-25", today) == 0.0           # invested: its cash is not idle
    os.remove(path)
    _momentum_db(path, 95_000.0, holdings=[("XYZ", 5.0, 1)])           # only a FROZEN name left
    assert vp.momentum_idle_cash("2026-11-25", today) == pytest.approx(95_000.0 * 0.9)   # its cash still counts


def test_one_lot_beyond_the_margin_capital_is_skipped_not_forced(env, monkeypatch):
    monkeypatch.setattr(vp, "CONDOR_CAPITAL", 100_000.0)               # Rs1L sleeve, momentum invested
    msg = vp.try_open(env["conn"], "BANKNIFTY", force=True)
    assert "margin" in msg and "OPENED" not in msg, msg
    assert env["conn"].execute("SELECT COUNT(*) FROM vrp_positions").fetchone()[0] == 0
    row = env["conn"].execute("SELECT decision FROM vrp_signals ORDER BY id DESC").fetchone()
    assert row["decision"].startswith("SIGNAL_SKIPPED: margin")


def test_idle_momentum_cash_lets_the_condor_trade_within_margin(env, tmp_path, monkeypatch):
    monkeypatch.setattr(vp, "CONDOR_CAPITAL", 100_000.0)
    exp = env["exp"]
    path = str(tmp_path / "mom_idle.db")
    _momentum_db(path, 100_000.0)
    monkeypatch.setattr(vp, "MOMENTUM_DB", path)
    real = vp.momentum_idle_cash                                      # "today" in the expiry's month
    monkeypatch.setattr(vp, "momentum_idle_cash", lambda e, today=None: real(e, date.fromisoformat(e)))
    pos = _open(env)
    capital = 100_000.0 + 0.9 * 100_000.0                             # sleeve + idle momentum after haircut
    mlu = pos["max_loss"] / pos["units"]
    assert pos["lots"] == vp.p5_lots(capital, mlu, LOT, pos["width"], SPOT, exp) >= 1
    assert vp.margin_peak(pos["width"], pos["units"], SPOT, exp) <= capital


def test_sleeve_capital_compounds_closed_condor_pnl(env):
    c = env["conn"]
    c.execute("INSERT INTO vrp_positions (underlying, status, net) VALUES ('BANKNIFTY', 'CLOSED', 4200.0)")
    c.execute("INSERT INTO vrp_positions (underlying, status, net) VALUES ('BANKNIFTY', 'CLOSED', -1200.0)")
    c.execute("INSERT INTO vrp_positions (underlying, status, net) VALUES ('BANKNIFTY', 'OPEN', NULL)")
    c.commit()
    assert vp.sleeve_capital(c) == pytest.approx(vp.CONDOR_CAPITAL + 3000.0)



def test_p5_lots_risk_sizing_then_steps_down_to_the_margin():
    exp = "2026-11-25"                                                # expiry-day add-on applies
    # margin per lot = 100 x 10 + 0.08 x 1,000 x 10 = Rs1,800; risk per lot = 50 x 10 = Rs500
    assert vp.margin_peak(100, 10, 1_000, exp) == pytest.approx(1_800.0)
    assert vp.p5_lots(20_000.0, 50, 10, 100, 1_000, exp) == 3         # 7.5% of 20k = 1,500 -> 3 lots; 3 x 1,800 fits
    assert vp.p5_lots(4_000.0, 1, 10, 100, 1_000, exp) == 2           # risk says 30 lots, margin allows only 2
    assert vp.p5_lots(1_700.0, 50, 10, 100, 1_000, exp) == 0          # one lot does not fit: no trade
    assert vp.p5_lots(1_800.0, 500, 10, 100, 1_000, exp) == 1         # risk below one lot still trades one


def test_closed_condor_profits_add_to_the_margin_capital_used_for_entry(env, monkeypatch):
    monkeypatch.setattr(vp, "CONDOR_CAPITAL", 100_000.0)              # alone: one lot does not fit
    assert "margin" in vp.try_open(env["conn"], "BANKNIFTY", force=True)
    c = env["conn"]
    c.execute("INSERT INTO vrp_positions (underlying, status, net) VALUES ('BANKNIFTY', 'CLOSED', 120000.0)")
    c.commit()
    msg = vp.try_open(c, "BANKNIFTY", force=True)                     # Rs2.2L now covers one lot
    assert "OPENED" in msg, msg
