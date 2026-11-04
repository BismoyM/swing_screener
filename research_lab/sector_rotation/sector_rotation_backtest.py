"""
sector_rotation.py -- monthly SECTOR-momentum rotation on NSE F&O stocks.

Strategy (one config = lookback L months, top K sectors, regime on/off):
  * Universe at a month-end d = every stock in the gamma_lab F&O panel on d
    (includes names that later left F&O). Sector = config.SECTOR_MAP (first
    sector a symbol is listed under); old tickers that SECTOR_MAP no longer
    lists inherit their successor's sector (ALIASES); pure renames are chained
    into one continuous series (RENAMES).
  * Sector index = equal-weight average of member monthly returns (month-end to
    month-end); a sector-month counts only if >= MIN_MEMBERS members.
  * Signal at month-end close d: trailing L-month compounded return of each
    sector index (skip = 0). Sectors need >= MIN_MEMBERS investable members.
  * Regime (optional): if NIFTY close(d) < its 200-day SMA(d) -> hold cash.
  * Trade at the NEXT trading day's CLOSE (d+1): each of the top K sectors gets
    1/K, split equally across its members. Hold to the next rebalance close.
  * Cost 0.20% per side on actual traded weight (drift-aware turnover).
  * Prices: unadjusted panel -> pre-2024 gross errors replaced by the
    near-month futures print (sr_data_quality.py) -> corporate actions
    back-adjusted from NSE's own option-contract adjustments (sr_corp_actions.py).

Validation protocol: IS = holding months 2022-01..2023-12 (first month where a
12-month lookback and NIFTY's 200-day SMA both exist), OOS = 2024-01..2026-09.
Config chosen on IS only (max IS Sharpe among configs beating NIFTY in IS).

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 research_lab/sector_rotation/sector_rotation_backtest.py
"""
import os
import sys
import itertools
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SS = os.path.abspath(os.path.join(HERE, "..", ".."))
for _p in (os.path.join(SS, "momentum_lab"), SS, HERE):     # HERE ends up first
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

import config                                   # noqa: E402  SECTOR_MAP (read-only)
import momentum_backtest as mb                  # noqa: E402  live strategy, for correlation
from sr_data_quality import near_futures_close, clean_close          # noqa: E402
from sr_corp_actions import load_panel, load_events, adjusted_close  # noqa: E402

COST = 0.0020                       # cash delivery, per side (STT + charges + slippage)
MIN_MEMBERS = 3
IS_START = pd.Timestamp("2022-01-01")
OOS_START = pd.Timestamp("2024-01-01")
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYFPI"}

# pure renames, verified contiguous in the panel with continuous raw prices
# (chronological so LTI -> LTIM -> LTM chains)
RENAMES = [("CADILAHC", "ZYDUSLIFE"), ("MOTHERSUMI", "MOTHERSON"), ("LTI", "LTIM"),
           ("SRTRANSFIN", "SHRIRAMFIN"), ("PVR", "PVRINOX"), ("L&TFH", "LTF"),
           ("MCDOWELL-N", "UNITDSPR"), ("GMRINFRA", "GMRAIRPORT"), ("ZOMATO", "ETERNAL"),
           ("TATAMOTORS", "TMPV"), ("LTIM", "LTM")]
# old tickers absent from SECTOR_MAP -> sector of their successor / business
ALIASES = {"AMARAJABAT": "Auto-Ancillary", "CADILAHC": "Pharma", "DELTACORP": "Hospitality",
           "GMRINFRA": "Logistics", "GSPL": "Oil-Gas", "GUJGASLTD": "Oil-Gas", "HDFC": "NBFC",
           "IBULHSGFIN": "NBFC", "IDFC": "NBFC", "L&TFH": "NBFC", "LTI": "IT", "LTIM": "IT",
           "MCDOWELL-N": "Liquor", "MINDTREE": "IT", "MOTHERSUMI": "Auto-Ancillary",
           "PEL": "NBFC", "PVR": "Hospitality", "SRTRANSFIN": "NBFC", "ZOMATO": "New-Age"}
# robustness only: collapse the config's 41 (partly thematic) sectors into 13 broad ones
BROAD = {"IT": "Tech", "Semiconductor": "Tech",
         "Banking": "Financials", "NBFC": "Financials", "Insurance": "Financials",
         "Exchange-Fintech": "Financials",
         "Pharma": "Healthcare", "Hospital": "Healthcare", "Diagnostics": "Healthcare",
         "Biotech": "Healthcare",
         "FMCG": "Staples", "Liquor": "Staples",
         "Retail": "Discretionary", "Consumer-Durables": "Discretionary", "Paints": "Discretionary",
         "Hospitality": "Discretionary", "Media": "Discretionary", "New-Age": "Discretionary",
         "Textiles": "Discretionary", "Textile": "Discretionary",
         "Auto": "Auto", "Auto-Ancillary": "Auto", "EV": "Auto",
         "Capital-Goods": "Industrials", "Defence": "Industrials", "Railways": "Industrials",
         "Cables-Wires": "Industrials", "Logistics": "Industrials", "Aviation": "Industrials",
         "Diversified": "Industrials",
         "Chemicals": "Materials", "Metals": "Materials", "Infra-Cement": "Materials",
         "Oil-Gas": "Energy", "Power-Renewables": "Utilities",
         "Telecom": "Telecom", "Telecom-Infra": "Telecom",
         "Realty": "RealEstate", "REITs": "RealEstate"}


# ----------------------------------------------------------------------------- data
def build_prices(credit_dividends=True):
    u = load_panel()
    raw = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    clean, repaired = clean_close(raw, near_futures_close(), verbose=False)
    ev = load_events().copy()
    hint = {}
    for old, new in RENAMES:
        if old in clean.columns and new in clean.columns:
            assert clean[old].last_valid_index() < clean[new].first_valid_index(), (old, new)
            clean[new] = clean[new].combine_first(clean[old])
            clean = clean.drop(columns=old)
            ev.loc[ev["symbol"] == old, "symbol"] = new
            hint[new] = hint.get(old, old)          # oldest ticker in the chain decides sector
    adj, applied = adjusted_close(clean, ev, credit_dividends=credit_dividends)
    stocks = adj.drop(columns=[c for c in adj.columns if c in INDICES])
    return dict(stocks=stocks, nifty=raw["NIFTY"].copy(), applied=applied,
                repaired=repaired, hint=hint, raw=raw)


def assign_sectors(symbols, hint, broad=False):
    first = {}
    for sec, lst in config.SECTOR_MAP.items():
        for s in lst:
            first.setdefault(s, sec)
    out = {}
    for s in symbols:
        k = hint.get(s, s)
        sec = first.get(k) or ALIASES.get(k) or first.get(s) or ALIASES.get(s)
        out[s] = BROAD.get(sec) if (broad and sec) else sec
    return out


# ------------------------------------------------------------------ precomputation
class Panel:
    """Everything that does not depend on the strategy parameters."""

    def __init__(self, stocks, nifty, sectors, min_members=MIN_MEMBERS):
        self.px, self.nifty = stocks, nifty.reindex(stocks.index)
        days = stocks.index
        s = pd.Series(days, index=days)
        me = [d for d in s.groupby(days.to_period("M")).last() if d < days[-1]]
        self.grid = [days[0]] + me                   # days[0] = pseudo Dec-2020 month-end
        self.exe = [days[days.get_loc(d) + 1] for d in self.grid]
        self.end = self.exe[1:] + [days[-1]]         # holding period i: exe[i] -> end[i]
        self.min_members = min_members
        self.sectors = sectors
        self.sec_names = sorted({v for v in sectors.values() if v})
        self.members = {k: [s for s, v in sectors.items() if v == k and s in stocks.columns]
                        for k in self.sec_names}
        n = len(self.grid)
        P = stocks
        # ---- signal: month-end -> month-end stock returns (last print if it left F&O)
        sig = np.full((n, P.shape[1]), np.nan)
        for j in range(1, n):
            a, b = self.grid[j - 1], self.grid[j]
            w = P.loc[(P.index > a) & (P.index <= b)]
            if len(w):
                sig[j] = w.ffill().iloc[-1].values / P.loc[a].values - 1
        self.sig = pd.DataFrame(sig, columns=P.columns)
        # sector index monthly returns + member counts
        self.sec_ret = pd.DataFrame({k: self.sig[m].mean(axis=1) for k, m in self.members.items()})
        self.sec_n = pd.DataFrame({k: self.sig[m].notna().sum(axis=1) for k, m in self.members.items()})
        self.sec_ret = self.sec_ret.where(self.sec_n >= min_members)
        # ---- holding-period returns and daily relative paths
        self.hold = np.full((n, P.shape[1]), np.nan)
        self.paths = []
        for i in range(n):
            a, b = self.exe[i], self.end[i]
            base = P.loc[a].values
            w = P.loc[(P.index > a) & (P.index <= b)].ffill()
            rel = w.values / base
            self.paths.append((w.index, rel))
            if len(w):
                self.hold[i] = rel[-1] - 1
        self.hold = pd.DataFrame(self.hold, columns=P.columns)
        self.live_d = P.loc[self.grid].notna().values          # priced at decision close
        self.live_e = P.loc[self.exe].notna().values           # priced at execution close
        self.cols = np.asarray(P.columns)
        self.col_ix = {c: k for k, c in enumerate(self.cols)}
        ma = nifty.rolling(200).mean()
        self.risk_on = [(nifty.loc[d] > ma.loc[d]) if np.isfinite(ma.loc[d]) else np.nan
                        for d in self.grid]
        self.nifty_ret = [nifty.loc[self.end[i]] / nifty.loc[self.exe[i]] - 1 for i in range(n)]
        self.first_i = next(i for i in range(n) if self.exe[i] >= IS_START)

    def momentum(self, i, L, skip=0):
        js = range(i - L - skip + 1, i - skip + 1)
        if js.start < 1:
            return pd.Series(dtype=float)
        block = self.sec_ret.iloc[list(js)]
        ok = block.notna().all()
        return ((1 + block).prod() - 1)[ok]

    def investable(self, i, sec):
        return [s for s in self.members[sec]
                if self.live_d[i, self.col_ix[s]] and self.live_e[i, self.col_ix[s]]]


# --------------------------------------------------------------------- backtest
def run(pn, L=6, K=3, regime=True, skip=0, weighting="sector_ew", pick="top",
        universe_baseline=False):
    rows, eq_days, eq_vals = [], [], []
    w_prev = pd.Series(dtype=float)
    r_prev = pd.Series(dtype=float)
    R_prev = 0.0
    V = 1.0
    contrib = []
    for i in range(pn.first_i, len(pn.grid)):
        on = True if not regime else bool(pn.risk_on[i])
        target = pd.Series(dtype=float)
        chosen = []
        if on:
            if universe_baseline:      # equal-weight every eligible sector / every stock
                mom = pn.momentum(i, 1)
                elig = [k for k in mom.index if len(pn.investable(i, k)) >= pn.min_members]
                chosen = elig
            else:
                mom = pn.momentum(i, L, skip)
                elig = mom[[k for k in mom.index if len(pn.investable(i, k)) >= pn.min_members]]
                elig = elig.sort_values(ascending=(pick == "bottom"))
                chosen = list(elig.index[:K])
            if chosen:
                if weighting == "sector_ew":
                    parts = []
                    for k in chosen:
                        m = pn.investable(i, k)
                        parts.append(pd.Series(1.0 / len(chosen) / len(m), index=m))
                    target = pd.concat(parts).groupby(level=0).sum()
                else:                                   # stock_ew
                    m = sorted({s for k in chosen for s in pn.investable(i, k)})
                    target = pd.Series(1.0 / len(m), index=m)
        # drifted weights of the book we carry into this rebalance
        if len(w_prev):
            w_drift = w_prev * (1 + r_prev.reindex(w_prev.index).fillna(0.0)) / (1 + R_prev)
        else:
            w_drift = pd.Series(dtype=float)
        allk = target.index.union(w_drift.index)
        dw = target.reindex(allk).fillna(0.0) - w_drift.reindex(allk).fillna(0.0)
        turnover = float(dw.abs().sum())
        cost = turnover * COST
        entries = int(((target.reindex(allk).fillna(0) > 0) & (w_drift.reindex(allk).fillna(0) <= 0)).sum())
        r_i = pn.hold.iloc[i]
        r_t = r_i.reindex(target.index).fillna(0.0)
        gross = float((target * r_t).sum())
        net = (1 - cost) * (1 + gross) - 1
        # daily equity path inside the period
        idx, rel = pn.paths[i]
        if len(target):
            cix = [pn.col_ix[s] for s in target.index]
            path = (1 - target.sum()) + rel[:, cix] @ target.values
        else:
            path = np.ones(len(idx))
        path = np.where(np.isfinite(path), path, np.nan)
        eq_days.extend(idx)
        eq_vals.extend(V * (1 - cost) * pd.Series(path).ffill().fillna(1.0).values)
        if len(target):
            for k in chosen:
                m = pn.investable(i, k) if weighting == "sector_ew" else [s for s in pn.investable(i, k)]
                contrib.append((pn.exe[i], k, float((target.reindex(m).fillna(0) * r_t.reindex(m).fillna(0)).sum())))
        V *= (1 + net)
        rows.append(dict(exec=pn.exe[i], end=pn.end[i], decision=pn.grid[i], risk_on=on,
                         sectors="|".join(chosen) if on else "CASH", n_stocks=len(target),
                         turnover=turnover, cost=cost, entries=entries, gross=gross, net=net,
                         nifty=pn.nifty_ret[i]))
        w_prev, r_prev, R_prev = target, r_t, gross
    res = pd.DataFrame(rows).set_index("exec")
    eq = pd.Series(eq_vals, index=pd.DatetimeIndex(eq_days))
    con = pd.DataFrame(contrib, columns=["exec", "sector", "contrib"])
    return res, eq, con


# ------------------------------------------------------------------------ stats
def window_stats(res, eq, nifty, a, b):
    r = res[(res.index >= a) & (res.index < b)]
    if r.empty:
        return {}
    t0, t1 = r.index[0], r["end"].iloc[-1]
    yrs = (t1 - t0).days / 365.25
    # daily equity rebased to 1 at the window's first execution close
    v0 = _equity_at(eq, res, t0)
    ed = pd.concat([pd.Series([v0], index=[t0]), eq[(eq.index > t0) & (eq.index <= t1)]]) / v0
    nd = nifty.loc[t0:t1] / nifty.loc[t0]
    cagr = (1 + r["net"]).prod() ** (1 / yrs) - 1
    ncagr = (1 + r["nifty"]).prod() ** (1 / yrs) - 1
    sd = r["net"].std()
    beta = np.cov(r["net"], r["nifty"])[0, 1] / np.var(r["nifty"], ddof=1)
    return dict(periods=len(r), cagr=cagr, nifty_cagr=ncagr, excess=cagr - ncagr,
                sharpe=r["net"].mean() / sd * np.sqrt(12) if sd > 0 else 0.0,
                nifty_sharpe=r["nifty"].mean() / r["nifty"].std() * np.sqrt(12),
                vol=sd * np.sqrt(12), maxdd=(ed / ed.cummax() - 1).min(),
                nifty_maxdd=(nd / nd.cummax() - 1).min(), beta=beta,
                hit_vs_nifty=(r["net"] > r["nifty"]).mean(), months_invested=int(r["risk_on"].sum()),
                avg_stocks=r.loc[r["risk_on"], "n_stocks"].mean(), entries=int(r["entries"].sum()),
                cost_per_yr=r["cost"].sum() / yrs, turnover_per_reb=r["turnover"].mean())


def _equity_at(eq, res, t0):
    """Equity value at the close of t0 (start of a window)."""
    before = eq.loc[:t0]
    if len(before) and before.index[-1] == t0:
        return float(before.iloc[-1])
    # t0 is the very first execution date -> equity 1 before any cost
    return float(before.iloc[-1]) if len(before) else 1.0


def summarize(name, res, eq, nifty):
    out = dict(config=name)
    for tag, (a, b) in {"IS": (IS_START, OOS_START), "OOS": (OOS_START, pd.Timestamp("2100-01-01"))}.items():
        st = window_stats(res, eq, nifty, a, b)
        for k, v in st.items():
            out[f"{tag}_{k}"] = v
    out["pass_both"] = (out["IS_cagr"] > out["IS_nifty_cagr"]) and (out["OOS_cagr"] > out["OOS_nifty_cagr"])
    return out


def fmt_row(o):
    return (f"{o['config']:<34} IS {o['IS_cagr']:7.1%} vs {o['IS_nifty_cagr']:6.1%} Shp {o['IS_sharpe']:5.2f} "
            f"DD {o['IS_maxdd']:6.1%} | OOS {o['OOS_cagr']:7.1%} vs {o['OOS_nifty_cagr']:6.1%} "
            f"Shp {o['OOS_sharpe']:5.2f} DD {o['OOS_maxdd']:6.1%} | {'PASS' if o['pass_both'] else 'fail'}")


# ------------------------------------------------------------------------- main
GRID_L = (3, 6, 9, 12)
GRID_K = (2, 3, 4)
GRID_REG = (True, False)


def cfg_name(L, K, reg, extra=""):
    return f"L{L:02d}_K{K}_{'reg' if reg else 'noreg'}{extra}"


def neighbours(L, K, reg):
    out = []
    li = GRID_L.index(L)
    for dl in (-1, 1):
        if 0 <= li + dl < len(GRID_L):
            out.append((GRID_L[li + dl], K, reg))
    ki = GRID_K.index(K)
    for dk in (-1, 1):
        if 0 <= ki + dk < len(GRID_K):
            out.append((L, GRID_K[ki + dk], reg))
    out.append((L, K, not reg))
    return out


def monthly(res):
    s = res["net"].copy()
    s.index = pd.DatetimeIndex(s.index).to_period("M")
    return s


def main():
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 40)
    pd.set_option("display.max_rows", 200)
    D = build_prices(credit_dividends=True)
    stocks, nifty = D["stocks"], D["nifty"]
    sectors = assign_sectors(stocks.columns, D["hint"])
    unmapped = [s for s, v in sectors.items() if v is None]
    print(f"prices: {stocks.shape[1]} stocks (after chaining {len(RENAMES)} renames), "
          f"{stocks.index.min().date()} -> {stocks.index.max().date()}; "
          f"{len(D['repaired'])} pre-2024 closes repaired from futures; "
          f"{len(D['applied'])} corporate-action factors applied {D['applied']['kind'].value_counts().to_dict()}")
    print(f"unmapped stocks (excluded): {unmapped}")
    pn = Panel(stocks, nifty, sectors)
    elig = pn.sec_n.iloc[1:].ge(MIN_MEMBERS).sum(axis=1)
    print(f"sectors defined: {len(pn.sec_names)}; sectors with >= {MIN_MEMBERS} members per month: "
          f"min {elig.min()}, median {elig.median():.0f}, max {elig.max()}")
    print(f"evaluation: first holding month {pn.exe[pn.first_i].date()}, "
          f"last period {pn.exe[-1].date()} -> {pn.end[-1].date()}\n")

    # ---------------- pre-registered grid (24 configs)
    results, store = [], {}
    for L, K, reg in itertools.product(GRID_L, GRID_K, GRID_REG):
        res, eq, con = run(pn, L, K, reg)
        o = summarize(cfg_name(L, K, reg), res, eq, nifty)
        o.update(L=L, K=K, regime=reg)
        results.append(o)
        store[(L, K, reg)] = (res, eq, con)
        print(fmt_row(o), flush=True)
    grid = pd.DataFrame(results)
    grid.to_csv(os.path.join(HERE, "grid.csv"), index=False)
    n_configs = len(grid)

    # ---------------- selection on IS ONLY
    cand = grid[grid["IS_cagr"] > grid["IS_nifty_cagr"]]
    if cand.empty:
        cand = grid
        print("\nno config beats NIFTY in IS -> choosing max IS Sharpe anyway")
    best = cand.sort_values("IS_sharpe", ascending=False).iloc[0]
    bL, bK, bR = int(best["L"]), int(best["K"]), bool(best["regime"])
    print(f"\nIS-selected config (max IS Sharpe among IS-beaters): {best['config']}")
    print("IS ranking (top 8 by IS Sharpe):")
    print(grid.sort_values("IS_sharpe", ascending=False)[
        ["config", "IS_cagr", "IS_nifty_cagr", "IS_sharpe", "IS_maxdd", "OOS_cagr", "OOS_nifty_cagr",
         "OOS_sharpe", "OOS_maxdd", "pass_both"]].head(8).to_string(index=False))

    # ---------------- plateau
    print("\nneighbours of the chosen config:")
    nb_pass = 0
    for nb in neighbours(bL, bK, bR):
        o = grid[(grid.L == nb[0]) & (grid.K == nb[1]) & (grid.regime == nb[2])].iloc[0]
        nb_pass += bool(o["pass_both"])
        print("  " + fmt_row(o))
    n_nb = len(neighbours(bL, bK, bR))
    print(f"neighbours passing both windows: {nb_pass}/{n_nb}; whole grid passing: "
          f"{int(grid['pass_both'].sum())}/{len(grid)}")

    res, eq, con = store[(bL, bK, bR)]
    res.to_csv(os.path.join(HERE, "chosen_periods.csv"))

    # ---------------- detailed stats of the chosen config
    print("\nchosen config, full stats:")
    o = grid[grid.config == best["config"]].iloc[0]
    for tag in ("IS", "OOS"):
        print(f"  {tag}: periods {o[tag + '_periods']}, CAGR {o[tag + '_cagr']:.1%} vs NIFTY "
              f"{o[tag + '_nifty_cagr']:.1%} (excess {o[tag + '_excess']:+.1%}), Sharpe {o[tag + '_sharpe']:.2f} "
              f"(NIFTY {o[tag + '_nifty_sharpe']:.2f}), vol {o[tag + '_vol']:.1%}, maxDD(daily) "
              f"{o[tag + '_maxdd']:.1%} (NIFTY {o[tag + '_nifty_maxdd']:.1%}), beta {o[tag + '_beta']:.2f}, "
              f"beat NIFTY {o[tag + '_hit_vs_nifty']:.0%} of months, invested {o[tag + '_months_invested']} months, "
              f"avg {o[tag + '_avg_stocks']:.0f} stocks, {o[tag + '_entries']} position entries, "
              f"turnover/rebalance {o[tag + '_turnover_per_reb']:.0%}, cost drag {o[tag + '_cost_per_yr']:.2%}/yr")
    print("\nsector picks by holding month (chosen config):")
    print(res[["sectors", "n_stocks", "net", "nifty"]].assign(
        net=lambda x: x.net.round(4), nifty=lambda x: x.nifty.round(4)).to_string())

    # ---------------- concentration
    print("\nconcentration checks (chosen config):")
    for tag, (a, b) in {"IS": (IS_START, OOS_START), "OOS": (OOS_START, pd.Timestamp("2100-01-01"))}.items():
        r = res[(res.index >= a) & (res.index < b)]
        yrs = (r["end"].iloc[-1] - r.index[0]).days / 365.25
        ex = r["net"] - r["nifty"]
        for drop in (1, 2, 3):
            keep = ex.sort_values().index[:-drop]
            c = (1 + r.loc[keep, "net"]).prod() ** (12 / len(keep)) - 1
            n = (1 + r.loc[keep, "nifty"]).prod() ** (12 / len(keep)) - 1
            print(f"  {tag}: drop {drop} best excess month(s) -> CAGR {c:.1%} vs NIFTY {n:.1%} "
                  f"(excess {c - n:+.1%})")
        cc = con[(con["exec"] >= a) & (con["exec"] < b)].groupby("sector")["contrib"].agg(["sum", "count"])
        cc["share"] = cc["sum"] / cc["sum"].sum()
        print(f"  {tag} sum of monthly return contributions by sector (count = months held):")
        print("   " + cc.sort_values("sum", ascending=False).round(3).to_string().replace("\n", "\n   "))
        print(f"  {tag} best/worst single month: {r['net'].max():+.1%} / {r['net'].min():+.1%}")

    # ---------------- robustness variants of the chosen config (not used for selection)
    print("\nrobustness variants of the chosen config (diagnostic, not for selection):")
    extra = []
    variants = [
        ("stock_ew weighting", dict(weighting="stock_ew"), pn),
        ("skip 1 month", dict(skip=1), pn),
        ("bottom-K sectors (losers)", dict(pick="bottom"), pn),
    ]
    pn4 = Panel(stocks, nifty, sectors, min_members=4)
    variants.append(("min 4 members/sector", {}, pn4))
    sectors_b = assign_sectors(stocks.columns, D["hint"], broad=True)
    pnb = Panel(stocks, nifty, sectors_b)
    variants.append(("13 broad sectors", {}, pnb))
    Dp = build_prices(credit_dividends=False)
    pnp = Panel(Dp["stocks"], nifty, assign_sectors(Dp["stocks"].columns, Dp["hint"]))
    variants.append(("price-only (no dividend credit)", {}, pnp))
    for label, kw, pnx in variants:
        r_, e_, _ = run(pnx, bL, bK, bR, **kw)
        o2 = summarize(f"{best['config']} | {label}", r_, e_, nifty)
        extra.append(o2)
        print("  " + fmt_row(o2))
    # 1-month industry momentum (Moskowitz-Grinblatt) for context
    r_, e_, _ = run(pn, 1, bK, bR)
    o2 = summarize(cfg_name(1, bK, bR) + " | 1m industry mom", r_, e_, nifty)
    extra.append(o2)
    print("  " + fmt_row(o2))
    # baselines: same universe, no sector selection
    for label, kw in (("EW all sectors (sector_ew)", dict(weighting="sector_ew")),
                      ("EW all stocks (stock_ew)", dict(weighting="stock_ew"))):
        r_, e_, _ = run(pn, 1, 99, bR, universe_baseline=True, **kw)
        o2 = summarize(f"baseline {label}, regime={bR}", r_, e_, nifty)
        extra.append(o2)
        print("  " + fmt_row(o2))
    n_configs += len(extra)
    pd.DataFrame(extra).to_csv(os.path.join(HERE, "robustness.csv"), index=False)

    # ---------------- correlation with the live 12-month stock momentum strategy
    print("\ncorrelation with live strategy momentum_backtest.run(lookback=12, skip=0, top=10, regime=True):")
    raw_stocks, raw_nifty = mb.load()
    sr = monthly(res)
    for label, stk in (("as live (raw panel closes)", raw_stocks), ("on adjusted closes", stocks)):
        m = mb.run(stk, raw_nifty, lookback=12, skip=0, top=10, regime=True)
        ms = m["strat"].copy()
        ms.index = pd.DatetimeIndex(ms.index).to_period("M")
        j = pd.concat([sr.rename("sector"), ms.rename("mom12"), m.set_index(ms.index)["n"].rename("n")],
                      axis=1).dropna()
        both = j[(j["n"] > 0) & (res.set_index(monthly(res).index)["risk_on"].reindex(j.index).fillna(False))]
        for tag, (a, b) in {"IS": ("2022-01", "2023-12"), "OOS": ("2024-01", "2026-12"),
                            "ALL": ("2022-01", "2026-12")}.items():
            jj = j.loc[a:b]
            bb = both.loc[a:b]
            print(f"  {label:28} {tag:3}: corr {jj['sector'].corr(jj['mom12']):.2f} (n={len(jj)}), "
                  f"both-invested months corr {bb['sector'].corr(bb['mom12']):.2f} (n={len(bb)})")
        mi = m.loc["2022-01-01":]
        st_is = mb.stats(mi.loc[:"2023-12-31", "strat"])
        st_oos = mb.stats(mi.loc["2024-01-01":, "strat"])
        print(f"  {label:28} live-mom12 itself (2022-01 onward): IS {st_is}  OOS {st_oos}")
    print(f"\nTOTAL configurations evaluated: {n_configs} "
          f"({len(grid)} grid + {len(extra)} robustness/baselines)")


if __name__ == "__main__":
    main()
