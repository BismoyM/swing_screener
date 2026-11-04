"""
mom_enhance.py -- can the LIVE 12-month momentum rotation be improved?

Baseline (live): momentum_lab/momentum_backtest.run(lookback=12, skip=0, top=10,
regime=True): month-end, rank F&O stocks by trailing 12m return, hold top 10
equal weight, all cash when NIFTY < 200-day SMA, 0.20%/side.

This engine re-tests the baseline and every candidate on equal terms:
  * corporate-action-adjusted closes (prep_data.py; the original backtest runs on
    an UNADJUSTED panel -- every split/bonus of a held name was a fake loss)
  * signal at the month-end close d, execution at the NEXT trading day's close
    (original: same close as the signal)
  * universe at d = names with a panel price at d and >= 80% price coverage over
    the lookback (original also required a price at the NEXT month-end = look-ahead)
  * names that leave the panel mid-period are frozen at their last close
  * cost 0.20% per side on sum |w_target - w_drifted| (includes re-equalising)
  * daily mark-to-market -> daily max drawdown; Sharpe on calendar-month returns
  * cash earns 0%

Selection protocol (pre-registered, IS = 2021-01-01..2023-12-31 only):
  choose the highest-IS-Sharpe config that (a) beats NIFTY CAGR in IS, (b) beats
  the baseline IS Sharpe or IS CAGR, (c) IS max DD no worse than baseline by more
  than DD_TOL pp, and (d) every grid neighbour also satisfies (b)+(c) in IS.
  Then report OOS (2024-01-01..2026-09-18) for it and its neighbours.

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 research_lab/momentum_enhance/mom_enhance.py
"""
import os
import sys
import time
import warnings
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=RuntimeWarning)
HERE = os.path.dirname(os.path.abspath(__file__))
SWING = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SWING, "momentum_lab"))
import momentum_backtest as MB  # noqa: E402  (baseline replication only; not edited)

COST = 0.0020
IS = ("2021-01-01", "2023-12-31")
OOS = ("2024-01-01", "2026-09-18")
FIRST_DECISION = pd.Timestamp("2022-01-31")
DD_TOL = 0.5          # pp: "no worse drawdown" tolerance, fixed before any run
COVER = 0.80
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYFPI"}
TDY = 247.0           # trading days per year; overwritten from the panel calendar in main()


# ----------------------------------------------------------------------------- data
class Data:
    def __init__(self, adjusted=True):
        if adjusted:
            px = pd.read_parquet(os.path.join(HERE, "adj_close.parquet"))
            op = pd.read_parquet(os.path.join(HERE, "adj_open.parquet"))
        else:
            u = pd.read_parquet(MB.PANEL)
            u["trade_date"] = pd.to_datetime(u["trade_date"])
            px = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
            op = u.pivot_table(index="trade_date", columns="symbol", values="open").sort_index()
        self.nifty = px["NIFTY"]
        self.stocks = px.drop(columns=[c for c in px.columns if c in INDICES])
        self.open = op.reindex(columns=self.stocks.columns)
        self.dates = self.stocks.index
        self.R = self.stocks.pct_change(fill_method=None)
        self.mret = self.nifty.pct_change()
        self.valid = self.stocks.notna()
        self.Pf = self.stocks.ffill()
        self.Of = self.open.ffill()
        self.sma = {L: self.nifty.rolling(L).mean() for L in (50, 100, 150, 200)}
        me = pd.Series(self.dates, index=self.dates).groupby(self.dates.to_period("M")).last()
        me = me[me >= FIRST_DECISION]
        self.dec_idx = [self.dates.get_loc(d) for d in me.values]
        self.dec_idx = [i for i in self.dec_idx if i + 1 < len(self.dates)]
        self._cache = {}

    # ---- signals: every one uses rows <= i only (i = decision row)
    def ret(self, i, L):
        p0, p1 = self.stocks.iloc[i - L], self.stocks.iloc[i]
        cov = self.valid.iloc[i - L + 1:i + 1].mean()
        return (p1 / p0 - 1).where(cov >= COVER)

    def vol(self, i, W):
        w = self.R.iloc[i - W + 1:i + 1]
        return (w.std() * np.sqrt(252)).where(w.count() >= COVER * W)

    def resid(self, i, L, standardize):
        Rw = self.R.iloc[i - L + 1:i + 1].values
        m = self.mret.iloc[i - L + 1:i + 1].values[:, None]
        M = ~np.isnan(Rw) & ~np.isnan(m)
        n = M.sum(0).astype(float)
        R0 = np.where(M, Rw, 0.0)
        m0 = np.where(M, np.broadcast_to(m, Rw.shape), 0.0)
        with np.errstate(invalid="ignore", divide="ignore"):
            mr, mm = R0.sum(0) / n, m0.sum(0) / n
            cov = (np.where(M, (Rw - mr) * (m - mm), 0.0)).sum(0) / (n - 1)
            var = (np.where(M, (m - mm) ** 2, 0.0)).sum(0) / (n - 1)
            beta = cov / var
            adj = np.where(M, Rw - beta * m, np.nan)          # market-adjusted daily return
            s = np.nanmean(adj, 0)
            if standardize:
                s = s / np.nanstd(adj, 0, ddof=1)
        out = pd.Series(s, index=self.stocks.columns)
        return out.where((n >= COVER * L) & self.stocks.iloc[i].notna().values)

    def score(self, i, sig):
        key = (i, sig)
        if key in self._cache:
            return self._cache[key]
        kind = sig[0]
        if kind == "ret":                       # ("ret", L)
            s = self.ret(i, sig[1])
        elif kind == "retvol":                  # ("retvol", L, W)
            s = self.ret(i, sig[1]) / self.vol(i, sig[2])
        elif kind == "resid":                   # ("resid", L, standardize)
            s = self.resid(i, sig[1], sig[2])
        elif kind == "blend":                   # ("blend", w6): rank-blend 6m & 12m
            r6, r12 = self.ret(i, 126), self.ret(i, 252)
            ok = r6.notna() & r12.notna()
            s = (sig[1] * r6[ok].rank(pct=True) + (1 - sig[1]) * r12[ok].rank(pct=True))
            s = s.reindex(self.stocks.columns)
        else:
            raise ValueError(sig)
        self._cache[key] = s
        return s


# ----------------------------------------------------------------------------- engine
def risk_on(D, i, regime):
    if regime is None:
        return True
    kind, L = regime[0], regime[1]
    if kind in ("sma", "sma_daily"):
        return bool(D.nifty.iloc[i] > D.sma[L].iloc[i])
    if kind == "cross":
        return bool(D.sma[L].iloc[i] > D.sma[regime[2]].iloc[i])
    raise ValueError(regime)


def select(score, prev, top, buffer_rank):
    s = score.dropna().sort_values(ascending=False, kind="mergesort")
    if len(s) < top:
        return []
    rank = pd.Series(np.arange(1, len(s) + 1), index=s.index)
    keep = [h for h in prev if h in rank.index and rank[h] <= buffer_rank]
    fill = [x for x in s.index if x not in keep][: top - len(keep)]
    return keep + fill


def simulate(D, cfg, execution="next_close", cost=COST):
    """Daily simulation. Returns (daily returns Series, trades DataFrame, positions DataFrame)."""
    sig, top, buf, regime = cfg["signal"], cfg["top"], cfg["buffer"], cfg["regime"]
    n = len(D.dates)
    lag = 0 if execution == "same_close" else 1
    dec = D.dec_idx
    exe = [i + lag for i in dec]
    daily = np.zeros(n)
    w_drift, prev = {}, []
    trades, pos = [], []
    daily_exit = regime is not None and regime[0] == "sma_daily"
    for k, (i_dec, i_exe) in enumerate(zip(dec, exe)):
        i_next = exe[k + 1] if k + 1 < len(exe) else n - 1
        names = select(D.score(i_dec, sig), prev, top, buf) if risk_on(D, i_dec, regime) else []
        w_new = {s: 1.0 / len(names) for s in names}
        turn = sum(abs(w_new.get(s, 0.0) - w_drift.get(s, 0.0)) for s in set(w_new) | set(w_drift))
        daily[i_exe] = (1 + daily[i_exe]) * (1 - turn * cost) - 1
        d_exe = D.dates[i_exe]
        for s in names:
            if s not in w_drift:
                trades.append((d_exe, s, "BUY"))
        for s in w_drift:
            if s not in w_new:
                trades.append((d_exe, s, "SELL"))
        if not names or i_next <= i_exe:
            w_drift, prev = {}, names
            continue
        P = D.Pf.iloc[i_exe:i_next + 1][names].values
        rel = P / P[0]
        w = np.array([w_new[s] for s in names])
        V = rel @ w
        end = len(V) - 1
        exited = False
        if daily_exit:                                  # exit at next close after a close < SMA
            nif = D.nifty.iloc[i_exe:i_next + 1].values
            sm = D.sma[regime[1]].iloc[i_exe:i_next + 1].values
            hit = np.where(nif[:-1] < sm[:-1])[0]
            if len(hit):
                t_exit = hit[0] + 1                     # row of the exit fill (<= end)
                V = V.copy()
                V[t_exit:] = V[t_exit] * (1 - cost * 1.0)   # sell everything, then flat cash
                end = t_exit
                exited = True
                for s in names:
                    trades.append((D.dates[i_exe + t_exit], s, "SELL_REGIME"))
        r = V[1:] / V[:-1] - 1
        daily[i_exe + 1:i_next + 1] = (1 + daily[i_exe + 1:i_next + 1]) * (1 + r) - 1
        for j, s in enumerate(names):
            pos.append((d_exe, s, w[j], rel[end, j] - 1))
        if exited:                                      # regime exit -> all cash at rebalance
            w_drift, prev = {}, []
        else:
            w_drift = {s: w[j] * rel[-1, j] / V[-1] for j, s in enumerate(names)}
            prev = names
    first = exe[0]
    out = pd.Series(daily[first:], index=D.dates[first:])
    return (out, pd.DataFrame(trades, columns=["date", "symbol", "side"]),
            pd.DataFrame(pos, columns=["date", "symbol", "weight", "ret"]))


def simulate_open(D, cfg, cost=COST):
    """Robustness: execute at the NEXT day's OPEN; period (open-to-open) returns."""
    sig, top, buf, regime = cfg["signal"], cfg["top"], cfg["buffer"], cfg["regime"]
    dec = D.dec_idx
    exe = [i + 1 for i in dec]
    rows, w_drift, prev = [], {}, []
    for k, (i_dec, i_exe) in enumerate(zip(dec, exe)):
        i_next = exe[k + 1] if k + 1 < len(exe) else len(D.dates) - 1
        names = select(D.score(i_dec, sig), prev, top, buf) if risk_on(D, i_dec, regime) else []
        w_new = {s: 1.0 / len(names) for s in names}
        turn = sum(abs(w_new.get(s, 0.0) - w_drift.get(s, 0.0)) for s in set(w_new) | set(w_drift))
        if names and i_next > i_exe:
            o0 = D.Of.iloc[i_exe][names].values
            o1 = (D.Of.iloc[i_next][names].values if k + 1 < len(exe)
                  else D.Pf.iloc[i_next][names].values)
            rel = o1 / o0
            w = np.array([w_new[s] for s in names])
            g = float(rel @ w) - 1
            w_drift = {s: w[j] * rel[j] / (1 + g) for j, s in enumerate(names)}
        else:
            g, w_drift = 0.0, {}
        rows.append((D.dates[i_next], (1 - turn * cost) * (1 + g) - 1))
        prev = names
    return pd.DataFrame(rows, columns=["date", "ret"]).set_index("date")["ret"]


# ----------------------------------------------------------------------------- stats
def seg(daily, nifty, a, b, trades=None):
    r = daily.loc[a:b]
    if r.empty:
        return {}
    nr = nifty.pct_change().reindex(r.index).fillna(0.0)
    out = {}
    for tag, x in (("", r), ("nifty_", nr)):
        eq = np.concatenate([[1.0], (1 + x).cumprod().values])
        yrs = len(x) / TDY
        m = (1 + x).resample("ME").prod() - 1
        out[tag + "cagr"] = (eq[-1] ** (1 / yrs) - 1) * 100
        out[tag + "maxdd"] = (eq / np.maximum.accumulate(eq) - 1).min() * 100
        out[tag + "sharpe"] = m.mean() / m.std() * np.sqrt(12) if m.std() > 0 else 0.0
        out[tag + "months"] = len(m)
    if trades is not None and len(trades):
        t = trades[(trades["date"] >= a) & (trades["date"] <= b)]
        out["buys"] = int((t["side"] == "BUY").sum())
    return out


def run_cfg(D, name, cfg, execution="next_close", cost=COST):
    daily, trades, pos = simulate(D, cfg, execution, cost)
    row = dict(name=name)
    for tag, (a, b) in (("IS", IS), ("OOS", OOS)):
        st = seg(daily, D.nifty, a, b, trades)
        for k, v in st.items():
            row[f"{tag}_{k}"] = v
    row["avg_names"] = np.nan if pos.empty else pos.groupby("date").size().mean()
    return row, daily, trades, pos


def beats_base(row, base, tag):
    better = (row[f"{tag}_sharpe"] > base[f"{tag}_sharpe"]) or (row[f"{tag}_cagr"] > base[f"{tag}_cagr"])
    dd_ok = row[f"{tag}_maxdd"] >= base[f"{tag}_maxdd"] - DD_TOL
    return bool(better and dd_ok)


# ----------------------------------------------------------------------------- grid
BASE = dict(signal=("ret", 252), top=10, buffer=10, regime=("sma", 200))


def C(**kw):
    c = dict(BASE)
    c.update(kw)
    return c


STAGE1 = {
    "B0_baseline": C(),
    "V63_ret/vol63": C(signal=("retvol", 252, 63)),
    "V126_ret/vol126": C(signal=("retvol", 252, 126)),
    "V252_ret/vol252": C(signal=("retvol", 252, 252)),
    "R126_resid_alpha": C(signal=("resid", 126, False)),
    "R252_resid_alpha": C(signal=("resid", 252, False)),
    "R252_resid_IR": C(signal=("resid", 252, True)),
    "R126_resid_IR": C(signal=("resid", 126, True)),
    "BL25_6m25/12m75": C(signal=("blend", 0.25)),
    "BL50_6m50/12m50": C(signal=("blend", 0.50)),
    "BL75_6m75/12m25": C(signal=("blend", 0.75)),
    "BUF15": C(buffer=15),
    "BUF20": C(buffer=20),
    "BUF25": C(buffer=25),
    "BUF30": C(buffer=30),
    "REG_sma100_m": C(regime=("sma", 100)),
    "REG_sma150_m": C(regime=("sma", 150)),
    "REG_x50_150_m": C(regime=("cross", 50, 150)),
    "REG_x50_200_m": C(regime=("cross", 50, 200)),
    "REG_sma200_daily": C(regime=("sma_daily", 200)),
    "REG_sma100_daily": C(regime=("sma_daily", 100)),
}
# grid axes used for neighbour (plateau) checks
SIGNAL_AXES = [
    [("ret", 252)],
    [("retvol", 252, 63), ("retvol", 252, 126), ("retvol", 252, 252)],
    [("resid", 126, False), ("resid", 252, False)],
    [("resid", 126, True), ("resid", 252, True)],
    [("ret", 252), ("blend", 0.25), ("blend", 0.50), ("blend", 0.75)],
]
BUFFER_AXIS = [10, 15, 20, 25, 30]
REGIME_AXES = [
    [("sma", 100), ("sma", 150), ("sma", 200)],
    [("sma_daily", 100), ("sma_daily", 200)],
    [("cross", 50, 150), ("cross", 50, 200)],
]


def neighbours(cfg):
    """Configs one grid step away along each axis on which cfg differs from BASE.
    The baseline value itself is never a neighbour (it cannot beat itself)."""
    out = []
    for field, axes in (("signal", SIGNAL_AXES), ("buffer", [BUFFER_AXIS]), ("regime", REGIME_AXES)):
        v = cfg[field]
        if v == BASE[field]:
            continue
        for axis in axes:
            if v in axis:
                j = axis.index(v)
                for jj in (j - 1, j + 1):
                    if 0 <= jj < len(axis) and axis[jj] != BASE[field]:
                        out.append(dict(cfg, **{field: axis[jj]}))
    return out


def cfg_key(c):
    return (c["signal"], c["top"], c["buffer"], c["regime"])


def label(c):
    sg = c["signal"]
    sig = {"ret": lambda: f"ret{sg[1]}", "retvol": lambda: f"ret{sg[1]}/vol{sg[2]}",
           "resid": lambda: f"resid{'IR' if sg[2] else 'A'}{sg[1]}",
           "blend": lambda: f"blend6m{int(sg[1] * 100)}"}[sg[0]]()
    rg = c["regime"]
    reg = "none" if rg is None else (f"x{rg[1]}/{rg[2]}" if rg[0] == "cross"
                                     else f"sma{rg[1]}{'d' if rg[0] == 'sma_daily' else 'm'}")
    return f"{sig}|buf{c['buffer']}|{reg}"


FMT = ["IS_cagr", "IS_sharpe", "IS_maxdd", "IS_nifty_cagr", "OOS_cagr", "OOS_sharpe",
       "OOS_maxdd", "OOS_nifty_cagr", "IS_buys", "OOS_buys", "IS_months", "OOS_months"]


def show(df, cols=FMT):
    d = df.copy()
    for c in cols:
        if c in d:
            d[c] = d[c].astype(float).round(2)
    print(d[["name"] + [c for c in cols if c in d]].to_string(index=False), flush=True)


def main():
    t0 = time.time()
    pd.set_option("display.width", 250)
    n_runs = 0

    # ---- 0. replicate the original baseline numbers, then isolate each correction
    print("=" * 100)
    print("0. BASELINE RECONCILIATION")
    stocks_raw, nifty_raw = MB.load()
    orig = MB.run(stocks_raw, nifty_raw, lookback=12, skip=0, top=10, regime=True)
    n_runs += 1
    for tag, (a, b) in (("IS", IS), ("OOS", OOS)):
        s, nb = MB.stats(orig.loc[a:b, "strat"]), MB.stats(orig.loc[a:b, "nifty"])
        print(f"  original momentum_backtest.run(12,0,10,True) {tag}: {s}  NIFTY {nb}")
    Draw = Data(adjusted=False)
    D = Data(adjusted=True)
    global TDY
    TDY = len(D.dates) / ((D.dates[-1] - D.dates[0]).days / 365.25)
    print(f"  trading days/year in panel: {TDY:.1f}")
    recon = []
    for nm, dd, ex in (("raw panel, same close", Draw, "same_close"),
                       ("raw panel, next close", Draw, "next_close"),
                       ("ADJUSTED, same close", D, "same_close"),
                       ("ADJUSTED, next close (engine default)", D, "next_close")):
        row, *_ = run_cfg(dd, nm, BASE, execution=ex)
        n_runs += 1
        recon.append(row)
    show(pd.DataFrame(recon))

    # ---- 1. single enhancements
    print("=" * 100)
    print("1. STAGE 1 -- single enhancements (adjusted data, next-close execution)")
    res, store = {}, {}
    for nm, cfg in STAGE1.items():
        row, daily, trades, pos = run_cfg(D, nm, cfg)
        n_runs += 1
        res[cfg_key(cfg)] = row
        store[cfg_key(cfg)] = (nm, cfg, daily, trades, pos)
    base = res[cfg_key(BASE)]
    t1 = pd.DataFrame(list(res.values()))
    t1["IS_beats_base"] = [beats_base(r, base, "IS") for r in res.values()]
    t1["OOS_beats_base"] = [beats_base(r, base, "OOS") for r in res.values()]
    show(t1, FMT + ["IS_beats_base", "OOS_beats_base"])

    def is_score(key):
        return res[key]["IS_sharpe"]

    def is_ok(row):
        return beats_base(row, base, "IS") and row["IS_cagr"] > row["IS_nifty_cagr"]

    # best per dimension (IS only); baseline value always allowed
    def best_of(keys):
        ok = [k for k in keys if k == cfg_key(BASE) or is_ok(res[k])]
        return max(ok, key=is_score)

    sig_keys = [cfg_key(c) for c in STAGE1.values() if c["buffer"] == 10 and c["regime"] == BASE["regime"]]
    buf_keys = [cfg_key(c) for c in STAGE1.values() if c["signal"] == BASE["signal"] and c["regime"] == BASE["regime"]]
    reg_keys = [cfg_key(c) for c in STAGE1.values() if c["signal"] == BASE["signal"] and c["buffer"] == 10]
    bs, bb, br = best_of(sig_keys), best_of(buf_keys), best_of(reg_keys)
    print(f"\nIS-best signal: {bs[0]}   IS-best buffer: {bb[2]}   IS-best regime: {br[3]}")

    # ---- 2. combinations of the IS-best components
    print("=" * 100)
    print("2. STAGE 2 -- combinations of IS-best components")
    combos = {}
    for nm, c in (("S+BUF", C(signal=bs[0], buffer=bb[2])),
                  ("S+REG", C(signal=bs[0], regime=br[3])),
                  ("BUF+REG", C(buffer=bb[2], regime=br[3])),
                  ("S+BUF+REG", C(signal=bs[0], buffer=bb[2], regime=br[3]))):
        if cfg_key(c) not in res:
            combos[nm] = c
    for nm, cfg in combos.items():
        row, daily, trades, pos = run_cfg(D, nm, cfg)
        n_runs += 1
        res[cfg_key(cfg)] = row
        store[cfg_key(cfg)] = (nm, cfg, daily, trades, pos)
    if combos:
        show(pd.DataFrame([res[cfg_key(c)] for c in combos.values()]))

    # ---- 3. IS-only selection with IS plateau
    print("=" * 100)
    print("3. SELECTION (IS only)")

    def ensure(cfg, lab):
        nonlocal n_runs
        k = cfg_key(cfg)
        if k not in res:
            row, daily, trades, pos = run_cfg(D, lab, cfg)
            n_runs += 1
            res[k] = row
            store[k] = (lab, cfg, daily, trades, pos)
        return res[k]

    # walk IS-qualified configs in IS-Sharpe order; first one with an IS plateau wins
    order = sorted([k for k, r in res.items() if k != cfg_key(BASE) and is_ok(r)],
                   key=lambda k: res[k]["IS_sharpe"], reverse=True)
    chosen = None
    for k in order:
        cfg = store[k][1]
        nbs = [ensure(nb, "nb:" + label(nb)) for nb in neighbours(cfg)]
        bad = [store[cfg_key(nb)][0] for nb, r in zip(neighbours(cfg), nbs) if not beats_base(r, base, "IS")]
        plateau = len(nbs) > 0 and not bad
        print(f"  {store[k][0]:28s} IS Sharpe {res[k]['IS_sharpe']:5.2f}  IS-plateau {plateau}"
              f"  ({len(nbs)} neighbours{'; failing: ' + ', '.join(bad) if bad else ''})")
        if plateau:
            chosen = k
            break

    print("=" * 100)
    if chosen is None:
        print("NO CONFIG passes the IS selection rule -> no enhancement to carry to OOS.")
    else:
        nm, cfg, daily, trades, pos = store[chosen]
        print(f"CHOSEN (IS only): {nm}  {cfg}")
        rows = [base, res[chosen]] + [res[cfg_key(nb)] for nb in neighbours(cfg)]
        tt = pd.DataFrame(rows)
        tt["name"] = ["BASELINE", "CHOSEN:" + nm] + ["nb:" + label(nb) for nb in neighbours(cfg)]
        tt["IS_pass"] = [beats_base(r, base, "IS") and r["IS_cagr"] > r["IS_nifty_cagr"] for r in rows]
        tt["OOS_pass"] = [beats_base(r, base, "OOS") and r["OOS_cagr"] > r["OOS_nifty_cagr"] for r in rows]
        show(tt, FMT + ["IS_pass", "OOS_pass"])

    full = pd.DataFrame(list(res.values()))
    full.insert(1, "config", [label(store[k][1]) for k in res])
    full["IS_beats_base"] = [beats_base(r, base, "IS") and r["IS_cagr"] > r["IS_nifty_cagr"] for r in res.values()]
    full["OOS_beats_base"] = [beats_base(r, base, "OOS") and r["OOS_cagr"] > r["OOS_nifty_cagr"] for r in res.values()]
    full.to_csv(os.path.join(HERE, "grid_results.csv"), index=False)
    print("=" * 100)
    print("FULL GRID (selection used IS columns only)")
    show(full.assign(name=full["config"]), FMT + ["IS_beats_base", "OOS_beats_base"])

    # ---- 4. diagnostics (do not feed selection): configs that pass vs baseline in BOTH periods
    print("=" * 100)
    print("4. DIAGNOSTICS -- baseline and every config that beats it in BOTH IS and OOS")
    both = [k for k, r in res.items() if k != cfg_key(BASE) and beats_base(r, base, "IS")
            and beats_base(r, base, "OOS") and r["IS_cagr"] > r["IS_nifty_cagr"]
            and r["OOS_cagr"] > r["OOS_nifty_cagr"]]
    diag = [cfg_key(BASE)] + both
    for k in diag:
        nm, cfg, daily, trades, pos = store[k]
        print(f"\n--- {label(cfg)}  ({nm})")
        nb_txt = []
        for nb in neighbours(cfg):
            r = res.get(cfg_key(nb))
            if r is None:
                nb_txt.append(f"{label(nb)}: not run")
            else:
                nb_txt.append(f"{label(nb)}: IS {'pass' if beats_base(r, base, 'IS') else 'FAIL'}"
                              f" / OOS {'pass' if beats_base(r, base, 'OOS') else 'FAIL'}")
        if nb_txt:
            print("  neighbours: " + "; ".join(nb_txt))
        yr = (1 + daily).groupby(daily.index.year).prod() - 1
        nyr = (1 + D.nifty.pct_change().reindex(daily.index).fillna(0)).groupby(daily.index.year).prod() - 1
        print("  calendar-year return %: " + "  ".join(
            f"{y}: {100 * yr[y]:+.1f} (N {100 * nyr[y]:+.1f})" for y in yr.index))
        p = pos.copy()
        p["contrib"] = p["weight"] * p["ret"]
        p["seg"] = np.where(p["date"] <= pd.Timestamp(IS[1]), "IS", "OOS")
        for sg_, (a, b) in (("IS", IS), ("OOS", OOS)):
            q = p[p["seg"] == sg_].sort_values("contrib", ascending=False)
            tot = q["contrib"].sum()
            top2 = q.head(2)
            # drop the best 2 position-months entirely (their return -> 0) and recompute CAGR
            d2 = daily.copy()
            for _, rr in top2.iterrows():
                i0 = D.dates.get_loc(rr["date"])
                nxt = [j for j in D.dec_idx if j + 1 > i0]
                i1 = (nxt[0] + 1) if nxt else len(D.dates) - 1
                seg_ = d2.loc[D.dates[i0 + 1]:D.dates[min(i1, len(D.dates) - 1)]]
                # approximate: remove that position's contribution evenly over its holding days
                d2.loc[seg_.index] = seg_ - rr["contrib"] / max(len(seg_), 1)
            st, st2 = seg(daily, D.nifty, a, b), seg(d2, D.nifty, a, b)
            sym = q.groupby("symbol")["contrib"].sum().sort_values(ascending=False)
            print(f"  {sg_}: positions {len(q)}, sum of contributions {100 * tot:.1f}%, "
                  f"top-2 position-months {', '.join(f'{r.symbol} {r.date.date()} {100 * r.contrib:+.1f}%' for r in top2.itertuples())}"
                  f" -> CAGR {st['cagr']:.1f}% becomes {st2['cagr']:.1f}% without them "
                  f"(NIFTY {st['nifty_cagr']:.1f}%); top-3 symbols {', '.join(f'{a_} {100 * b_:+.1f}%' for a_, b_ in sym.head(3).items())}")
        # robustness: next-open execution, 0.30% cost
        ro = simulate_open(D, cfg)
        n_runs += 1
        txt = []
        for sg_, (a, b) in (("IS", IS), ("OOS", OOS)):
            x = ro.loc[a:b]
            eq = (1 + x).cumprod()
            yrs = (x.index[-1] - x.index[0]).days / 365.25 + 1 / 12
            txt.append(f"{sg_} CAGR {100 * (eq.iloc[-1] ** (1 / yrs) - 1):.1f}% "
                       f"Sharpe {x.mean() / x.std() * np.sqrt(12):.2f}")
        print("  next-OPEN execution (period returns): " + "; ".join(txt))
        r30, *_ = run_cfg(D, nm, cfg, cost=0.0030)
        n_runs += 1
        print(f"  cost 0.30%/side: IS CAGR {r30['IS_cagr']:.1f}% Sharpe {r30['IS_sharpe']:.2f} DD {r30['IS_maxdd']:.1f}%"
              f"; OOS CAGR {r30['OOS_cagr']:.1f}% Sharpe {r30['OOS_sharpe']:.2f} DD {r30['OOS_maxdd']:.1f}%")
    pd.to_pickle({k: (v[0], v[1], v[2], v[3], v[4]) for k, v in store.items()},
                 os.path.join(HERE, "runs.pkl"))
    # ---- 5. POST-HOC probes: added AFTER seeing section 3; context only, never used to
    #         select or to change the verdict. They map the plateau edges of the closest leads.
    print("=" * 100)
    print("5. POST-HOC PROBES (context only -- not part of selection or verdict)")
    probes = [C(signal=("resid", 189, False)), C(signal=("resid", 189, False), buffer=15),
              C(signal=("resid", 252, False), buffer=25)]
    prow = []
    for c in probes:
        r = ensure(c, "probe:" + label(c))
        r = dict(r, name=label(c), IS_beats_base=beats_base(r, base, "IS"),
                 OOS_beats_base=beats_base(r, base, "OOS"))
        prow.append(r)
    show(pd.DataFrame(prow), FMT + ["IS_beats_base", "OOS_beats_base"])
    print("\nhalf-year excess return vs baseline (pp), lead configs:")
    bd = store[cfg_key(BASE)][2]
    hy = lambda x: (1 + x).groupby([x.index.year, (x.index.month > 6).astype(int) + 1]).prod() - 1
    tab = {}
    for c in (C(signal=("resid", 252, False)), C(buffer=15), C(signal=("resid", 252, False), buffer=15),
              C(signal=("resid", 252, False), buffer=20)):
        tab[label(c)] = 100 * (hy(store[cfg_key(c)][2]) - hy(bd))
    ht = pd.DataFrame(tab).round(1)
    ht.index = [f"{y}H{h}" for y, h in ht.index]
    print(ht.T.to_string())
    print("positive half-years: " + ", ".join(f"{k}: {(v > 0).sum()}/{v.notna().sum()}" for k, v in tab.items()))

    print(f"\nconfigs simulated this script: {n_runs}   elapsed {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
