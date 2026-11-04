"""smoke_test.py -- mechanics / invariant checks BEFORE pre-registration.
ai_assisted: true
Deliberately prints NO outcome information (no P&L, win rate, exit reasons): only entry
counts, skip reasons, sizing, margin and invariant assertions, plus a synthetic arithmetic
check of the cost model and expiry settlement."""
import math

import numpy as np

import bmc_lib as L
import bmc_engine as E

# ---- synthetic cost / settlement arithmetic
u = 30
assert abs(L.slip_fill(100.0, 1.0, "SELL") - 99.0) < 1e-9
assert abs(L.slip_fill(100.0, 1.0, "BUY") - 101.0) < 1e-9
assert abs(L.slip_fill(2.0, 1.0, "BUY") - 2.05) < 1e-9        # one-tick floor
c_sell = L.order_charges(100.0, u, "2025-06-02", "SELL")
exp_sell = 20 + 0.0003503 * 3000 + 0.000001 * 3000 + 0.001 * 3000 + 0.18 * (20 + 0.0003503 * 3000 + 0.000001 * 3000)
assert abs(c_sell - exp_sell) < 1e-6, (c_sell, exp_sell)
c_buy = L.order_charges(100.0, u, "2021-06-02", "BUY")
exp_buy = 20 + 0.00053 * 3000 + 0.000001 * 3000 + 0.00003 * 3000 + 0.18 * (20 + 0.00053 * 3000 + 0.000001 * 3000)
assert abs(c_buy - exp_buy) < 1e-6
assert abs(L.exercise_charges(200.0, u, "2025-06-02", True) - 0.00125 * 6000) < 1e-9
assert abs(L.exercise_charges(200.0, u, "2026-06-02", True) - 0.0015 * 6000) < 1e-9
assert L.exercise_charges(200.0, u, "2026-06-02", False) == 0.0
assert L.rates("2026-04-01")["stt_sell"] == 0.0015
print("cost model arithmetic: OK")

# ---- IV round trip
p = L.bs_price(50000, 51000, 20 / 365, L.RATE, 0.16, "CE")
iv = L.implied_vol(p, 50000, 51000, 20 / 365, L.RATE, "CE")
assert abs(iv - 0.16) < 1e-4
print("BS / IV round trip: OK")

datas = {s: L.MonthlyData(s) for s in ("BANKNIFTY", "NIFTY")}
for s, D in datas.items():
    print(s, "lot fixes:", D.lot_fix)

cfgs = {
    "live_W4_single_g5": dict(syms=["BANKNIFTY"], windows=["W4"], mode="single", per_window=None, gate=0.05),
    "W1234_overlap_g3": dict(syms=["BANKNIFTY"], windows=["W1", "W2", "W3", "W4"], mode="overlap", per_window=1, gate=0.03),
    "BOTH_W1234_overlap_g3": dict(syms=["BANKNIFTY", "NIFTY"], windows=["W1", "W2", "W3", "W4"], mode="overlap", per_window=1, gate=0.03),
    "W1234_single_g3": dict(syms=["BANKNIFTY"], windows=["W1", "W2", "W3", "W4"], mode="single", per_window=1, gate=0.03),
}
for name, cfg in cfgs.items():
    tr, eq, meta = E.run(datas, cfg, "2021-01-01", "2023-12-29", 1.0)
    print(f"\n[{name}] entries={len(tr)}  peak_margin={meta['peak_margin']:,.0f}  max_open={meta['max_open']}")
    print("  skips:", meta["skips"])
    if tr.empty:
        continue
    assert meta["peak_margin"] <= E.CAPITAL + 1e-6
    assert (tr["max_loss"] <= 25_000 + 1).all(), tr["max_loss"].max()
    assert (tr["units"] == (tr["lots"] * tr["lot_size"]).round()).all()
    assert (tr["entry_date"] < "2023-12-29").all()
    assert (tr["exit_date"] >= tr["entry_date"]).all()
    assert (tr["dte_entry"] >= 2).all()
    # windows respected
    for _, r in tr.iterrows():
        lo, hi = E.WINDOWS[r["window"]]
        assert lo <= r["dte_entry"] <= hi
    if cfg["mode"] == "single":
        for s, g in tr.groupby("symbol"):
            g = g.sort_values("entry_date")
            assert (g["entry_date"].values[1:] >= g["exit_date"].values[:-1]).all(), "overlap in single mode"
    if cfg.get("per_window") == 1:
        assert not tr.duplicated(["symbol", "expiry", "window"]).any()
    print("  lots:", tr["lots"].value_counts().sort_index().to_dict(),
          " max_loss median:", int(tr["max_loss"].median()),
          " margin median:", int(tr["margin"].median()))
    print("  entries by window:", tr["window"].value_counts().sort_index().to_dict(),
          " by year:", tr["entry_date"].str[:4].value_counts().sort_index().to_dict())
    print("  vrp at entry (pts) min/median:", round(tr["vrp"].min() * 100, 2), round(tr["vrp"].median() * 100, 2))
    print("  missing-mark days total:", int(tr["missing_marks"].sum()), " stop checks total:", int(tr["stop_checks"].sum()))
    print("  first entries:")
    print(tr[["symbol", "entry_date", "expiry", "window", "dte_entry", "lots", "units", "legs", "credit", "width", "max_loss", "margin"]].head(4).to_string(index=False))
print("\ninvariants: OK")
