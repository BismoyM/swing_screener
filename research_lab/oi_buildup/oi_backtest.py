"""
oi_backtest.py -- portfolio backtests of stock-futures OI build-up signals (NSE F&O).

Signals (computed at the close of day t from that day's bhavcopy; traded at the OPEN of t+1)
  oi_rev(k): score = -(k-day log change of aggregate OI)   -> long OI unwinding, short build-up
  oi_mom(k): score = +(k-day log change of aggregate OI)   -> long build-up, short unwinding
  (aggregate OI = all expiries, chain-linked over continuing contracts; see oi_panel.py)

Portfolios
  LS (market-neutral, stock futures): every R trading days, long the top-N and short the
      bottom-N scores, equal weight, 1x long + 1x short per unit capital, buy-and-hold within the
      period, open(t+1) -> open(t+1+R).  Costs 0.06%/side on turnover sum|dw|, plus a roll
      (2 x 0.06%) on every position held through a roll close (the day before expiry), except
      positions opened that same day (assumed opened directly in the next contract).
      Benchmark: zero.
  LO (long-only cash): top-N, weights 1/N, spot prices (underlying panel), 0.20%/side.
      Benchmark: NIFTY buy-and-hold.

Universe on day t: futures present, not a new entrant (<30 days), not in F&O exclusion run-off,
valid price; LO additionally needs a spot price.

IS = 2021-01-01..2023-12-31 (selection), OOS = 2024-01-01..2026-09-18 (report only).

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 oi_backtest.py
"""
import itertools
import os
import sys

import numpy as np
import pandas as pd

from oi_panel import load_panel

HERE = os.path.dirname(os.path.abspath(__file__))
START = "2021-04-01"            # warm-up for the longest (60d) window
IS = ("2021-01-01", "2023-12-31")
OOS = ("2024-01-01", "2026-09-18")
COST = {"LS": 0.0006, "LO": 0.0020}


def make_score(P, kind, k):
    loi = np.log(P["OIR"])
    o = loi.rolling(k, min_periods=k).sum()
    if kind == "oi_rev":
        return -o
    if kind == "oi_mom":
        return o
    raise ValueError(kind)


def universe(P, mode):
    u = P["OI"].notna() & P["CC"].notna() & ~P["NEW"] & ~P["PHASE"]
    if mode == "LO":
        u &= P["S_CC"].notna()
    return u


def backtest(P, score, R, N, mode="LS", start=START):
    dates = P["dates"]
    nd = len(dates)
    if mode == "LS":
        ON, ID = P["ON"].values, P["ID"].values
        ROLL = P["ROLL"].values
    else:
        ON, ID = P["S_ON"].values, P["S_ID"].values
        ROLL = np.zeros(ON.shape, dtype=bool)
    syms = P["CC"].columns
    sc = score.where(universe(P, mode)).values
    c = COST[mode]
    i0 = int(np.searchsorted(dates, pd.Timestamp(start)))
    nav_close = np.full(nd, np.nan)
    nav = 1.0
    nav_close[i0] = nav
    w_old = {}
    trades = []
    turn_list = []
    i = i0
    while i + 1 < nd:
        e = min(i + 1 + R, nd - 1)                     # exit at open of e (= next entry)
        s_row = sc[i]
        ok = np.where(np.isfinite(s_row))[0]
        n_here = len(ok) if N == 0 else N              # N == 0 (LO only): hold every eligible name
        need = (2 * n_here + 10) if mode == "LS" else (n_here + 10 if N else 30)
        if len(ok) < need:
            w_new = {}
        else:
            order = ok[np.argsort(s_row[ok])]
            longs = order[-n_here:]
            w_new = {j: 1.0 / n_here for j in longs}
            if mode == "LS":
                for j in order[:n_here]:
                    w_new[j] = -1.0 / n_here
        keys = set(w_new) | set(w_old)
        turn = sum(abs(w_new.get(j, 0.0) - w_old.get(j, 0.0)) for j in keys)
        turn_list.append(turn)
        nav *= (1 - turn * c)                          # trade at open of i+1
        nav_start = nav
        if not w_new:
            for d in range(i + 1, e):
                nav_close[d] = nav
            w_old = {}
            if e >= nd - 1:
                break
            i = e - 1
            continue
        js = np.array(list(w_new.keys()))
        ws = np.array([w_new[j] for j in js])
        G = np.ones(len(js))
        roll_cost_acc = 0.0
        for d in range(i + 1, e):
            idd = ID[d, js]
            g_day = np.where(np.isfinite(idd), idd, 1.0)
            if d > i + 1:
                on = ON[d, js]
                g_day = g_day * np.where(np.isfinite(on), on, 1.0)
            G = G * g_day
            if mode == "LS" and d > i + 1:
                rolled = ROLL[d, js]
                if rolled.any():
                    roll_cost_acc += np.abs(ws[rolled]).sum() * 2 * c
            elif mode == "LS" and d == i + 1:
                pass                                   # opened directly in the new contract
            nav_close[d] = nav_start * (1 + (ws * (G - 1)).sum() - roll_cost_acc)
        # roll on the entry day itself is charged only for carried-over names
        if mode == "LS" and ROLL[i + 1].any():
            carried = np.array([w_old.get(j, 0.0) != 0 and np.sign(w_old.get(j, 0.0)) == np.sign(w_new[j])
                                for j in js])
            rolled = ROLL[i + 1, js] & carried
            if rolled.any():
                extra = np.abs(ws[rolled]).sum() * 2 * c
                roll_cost_acc += extra
                for d in range(i + 1, e):
                    nav_close[d] -= nav_start * extra
        on_e = ON[e, js]
        G_exit = G * np.where(np.isfinite(on_e), on_e, 1.0)
        pnl = ws * (G_exit - 1)
        nav = nav_start * (1 + pnl.sum() - roll_cost_acc)
        for j, wj, gj, pj in zip(js, ws, G_exit, pnl):
            trades.append((dates[i + 1], dates[e], syms[j], wj, gj - 1, pj * nav_start))
        w_old = w_new
        if e >= nd - 1:                                # reached the last day: stop
            break
        i = e - 1
    navs = pd.Series(nav_close, index=dates).ffill()
    navs = navs[navs.index >= dates[i0]]
    tr = pd.DataFrame(trades, columns=["entry", "exit", "symbol", "w", "ret", "pnl"])
    return navs, tr, float(np.mean(turn_list)) if turn_list else 0.0


def metrics(nav, a, b, bench=None):
    """Window stats on the daily close NAV; includes the return from the last close before a."""
    prev = nav[nav.index < a]
    n = nav[(nav.index >= a) & (nav.index <= b)]
    if len(prev):
        n = pd.concat([prev.iloc[-1:], n])
    if len(n) < 30:
        return {}
    r = n.pct_change().dropna()
    yrs = len(r) / 252
    tot = n.iloc[-1] / n.iloc[0] - 1
    out = dict(cagr=round(((1 + tot) ** (1 / yrs) - 1) * 100, 2),
               sharpe=round(r.mean() / r.std() * np.sqrt(252), 2) if r.std() > 0 else 0.0,
               maxdd=round(((n / n.cummax()) - 1).min() * 100, 2),
               vol=round(r.std() * np.sqrt(252) * 100, 1))
    if bench is not None:
        bn = bench.reindex(n.index).ffill().dropna()
        bt = bn.iloc[-1] / bn.iloc[0] - 1
        out["bench_cagr"] = round(((1 + bt) ** (1 / yrs) - 1) * 100, 2)
        br = bn.pct_change().dropna()
        out["bench_sharpe"] = round(br.mean() / br.std() * np.sqrt(252), 2)
        out["bench_maxdd"] = round(((bn / bn.cummax()) - 1).min() * 100, 2)
        out["excess"] = round(out["cagr"] - out["bench_cagr"], 2)
    return out


def grid():
    cfgs = []
    for k, R, N in itertools.product((1, 3, 5), (3, 5, 10), (15, 30)):
        cfgs.append(("LS", "oi_rev", k, R, N))
    for k, N in itertools.product((20, 40, 60), (15, 30)):
        cfgs.append(("LS", "oi_mom", k, 20, N))
    for k, R in itertools.product((1, 5), (5, 10)):
        cfgs.append(("LO", "oi_rev", k, R, 20))
    for k in (20, 40):
        cfgs.append(("LO", "oi_mom", k, 20, 20))
    return cfgs


def run_grid(P, show_oos):
    rows, navs = [], {}
    nifty = P["NIFTY"]
    for mode, kind, k, R, N in grid():
        sc = make_score(P, kind, k)
        nav, tr, turn = backtest(P, sc, R, N, mode)
        navs[(mode, kind, k, R, N)] = (nav, tr)
        row = dict(mode=mode, sig=kind, k=k, R=R, N=N, turn=round(turn, 2))
        for tag, (a, b) in (("IS", IS), ("OOS", OOS)):
            if tag == "OOS" and not show_oos:
                continue
            m = metrics(nav, a, b, nifty if mode == "LO" else None)
            row.update({f"{tag}_{kk}": v for kk, v in m.items()})
            row[f"{tag}_trades"] = int(((tr.entry >= a) & (tr.entry <= b)).sum())
        rows.append(row)
    return pd.DataFrame(rows), navs


def neighbours(cfg, table):
    """Configs differing from cfg in exactly one parameter by one grid step (same mode+signal)."""
    mode, kind, k, R, N = cfg
    sub = table[(table["mode"] == mode) & (table["sig"] == kind)]
    ks, Rs, Ns = sorted(sub.k.unique()), sorted(sub.R.unique()), sorted(sub.N.unique())
    out = []
    for name, vals, cur in (("k", ks, k), ("R", Rs, R), ("N", Ns, N)):
        i = vals.index(cur)
        for j in (i - 1, i + 1):
            if 0 <= j < len(vals):
                c = dict(k=k, R=R, N=N)
                c[name] = vals[j]
                hit = sub[(sub.k == c["k"]) & (sub.R == c["R"]) & (sub.N == c["N"])]
                if len(hit):
                    out.append(hit.index[0])
    return out


def select(table):
    """PRE-DECLARED IS-ONLY RULE.
    LS: highest IS Sharpe among configs with IS CAGR > 0 and >= 30 IS trades.
    LO: highest IS excess CAGR over NIFTY among configs with >= 30 IS trades."""
    ls = table[(table["mode"] == "LS") & (table.IS_cagr > 0) & (table.IS_trades >= 30)]
    lo = table[(table["mode"] == "LO") & (table.IS_trades >= 30)]
    pick = {}
    if len(ls):
        pick["LS"] = int(ls.IS_sharpe.idxmax())
    if len(lo):
        pick["LO"] = int(lo.IS_excess.idxmax())
    return pick


def main():
    phase = sys.argv[1] if len(sys.argv) > 1 else "is"
    P = load_panel()
    pd.set_option("display.width", 260)
    pd.set_option("display.max_columns", 40)
    t, navs = run_grid(P, show_oos=(phase == "oos"))
    print(f"configs tried: {len(t)}")
    is_cols = [c for c in t.columns if not c.startswith("OOS")]
    print("\nIN-SAMPLE GRID")
    print(t[is_cols].to_string())
    pick = select(t)
    sel_path = os.path.join(HERE, "selection.txt")
    if phase == "is":
        with open(sel_path, "w") as fh:
            for m, i in pick.items():
                fh.write(f"{m} {i} {tuple(t.loc[i, ['mode','sig','k','R','N']])}\n")
        for m, i in pick.items():
            nb = neighbours(tuple(t.loc[i, ["mode", "sig", "k", "R", "N"]]), t)
            print(f"\nSELECTED {m}: row {i}", dict(t.loc[i, is_cols]))
            print("IS neighbours:\n", t.loc[nb, is_cols].to_string())
        t[is_cols].to_csv(os.path.join(HERE, "grid_is.csv"))
        return
    # OOS reveal for the locked selection
    locked = {}
    for line in open(sel_path):
        m, i = line.split()[:2]
        locked[m] = int(i)
    t.to_csv(os.path.join(HERE, "grid_full.csv"))
    print("\nFULL GRID WITH OOS")
    print(t.to_string())
    for m, i in locked.items():
        nb = neighbours(tuple(t.loc[i, ["mode", "sig", "k", "R", "N"]]), t)
        print(f"\nLOCKED {m}: row {i}")
        print(t.loc[[i] + nb].to_string())


if __name__ == "__main__":
    sys.exit(main())
