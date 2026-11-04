"""
futures_basis_backtest.py -- futures basis / carry research on NSE F&O stocks.

Question: does the annualised futures premium/discount (basis, carry) or the
calendar-spread slope predict subsequent futures returns cross-sectionally, and
is a cash-and-carry basis-capture trade profitable net of costs?

DATA CAVEATS FOUND (and how they are handled)
* underlying_panel close for 2021-2023 is a PUT-CALL-PARITY reconstruction
  (close_source == 'pcp', flat 6.5% discount, nearest-expiry options). F/S_pcp
  is therefore ~6.5% + futures-vs-options-forward noise and contains NO
  dividend / true-carry information. It cannot be used as "spot" for basis.
* TRUE spot is observable on every monthly expiry day E: the expiring stock
  future's settle on E is the final settlement price = official underlying
  close (verified: equal to published UndrlygPric for all 6,482 2024+ cases).
  On E-1 the expiring contract (1 trading day left) is a spot proxy, so
      carry(E-1) = (F_next / F_near - 1) * 365 / (E_next - E)
  is the true annualised basis of the contract that will be held E -> E_next.
  This is identical to the calendar-spread slope F2/F1 evaluated at E-1.
* Corporate actions (splits, bonuses, demergers, large dividends) rescale the
  contracts; their ex-day raw settle ratio is not a P&L. Those days are
  detected from option strike-grid rewrites (build_ca_days.py) and the stock's
  return on that single day is replaced by the cross-sectional median return.

STRATEGY FAMILIES (pre-registered grid, IS-only selection)
 A  monthly expiry-cycle cross-sectional stock-futures portfolios
    signal at E-1 close, trade at E close (next close), hold the next-month
    contract to its expiry E_next (converges to spot). 0.06%/side.
      A_LS     long cheapest q / short richest q            (carry direction)
      A_LSrev  long richest q / short cheapest q            (sentiment direction)
      A_UvR    long equal-weight universe / short richest q (pure richness leg)
 B  weekly calendar-slope cross-sectional futures L/S: signal = slope12 on the
    week's last trading day, trade next trading day close, hold one week in the
    nearest contract that does not expire before the next rebalance.
      B_LS (carry) and B_LSrev
 C  cash-and-carry basis capture (buy spot at E close = final settlement price,
    short next-month future at E settle, hold to convergence at E_next).
    Spot 0.20%/side + futures 0.06%/side. Benchmark = cash (repo path).
      C1 one-shot top-N each cycle; C2 rolling top-N with 2N hysteresis;
      C3 one-shot only when carry >= threshold, else cash;
      C4 rolling top-N, low churn: keep a name while its carry >= universe median.

  HOME=/root/Bismoy_new/bismoy swing_screener/venv/bin/python3 \
      swing_screener/research_lab/futures_basis/futures_basis_backtest.py
"""
import os, sys, time
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
FUT_PATH = os.path.join(HERE, "fut_panel.parquet")
CA_PATH = os.path.join(HERE, "ca_days.parquet")
PANEL = os.path.expanduser("~/gamma_lab_data/parquet/underlying_panel.parquet")

IS_END = pd.Timestamp("2023-12-31")
OOS_START = pd.Timestamp("2024-01-01")
FUT_COST = 0.0006      # stock futures, per side
CASH_COST = 0.0020     # stock cash delivery, per side
MIN_UNIV = 50

# RBI policy repo rate (effective dates). Public policy history, hard-coded; the
# post-Dec-2025 value is held flat (assumption). Overnight/T-bill rates were
# BELOW repo in 2021, so this makes the cash benchmark slightly conservative.
REPO = [("2021-01-01", 4.00), ("2022-05-04", 4.40), ("2022-06-08", 4.90),
        ("2022-08-05", 5.40), ("2022-09-30", 5.90), ("2022-12-07", 6.25),
        ("2023-02-08", 6.50), ("2025-02-07", 6.25), ("2025-04-09", 6.00),
        ("2025-06-06", 5.50), ("2025-12-05", 5.25)]


def repo_rate(d):
    r = REPO[0][1]
    for ds, v in REPO:
        if pd.Timestamp(ds) <= d:
            r = v
    return r / 100.0


# ───────────────────────────── data ─────────────────────────────
def load_data():
    f = pd.read_parquet(FUT_PATH, columns=["trade_date", "symbol", "instrument", "expiry",
                                           "settle", "oi_shares", "volume_lots",
                                           "underlying_price"])
    f = f[(f.instrument == "FUTSTK") & (f.settle > 0)].drop(columns="instrument")
    f.loc[f.expiry == pd.Timestamp("2023-06-29"), "expiry"] = pd.Timestamp("2023-06-28")
    f = f[f.expiry >= f.trade_date]
    f = f.drop_duplicates(["trade_date", "symbol", "expiry"]).sort_values(
        ["symbol", "expiry", "trade_date"]).reset_index(drop=True)

    dates = np.array(sorted(f.trade_date.unique()))
    expiries = sorted(f.loc[f.expiry == f.trade_date, "trade_date"].unique())

    # daily contract returns (same contract, consecutive observations)
    g = f.groupby(["symbol", "expiry"], sort=False)
    f["r"] = f.settle / g.settle.shift(1) - 1
    ca = pd.read_parquet(CA_PATH)
    ca_set = set(zip(ca.symbol, ca.trade_date))
    is_ca = np.array([(s, d) in ca_set for s, d in zip(f.symbol, f.trade_date)])
    f["ca"] = is_ca
    med = f.loc[~f.ca & f.r.notna()].groupby("trade_date").r.median()
    f.loc[f.ca & f.r.notna(), "r"] = f.loc[f.ca & f.r.notna(), "trade_date"].map(med).values
    R = f.loc[f.r.notna(), ["trade_date", "symbol", "expiry", "r"]].sort_values(
        "trade_date").reset_index(drop=True)

    # per (date, symbol) snapshot: near / next contract, slope12, OI notional
    f["k"] = f.groupby(["trade_date", "symbol"]).expiry.rank(method="first")
    f1 = f[f.k == 1][["trade_date", "symbol", "expiry", "settle"]].rename(
        columns={"expiry": "E1", "settle": "F1"})
    f2 = f[f.k == 2][["trade_date", "symbol", "expiry", "settle", "volume_lots"]].rename(
        columns={"expiry": "E2", "settle": "F2", "volume_lots": "vol2"})
    f3 = f[f.k == 3][["trade_date", "symbol", "expiry", "settle"]].rename(
        columns={"expiry": "E3", "settle": "F3"})
    snap = f1.merge(f2, on=["trade_date", "symbol"], how="inner")
    snap = snap.merge(f3, on=["trade_date", "symbol"], how="left")
    snap["slope12"] = (snap.F2 / snap.F1 - 1) * 365.0 / (snap.E2 - snap.E1).dt.days
    oin = (f.oi_shares * f.settle).groupby([f.trade_date, f.symbol]).sum().rename("oin")
    snap = snap.merge(oin.reset_index(), on=["trade_date", "symbol"], how="left")
    snap = snap.set_index(["trade_date", "symbol"]).sort_index()

    px = f.set_index(["trade_date", "symbol", "expiry"]).settle.sort_index()

    u = pd.read_parquet(PANEL, columns=["trade_date", "symbol", "close"])
    u["trade_date"] = pd.to_datetime(u.trade_date)
    nifty = u[u.symbol == "NIFTY"].set_index("trade_date").close.sort_index()
    return f, R, snap, px, dates, expiries, nifty


class Ret:
    """Fast compounded contract returns over (x0, x1]."""
    def __init__(self, R):
        self.R = R
        self.d = R.trade_date.values

    def period(self, held, x0, x1):
        a = np.searchsorted(self.d, np.datetime64(x0), side="right")
        b = np.searchsorted(self.d, np.datetime64(x1), side="right")
        sl = self.R.iloc[a:b]
        m = sl.merge(held[["symbol", "expiry"]], on=["symbol", "expiry"], how="inner")
        out = (1 + m.r).groupby([m.symbol, m.expiry]).prod() - 1
        return out


def prev_trading_day(dates, d):
    k = np.searchsorted(dates, np.datetime64(d))
    return pd.Timestamp(dates[k - 1])


def next_trading_day(dates, d):
    k = np.searchsorted(dates, np.datetime64(d), side="right")
    return pd.Timestamp(dates[k]) if k < len(dates) else None


# ─────────────────────── schedules ───────────────────────
def monthly_schedule(dates, expiries):
    """signal = E-1, execute = E, hold to E_next. Returns list of (t, x0, x1)."""
    out = []
    for i in range(len(expiries) - 1):
        e, en = pd.Timestamp(expiries[i]), pd.Timestamp(expiries[i + 1])
        out.append((prev_trading_day(dates, e), e, en))
    return out


def weekly_schedule(dates):
    s = pd.Series(dates, index=pd.DatetimeIndex(dates))
    sig = list(s.groupby(s.index.to_period("W-FRI")).last())
    ex = [next_trading_day(dates, t) for t in sig]
    out = []
    for i in range(len(sig) - 1):
        if ex[i] is None or ex[i + 1] is None:
            continue
        out.append((pd.Timestamp(sig[i]), ex[i], ex[i + 1]))
    return out


# ─────────────────────── cross-sectional engine (A, B) ───────────────────────
def build_book(snap, px, t, x0, x1, contract, univ, monthly_next_expiry=None):
    """Valid universe at signal date t with the contract to hold over (x0, x1]."""
    try:
        s = snap.loc[t].copy()
    except KeyError:
        return None
    s = s[np.isfinite(s.slope12)]
    if contract == "monthly":
        s["hold"] = monthly_next_expiry          # contract expiring at x1
        s = s[s.E2 == monthly_next_expiry]
    else:                                         # weekly: nearest expiry >= x1
        s["hold"] = np.where(s.E1 >= x1, s.E1, s.E2)
        s["hold"] = pd.to_datetime(s["hold"])
        s = s[s.hold >= x1]
    keys = list(zip([x0] * len(s), s.index, s.hold))
    ok = [k in px.index for k in keys]
    s = s[ok]
    if univ == "LIQ100":
        s = s.sort_values("oin", ascending=False).head(100)
    return s if len(s) >= MIN_UNIV else None


def run_xs(D, sched, mode, q, univ, contract):
    f, R, snap, px, dates, expiries, nifty, RET = D
    prev_w = {}
    rows, contrib, ics = [], {}, []
    for t, x0, x1 in sched:
        s = build_book(snap, px, t, x0, x1, contract, univ,
                       monthly_next_expiry=x1 if contract == "monthly" else None)
        if s is None:
            continue
        n = max(1, int(np.floor(q * len(s))))
        srt = s.sort_values("slope12")
        cheap, rich = srt.head(n), srt.tail(n)
        w = {}
        if mode == "LS":
            for sym, r in cheap.iterrows(): w[(sym, r.hold)] = w.get((sym, r.hold), 0) + 1.0 / n
            for sym, r in rich.iterrows(): w[(sym, r.hold)] = w.get((sym, r.hold), 0) - 1.0 / n
        elif mode == "LSrev":
            for sym, r in rich.iterrows(): w[(sym, r.hold)] = w.get((sym, r.hold), 0) + 1.0 / n
            for sym, r in cheap.iterrows(): w[(sym, r.hold)] = w.get((sym, r.hold), 0) - 1.0 / n
        elif mode == "UvR":
            N = len(s)
            for sym, r in s.iterrows(): w[(sym, r.hold)] = w.get((sym, r.hold), 0) + 1.0 / N
            for sym, r in rich.iterrows(): w[(sym, r.hold)] = w.get((sym, r.hold), 0) - 1.0 / n
        held = pd.DataFrame([(k[0], k[1]) for k in w], columns=["symbol", "expiry"])
        pr = RET.period(held, x0, x1)
        # all names in the universe (for IC / leg diagnostics)
        allh = pd.DataFrame({"symbol": s.index, "expiry": s.hold.values})
        pr_all = RET.period(allh, x0, x1)
        ra = pd.Series({sym: pr_all.get((sym, e), 0.0) for sym, e in zip(s.index, s.hold)})
        ic = pd.Series(s.slope12.values, index=s.index).rank().corr(ra.rank())
        gross = 0.0
        for k, wk in w.items():
            rk = pr.get(k, 0.0)
            gross += wk * rk
            contrib[k[0]] = contrib.get(k[0], 0.0) + wk * rk
        keys = set(w) | set(prev_w)
        turn = sum(abs(w.get(k, 0.0) - prev_w.get(k, 0.0)) for k in keys)
        cost = FUT_COST * turn
        carry_spread = (rich.slope12.mean() - cheap.slope12.mean()) * (x1 - x0).days / 365.0
        rows.append(dict(t=t, start=x0, end=x1, gross=gross, cost=cost, net=gross - cost,
                         n_univ=len(s), n_leg=n, ic=ic,
                         r_cheap=ra[cheap.index].mean(), r_rich=ra[rich.index].mean(),
                         r_univ=ra.mean(), carry_spread=carry_spread,
                         n_trades=sum(1 for k in w if abs(w[k] - prev_w.get(k, 0.0)) > 1e-12),
                         nifty=nifty.asof(x1) / nifty.asof(x0) - 1))
        prev_w = w
    return pd.DataFrame(rows), contrib


# ─────────────────────── cash-and-carry engine (C) ───────────────────────
def run_carry(D, sched, variant, N, thr=None, univ="LIQ100"):
    f, R, snap, px, dates, expiries, nifty, RET = D
    rows, held_prev, contrib = [], set(), {}
    for t, x0, x1 in sched:                     # x0 = E, x1 = E_next
        s = build_book(snap, px, t, x0, x1, "monthly", univ, monthly_next_expiry=x1)
        rf = repo_rate(x0) * (x1 - x0).days / 365.0
        if s is None:
            rows.append(dict(t=t, start=x0, end=x1, net=rf, rf=rf, n_pos=0, gross_carry=np.nan,
                             n_trades=0, cost=0.0))
            continue
        # locked carry at execution: F_next(E) / S(E) - 1, S(E) = final settlement of expiring
        lock = {}
        for sym in s.index:
            try:
                fe = px.loc[(x0, sym, x1)]
                se = px.loc[(x0, sym, x0)]       # expiring contract settle on E = spot close
            except KeyError:
                continue
            lock[sym] = fe / se - 1
        s = s[s.index.isin(lock.keys())]
        srt = s.sort_values("slope12", ascending=False)
        if variant in ("C2", "C4"):
            rank = {sym: i for i, sym in enumerate(srt.index)}
            if variant == "C2":      # keep while rank < 2N
                keep = [sym for sym in held_prev if sym in rank and rank[sym] < 2 * N]
            else:                    # C4 low churn: keep while carry >= universe median
                med = srt.slope12.median()
                keep = [sym for sym in held_prev if sym in rank and srt.loc[sym, "slope12"] >= med]
            new = [sym for sym in srt.index if sym not in keep][: max(0, N - len(keep))]
            hold = set(keep) | set(new)
        elif variant == "C3":
            hold = set(srt[srt.slope12 >= thr].index[:N])
        else:  # C1
            hold = set(srt.index[:N])
        if variant in ("C2", "C4"):
            cont = hold & held_prev
            cost = (len(cont) * 2 * FUT_COST + len(hold - held_prev) * (CASH_COST + FUT_COST)
                    + len(held_prev - hold) * (CASH_COST + FUT_COST)) / N
            n_tr = len(hold - held_prev)
        else:
            cost = len(hold) * 2 * (CASH_COST + FUT_COST) / N
            n_tr = len(hold)
        carry = np.mean([lock[sym] for sym in hold]) if hold else 0.0
        for sym in hold:
            contrib[sym] = contrib.get(sym, 0.0) + lock[sym] / N
        net = (len(hold) / N) * carry + (1 - len(hold) / N) * rf - cost
        rows.append(dict(t=t, start=x0, end=x1, net=net, rf=rf, n_pos=len(hold),
                         gross_carry=carry, n_trades=n_tr, cost=cost,
                         ann_carry_sel=srt.loc[list(hold), "slope12"].mean() if hold else np.nan,
                         ann_carry_med=s.slope12.median()))
        held_prev = hold
    df = pd.DataFrame(rows)
    if variant in ("C2", "C4") and len(df):  # final unwind of the last book
        df.loc[df.index[-1], "net"] -= len(held_prev) * (CASH_COST + FUT_COST) / N
    return df, contrib


# ─────────────────────── stats ───────────────────────
def stats(r, ppy):
    r = r.dropna()
    if len(r) < 2:
        return dict(n=len(r), cagr=np.nan, vol=np.nan, sharpe=np.nan, maxdd=np.nan, tot=np.nan)
    eq = np.concatenate([[1.0], (1 + r.values).cumprod()])
    yrs = len(r) / ppy
    cagr = eq[-1] ** (1 / yrs) - 1
    dd = (eq / np.maximum.accumulate(eq) - 1).min()
    sd = r.std()
    return dict(n=len(r), cagr=cagr * 100, vol=sd * np.sqrt(ppy) * 100,
                sharpe=(r.mean() / sd * np.sqrt(ppy)) if sd > 0 else np.nan,
                maxdd=dd * 100, tot=(eq[-1] - 1) * 100)


def split(df):
    return df[df.end <= IS_END], df[df.end >= OOS_START]


def evaluate(name, fam, params, df, ppy, kind):
    out = dict(config=name, family=fam, **params)
    for lab, part in zip(("IS", "OOS"), split(df)):
        if kind == "LS":
            st = stats(part.net, ppy)
            out.update({f"{lab}_n": st["n"], f"{lab}_trades": int(part.n_trades.sum()),
                        f"{lab}_cagr": st["cagr"], f"{lab}_sharpe": st["sharpe"],
                        f"{lab}_maxdd": st["maxdd"], f"{lab}_vol": st["vol"],
                        f"{lab}_bench_cagr": 0.0,
                        f"{lab}_nifty_cagr": stats(part.nifty, ppy)["cagr"],
                        f"{lab}_ic": part.ic.mean(),
                        f"{lab}_ic_t": part.ic.mean() / part.ic.std() * np.sqrt(len(part))
                        if len(part) > 2 else np.nan,
                        f"{lab}_gross_cagr": stats(part.gross, ppy)["cagr"]})
            out[f"{lab}_pass"] = bool(st["cagr"] > 0 and (st["sharpe"] or 0) > 0.5 and
                                      (st["n"] >= 24 or part.n_trades.sum() >= 30))
        else:   # carry: benchmark cash
            st = stats(part.net, ppy)
            cash = stats(part.rf, ppy)
            ex = stats(part.net - part.rf, ppy)
            out.update({f"{lab}_n": st["n"], f"{lab}_trades": int(part.n_trades.sum()),
                        f"{lab}_cagr": st["cagr"], f"{lab}_sharpe": ex["sharpe"],
                        f"{lab}_maxdd": st["maxdd"], f"{lab}_ex_maxdd": ex["maxdd"],
                        f"{lab}_vol": ex["vol"], f"{lab}_bench_cagr": cash["cagr"],
                        f"{lab}_excess_cagr": ex["cagr"],
                        f"{lab}_avg_pos": part.n_pos.mean()})
            out[f"{lab}_pass"] = bool(st["cagr"] > cash["cagr"] and (ex["sharpe"] or 0) > 0.5 and
                                      (st["n"] >= 24 or part.n_trades.sum() >= 30))
    return out


def main():
    t0 = time.time()
    f, R, snap, px, dates, expiries, nifty = load_data()
    RET = Ret(R)
    D = (f, R, snap, px, dates, expiries, nifty, RET)
    print(f"loaded {len(f):,} stock-futures rows, {len(expiries)} monthly expiries, "
          f"{f.ca.sum()} CA-neutralised contract-days  [{time.time()-t0:.0f}s]")

    msched = monthly_schedule(dates, expiries)
    wsched = weekly_schedule(dates)
    print(f"monthly cycles {len(msched)}, weekly periods {len(wsched)}")

    # ── sanity: carry(E-1) from futures vs true basis vs published spot (2024+) ──
    chk = []
    for t, x0, x1 in msched:
        if t < OOS_START:
            continue
        s = snap.loc[t]
        sub = f[(f.trade_date == t)].groupby("symbol").underlying_price.first()
        tb = (s.F2 / sub.reindex(s.index) - 1) * 365.0 / (s.E2 - t).dt.days
        chk.append(pd.DataFrame({"slope": s.slope12, "true": tb}).dropna())
    chk = pd.concat(chk)
    print(f"sanity 2024+: corr(carry from F2/F1 at E-1, F2/published-spot basis) = "
          f"{chk.corr().iloc[0,1]:.4f}, median abs diff {((chk.slope-chk.true).abs().median()*100):.3f} ann-pct-pts")

    results, store = [], {}

    # ── Family A: monthly expiry-cycle cross-sectional ──
    for mode in ("LS", "LSrev", "UvR"):
        for univ in ("ALL", "LIQ100"):
            for q in (0.1, 0.2, 0.3):
                name = f"A_{mode}_{univ}_q{q}"
                df, contrib = run_xs(D, msched, mode, q, univ, "monthly")
                store[name] = (df, contrib, 12, "LS")
                results.append(evaluate(name, "A", dict(mode=mode, univ=univ, q=q, N=np.nan,
                                                        thr=np.nan), df, 12, "LS"))
                print(f"  {name:22s} IS {results[-1]['IS_cagr']:6.2f}% shp {results[-1]['IS_sharpe']:5.2f} | "
                      f"OOS {results[-1]['OOS_cagr']:6.2f}% shp {results[-1]['OOS_sharpe']:5.2f}  "
                      f"[{time.time()-t0:.0f}s]", flush=True)

    # ── Family B: weekly calendar-slope cross-sectional ──
    for mode in ("LS", "LSrev"):
        for univ in ("ALL", "LIQ100"):
            for q in (0.1, 0.2):
                name = f"B_{mode}_{univ}_q{q}"
                df, contrib = run_xs(D, wsched, mode, q, univ, "weekly")
                store[name] = (df, contrib, 52, "LS")
                results.append(evaluate(name, "B", dict(mode=mode, univ=univ, q=q, N=np.nan,
                                                        thr=np.nan), df, 52, "LS"))
                print(f"  {name:22s} IS {results[-1]['IS_cagr']:6.2f}% shp {results[-1]['IS_sharpe']:5.2f} | "
                      f"OOS {results[-1]['OOS_cagr']:6.2f}% shp {results[-1]['OOS_sharpe']:5.2f}  "
                      f"[{time.time()-t0:.0f}s]", flush=True)

    # ── Family C: cash-and-carry ──
    for variant, N, thr in (("C1", 10, None), ("C1", 20, None), ("C2", 10, None),
                            ("C2", 20, None), ("C3", 20, 0.12), ("C3", 20, 0.15),
                            ("C4", 10, None), ("C4", 20, None)):
        name = f"{variant}_N{N}" + (f"_thr{int(thr*100)}" if thr else "")
        df, contrib = run_carry(D, msched, variant, N, thr)
        store[name] = (df, contrib, 12, "CARRY")
        results.append(evaluate(name, "C", dict(mode=variant, univ="LIQ100", q=np.nan, N=N,
                                                thr=thr if thr else np.nan), df, 12, "CARRY"))
        r = results[-1]
        print(f"  {name:22s} IS {r['IS_cagr']:6.2f}% vs cash {r['IS_bench_cagr']:5.2f}% exShp {r['IS_sharpe']:5.2f} | "
              f"OOS {r['OOS_cagr']:6.2f}% vs cash {r['OOS_bench_cagr']:5.2f}% exShp {r['OOS_sharpe']:5.2f}", flush=True)

    res = pd.DataFrame(results)
    res.to_csv(os.path.join(HERE, "grid_results.csv"), index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
    cols = ["config", "IS_n", "IS_trades", "IS_cagr", "IS_sharpe", "IS_maxdd", "IS_bench_cagr",
            "IS_pass", "OOS_n", "OOS_trades", "OOS_cagr", "OOS_sharpe", "OOS_maxdd",
            "OOS_bench_cagr", "OOS_pass"]
    print("\n=== GRID (selection uses IS columns only) ===")
    print(res[cols].round(2).to_string(index=False))

    # ── IS-only selection ──
    elig = res[res.IS_pass]
    pick_from = elig if len(elig) else res
    chosen = pick_from.sort_values("IS_sharpe", ascending=False).iloc[0]
    print(f"\nIS-eligible configs: {len(elig)} of {len(res)}. CHOSEN (max IS Sharpe"
          f"{'' if len(elig) else ', none eligible'}): {chosen.config}")
    print(chosen[cols].to_string())

    # ── plateau: neighbours of the chosen config ──
    def neighbours(row):
        same = res[(res.family == row.family) & (res["mode"] == row["mode"])]
        out = []
        if row.family in ("A", "B"):
            qs = sorted(same.q.unique())
            i = qs.index(row.q)
            for j in (i - 1, i + 1):
                if 0 <= j < len(qs):
                    out += list(same[(same.univ == row.univ) & (same.q == qs[j])].config)
            out += list(same[(same.univ != row.univ) & (same.q == row.q)].config)
        else:
            out += list(res[(res.family == "C") & (res.config != row.config) &
                            (res["mode"] == row["mode"])].config)
        return out
    nb = neighbours(chosen)
    print("\nneighbours:", nb)
    print(res[res.config.isin(nb)][cols].round(2).to_string(index=False))

    # ── chosen config deep-dive ──
    df, contrib, ppy, kind = store[chosen.config]
    df.to_csv(os.path.join(HERE, f"periods_{chosen.config}.csv"), index=False)
    print("\n=== chosen config diagnostics ===")
    for lab, part in zip(("IS", "OOS"), split(df)):
        r = part.net
        lr = np.log1p(r)
        top2 = lr.nlargest(2).sum() / lr.sum() if lr.sum() != 0 else np.nan
        ex2 = r.drop(r.nlargest(2).index)
        print(f"{lab}: periods {len(r)}, total {stats(r, ppy)['tot']:.2f}%, top-2 periods share of "
              f"log-return {top2:.2f}, ex-top-2 CAGR {stats(ex2, ppy)['cagr']:.2f}% "
              f"Sharpe {stats(ex2, ppy)['sharpe']:.2f}")
        if kind == "LS":
            print(f"   mean IC {part.ic.mean():.3f} (t {part.ic.mean()/part.ic.std()*np.sqrt(len(part)):.2f}); "
                  f"cheap-leg {part.r_cheap.mean()*100:.3f}%/per, rich-leg {part.r_rich.mean()*100:.3f}%/per, "
                  f"universe {part.r_univ.mean()*100:.3f}%/per, ex-ante carry spread "
                  f"{part.carry_spread.mean()*100:.3f}%/per, cost {part.cost.mean()*100:.3f}%/per")
        else:
            print(f"   avg selected ann carry {part.ann_carry_sel.mean()*100:.2f}%, median-stock ann carry "
                  f"{part.ann_carry_med.mean()*100:.2f}%, avg rf/period {part.rf.mean()*100:.3f}%, "
                  f"avg cost/period {part.cost.mean()*100:.3f}%")
        yr = part.groupby(part.end.dt.year).net.apply(lambda x: (1 + x).prod() - 1) * 100
        print("   by year %:", yr.round(2).to_dict())
    c = pd.Series(contrib).sort_values()
    tot = c.sum()
    print(f"stock contributions (sum of w*R over all periods): total {tot*100:.2f}%, "
          f"top-5 {c.tail(5).sum()*100:.2f}% {list(c.tail(5).index)}, bottom-5 {c.head(5).sum()*100:.2f}%")
    print(f"\nruntime {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
