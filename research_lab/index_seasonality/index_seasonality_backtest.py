"""
index_seasonality_backtest.py -- calendar / microstructure rules on NIFTY & BANKNIFTY
index futures, net of 0.03%/side, IS 2021-2023 vs OOS 2024-01-01..2026-09-18.

Families (all long-only, 1x notional, flat = cash; futures P&L is excess-over-cash):
  TOM       turn of month: hold the last |a| trading days of month m and the first b
            trading days of month m+1 (a in -3,-2,-1,+1 ; +1 = start with day 1 only),
            b in 2,3,4. Enter at the CLOSE of the day before the window, exit at the
            CLOSE of window day b.
  PREHOL    hold the trading day before an exchange holiday (days=1) or the 2 days
            before it (days=2), close->close.
  POSTEXP   hold trading days E+1..E+b after the monthly futures expiry E (enter at the
            expiry-day close), b in 2,3,4.
  DOW       hold one weekday close->close (Mon, Tue, Wed).
  OVERNIGHT hold every night close->next open, flat intraday.
Instruments: NIFTY, BANKNIFTY near-month futures (rolled at the expiry close, 2 sides).

Selection (declared before any OOS number is computed):
  IS-eligible = IS net return > 0, IS Sharpe > 0.5, >= 30 IS trades.
  plateau score = mean IS Sharpe of the config and its grid neighbours
    (same family+instrument one step away in each parameter, plus the identical
    rule on the other instrument).
  chosen = IS-eligible config with the highest plateau score.
PASS = chosen beats cash with Sharpe > 0.5 in IS and OOS, >= 30 trades in each,
  >= 75% of its same-instrument parameter neighbours also do, and the result does
  not hinge on the top 1-2 trades.

  cd swing_screener/research_lab/index_seasonality
  HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 index_seasonality_backtest.py
"""
import os
import sys

import numpy as np
import pandas as pd

from seasonality_lib import BASE, COST, IS, LAB, OOS, SYMS, build, load_raw, perf, simulate

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_rows", 200)

TOM_A = [-3, -2, -1, 1]
TOM_B = [2, 3, 4]
PARAM_KEYS = {"TOM": ("a", "b"), "PREHOL": ("days",), "POSTEXP": ("b",), "DOW": ("dow",), "OVERNIGHT": ()}


# --------------------------------------------------------------------------- rules
def tom_mask(d, a, b):
    held = d.pos_start.le(b)
    if a < 0:
        held = held | d.pos_end.ge(a)
    return held.fillna(False)


def exposures(d, c):
    f = c["fam"]
    if f == "TOM":
        h = tom_mask(d, c["a"], c["b"])
        return h.astype(float), h.astype(float)
    if f == "PREHOL":
        h = d.pre_hol.astype(bool)
        if c["days"] == 2:
            h = h | d.pre_hol.shift(-1, fill_value=False).astype(bool)
        return h.astype(float), h.astype(float)
    if f == "POSTEXP":
        h = d.from_exp.between(1, c["b"]).fillna(False)
        return h.astype(float), h.astype(float)
    if f == "DOW":
        h = d.dow.eq(c["dow"])
        return h.astype(float), h.astype(float)
    if f == "OVERNIGHT":
        return pd.Series(1.0, index=d.index), pd.Series(0.0, index=d.index)
    raise ValueError(f)


def label(c):
    p = ",".join(f"{k}={c[k]}" for k in PARAM_KEYS[c["fam"]])
    return f"{c['fam']}({p})@{c['sym']}"


def grid():
    cs = []
    for sym in SYMS:
        for a in TOM_A:
            for b in TOM_B:
                cs.append(dict(fam="TOM", sym=sym, a=a, b=b))
        for n in (1, 2):
            cs.append(dict(fam="PREHOL", sym=sym, days=n))
        for b in (2, 3, 4):
            cs.append(dict(fam="POSTEXP", sym=sym, b=b))
        for dw in (0, 1, 2):
            cs.append(dict(fam="DOW", sym=sym, dow=dw))
        cs.append(dict(fam="OVERNIGHT", sym=sym))
    return cs


def step(fam, key, v):
    return TOM_A.index(v) if (fam == "TOM" and key == "a") else v


def neighbours(c, cs, same_sym_only=False):
    out = []
    keys = PARAM_KEYS[c["fam"]]
    for o in cs:
        if o is c or o["fam"] != c["fam"]:
            continue
        dist = sum(abs(step(c["fam"], k, o[k]) - step(c["fam"], k, c[k])) for k in keys)
        if o["sym"] == c["sym"] and dist == 1:
            out.append(o)
        elif o["sym"] != c["sym"] and dist == 0 and not same_sym_only:
            out.append(o)
    return out


# --------------------------------------------------------------------------- eval
def evaluate(d, c, cost=None, entry_open=False):
    e_on, e_id = exposures(d, c)
    if entry_open:                       # robustness: skip the first overnight of every run
        first = (e_id > 0) & (e_on > 0) & (e_id.shift(1, fill_value=0) == 0)
        e_on = e_on.where(~first, 0.0)
    net, tr = simulate(d, e_on, e_id, COST[c["sym"]] if cost is None else cost)
    net.attrs["held"] = (e_on > 0) | (e_id > 0)      # days with any position (for exposure %)
    return net, tr


def period_stats(net, tr, lo, hi):
    p = perf(net, lo, hi)
    if "held" in net.attrs:
        p["expo"] = net.attrs["held"].loc[lo:hi].mean() * 100
    t = tr[(tr.exit_date >= lo) & (tr.exit_date <= hi)] if not tr.empty else tr
    p["trades"] = len(t)
    p["hit"] = (t.net > 0).mean() * 100 if len(t) else np.nan
    p["avg_trade_bp"] = t.net.mean() * 1e4 if len(t) else np.nan
    return p


def passes(p):
    return bool(p and p["tot"] > 0 and p["sharpe"] > 0.5)


def concentration(net, tr, lo, hi):
    t = tr[(tr.exit_date >= lo) & (tr.exit_date <= hi)].sort_values("net", ascending=False)
    if t.empty:
        return {}
    tot = t.net.sum()
    drop = net.copy()
    for _, r in t.head(2).iterrows():
        a = r.entry_date if r.entry_when == "open" else drop.index[drop.index.get_loc(r.entry_date) + 1]
        drop.loc[a:r.exit_date] = 0.0
    p = perf(drop, lo, hi)
    return dict(sum_trade_net_pct=tot * 100, top1_share=t.net.iloc[0] / tot * 100 if tot else np.nan,
                top2_share=t.net.iloc[:2].sum() / tot * 100 if tot else np.nan,
                ex_top2_tot=p["tot"], ex_top2_sharpe=p["sharpe"], ex_top2_cagr=p["cagr"])


def bh_stats(data):
    """Buy & hold: NIFTY/BANKNIFTY spot (panel close) and rolled near futures (excess)."""
    pan = pd.read_parquet(os.path.join(BASE, "gamma_lab_data/parquet/underlying_panel.parquet"),
                          columns=["trade_date", "symbol", "close"])
    pan["trade_date"] = pd.to_datetime(pan.trade_date)
    out = {}
    for sym in SYMS:
        s = pan[pan.symbol == sym].set_index("trade_date").close.sort_index()
        r_spot = s.pct_change().dropna()
        d = data[sym]
        r_fut = d.r_cc.fillna(0.0) - np.where(d.roll_after, 2 * COST[sym], 0.0)
        r_fut = pd.Series(r_fut, index=d.index)
        for nm, (lo, hi) in (("IS", IS), ("OOS", OOS)):
            out[(sym, "spot", nm)] = perf(r_spot, lo, hi)
            out[(sym, "fut", nm)] = perf(r_fut, lo, hi)
    return out


def shift_test(d, a, b, sym):
    """Move the chosen TOM window by s trading days around the month turn."""
    m_start = d.pos_start - 1                         # first day of month -> 0
    m_end = d.pos_end                                 # last day of month -> -1
    use_start = (d.pos_start <= (-d.pos_end)) | d.pos_end.isna()
    m = np.where(use_start, m_start, m_end)
    lo_m = a if a < 0 else a - 1
    hi_m = b - 1
    rows = []
    for s in range(-8, 9):
        h = pd.Series((m >= lo_m + s) & (m <= hi_m + s), index=d.index).astype(float)
        net, tr = simulate(d, h, h, COST[sym])
        pi, po = period_stats(net, tr, *IS), period_stats(net, tr, *OOS)
        rows.append(dict(shift=s, IS_sharpe=pi["sharpe"], IS_cagr=pi["cagr"], OOS_sharpe=po["sharpe"],
                         OOS_cagr=po["cagr"], OOS_trades=po["trades"]))
    return pd.DataFrame(rows)


def main():
    df = load_raw()
    data = {s: build(s, df) for s in SYMS}
    cs = grid()
    print(f"configs in grid: {len(cs)}  (cost {COST} per side, roll = 2 sides)\n")

    # ---------------- stage 1: IS only -> choose
    for c in cs:
        net, tr = evaluate(data[c["sym"]], c)
        c["_net"], c["_tr"] = net, tr
        c["IS"] = period_stats(net, tr, *IS)
    for c in cs:
        nb = neighbours(c, cs)
        c["plateau"] = np.mean([c["IS"]["sharpe"]] + [o["IS"]["sharpe"] for o in nb])
        c["eligible"] = passes(c["IS"]) and c["IS"]["trades"] >= 30
    elig = [c for c in cs if c["eligible"]]
    chosen = max(elig, key=lambda c: c["plateau"]) if elig else None
    is_tab = pd.DataFrame([dict(config=label(c), IS_cagr=c["IS"]["cagr"], IS_sharpe=c["IS"]["sharpe"],
                                IS_maxdd=c["IS"]["maxdd"], IS_trades=c["IS"]["trades"],
                                IS_expo=c["IS"]["expo"], plateau=c["plateau"], eligible=c["eligible"])
                           for c in cs]).sort_values("plateau", ascending=False)
    print("== STAGE 1 (IS only), sorted by plateau score")
    print(is_tab.round(2).to_string(index=False))
    if chosen is None:
        print("\nno IS-eligible config -> FAIL")
        return
    print(f"\nCHOSEN on IS: {label(chosen)}  plateau={chosen['plateau']:.2f}  IS Sharpe={chosen['IS']['sharpe']:.2f}\n")
    if "--is-only" in sys.argv:
        return

    # ---------------- stage 2: OOS for everything (chosen config already fixed)
    for c in cs:
        c["OOS"] = period_stats(c["_net"], c["_tr"], *OOS)
    full = pd.DataFrame([dict(config=label(c), IS_cagr=c["IS"]["cagr"], IS_sharpe=c["IS"]["sharpe"],
                              IS_maxdd=c["IS"]["maxdd"], IS_trades=c["IS"]["trades"],
                              OOS_cagr=c["OOS"]["cagr"], OOS_sharpe=c["OOS"]["sharpe"],
                              OOS_maxdd=c["OOS"]["maxdd"], OOS_trades=c["OOS"]["trades"],
                              OOS_expo=c["OOS"]["expo"], plateau=c["plateau"],
                              pass_both=passes(c["IS"]) and passes(c["OOS"]))
                         for c in cs])
    full.round(2).to_csv(os.path.join(LAB, "grid_results.csv"), index=False)
    print("== STAGE 2: IS + OOS for all configs")
    print(full.round(2).to_string(index=False))

    # ---------------- chosen config detail
    c = chosen
    net, tr = c["_net"], c["_tr"]
    nb = neighbours(c, cs, same_sym_only=True)
    twin = [o for o in neighbours(c, cs) if o["sym"] != c["sym"]]
    print(f"\n== CHOSEN {label(c)}")
    for nm in ("IS", "OOS"):
        p = c[nm]
        print(f"  {nm}: CAGR {p['cagr']:.2f}%  total {p['tot']:.1f}%  Sharpe {p['sharpe']:.2f}  "
              f"maxDD {p['maxdd']:.1f}%  trades {p['trades']}  hit {p['hit']:.0f}%  "
              f"avg trade {p['avg_trade_bp']:.1f}bp  exposure {p['expo']:.0f}% of days")
    print("  neighbours (same instrument):")
    nb_pass = 0
    for o in nb + twin:
        ok = passes(o["IS"]) and passes(o["OOS"])
        if o in nb:
            nb_pass += ok
        print(f"    {label(o):34s} IS Sh {o['IS']['sharpe']:5.2f} CAGR {o['IS']['cagr']:5.1f}% | "
              f"OOS Sh {o['OOS']['sharpe']:5.2f} CAGR {o['OOS']['cagr']:5.1f}% DD {o['OOS']['maxdd']:5.1f}% "
              f"-> {'pass' if ok else 'FAIL'}{'  (other instrument)' if o in twin else ''}")
    plateau_ok = nb_pass >= 0.75 * len(nb)
    conc = {nm: concentration(net, tr, *rng) for nm, rng in (("IS", IS), ("OOS", OOS))}
    print("  concentration:", {k: {kk: round(vv, 2) for kk, vv in v.items()} for k, v in conc.items()})

    # robustness on the chosen rule (not used for selection)
    d = data[c["sym"]]
    rob = {}
    for nm, kw in (("2x cost", dict(cost=2 * COST[c["sym"]])), ("3x cost", dict(cost=3 * COST[c["sym"]])),
                   ("enter next OPEN", dict(entry_open=True))):
        n2, t2 = evaluate(d, c, **kw)
        rob[nm] = (period_stats(n2, t2, *IS), period_stats(n2, t2, *OOS))
        print(f"  robustness {nm:16s} IS Sh {rob[nm][0]['sharpe']:.2f} CAGR {rob[nm][0]['cagr']:.1f}% | "
              f"OOS Sh {rob[nm][1]['sharpe']:.2f} CAGR {rob[nm][1]['cagr']:.1f}%")
    yr = net.groupby(net.index.year).apply(lambda r: ((1 + r).prod() - 1) * 100)
    bh = bh_stats(data)
    fut_bh = pd.Series(data[c["sym"]].r_cc.fillna(0.0).values
                       - np.where(data[c["sym"]].roll_after, 2 * COST[c["sym"]], 0.0), index=d.index)
    yb = fut_bh.groupby(fut_bh.index.year).apply(lambda r: ((1 + r).prod() - 1) * 100)
    print("  calendar-year net % (strategy | rolled-futures B&H):",
          {int(y): (round(v, 1), round(yb[y], 1)) for y, v in yr.items()})
    for sym in SYMS:
        for nm in ("IS", "OOS"):
            s, f = bh[(sym, "spot", nm)], bh[(sym, "fut", nm)]
            print(f"  B&H {sym:9s} {nm:3s}: spot CAGR {s['cagr']:5.1f}% Sh {s['sharpe']:.2f} DD {s['maxdd']:.1f}% | "
                  f"rolled fut (excess) CAGR {f['cagr']:5.1f}% Sh {f['sharpe']:.2f} DD {f['maxdd']:.1f}%")
    if c["fam"] == "TOM":
        st = shift_test(d, c["a"], c["b"], c["sym"])
        st.round(2).to_csv(os.path.join(LAB, "shift_test.csv"), index=False)
        print("  window shift test (s = trading days moved; 0 = chosen window):")
        print(st.round(2).to_string(index=False))
    tr.assign(gross_bp=tr.gross * 1e4, net_bp=tr.net * 1e4).to_csv(os.path.join(LAB, "chosen_trades.csv"), index=False)

    ok1 = passes(c["IS"]) and passes(c["OOS"])
    ok3 = c["IS"]["trades"] >= 30 and c["OOS"]["trades"] >= 30
    ok_conc = all(v and v["ex_top2_tot"] > 0 for v in conc.values())
    print(f"\n== VERDICT inputs: beats cash & Sharpe>0.5 both={ok1}  plateau {nb_pass}/{len(nb)} -> {plateau_ok}  "
          f"trades>=30 both={ok3}  survives ex-top2={ok_conc}")
    print("== VERDICT:", "PASS" if (ok1 and plateau_ok and ok3 and ok_conc) else "FAIL")


if __name__ == "__main__":
    main()
