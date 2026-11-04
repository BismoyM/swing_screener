"""fetch_yahoo_daily.py -- daily OHLCV 2009-01-01..today from Yahoo for the momentum older-period test.

Symbols = F&O names in the gamma_lab panel (2021-26, incl. ones that later left F&O) + today's NIFTY 500 list,
plus ^NSEI (NIFTY 50) and ^INDIAVIX. auto_adjust=True (splits + dividends). Survivorship caveat: names that died
or left before 2021 are missing, which flatters momentum in the older years -- the agent must quantify that.
Output: yahoo_daily.pkl = {"close": df, "open": df, "high": df, "low": df, "volume": df, "nifty": s, "vix": s, "missing": [...]}
"""
import os, sys, warnings
import pandas as pd
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
import intraday_v2 as v2
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
u = pd.read_parquet(os.path.expanduser("~/gamma_lab_data/parquet/underlying_panel.parquet"))
fo = sorted(set(u.loc[~u["is_index"].astype(bool), "symbol"]))
syms = sorted(set(fo) | set(v2.nifty500_symbols()))
tick = {s + ".NS": s for s in syms}
frames = {}
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    names = list(tick) + ["^NSEI", "^INDIAVIX"]
    for i in range(0, len(names), 100):
        raw = yf.download(names[i:i + 100], start="2009-01-01", interval="1d", group_by="ticker",
                          auto_adjust=True, threads=True, progress=False)
        for t in names[i:i + 100]:
            try:
                df = raw[t].dropna(subset=["Close"])
            except KeyError:
                continue
            if len(df):
                frames[t] = df
out = {}
for f in ("Open", "High", "Low", "Close", "Volume"):
    out[f.lower()] = pd.DataFrame({tick[t]: frames[t][f] for t in frames if t in tick}).sort_index()
out["nifty"] = frames["^NSEI"]["Close"] if "^NSEI" in frames else None
out["vix"] = frames["^INDIAVIX"]["Close"] if "^INDIAVIX" in frames else None
out["missing"] = sorted(s for t, s in tick.items() if t not in frames)
out["fo_symbols"] = fo
pd.to_pickle(out, os.path.join(HERE, "yahoo_daily.pkl"))
c = out["close"]
print(f"stocks {c.shape[1]}/{len(syms)} | {c.index.min().date()}..{c.index.max().date()} | missing {len(out['missing'])}")
print("names with data by year:", {y: int(c[c.index.year == y].notna().any().sum()) for y in (2010, 2013, 2016, 2019, 2022, 2025)})
print("NIFTY", out["nifty"].index.min().date() if out["nifty"] is not None else None, "| VIX", out["vix"].index.min().date() if out["vix"] is not None else None)
