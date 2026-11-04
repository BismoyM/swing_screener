"""
diagnostics.py -- robustness / explanation runs for the options_putwrite study.
NOT used for selection (the choice was made in putwrite_backtest.py on IS only).

ai_assisted: true

1. Chosen config under lenient timing (same-close fill) and with zero costs: is the
   OOS failure an artefact of the strict protocol or of costs?
2. IS vs OOS anatomy of the chosen config's trades: credit/width, IV, VRP, realised
   move at expiry in SD units, breach frequency.
3. Reference iron condor decomposition: old-engine conventions (same-close fill,
   same-close stop, panel-spot settlement) -> FSP settlement -> protocol timing.
4. The original vrp_backtest.py (imported, unmodified) for the same IC rule, with a
   Sharpe computed from its trade P&L placed on exit dates.
"""
import os
import sys
import json
import math
import functools

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import numpy as np            # noqa: E402
import pandas as pd           # noqa: E402

import putwrite_lib as L      # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)

books = {}


def book(sym):
    if sym not in books:
        books[sym] = L.Book(sym)
    return books[sym]


def row(name, cfg):
    pnl, tr = L.run(book(cfg["sym"]), cfg)
    r = dict(name=name)
    for tag, (a, z) in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE)):
        st = L.period_stats(pnl, tr, a, z)
        for k in ("trades", "ret_pct", "sharpe", "maxdd_pct", "pf", "win_pct", "avgR"):
            r[f"{tag}_{k}"] = st.get(k)
    return r, pnl, tr


def main():
    chosen = json.load(open(os.path.join(_HERE, "chosen_config.json")))
    cc = chosen["cfg"]
    n = 0
    rows = []

    # ---------------------------------------------------------------- 1. chosen robustness
    r, pnl_c, tr_c = row("chosen (protocol)", dict(cc))
    rows.append(r)
    r, _, _ = row("chosen, same-close fill (lenient)", dict(cc, fill_lag=0)); rows.append(r); n += 1
    r, _, _ = row("chosen, zero costs & zero slippage", dict(cc, slip=0.0, costs=False)); rows.append(r); n += 1
    print("1. CHOSEN CONFIG ROBUSTNESS")
    print(pd.DataFrame(rows).to_string(index=False))

    # ---------------------------------------------------------------- 2. anatomy IS vs OOS
    b = book(cc["sym"])
    t = tr_c.copy()
    t["period"] = np.where(t["entry"] <= L.IS_RANGE[1], "IS", "OOS")
    t["credit_w"] = t["credit"] / t["width"]
    t["k_short"] = t["legs"].str.extract(r"SPE([\d.]+)@").astype(float)
    t["sd"] = t["spot_entry"] * t["iv_entry"] * np.sqrt(t["dte"].clip(lower=1) / 365.0)
    t["move_sd"] = (t["settle_px"] - t["spot_entry"]) / t["sd"]
    t["breach"] = t["settle_px"] < t["k_short"]
    rv = b.rv20
    t["rv_t"] = t["decision"].map(rv)
    g = t.groupby("period").agg(
        trades=("net", "size"), credit_over_width=("credit_w", "mean"),
        iv_entry=("iv_entry", "mean"), vrp_t=("vrp_t", "mean"), rv20_t=("rv_t", "mean"),
        mean_move_sd=("move_sd", "mean"), frac_move_below_m1sd=("move_sd", lambda x: (x < -1).mean()),
        breach_rate=("breach", "mean"), win=("net", lambda x: (x > 0).mean()),
        avgR=("R", "mean"))
    print("\n2. CHOSEN CONFIG ANATOMY (IS vs OOS)")
    print(g.round(4).to_string())
    # breakeven: a spread with credit c and width W wins c, loses up to W-c
    for p in ("IS", "OOS"):
        cw = g.loc[p, "credit_over_width"]
        print(f"   {p}: credit/width {cw:.3f} -> breakeven win-rate if losers lose the full "
              f"width {1-cw:.3f}; realised win-rate {g.loc[p, 'win']:.3f}")

    # all-day unconditional check: how often did NIFTY fall >1 SD (weekly ATM IV) in a week?
    # (uses every weekly cycle, no gate)
    _, tr0 = L.run(b, dict(cc, vrp=None))
    tr0["sd"] = tr0["spot_entry"] * tr0["iv_entry"] * np.sqrt(tr0["dte"].clip(lower=1) / 365.0)
    tr0["move_sd"] = (tr0["settle_px"] - tr0["spot_entry"]) / tr0["sd"]
    tr0["period"] = np.where(tr0["entry"] <= L.IS_RANGE[1], "IS", "OOS")
    print("   every weekly cycle (no gate): P(move < -1 SD) by period:",
          tr0.groupby("period")["move_sd"].apply(lambda x: round((x < -1).mean(), 3)).to_dict(),
          " mean move (SD):", tr0.groupby("period")["move_sd"].mean().round(3).to_dict(),
          " mean |move| (SD):", tr0.groupby("period")["move_sd"].apply(lambda x: round(x.abs().mean(), 3)).to_dict())
    n += 1

    # ---------------------------------------------------------------- 3. IC decomposition
    ic = dict(sym="BANKNIFTY", cycle="W", mode="IC", k=1.0, w=0.5, sma=None, vrp=0.05,
              stop=2.0, daily_entry=True, min_dte_w=2, max_dte=8)
    rows = []
    for name, extra in [
        ("IC old conventions: same-close fill+stop, panel-spot settle", dict(fill_lag=0, stop_lag=0, settle_src="panel")),
        ("IC same-close fill+stop, FSP settle", dict(fill_lag=0, stop_lag=0, settle_src="fsp")),
        ("IC same-close entry, next-close stop, FSP", dict(fill_lag=0, stop_lag=1)),
        ("IC next-close entry, same-close stop, FSP", dict(fill_lag=1, stop_lag=0)),
        ("IC protocol: next-close fill+stop, FSP settle", dict()),
    ]:
        r, _, _ = row(name, dict(ic, **extra))
        rows.append(r)
        if extra:
            n += 1
    print("\n3. REFERENCE IRON CONDOR (BANKNIFTY, VRP>=5, 1SD/+0.5SD, 2x stop) DECOMPOSITION")
    print(pd.DataFrame(rows).to_string(index=False))

    # ---------------------------------------------------------------- 4. original engine
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(_HERE)), "vrp_lab"))
    import vrp_backtest as vb  # noqa: E402  (read-only import)
    vb.load_spot = functools.lru_cache(None)(vb.load_spot)
    vb.load_options = functools.lru_cache(None)(vb.load_options)
    out = []
    for split in ("is", "oos"):
        d0, d1 = vb.SPLITS[split]
        cfg = dict(date_from=d0, date_to=d1, vrp_min=0.05, stop_mult=2.0, slippage=1.0,
                   risk_rs=5000.0)
        tv = vb.simulate("BANKNIFTY", "iron_condor", cfg)
        s = vb.stats(tv)
        # Sharpe from trade P&L on exit dates over all trading days of the split
        days = [d for d in book("BANKNIFTY").dates if d0 <= d < d1]
        ser = pd.Series(0.0, index=days)
        for _, rr in tv.iterrows():
            if rr["exit_date"] in ser.index:
                ser[rr["exit_date"]] += rr["net"]
        sh = ser.mean() / ser.std() * math.sqrt(252) if ser.std() > 0 else 0.0
        eq = 250_000 + ser.cumsum()                      # Rs 5k risk = 2% of Rs 2.5L
        dd = (eq / eq.cummax() - 1).min()
        out.append(dict(split=split, trades=s["trades"], win=s["win"], pf=s["pf"],
                        net_rs=int(s["net"]), sharpe_daily=round(sh, 2),
                        maxdd_pct_on_2pct_risk=round(100 * dd, 2)))
    print("\n4. ORIGINAL vrp_backtest.py, BANKNIFTY iron_condor, vrp>=0.05, stop 2x (as live rule)")
    print(pd.DataFrame(out).to_string(index=False))
    print(f"\nDIAGNOSTIC ENGINE RUNS (not selectable): {n}")


if __name__ == "__main__":
    main()
