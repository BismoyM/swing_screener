"""
momentum_backtest.py -- monthly cross-sectional momentum rotation on NSE F&O stocks.

Each month-end: rank F&O stocks by trailing return (lookback months, skipping the
most recent `skip` months), hold the top N equal-weight for the next month.
Regime filter: if NIFTY closes below its 200-day average at rebalance, hold cash.
Cost: COST_PCT per side on the turnover actually traded.
Universe = every symbol in the gamma_lab spot panel on that date (includes names
that later left F&O, so no survivor bias from today's list).

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 momentum_lab/momentum_backtest.py
"""
import os, itertools
import numpy as np
import pandas as pd

PANEL = os.path.expanduser("~/gamma_lab_data/parquet/underlying_panel.parquet")
COST_PCT = 0.20                        # per side: STT 0.1% + charges + slippage
SPLITS = {"IS 2021-23": ("2021-01-01", "2024-01-01"),
          "OOS 2024-26": ("2024-01-01", "2026-12-31")}
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYFPI"}


def load():
    u = pd.read_parquet(PANEL)
    u["trade_date"] = pd.to_datetime(u["trade_date"])
    px = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    nifty = px["NIFTY"]
    stocks = px.drop(columns=[c for c in px.columns if c in INDICES])
    return stocks, nifty


def run(stocks, nifty, lookback=6, skip=1, top=10, regime=True):
    me = stocks.resample("ME").last()
    me_dates = stocks.groupby(stocks.index.to_period("M")).apply(lambda g: g.index[-1])
    nifty_ma = nifty.rolling(200).mean()
    rets, hold_prev, rows = [], set(), []
    for i in range(lookback + skip, len(me_dates) - 1):
        d, d_next = me_dates.iloc[i], me_dates.iloc[i + 1]
        p_now = stocks.loc[d]
        mom = stocks.loc[me_dates.iloc[i - skip]] / stocks.loc[me_dates.iloc[i - lookback - skip]] - 1
        live = p_now.notna() & stocks.loc[d_next].notna()      # tradable now
        mom = mom[live].dropna()
        risk_on = (not regime) or (nifty.loc[d] > nifty_ma.loc[d])
        hold = set(mom.nlargest(top).index) if risk_on and len(mom) >= top else set()
        turnover = len(hold ^ hold_prev) / max(top, 1)          # fraction of book traded
        gross = (stocks.loc[d_next, list(hold)] / p_now[list(hold)] - 1).mean() if hold else 0.0
        net = gross - turnover * COST_PCT / 100
        nret = nifty.loc[d_next] / nifty.loc[d] - 1
        rows.append((d_next, net, nret, len(hold)))
        hold_prev = hold
    return pd.DataFrame(rows, columns=["date", "strat", "nifty", "n"]).set_index("date")


def stats(r):
    if r.empty:
        return {}
    yrs = len(r) / 12
    eq = (1 + r).cumprod()
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    dd = (eq / eq.cummax() - 1).min()
    sharpe = r.mean() / r.std() * np.sqrt(12) if r.std() > 0 else 0
    return dict(cagr=round(cagr * 100, 1), maxdd=round(dd * 100, 1), sharpe=round(sharpe, 2),
                win_m=round((r > 0).mean() * 100, 0))


def main():
    stocks, nifty = load()
    print(f"panel {stocks.index.min().date()} -> {stocks.index.max().date()}, "
          f"{stocks.shape[1]} stocks, cost {COST_PCT}%/side\n")
    grid = list(itertools.product([3, 6, 12], [0, 1], [5, 10, 20], [True, False]))
    out = []
    for lb, sk, top, reg in grid:
        r = run(stocks, nifty, lb, sk, top, reg)
        row = dict(lookback=lb, skip=sk, top=top, regime=reg)
        for name, (a, b) in SPLITS.items():
            s = r.loc[a:b]
            st, bn = stats(s["strat"]), stats(s["nifty"])
            row[f"{name} CAGR"] = st["cagr"]; row[f"{name} DD"] = st["maxdd"]
            row[f"{name} Sharpe"] = st["sharpe"]; row[f"{name} NIFTY"] = bn["cagr"]
        out.append(row)
    t = pd.DataFrame(out).sort_values("IS 2021-23 Sharpe", ascending=False)
    pd.set_option("display.width", 250)
    print(t.to_string(index=False))
    t.to_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "grid.csv"), index=False)


if __name__ == "__main__":
    main()
