#!/usr/bin/env python3
"""
index_trend_backtest.py -- time-series trend following on NIFTY & BANKNIFTY index FUTURES.
ai_assisted: true

Run:
  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 \
      /root/Bismoy_new/bismoy/swing_screener/research_lab/index_trend/index_trend_backtest.py

DESIGN (fixed before looking at any result)
  Instruments : NIFTY + BANKNIFTY near-month index futures from futures/<date>.parquet. A contract is
                identified by its expiry YEAR-MONTH (NSE re-dated live contracts: BANKNIFTY Mar-2024,
                Jan-2025, both indices Aug-2025). Hold the near month; roll to the next month at the
                OPEN of the session when <= 4 sessions remain to expiry (3 sessions before expiry day).
  Signal data : index spot close (underlying_panel.parquet) at close t. Only data <= t is used.
  Execution   : position decided at close t is traded at the OPEN of t+1 on the futures.
  Portfolio   : 50% of capital notional per index (1x gross when both are on), or vol-targeted:
                0.5 * min(2, 15% / 60d realised vol) per index. Units are fixed between events; size
                is reset only at entries / flips / monthly rolls (no daily rebalancing churn).
  Costs       : 0.03% of notional per side on EVERY futures fill (entry, exit, both roll legs).
  Return basis: futures P&L / capital = EXCESS return over cash. Benchmarks for "NIFTY buy & hold":
                  (A) NIFTY held through the same rolled near-month futures, same costs (excess basis,
                      apples-to-apples, no rate assumption needed);
                  (B) NIFTY spot price index vs strategy + an assumed T-bill yield on capital.
                PASS needs BOTH beaten.
  Grid        : 8 signals x {long-only, long/short} x {fixed 1x, vol-target} = 32 portfolio configs.
  IS window   : 2021-01-01..2023-12-31 but every series has only 2021+ history, so all configs AND
                benchmarks are scored on the common window that starts once the slowest signal
                (200-day) exists (~Oct-2021). The flat-warm-up 2021-01-01 view is also printed.
  Selection   : IS only. Eligible = beats both IS benchmarks (CAGR) and >= 30 IS trades.
                Pick max IS Sharpe among eligible; fall back to max IS Sharpe overall (=> FAIL).
"""
import os, glob, json, itertools
import numpy as np
import pandas as pd

HOME = os.path.expanduser("~")
PQ = os.path.join(HOME, "gamma_lab_data", "parquet")
OUT = os.path.dirname(os.path.abspath(__file__))
FUT_CACHE = os.path.join(OUT, "idx_futures_raw.parquet")
SYMS = ("NIFTY", "BANKNIFTY")
COST = 0.0003                       # index futures, per side
ROLL_SESSIONS = 4                   # roll at the open when <= 4 sessions (incl. expiry day) remain
VOL_TARGET, VOL_LB, LEV_CAP = 0.15, 60, 2.0
IS_END = pd.Timestamp("2023-12-31")
OOS_START, OOS_END = pd.Timestamp("2024-01-01"), pd.Timestamp("2026-09-18")
MIN_TRADES = 30
# Assumed cash yield (approx 91-day T-bill path) -- used ONLY for benchmark (B), funded basis.
RF_PATH = [("2021-01-01", 0.034), ("2022-05-01", 0.050), ("2022-10-01", 0.062),
           ("2023-02-01", 0.068), ("2025-02-07", 0.063), ("2025-06-06", 0.055)]


# ----------------------------------------------------------------------------- data
def load_futures():
    if os.path.exists(FUT_CACHE):
        df = pd.read_parquet(FUT_CACHE)
    else:
        parts = []
        for f in sorted(glob.glob(os.path.join(PQ, "futures", "*.parquet"))):
            d = pd.read_parquet(f)
            parts.append(d[d.symbol.isin(SYMS)])
        df = pd.concat(parts, ignore_index=True)
        df.to_parquet(FUT_CACHE)
    df = df.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df["expiry"] = pd.to_datetime(df["expiry"])
    df["cmonth"] = df["expiry"].dt.to_period("M")
    assert not df.duplicated(["trade_date", "symbol", "cmonth"]).any(), "contract-month not unique"
    return df


def load_spot():
    u = pd.read_parquet(os.path.join(PQ, "underlying_panel.parquet"),
                        columns=["trade_date", "symbol", "close"])
    u = u[u.symbol.isin(SYMS)].copy()
    u["trade_date"] = pd.to_datetime(u["trade_date"])
    return u.pivot(index="trade_date", columns="symbol", values="close").sort_index()


def build_legs(fut, dates):
    """Per symbol arrays for the continuous near-month position (roll schedule)."""
    ext = dates.union(pd.bdate_range(dates[-1] + pd.Timedelta(days=1), fut["expiry"].max()))
    legs = {}
    for s in SYMS:
        fs = fut[fut.symbol == s]
        O = fs.pivot(index="trade_date", columns="cmonth", values="open").reindex(dates)
        C = fs.pivot(index="trade_date", columns="cmonth", values="close").reindex(dates)
        X = fs.pivot(index="trade_date", columns="cmonth", values="expiry").reindex(dates)
        col = {m: j for j, m in enumerate(O.columns)}
        act = []
        for i, d in enumerate(dates):
            pick = None
            for m, e in X.iloc[i].dropna().sort_values().items():
                n_sess = ext.searchsorted(e, side="right") - ext.searchsorted(d, side="left")
                if n_sess > ROLL_SESSIONS:
                    pick = m
                    break
            assert pick is not None, (s, d)
            act.append(pick)
        ai = np.array([col[m] for m in act])
        n, idx = len(dates), np.arange(len(dates))
        Ov, Cv = O.values, C.values
        A_O, A_C = Ov[idx, ai], Cv[idx, ai]                 # today's active contract open/close
        P_O = np.full(n, np.nan); Q_C = np.full(n, np.nan)
        P_O[1:] = Ov[idx[1:], ai[:-1]]                      # today's open of yesterday's contract
        Q_C[1:] = Cv[idx[:-1], ai[1:]]                      # yesterday's close of today's contract
        roll = np.zeros(n, bool); roll[1:] = ai[1:] != ai[:-1]
        for a in (A_O, A_C, P_O[1:], Q_C[1:]):
            assert not np.isnan(a).any(), f"missing price on held contract {s}"
        legs[s] = dict(A_O=A_O, A_C=A_C, P_O=P_O, Q_C=Q_C, roll=roll,
                       act=pd.Series([str(m) for m in act], index=dates))
    return legs


# ----------------------------------------------------------------------------- signals
def sma_sig(c, n):
    ma = c.rolling(n, min_periods=n).mean()
    s = pd.Series(np.where(c > ma, 1.0, -1.0), index=c.index)
    s[ma.isna()] = np.nan
    return s


def cross_sig(c, f, sl):
    a = c.rolling(f, min_periods=f).mean()
    b = c.rolling(sl, min_periods=sl).mean()
    s = pd.Series(np.where(a > b, 1.0, -1.0), index=c.index)
    s[b.isna()] = np.nan
    return s


def donchian_sig(c, n, m, short):
    """Close breakout above prior-n-close high -> long; exit long below prior-m-close low.
    Mirror for shorts when short=True. Channels exclude today's close."""
    p = c.shift(1)
    hn, ln = p.rolling(n, min_periods=n).max().values, p.rolling(n, min_periods=n).min().values
    hm, lm = p.rolling(m, min_periods=m).max().values, p.rolling(m, min_periods=m).min().values
    x = c.values
    out, st = np.full(len(c), np.nan), 0.0
    for i in range(len(c)):
        if np.isnan(hn[i]):
            continue
        if st > 0 and x[i] < lm[i]:
            st = 0.0
        elif st < 0 and x[i] > hm[i]:
            st = 0.0
        if st <= 0 and x[i] > hn[i]:
            st = 1.0
        elif st >= 0 and short and x[i] < ln[i]:
            st = -1.0
        out[i] = st
    return pd.Series(out, index=c.index)


SIGNALS = {
    "SMA50":   lambda c, sh: sma_sig(c, 50),
    "SMA100":  lambda c, sh: sma_sig(c, 100),
    "SMA200":  lambda c, sh: sma_sig(c, 200),
    "X20/100": lambda c, sh: cross_sig(c, 20, 100),
    "X50/200": lambda c, sh: cross_sig(c, 50, 200),
    "DC20/10": lambda c, sh: donchian_sig(c, 20, 10, sh),
    "DC50/25": lambda c, sh: donchian_sig(c, 50, 25, sh),
    "DC100/50": lambda c, sh: donchian_sig(c, 100, 50, sh),
}
NEIGHBOURS = {  # adjacent look-backs within the same rule type
    "SMA50": ["SMA100"], "SMA100": ["SMA50", "SMA200"], "SMA200": ["SMA100"],
    "X20/100": ["X50/200"], "X50/200": ["X20/100"],
    "DC20/10": ["DC50/25"], "DC50/25": ["DC20/10", "DC100/50"], "DC100/50": ["DC50/25"],
}


def direction(c, sig, longshort):
    s = SIGNALS[sig](c, longshort)
    if not longshort:
        s = s.where(s.isna(), s.clip(lower=0.0))
    return s


def vol_size(c):
    vol = np.log(c).diff().rolling(VOL_LB, min_periods=VOL_LB).std() * np.sqrt(252)
    return (VOL_TARGET / vol).clip(upper=LEV_CAP)


# ----------------------------------------------------------------------------- engine
def simulate(dirs, sizes, weights, legs, n, cost=COST, mode="open"):
    """dirs/sizes: sym -> np.array indexed by decision day t (known at close t).
    mode='open' : decision at close t traded at OPEN t+1 (primary).
    mode='close': decision at close t traded at CLOSE t+1 (one full day later; robustness).
    Returns daily excess return array, gross exposure, trade list, attribution parts."""
    E = 1.0
    ret, gross = np.zeros(n), np.zeros(n)
    q = {s: 0.0 for s in weights}; dcur = {s: 0.0 for s in weights}; tid = {s: -1 for s in weights}
    trades, parts = [], []
    lag = 1 if mode == "open" else 2
    for i in range(1, n):
        E_prev = E
        dt, sz = {}, {}
        for s in weights:
            j = i - lag
            d_ = dirs[s][j] if j >= 0 else np.nan
            sz[s] = sizes[s][j] if j >= 0 else np.nan
            # flat until BOTH the signal and the position size are defined (warm-up)
            dt[s] = 0.0 if (np.isnan(d_) or np.isnan(sz[s])) else float(d_)
        if mode == "open":
            pnl_old = {s: q[s] * (legs[s]["P_O"][i] - legs[s]["A_C"][i - 1]) for s in weights}
            E_trade = E_prev + sum(pnl_old.values())
        else:
            pnl_old = {s: 0.0 for s in weights}
            E_trade = E_prev
        E_new = E_trade
        for s, w in weights.items():
            L = legs[s]
            px_old = L["P_O"][i] if mode == "open" else L["A_C"][i - 1]
            px_new = L["A_O"][i] if mode == "open" else L["Q_C"][i]
            flip = dt[s] != dcur[s]
            change = flip or (L["roll"][i] and dcur[s] != 0)
            c_old = c_new = 0.0
            old_tid = tid[s]
            if change:
                c_old = abs(q[s]) * px_old * cost
                if dt[s] != 0:
                    if np.isnan(sz[s]):
                        raise ValueError("size undefined while signal defined")
                    q_new = dt[s] * w * sz[s] * E_trade / px_new
                else:
                    q_new = 0.0
                c_new = abs(q_new) * px_new * cost
                if flip:
                    if dcur[s] != 0:
                        trades[old_tid]["exit_i"] = i
                    if dt[s] != 0:
                        trades.append(dict(sym=s, dir=dt[s], entry_i=i, exit_i=None, e_entry=E_trade))
                        tid[s] = len(trades) - 1
                    else:
                        tid[s] = -1
                q[s], dcur[s] = q_new, dt[s]
            pnl_new = q[s] * (L["A_C"][i] - px_new)
            if old_tid >= 0:
                parts.append((i, s, old_tid, pnl_old[s] - c_old))
            elif c_old:
                raise RuntimeError("cost without trade")
            if tid[s] >= 0:
                parts.append((i, s, tid[s], pnl_new - c_new))
            E_new += pnl_new - c_old - c_new
            gross[i] += abs(q[s]) * L["A_C"][i]
        E = E_new
        ret[i] = E / E_prev - 1
        gross[i] /= E
    return dict(ret=ret, gross=gross, trades=trades, parts=parts)


def trade_table(res, dates):
    t = pd.DataFrame(res["trades"])
    if t.empty:
        return t
    p = pd.DataFrame(res["parts"], columns=["i", "sym", "tid", "pnl"])
    t["pnl"] = p.groupby("tid")["pnl"].sum().reindex(t.index).fillna(0.0).values
    t["ret_on_entry_eq"] = t["pnl"] / t["e_entry"]
    t["entry"] = dates[t["entry_i"].values]
    t["exit"] = [dates[int(x)] if x == x and x is not None else pd.NaT for x in t["exit_i"]]
    t["days"] = [(int(x) if x == x and x is not None else len(dates) - 1) - a
                 for a, x in zip(t["entry_i"], t["exit_i"])]
    return t


# ----------------------------------------------------------------------------- metrics
def rf_daily(dates):
    r = pd.Series(np.nan, index=dates)
    for d, v in RF_PATH:
        r[r.index >= pd.Timestamp(d)] = v
    return (r / 252.0).values


def metrics(ret, dates, a, b):
    """ret: daily simple returns; window = returns on dates[a..b] (rebased at close a-1)."""
    r = ret[a:b + 1]
    eq = np.cumprod(1 + r)
    days = (dates[b] - dates[a - 1]).days
    cagr = eq[-1] ** (365.25 / days) - 1
    sd = r.std(ddof=1)
    sharpe = r.mean() / sd * np.sqrt(252) if sd > 0 else 0.0
    peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))
    dd = (np.concatenate([[1.0], eq]) / peak - 1).min()
    return dict(cagr=cagr * 100, vol=sd * np.sqrt(252) * 100, sharpe=sharpe, maxdd=dd * 100,
                tot=(eq[-1] - 1) * 100)


def window_idx(dates, start, end):
    a = int(np.searchsorted(dates, start, side="left"))
    b = int(np.searchsorted(dates, end, side="right")) - 1
    return max(a, 1), b


def fmt(m):
    return f"CAGR {m['cagr']:6.2f}% Sh {m['sharpe']:5.2f} DD {m['maxdd']:6.1f}% vol {m['vol']:5.1f}%"


# ----------------------------------------------------------------------------- main
def main():
    pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)
    fut, spot = load_futures(), load_spot()
    dates = pd.DatetimeIndex(sorted(fut["trade_date"].unique()))
    assert dates.equals(spot.index), "spot/futures calendars differ"
    n = len(dates)
    legs = build_legs(fut, dates)
    rf = rf_daily(dates)

    # --- signals (decision at close t) ---
    dirs, sizes = {}, {}
    for s in SYMS:
        c = spot[s]
        sizes[(s, "fixed")] = np.ones(n)
        sizes[(s, "vt15")] = vol_size(c).values
        for sig in SIGNALS:
            for ls in (False, True):
                dirs[(s, sig, ls)] = direction(c, sig, ls).values

    # --- causality audit: signals recomputed on truncated history must match full-history ---
    for cut in ("2022-06-30", "2023-12-29", "2025-03-28"):
        for s in SYMS:
            ct = spot[s].loc[:cut]
            for sig in SIGNALS:
                for ls in (False, True):
                    a = direction(ct, sig, ls).values
                    b = dirs[(s, sig, ls)][:len(a)]
                    assert np.array_equal(np.nan_to_num(a, nan=9), np.nan_to_num(b, nan=9)), (s, sig, cut)
            a = vol_size(ct).values; b = sizes[(s, "vt15")][:len(a)]
            assert np.allclose(np.nan_to_num(a, nan=9), np.nan_to_num(b, nan=9))
    print("causality audit: all signals/sizes identical on truncated history -> no look-ahead in signals")

    # common IS window start = first day a position can exist for EVERY config
    first_def = max(int(np.argmax(~np.isnan(v))) for v in dirs.values())
    first_def = max(first_def, max(int(np.argmax(~np.isnan(sizes[(s, 'vt15')]))) for s in SYMS))
    is_a, is_b = first_def + 1, window_idx(dates, dates[0], IS_END)[1]
    full_a = 1
    oos_a, oos_b = window_idx(dates, OOS_START, OOS_END)
    W = {"IS": (is_a, is_b), "OOS": (oos_a, oos_b), "ISfull": (full_a, is_b), "ALL": (is_a, oos_b)}
    print(f"data {dates[0].date()} -> {dates[-1].date()} ({n} sessions); common IS window "
          f"{dates[is_a].date()} -> {dates[is_b].date()} ({is_b - is_a + 1} sessions); "
          f"OOS {dates[oos_a].date()} -> {dates[oos_b].date()} ({oos_b - oos_a + 1})")
    nroll = {s: int(legs[s]["roll"].sum()) for s in SYMS}
    print(f"rolls in data: {nroll}")

    # --- benchmarks ---
    ones = {s: np.ones(n) for s in SYMS}
    bh_fut = simulate({"NIFTY": ones["NIFTY"]}, {"NIFTY": ones["NIFTY"]}, {"NIFTY": 1.0}, legs, n)["ret"]
    bh_fut5050 = simulate(ones, ones, {"NIFTY": 0.5, "BANKNIFTY": 0.5}, legs, n)["ret"]
    spot_ret = np.concatenate([[0.0], spot["NIFTY"].pct_change().values[1:]])
    bn_ret = np.concatenate([[0.0], spot["BANKNIFTY"].pct_change().values[1:]])
    bench = {}
    for w, (a, b) in W.items():
        bench[w] = dict(spot=metrics(spot_ret, dates, a, b), fut=metrics(bh_fut, dates, a, b),
                        fut_funded=metrics(bh_fut + rf, dates, a, b),
                        fut5050=metrics(bh_fut5050, dates, a, b),
                        bnspot=metrics(bn_ret, dates, a, b))
    print("\nBENCHMARKS (NIFTY buy & hold)")
    for w in ("IS", "OOS", "ISfull"):
        bm = bench[w]
        print(f"  {w:6s} spot price: {fmt(bm['spot'])} | NIFTY fut rolled (excess): {fmt(bm['fut'])} | "
              f"fut+rf: {bm['fut_funded']['cagr']:.2f}% | 50/50 fut excess {bm['fut5050']['cagr']:.2f}% "
              f"| BANKNIFTY spot {bm['bnspot']['cagr']:.2f}%")

    # --- grid ---
    weights = {"NIFTY": 0.5, "BANKNIFTY": 0.5}
    rows, store = [], {}
    for sig, ls, sizing in itertools.product(SIGNALS, (False, True), ("fixed", "vt15")):
        key = (sig, "LS" if ls else "LO", sizing)
        res = simulate({s: dirs[(s, sig, ls)] for s in SYMS}, {s: sizes[(s, sizing)] for s in SYMS},
                       weights, legs, n)
        tt = trade_table(res, dates)
        store[key] = (res, tt)
        row = dict(signal=sig, dir=key[1], sizing=sizing)
        for w, (a, b) in W.items():
            m = metrics(res["ret"], dates, a, b)
            mf = metrics(res["ret"] + rf, dates, a, b)
            row[f"{w}_cagr"] = m["cagr"]; row[f"{w}_sh"] = m["sharpe"]; row[f"{w}_dd"] = m["maxdd"]
            row[f"{w}_fcagr"] = mf["cagr"]
            row[f"{w}_trades"] = int(((tt["entry_i"] >= a) & (tt["entry_i"] <= b)).sum()) if len(tt) else 0
            row[f"{w}_expo"] = res["gross"][a:b + 1].mean()
            row[f"{w}_beatA"] = m["cagr"] > bench[w]["fut"]["cagr"]
            row[f"{w}_beatB"] = mf["cagr"] > bench[w]["spot"]["cagr"]
            row[f"{w}_beat"] = row[f"{w}_beatA"] and row[f"{w}_beatB"]
        rows.append(row)
    g = pd.DataFrame(rows)
    g["IS_ok_sh"] = (g["dir"] == "LO") | (g["IS_sh"] > 0.5)
    g["OOS_ok_sh"] = (g["dir"] == "LO") | (g["OOS_sh"] > 0.5)
    g.to_csv(os.path.join(OUT, "grid_results.csv"), index=False)
    show = ["signal", "dir", "sizing", "IS_cagr", "IS_fcagr", "IS_sh", "IS_dd", "IS_trades", "IS_expo",
            "IS_beat", "OOS_cagr", "OOS_fcagr", "OOS_sh", "OOS_dd", "OOS_trades", "OOS_beat", "ISfull_cagr"]
    print(f"\nGRID ({len(g)} configs; cagr = excess/futures-only, fcagr = + assumed T-bill; "
          f"IS bench: fut {bench['IS']['fut']['cagr']:.2f}% / spot {bench['IS']['spot']['cagr']:.2f}%; "
          f"OOS bench: fut {bench['OOS']['fut']['cagr']:.2f}% / spot {bench['OOS']['spot']['cagr']:.2f}%)")
    print(g.sort_values("IS_sh", ascending=False)[show].round(2).to_string(index=False))

    # --- IS-only selection ---
    elig = g[g["IS_beat"] & g["IS_ok_sh"] & (g["IS_trades"] >= MIN_TRADES)]
    rule = "eligible (beats both IS benchmarks, >=30 IS trades, Sharpe>0.5 if L/S): max IS Sharpe"
    if elig.empty:
        elig = g[g["IS_beat"] & g["IS_ok_sh"]]
        rule = "NO config met all IS gates incl. trades; among IS-benchmark beaters: max IS Sharpe"
    if elig.empty:
        elig = g
        rule = "NO config beat the IS benchmark; reporting max IS Sharpe overall"
    ch = elig.sort_values("IS_sh", ascending=False).iloc[0]
    key = (ch["signal"], ch["dir"], ch["sizing"])
    print(f"\nSELECTION RULE: {rule}\n  -> chosen {key}; eligible count {len(elig)}")
    print(f"  IS-beaters: {int(g['IS_beat'].sum())}/{len(g)}, OOS-beaters: {int(g['OOS_beat'].sum())}/{len(g)}, "
          f"both: {int((g['IS_beat'] & g['OOS_beat']).sum())}")

    res, tt = store[key]
    out = {"chosen": dict(signal=key[0], dir=key[1], sizing=key[2]), "rule": rule}
    for w in ("IS", "OOS", "ISfull", "ALL"):
        a, b = W[w]
        m = metrics(res["ret"], dates, a, b); mf = metrics(res["ret"] + rf, dates, a, b)
        out[w] = dict(excess=m, funded=mf, bench_spot=bench[w]["spot"], bench_fut=bench[w]["fut"],
                      trades=int(((tt["entry_i"] >= a) & (tt["entry_i"] <= b)).sum()),
                      exposure=float(res["gross"][a:b + 1].mean()),
                      months=int(len(pd.period_range(dates[a], dates[b], freq="M"))))
        print(f"  {w:6s} strat excess {fmt(m)} | funded CAGR {mf['cagr']:.2f}% | trades {out[w]['trades']} | "
              f"avg gross {out[w]['exposure']:.2f}x || bench spot {bench[w]['spot']['cagr']:.2f}% "
              f"(DD {bench[w]['spot']['maxdd']:.1f}%), fut {bench[w]['fut']['cagr']:.2f}%")

    # --- plateau: adjacent look-backs + sizing twin ---
    def cfg(sig, d, sz):
        return g[(g.signal == sig) & (g.dir == d) & (g.sizing == sz)].iloc[0]
    pl = []
    for nb in NEIGHBOURS[key[0]]:
        r_ = cfg(nb, key[1], key[2]); pl.append((nb, key[1], key[2], r_))
    twin = "fixed" if key[2] == "vt15" else "vt15"
    pl.append((key[0], key[1], twin, cfg(key[0], key[1], twin)))
    print("\nPLATEAU (neighbours of chosen config)")
    out["plateau"] = []
    for sig, d, sz, r_ in pl:
        ok = bool(r_["IS_beat"] and r_["OOS_beat"] and r_["IS_ok_sh"] and r_["OOS_ok_sh"])
        out["plateau"].append(dict(cfg=f"{sig}/{d}/{sz}", IS_cagr=r_["IS_cagr"], OOS_cagr=r_["OOS_cagr"],
                                   IS_sh=r_["IS_sh"], OOS_sh=r_["OOS_sh"], passes=ok))
        print(f"  {sig:8s} {d} {sz:5s}: IS {r_['IS_cagr']:6.2f}% (Sh {r_['IS_sh']:.2f}, beat {r_['IS_beat']})  "
              f"OOS {r_['OOS_cagr']:6.2f}% (Sh {r_['OOS_sh']:.2f}, beat {r_['OOS_beat']}) -> pass={ok}")

    # --- concentration ---
    p = pd.DataFrame(res["parts"], columns=["i", "sym", "tid", "pnl"])
    E = np.cumprod(1 + res["ret"])
    E_prev = np.concatenate([[1.0], E[:-1]])
    print("\nCONCENTRATION (trades by P&L, per window)")
    out["concentration"] = {}
    for w in ("IS", "OOS"):
        a, b = W[w]
        tw = tt[(tt["entry_i"] >= a) & (tt["entry_i"] <= b)].sort_values("pnl", ascending=False)
        tot = tw["pnl"].sum()
        top2 = tw.head(2)
        r2 = res["ret"].copy()
        pp = p[p["tid"].isin(top2.index)]
        for i_, grp in pp.groupby("i"):
            r2[i_] -= grp["pnl"].sum() / E_prev[i_]
        m2 = metrics(r2, dates, a, b); mf2 = metrics(r2 + rf, dates, a, b)
        share = float(top2["pnl"].sum() / tot) if tot != 0 else np.nan
        out["concentration"][w] = dict(top2_share_of_net_pnl=share, cagr_ex_top2=m2["cagr"],
                                       funded_cagr_ex_top2=mf2["cagr"],
                                       win_rate=float((tw["pnl"] > 0).mean()) if len(tw) else np.nan,
                                       n=len(tw))
        print(f"  {w}: {len(tw)} trades, win {out['concentration'][w]['win_rate']*100:.0f}%, "
              f"top-2 trades = {share*100:.0f}% of net P&L; ex-top-2 excess CAGR {m2['cagr']:.2f}% "
              f"(funded {mf2['cagr']:.2f}%) vs bench fut {bench[w]['fut']['cagr']:.2f}% / spot "
              f"{bench[w]['spot']['cagr']:.2f}%")
        print(tw.head(5)[["sym", "dir", "entry", "exit", "days", "ret_on_entry_eq"]].to_string(index=False))

    # --- yearly table ---
    yr = pd.DataFrame({"strat": res["ret"], "strat_funded": res["ret"] + rf, "nifty_spot": spot_ret,
                       "nifty_fut": bh_fut}, index=dates).iloc[is_a:]
    yt = (yr.groupby(yr.index.year).apply(lambda x: (1 + x).prod() - 1) * 100).round(1)
    print("\nCALENDAR-YEAR RETURNS % (from common start)\n" + yt.to_string())
    out["yearly"] = yt.to_dict()

    # --- diagnostics on the chosen config (counted as configs tried) ---
    sig, d, sz = key; ls = d == "LS"
    diag = {}
    for name, kw in {
        "NIFTY only 1x": dict(dirs={"NIFTY": dirs[("NIFTY", sig, ls)]}, sizes={"NIFTY": sizes[("NIFTY", sz)]},
                              weights={"NIFTY": 1.0}),
        "BANKNIFTY only 1x": dict(dirs={"BANKNIFTY": dirs[("BANKNIFTY", sig, ls)]},
                                  sizes={"BANKNIFTY": sizes[("BANKNIFTY", sz)]}, weights={"BANKNIFTY": 1.0}),
        "2x costs": dict(dirs={s: dirs[(s, sig, ls)] for s in SYMS}, sizes={s: sizes[(s, sz)] for s in SYMS},
                         weights=weights, cost=2 * COST),
        "trade next CLOSE": dict(dirs={s: dirs[(s, sig, ls)] for s in SYMS},
                                 sizes={s: sizes[(s, sz)] for s in SYMS}, weights=weights, mode="close"),
    }.items():
        r_ = simulate(legs=legs, n=n, **kw)["ret"]
        diag[name] = {w: metrics(r_, dates, *W[w]) for w in ("IS", "OOS")}
        print(f"  diag {name:18s}: IS {fmt(diag[name]['IS'])} | OOS {fmt(diag[name]['OOS'])}")
    out["diagnostics"] = diag
    out["bench"] = {w: bench[w] for w in ("IS", "OOS", "ISfull")}
    out["configs_tried"] = len(g) + len(diag)
    out["windows"] = {w: [str(dates[a].date()), str(dates[b].date())] for w, (a, b) in W.items()}

    pd.DataFrame({"date": dates, "ret_excess": res["ret"], "gross": res["gross"],
                  "nifty_spot_ret": spot_ret, "nifty_fut_bh_ret": bh_fut}).to_csv(
        os.path.join(OUT, "chosen_daily.csv"), index=False)
    tt.to_csv(os.path.join(OUT, "chosen_trades.csv"), index=False)
    with open(os.path.join(OUT, "summary.json"), "w") as f:
        json.dump(out, f, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    print(f"\nconfigs tried: {out['configs_tried']} ({len(g)} grid + {len(diag)} diagnostics)")


if __name__ == "__main__":
    main()
