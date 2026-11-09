"""Offline tests for momentum_lab/momentum_paper.py -- synthetic price cache, temp DB."""
import os
import sys
import types
from datetime import date

import numpy as np
import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "momentum_lab"))

import momentum_paper as mp  # noqa: E402

N_DAYS = 300


def _days():
    return pd.bdate_range(end=pd.Timestamp(date.today()), periods=N_DAYS)


def _frame(closes, utc=False):
    idx = _days()
    if utc:   # the feed stamps some symbols 18:30 UTC of the previous calendar day
        idx = (idx - pd.Timedelta(hours=5, minutes=30)).tz_localize("UTC")
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes,
                         "Volume": 1.0}, index=idx)


def _trend(start, total_return, n=N_DAYS):
    return start * np.exp(np.linspace(0, np.log(1 + total_return), n))


@pytest.fixture
def cache(tmp_path, monkeypatch):
    """Twelve symbols S00..S11 with steadily rising, distinct 12-month returns plus NIFTY."""
    series = {f"S{i:02d}": _trend(100, 0.05 * (i + 1)) for i in range(12)}
    series["^NSEI"] = _trend(20000, 0.20)                     # above its 200-day average
    state = {"series": series, "utc": set()}

    def write(upto=None):
        """upto=-1 hides the latest bar (the book's view one session earlier)."""
        data = {s: _frame(c, utc=s in state["utc"]).iloc[:upto] for s, c in state["series"].items()}
        pd.to_pickle(data, tmp_path / "ohlcv_450d_1d_test.pkl")
        (tmp_path / "universe.txt").write_text(
            "\n".join(s for s in state["series"] if s != "^NSEI") + "\n")

    monkeypatch.setattr(mp, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(mp, "UNIVERSE_FILE", str(tmp_path / "universe.txt"))
    monkeypatch.setattr(mp, "DB", str(tmp_path / "mom.db"))
    write()
    state["write"] = write
    return state


def _rebalance(force=True):
    return mp.cmd_rebalance(types.SimpleNamespace(force=force))


def _holdings():
    conn = mp._connect()
    return {r["symbol"]: dict(r) for r in conn.execute("SELECT * FROM mom_holdings")}


def test_utc_stamped_symbol_aligns_with_naive_ones(cache):
    cache["utc"] = {"S03"}
    cache["write"]()
    px, raw, nifty, _ = mp.load_prices()
    assert len(px) == N_DAYS and int((px.index.dayofweek >= 5).sum()) == 0
    assert px["S03"].notna().all()


def test_first_rebalance_buys_top10_equal_weight(cache):
    _rebalance()
    h = _holdings()
    assert set(h) == {f"S{i:02d}" for i in range(2, 12)}       # the 10 strongest
    px, raw, _, _ = mp.load_prices()
    values = [h[s]["shares"] * raw[s].iloc[-1] for s in h]
    assert max(values) / min(values) < 1.02                      # equal weight
    assert mp._cash(mp._connect()) >= 0


def test_back_adjusted_split_on_held_name_preserves_value(cache):
    _rebalance()
    before = _holdings()["S11"]
    px0, raw0, _, _ = mp.load_prices()
    v0 = before["shares"] * raw0["S11"].iloc[-1]
    cache["series"]["S11"] = cache["series"]["S11"] * 0.2        # cache rewrites history: 1:5 split
    cache["write"]()
    conn = mp._connect()
    _, raw, _, _ = mp.load_prices(["S11"])
    mp.reconcile(conn, raw, date.today().isoformat())
    conn.commit()
    after = _holdings()["S11"]
    assert after["shares"] == pytest.approx(before["shares"] * 5, rel=1e-6)
    assert after["shares"] * raw["S11"].iloc[-1] == pytest.approx(v0, rel=1e-6)
    assert not after["frozen"]


def test_ratio_matching_jump_freezes_until_the_cache_confirms_the_split(cache):
    cache["write"](upto=-1)                                      # book opened yesterday
    _rebalance()
    before = _holdings()["S10"]
    s = cache["series"]["S10"].copy()
    s[-1] = s[-2] * 0.5 * 1.02                                   # today: -49%: a 1:1 bonus OR a real crash
    cache["series"]["S10"] = s
    cache["write"]()
    conn = mp._connect()
    _, raw, _, _ = mp.load_prices(["S10"])
    mp.reconcile(conn, raw, date.today().isoformat())
    conn.commit()
    mid = _holdings()["S10"]
    assert mid["frozen"] == 1 and mid["shares"] == before["shares"]   # no guess either way
    assert mid["frozen_reason"].startswith(mp.PENDING_SPLIT)
    # a genuine crash: the cache never back-adjusts -> stays frozen on the next run
    mp.reconcile(conn, raw, date.today().isoformat())
    conn.commit()
    assert _holdings()["S10"]["frozen"] == 1
    # it WAS a bonus: the cache back-adjusts all earlier closes by 0.5 -> auto-confirmed, shares doubled
    s2 = s.copy()
    s2[:-1] = s2[:-1] * 0.5
    cache["series"]["S10"] = s2
    cache["write"]()
    _, raw2, _, _ = mp.load_prices(["S10"])
    mp.reconcile(conn, raw2, date.today().isoformat())
    conn.commit()
    after = _holdings()["S10"]
    assert not after["frozen"]
    assert after["shares"] == pytest.approx(before["shares"] * 2, rel=1e-9)


def test_unexplained_drop_freezes_and_is_never_sold(cache):
    cache["write"](upto=-1)
    _rebalance()
    s = cache["series"]["S09"].copy()
    s[-1] = s[-2] * 0.62                                         # -38%: demerger-like, no standard ratio
    cache["series"]["S09"] = s
    cache["write"]()
    _rebalance()
    h = _holdings()
    assert "S09" in h and h["S09"]["frozen"] == 1 and "unexplained" in h["S09"]["frozen_reason"]
    fills = mp._connect().execute("SELECT side FROM mom_fills WHERE symbol='S09'").fetchall()
    assert "SELL" not in [f[0] for f in fills]
    # a human resolves it as a 0.6 demerger factor -> rescaled and unfrozen
    sh = h["S09"]["shares"]
    assert mp.cmd_resolve(types.SimpleNamespace(symbol="S09", ratio=0.6, genuine=False)) == 0
    h2 = _holdings()["S09"]
    assert h2["frozen"] == 0 and h2["shares"] == pytest.approx(sh / 0.6)


def test_stale_holding_is_frozen_not_valued_at_entry(cache):
    _rebalance()
    s = cache["series"]["S08"].astype(float).copy()
    s[-8:] = np.nan                                              # feed stopped 8 sessions ago
    cache["series"]["S08"] = s
    cache["write"]()
    conn = mp._connect()
    _, raw, _, _ = mp.load_prices(["S08"])
    mp.reconcile(conn, raw, date.today().isoformat())
    conn.commit()
    h = _holdings()["S08"]
    assert h["frozen"] == 1 and "no price since" in h["frozen_reason"]
    assert mp._last_price(raw, "S08") == pytest.approx(cache["series"]["S08"][-9])


def test_overweight_winner_is_trimmed_back_to_equal_weight(cache):
    cache["write"](upto=-1)
    _rebalance()
    s = cache["series"]["S11"].copy()
    s[-1] = s[-2] * 1.20                                         # +20% day: genuine, below jump limit
    cache["series"]["S11"] = s
    cache["write"]()
    _rebalance()
    fills = [f[0] for f in mp._connect().execute("SELECT side FROM mom_fills WHERE symbol='S11'")]
    assert "TRIM" in fills
    h = _holdings()
    _, raw, _, _ = mp.load_prices()
    values = [h[s]["shares"] * raw[s].iloc[-1] for s in h]
    assert max(values) / min(values) < 1.1
    assert mp._cash(mp._connect()) >= 0


def test_ranking_skips_ambiguous_ratio_jump_and_counts_real_crash(cache):
    s11 = cache["series"]["S11"].copy()
    s11[150:] = s11[150:] * 0.2                                  # unadjusted 1:5 split mid-year
    s10 = cache["series"]["S10"].copy()
    s10[150:] = s10[150:] * 0.70                                 # genuine -30% crash
    cache["series"]["S11"], cache["series"]["S10"] = s11, s10
    cache["write"]()
    px, raw, nifty, _ = mp.load_prices()
    targets, regime, _, _ = mp.pick_targets(px, nifty)
    assert regime == "RISK_ON"
    assert "S11" not in targets                                  # unadjusted ratio jump: ambiguous -> skipped
    assert "S10" not in targets                                  # the crash counts


def test_target_needs_a_current_price(cache):
    s = cache["series"]["S11"].astype(float).copy()
    s[-5:] = np.nan                                              # beyond the 3-session fill
    cache["series"]["S11"] = s
    cache["write"]()
    px, raw, nifty, _ = mp.load_prices()
    targets, _, _, _ = mp.pick_targets(px, nifty)
    assert "S11" not in targets


def test_month_guard(cache, capsys):
    _rebalance(force=False)
    run_at = mp._connect().execute("SELECT run_at FROM mom_rebalances").fetchone()[0]
    capsys.readouterr()
    _rebalance(force=False)
    assert "already rebalanced" in capsys.readouterr().out
    assert mp._connect().execute("SELECT run_at FROM mom_rebalances").fetchone()[0] == run_at


def test_risk_off_sells_everything_unfrozen(cache):
    _rebalance()
    cache["series"]["^NSEI"] = _trend(20000, -0.20)               # below its 200-day average
    cache["write"]()
    _rebalance()
    assert _holdings() == {}
    assert mp._cash(mp._connect()) == pytest.approx(mp._equity(mp._connect(), mp.load_prices()[1]))


# ── liquid-fund yield on idle cash + the P5 rebase (2026-11-04) ───────────────

def test_interest_clock_accrues_each_elapsed_period_once(cache):
    from datetime import date as d_
    conn = mp._connect()
    assert mp.accrue_interest(conn, d_(2026, 11, 1)) == 0.0              # first call: clock only
    cash0 = mp._cash(conn)
    first = mp.accrue_interest(conn, d_(2026, 12, 1))                    # 30 days later
    assert first == pytest.approx(cash0 * (1.06 ** (30 / 365) - 1))
    assert mp.accrue_interest(conn, d_(2026, 12, 1)) == 0.0              # same day again: nothing
    second = mp.accrue_interest(conn, d_(2026, 12, 31))                  # the clock moved: 30 days, not 60
    assert second == pytest.approx((cash0 + first) * (1.06 ** (30 / 365) - 1))
    assert mp._cash(conn) == pytest.approx(cash0 + first + second)
    row = conn.execute("SELECT side, pnl FROM mom_fills ORDER BY id DESC").fetchone()
    assert row["side"] == "INTEREST" and row["pnl"] == pytest.approx(second, abs=0.01)


def test_interest_is_on_cash_only_when_the_book_holds_stocks(cache):
    from datetime import date as d_, timedelta as td_
    _rebalance()                                                          # risk-on fixture: buys 10 names
    conn = mp._connect()
    assert conn.execute("SELECT COUNT(*) FROM mom_holdings").fetchone()[0] == 10
    cash = mp._cash(conn)
    got = mp.accrue_interest(conn, d_.today() + td_(days=30))
    assert got == pytest.approx(cash * (1.06 ** (30 / 365) - 1))        # not on the stock value


def test_rebalance_books_interest_before_the_month_s_trades(cache):
    from datetime import date as d_, timedelta as td_
    conn = mp._connect()
    conn.execute("INSERT OR REPLACE INTO mom_settings VALUES ('last_accrual', ?)",
                 ((d_.today() - td_(days=30)).isoformat(),))
    conn.commit()
    cash0 = mp._cash(conn)
    _rebalance()
    fills = list(mp._connect().execute("SELECT id, side, pnl FROM mom_fills ORDER BY id"))
    assert fills[0]["side"] == "INTEREST" and fills[0]["pnl"] == pytest.approx(cash0 * (1.06 ** (30 / 365) - 1), abs=0.01)
    assert {f["side"] for f in fills[1:]} == {"BUY"}


def test_rebase_sets_capital_restarts_the_clock_and_refuses_once_traded(cache):
    import types as t_
    from datetime import date as d_
    assert mp.cmd_rebase(t_.SimpleNamespace(capital=150_000.0)) == 0    # differs from the 1L default
    conn = mp._connect()
    assert mp._cash(conn) == 150_000.0 and mp._capital(conn) == 150_000.0
    last = conn.execute("SELECT value FROM mom_settings WHERE key='last_accrual'").fetchone()[0]
    assert last == d_.today().isoformat()
    conn.execute("INSERT INTO mom_fills (fill_date, symbol, side, shares, price) VALUES ('2026-10-01', 'ABC', 'BUY', 1, 100)")
    conn.execute("INSERT INTO mom_fills (fill_date, symbol, side, shares, price) VALUES ('2026-10-02', 'ABC', 'SELL', 1, 101)")
    conn.commit()                                                         # traded, now flat again
    with pytest.raises(SystemExit):
        mp.cmd_rebase(t_.SimpleNamespace(capital=500_000.0))
