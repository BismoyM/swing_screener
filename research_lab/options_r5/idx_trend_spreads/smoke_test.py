"""
smoke_test.py -- mechanics / invariant checks BEFORE pre-registration.

ai_assisted: true

Part A: SYNTHETIC chain (hand-made prices, no market data) -> every exit path of the engine is
        checked against hand arithmetic: profit-take, stop, expiry settlement (both legs ITM,
        exercise STT), missing-mark day, no same-day re-entry, margin cap, t+1 fill, last-day
        force close; plus the cost wrapper (gamma_lab.costs + 2026-04 top-up) and Black-76 IV.
Part B: REAL data, IS dates, a few configs -> prints NO outcome information (no P&L, no win
        rate, no exit reasons): only entry counts, skip reasons, sizing, margin and invariants.
"""
import math

import numpy as np
import pandas as pd

import configs as C
import its_engine as E
import its_lib as L
from gamma_lab.costs import option_charges

# =========================================================================== Part A
# ---- cost wrapper vs independent arithmetic
u = 100
r1 = dict(stt=0.0005, exch=0.00053, sebi=0.000001, stamp=0.00003)          # 2021
r4 = dict(stt=0.0010, exch=0.0003503, sebi=0.000001, stamp=0.00003)        # 2024-10..


def order(px, units, r, side, topup=0.0):
    v = px * units
    ex, se = r["exch"] * v, r["sebi"] * v
    stt = (r["stt"] + topup) * v if side == "SELL" else 0.0
    stamp = r["stamp"] * v if side == "BUY" else 0.0
    return 20 + ex + se + stt + stamp + 0.18 * (20 + ex + se)


got = L.leg_charges(10.0, 4.0, u, "2021-06-01", "2021-06-10", "SELL", settled=False)
exp = order(10.0, u, r1, "SELL") + order(4.0, u, r1, "BUY")
assert abs(got - exp) < 1e-3, (got, exp)
got = L.leg_charges(4.0, 1.0, u, "2025-06-01", "2025-06-10", "BUY", settled=False)
exp = order(4.0, u, r4, "BUY") + order(1.0, u, r4, "SELL")
assert abs(got - exp) < 1e-3, (got, exp)
got = L.leg_charges(10.0, 0.0, u, "2026-05-04", "2026-05-26", "SELL", settled=True)
exp = order(10.0, u, r4, "SELL", topup=0.0005)
assert abs(got - exp) < 1e-3, (got, exp)
got = L.leg_charges(3.0, 5.0, u, "2026-03-20", "2026-04-02", "BUY", settled=False)
exp = order(3.0, u, r4, "BUY") + order(5.0, u, r4, "SELL", topup=0.0005)
assert abs(got - exp) < 1e-3, (got, exp)
assert abs(L.entry_charges(10.0, u, "2021-06-01", "BUY") - order(10.0, u, r1, "BUY")) < 1e-3
assert abs(L.exercise_stt(50.0, u, "2025-06-01", True) - 0.00125 * 5000) < 1e-9
assert abs(L.exercise_stt(50.0, u, "2026-06-01", True) - 0.0015 * 5000) < 1e-9
assert L.exercise_stt(50.0, u, "2026-06-01", False) == 0.0
assert abs(L.slip_fill(100.0, "SELL") - 99.0) < 1e-12 and abs(L.slip_fill(2.0, "BUY") - 2.05) < 1e-12
assert abs(L.slip_fill(100.0, "BUY", 2.0) - 102.0) < 1e-12 and abs(L.slip_fill(2.0, "SELL", 2.0) - 1.90) < 1e-12
assert abs(L.margin_per_lot(200, 75, 25000, "2025-05-29", "peak") - (200 * 75 + 0.04 * 25000 * 75)) < 1e-6
assert abs(L.margin_per_lot(200, 75, 25000, "2025-05-29", "entry") - (200 * 75 + 0.02 * 25000 * 75)) < 1e-6
assert abs(L.margin_per_lot(200, 50, 18000, "2024-10-31", "peak") - (200 * 50 + 0.02 * 18000 * 50)) < 1e-6
print("cost / slippage / margin arithmetic: OK")

# ---- Black-76 IV: round trip, and equals Black-Scholes when tau = T_cal
for S, K, Tc, tau, sig, cp in ((22000, 22500, 20 / 365, 14 / 252, 0.14, True),
                               (48000, 46000, 9 / 365, 6 / 252, 0.18, False)):
    p = float(L.b76_price(S, K, Tc, tau, sig, cp))
    iv = float(L.b76_iv(p, S, K, Tc, tau, cp)[0])
    assert abs(iv - sig) < 1e-5, (iv, sig)
    bs = L.B.bs_price(S, K, Tc, L.RATE, sig, "CE" if cp else "PE")
    assert abs(float(L.b76_price(S, K, Tc, Tc, sig, cp)) - bs) < 1e-3, (bs,)
print("Black-76 trading-clock IV: OK")


# ---- synthetic market
class FakeD:
    def __init__(self, dates, spot):
        self.dates = dates
        self.spot = spot


class FakeMkt:
    def __init__(self, dates, marks, fsp, liq=None, syms=("NIFTY",)):
        self.syms = syms
        self.D = {s: FakeD(dates, {d: 1000.0 for d in dates}) for s in syms}
        self.cal = dates
        self.cidx = {d: i for i, d in enumerate(dates)}
        self.marks = marks              # {d: {(sym, k, o): price or None}}
        self.fsp = fsp                  # {e: value}
        self.liq = liq or {}

    def sessions(self, d, e):
        return self.cidx[e] - self.cidx[d]

    def mark(self, sym, d, e, k, o):
        return self.marks.get(d, {}).get((sym, k, o))

    def settlement(self, sym, e, d):
        return self.fsp[e], "fsp"

    def liquid_now(self, sym, d, e, k, o):
        p = self.liq.get(d, {}).get((sym, k, o))
        return None if p is None else (p, 1000.0, 1e7, 50.0, True, True)


DATES = ["2022-03-01", "2022-03-02", "2022-03-03", "2022-03-04", "2022-03-07", "2022-03-08",
         "2022-03-09", "2022-03-10"]
EXP = "2022-03-10"


def make_row(d, sym="NIFTY", state=1, cands=None, close=1000.0):
    return dict(sym=sym, d=d, e=EXP, n=DATES.index(EXP) - DATES.index(d), close=close, rv20=0.10,
                iv=0.15, S=1000.0, sd=50.0, state={"T200": state, "S50": state, "BOTH": state},
                state_own={"T200": state, "S50": state, "BOTH": state}, cand=cands or {})


def cand(short_k, long_k, ps, pl, o=1):
    return dict(legs=[(short_k, o, -1), (long_k, o, +1)], px=[ps, pl], vol=[1000.0, 1000.0],
                oi_lots=[1e5, 1e5], lot=50.0, width=abs(short_k - long_k), credit_raw=ps - pl, why=None)


cfg = dict(id="t", kind="trend", state="T200", side="UP", k=1.0, win="4-8", pt=0.5, gate=None, stop=2.0)

# A1: profit-take.  entry 2022-03-02 (n=6): short P100 @10, long P90 @4 -> fills 9.90 / 4.05
tab = {"NIFTY": {DATES[1]: make_row(DATES[1], cands={("P", 1.0): cand(100, 90, 10.0, 4.0)}),
                 DATES[2]: make_row(DATES[2], cands={("P", 1.0): cand(100, 90, 9.0, 3.0)})}}
marks = {DATES[2]: {("NIFTY", 100, 1): 4.0, ("NIFTY", 90, 1): 1.2}}
m = FakeMkt(DATES, marks, {EXP: 1000.0})
tr, eq, meta = E.run(m, tab, cfg, DATES[0], DATES[-1])
credit = 9.90 - 4.05
lots = int(15000 // ((10 - credit) * 50))
units = lots * 50
assert len(tr) == 1 and tr.iloc[0]["reason"] == "pt", tr
r = tr.iloc[0]
assert r["units"] == units and abs(r["credit"] - credit) < 1e-9
gross = (9.90 - 4.05) * units + (1.15 - 4.05) * units
chg = (order(9.90, units, r1, "SELL") + order(4.05, units, r1, "BUY")
       + order(1.15, units, r1, "SELL") + order(4.05, units, r1, "BUY"))
assert abs(r["gross"] - round(gross, 2)) < 0.02 and abs(r["charges"] - round(chg, 2)) < 0.02, (r["gross"], gross, r["charges"], chg)
assert abs(r["net"] - round(gross - chg, 2)) < 0.03
# no same-day re-entry on 03-03 (exit day), even though a candidate exists
assert meta["skips"].get("no_same_day_reentry", 0) == 1, meta
assert abs(r["margin"] - lots * (10 * 50 + 0.02 * 1000 * 50)) < 1e-6
print("A1 profit-take + charges + no same-day re-entry: OK")

# A2: stop.  short P100 @4, long P90 @2 -> fills 3.95 / 2.05, credit 1.90; stop when cost >= 5.70
tab = {"NIFTY": {DATES[1]: make_row(DATES[1], cands={("P", 1.0): cand(100, 90, 4.0, 2.0)})}}
marks = {DATES[2]: {("NIFTY", 100, 1): 5.0, ("NIFTY", 90, 1): 1.0},       # cost 4.0: hold
         DATES[3]: {("NIFTY", 100, 1): 8.0, ("NIFTY", 90, 1): None},      # missing mark: no check
         DATES[4]: {("NIFTY", 100, 1): 8.0, ("NIFTY", 90, 1): 2.0}}       # cost 6.0: stop
m = FakeMkt(DATES, marks, {EXP: 1000.0})
tr, eq, meta = E.run(m, tab, dict(cfg, pt=None), DATES[0], DATES[-1])
r = tr.iloc[0]
assert len(tr) == 1 and r["reason"] == "stop" and r["exit_date"] == DATES[4], tr
units = int(15000 // ((10 - 1.90) * 50)) * 50
gross = (3.95 - 8.08) * units + (1.95 - 2.05) * units
assert abs(r["gross"] - round(gross, 2)) < 0.02 and r["missing_marks"] == 1 and r["checks"] == 2
# daily MTM: on DATES[3] the long mark is missing -> carried at its last mark (1.0)
exp_unreal = (-(8.0 - 3.95) + (1.0 - 2.05)) * units - (order(3.95, units, r1, "SELL") + order(2.05, units, r1, "BUY"))
assert abs(eq[DATES[3]] - exp_unreal) < 0.01, (eq[DATES[3]], exp_unreal)
print("A2 stop + missing-mark day + MTM carry: OK")

# A3: expiry settlement, both legs ITM (FSP 85 < 90 < 100), no pt
tab = {"NIFTY": {DATES[1]: make_row(DATES[1], cands={("P", 1.0): cand(100, 90, 4.0, 2.0)})}}
marks = {d: {("NIFTY", 100, 1): 6.0, ("NIFTY", 90, 1): 3.0} for d in DATES[2:7]}   # cost 3.0 < 5.7
m = FakeMkt(DATES, marks, {EXP: 85.0})
tr, eq, meta = E.run(m, tab, dict(cfg, pt=None), DATES[0], DATES[-1], end_label="data_end")
r = tr.iloc[0]
assert r["reason"] == "expiry" and r["exit_date"] == EXP, tr
gross = (3.95 - 15.0) * units + (5.0 - 2.05) * units
chg = order(3.95, units, r1, "SELL") + order(2.05, units, r1, "BUY") + 0.00125 * 5.0 * units
assert abs(r["gross"] - round(gross, 2)) < 0.02 and abs(r["charges"] - round(chg, 2)) < 0.02, (r["charges"], chg)
assert abs(r["exit_cost"] - 10.0) < 1e-9
print("A3 expiry settlement at FSP (no exit order, exercise STT on long ITM leg): OK")

# A4: force close on the last day of the window (window ends before expiry)
tr, eq, meta = E.run(m, tab, dict(cfg, pt=None), DATES[0], DATES[5], end_label="split_end")
r = tr.iloc[0]
assert r["reason"] == "split_end" and r["exit_date"] == DATES[5]
gross = (3.95 - 6.06) * units + (2.95 - 2.05) * units
assert abs(r["gross"] - round(gross, 2)) < 0.02
print("A4 last-day force close at marks with slippage: OK")

# A5: control B opens a put AND a call spread; margin cap reduces the second
big = dict(legs=[(100, 1, -1), (60, 1, +1)], px=[2.0, 1.0], vol=[1e3, 1e3], oi_lots=[1e5, 1e5],
           lot=50.0, width=40, credit_raw=1.0, why=None)
bigc = dict(legs=[(110, 0, -1), (150, 0, +1)], px=[2.0, 1.0], vol=[1e3, 1e3], oi_lots=[1e5, 1e5],
            lot=50.0, width=40, credit_raw=1.0, why=None)
tab = {"NIFTY": {DATES[1]: make_row(DATES[1], close=20000.0, cands={("P", 1.0): big, ("C", 1.0): bigc})}}
m = FakeMkt(DATES, {}, {EXP: 105.0})
cfgb = dict(id="cb", kind="control", ctrl="B", k=1.0, win="4-8", pt=None, gate=None, stop=2.0)
tr, eq, meta = E.run(m, tab, cfgb, DATES[0], DATES[-1])
cr = 1.95 - 1.05
lots1 = int(15000 // ((40 - cr) * 50))
mlot = 40 * 50 + 0.02 * 20000 * 50
lots2 = int((180000 - lots1 * mlot) // mlot)
assert lots1 == 7 and lots2 == 1
assert tr.sort_values("side", ascending=False)["lots"].tolist() == [lots1, lots2], (tr[["side", "lots"]], lots1, lots2)
assert meta["peak_margin"] <= 180000 + 1e-6
assert set(tr["side"]) == {"P", "C"} and (tr["reason"] == "expiry").all()
print("A5 control-B two slots + margin cap: OK")

# A6: t+1 entry fills at the next day's price with the same strikes
tab = {"NIFTY": {DATES[1]: make_row(DATES[1], cands={("P", 1.0): cand(100, 90, 4.0, 2.0)})}}
liq = {DATES[2]: {("NIFTY", 100, 1): 5.0, ("NIFTY", 90, 1): 2.5}}
m = FakeMkt(DATES, {}, {EXP: 1000.0}, liq=liq)
tr, eq, meta = E.run(m, tab, dict(cfg, pt=None), DATES[0], DATES[-1], entry_lag=1)
r = tr.iloc[0]
assert r["entry_date"] == DATES[2] and r["signal_date"] == DATES[1] and abs(r["credit"] - (4.95 - 2.55)) < 1e-9
print("A6 t+1 fill: OK")

# A7: trend rule: UP takes nothing in a downtrend, TS takes the call side
tab = {"NIFTY": {DATES[1]: make_row(DATES[1], state=-1, cands={("P", 1.0): cand(100, 90, 4.0, 2.0),
                                                               ("C", 1.0): cand(110, 120, 4.0, 2.0, o=0)})}}
m = FakeMkt(DATES, {}, {EXP: 1000.0})
tr, _, _ = E.run(m, tab, dict(cfg, pt=None), DATES[0], DATES[-1])
assert tr.empty
tr, _, _ = E.run(m, tab, dict(cfg, side="TS", pt=None), DATES[0], DATES[-1])
assert len(tr) == 1 and tr.iloc[0]["side"] == "C" and tr.iloc[0]["reason"] == "expiry"
print("A7 trend side rules: OK")

# A8: stats on a hand series
eqs = pd.Series({"2022-01-03": 0.0, "2022-01-31": -5000.0, "2022-02-15": 3000.0, "2022-02-28": -12000.0,
                 "2022-03-31": 1000.0})
trs = pd.DataFrame({"exit_date": ["2022-02-15", "2022-03-31"], "net": [3000.0, -2000.0],
                    "reason": ["pt", "stop"]})
s = E.stats(trs, eqs, "2022-01-01", "2022-03-31")
assert s["max_dd"] == -15000.0 and s["worst_month"] == -7000.0 and s["win"] == 50.0, s
print("A8 stats (max DD on MTM, worst month = lower of realized / MTM): OK")

# =========================================================================== Part B
mkt = L.Market()
tab = L.build_table(mkt, "2021-01-01", "2023-12-31")
print("\nREAL DATA (IS dates only) -- NO P&L / win rate / exit reasons are printed")
print("BANKNIFTY basket weights:", mkt.bn_weights.round(3).to_dict())
for cid in ("T200|TS|k1|w4-8|pt50|g0", "BOTH|UP|k0.75|w9-21|ptN|gN", "S50|TS|k0.75|w4-8|pt50|gN",
            "C-B|k1|w4-8|ptN|gN"):
    cfg = C.BY_ID[cid]
    tr, eq, meta = E.run(mkt, tab, cfg, C.IS[0], C.IS[1])
    print(f"\n[{cid}] entries={len(tr)}  peak_margin={meta['peak_margin']:,.0f}  max_open={meta['max_open']}")
    print("  skips:", meta["skips"])
    if tr.empty:
        continue
    lo, hi = E.WINDOWS[cfg["win"]]
    assert meta["peak_margin"] <= E.MARGIN_CAP + 1e-6
    assert (tr["max_loss"] <= E.MAX_LOSS_CAP + 1).all()
    assert (tr["units"] == (tr["lots"] * tr["lot_size"]).round()).all()
    assert tr["sessions_entry"].between(lo, hi).all()
    assert (tr["exit_date"] >= tr["entry_date"]).all() and (tr["entry_date"] < "2023-12-29").all()
    assert (tr["min_leg_vol"] >= 50).all() and (tr["min_leg_oi_lots"] >= 50).all()
    slot = ["symbol", "side"] if cfg.get("ctrl") == "B" else ["symbol"]
    for _, g in tr.groupby(slot):
        g = g.sort_values("entry_date")
        assert (g["entry_date"].values[1:] > g["exit_date"].values[:-1]).all(), "overlap / same-day re-entry"
    if cfg.get("kind") == "trend":
        col = "st_" + cfg["state"]
        assert ((tr["side"] == "P") == (tr[col] == 1)).all()
        if cfg["side"] == "UP":
            assert (tr["side"] == "P").all()
    print("  lots:", tr["lots"].value_counts().sort_index().to_dict(),
          " max_loss median:", int(tr["max_loss"].median()), " margin median:", int(tr["margin"].median()))
    print("  entries by year:", tr["entry_date"].str[:4].value_counts().sort_index().to_dict(),
          " by index:", tr["symbol"].value_counts().to_dict(), " by side:", tr["side"].value_counts().to_dict())
    print("  credit/width median:", round(float((tr["credit"] / tr["width"]).median()), 3),
          " min leg volume (lots) min:", int(tr["min_leg_vol"].min()))
print("\ninvariants: OK")
