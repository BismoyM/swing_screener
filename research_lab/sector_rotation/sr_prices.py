"""
prices.py -- the clean, corporate-action-adjusted daily close panel used by the
sector-rotation backtest, plus validation against independent sources.

  raw panel close --(data_quality: pre-2024 gross errors -> futures print)-->
  clean close --(corp_actions: splits/bonuses/rights exact, demergers neutralised,
  large dividends credited)--> adjusted close

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 research_lab/sector_rotation/sr_prices.py
"""
import os
import sys
import glob
import pickle
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sr_data_quality import near_futures_close, clean_close          # noqa: E402
from sr_corp_actions import load_panel, load_events, adjusted_close  # noqa: E402

INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYFPI"}
CACHE_GLOB = os.path.expanduser("~/swing_screener/ohlcv_cache/ohlcv_450d_1d_*.pkl")


def build(credit_dividends=True, verbose=True):
    """Returns dict(raw, clean, adj, nifty, events, applied, repaired)."""
    u = load_panel()
    raw = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    fut = near_futures_close()
    clean, repaired = clean_close(raw, fut, verbose=verbose)
    ev = load_events()
    adj, applied = adjusted_close(clean, ev, credit_dividends=credit_dividends)
    nifty = raw["NIFTY"].copy()
    stocks = adj.drop(columns=[c for c in adj.columns if c in INDICES])
    if verbose:
        print(f"[prices] {stocks.shape[1]} stocks, {len(stocks)} days; "
              f"corporate-action factors applied: {len(applied)} "
              f"({applied['kind'].value_counts().to_dict()}), credit_dividends={credit_dividends}")
    return dict(raw=raw, clean=clean, stocks=stocks, nifty=nifty, events=ev,
                applied=applied, repaired=repaired)


def validate(P):
    stocks = P["stocks"]
    r = stocks.pct_change(fill_method=None).stack()
    big = r[(r < -0.20) | (r > 0.25)]
    print(f"\n[validate] daily moves beyond -20%/+25% AFTER adjustment: {len(big)}")
    print(big.sort_values().round(3).to_string())
    # independent check vs the OHLCV cache (Aug-2025 .. ; split-adjusted feed)
    f = sorted(glob.glob(CACHE_GLOB))
    if not f:
        print("[validate] no OHLCV cache found"); return
    d = pickle.load(open(f[-1], "rb"))
    me = stocks.groupby(stocks.index.to_period("M")).tail(1)
    rows = []
    for s in stocks.columns:
        if s not in d:
            continue
        c = d[s]["Close"].copy()
        idx = pd.to_datetime(c.index)
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
        c.index = idx.normalize()
        for a, b in zip(me.index[:-1], me.index[1:]):
            if a < pd.Timestamp("2025-09-01"):
                continue
            pa, pb = me.at[a, s], me.at[b, s]
            if not (np.isfinite(pa) and np.isfinite(pb)) or a not in c.index or b not in c.index:
                continue
            rows.append((s, b.date(), pb / pa - 1, c.loc[b] / c.loc[a] - 1))
    t = pd.DataFrame(rows, columns=["symbol", "month_end", "panel_adj", "cache"])
    t["diff"] = t["panel_adj"] - t["cache"]
    print(f"\n[validate] monthly returns vs OHLCV cache, {len(t)} stock-months "
          f"({t.symbol.nunique()} symbols): median |diff| {t['diff'].abs().median():.4%}, "
          f"p95 {t['diff'].abs().quantile(.95):.3%}, max {t['diff'].abs().max():.2%}")
    print(t.reindex(t["diff"].abs().sort_values(ascending=False).index).head(12).to_string(index=False))


if __name__ == "__main__":
    P = build()
    print(P["applied"][P["applied"].kind != "strike_shift"].to_string(index=False))
    validate(P)
