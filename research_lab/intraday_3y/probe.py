"""probe.py -- does Angel's FIVE_MINUTE history reach back 3 years, and is it split-adjusted?"""
import sys, time
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
import pandas as pd
from market_data import _AngelDataProvider as A
from angel_instruments import get_symbol_token

def get(sym, frm, to, token=None):
    tok = token or get_symbol_token(sym)
    r = A._smart.getCandleData({"exchange": "NSE", "symboltoken": str(tok), "interval": "FIVE_MINUTE",
                                "fromdate": frm, "todate": to})
    rows = (r or {}).get("data") or []
    df = pd.DataFrame(rows, columns=["datetime", "Open", "High", "Low", "Close", "Volume"])
    if not df.empty:
        df.index = pd.to_datetime(df.pop("datetime"), utc=True).dt.tz_convert("Asia/Kolkata")
    time.sleep(1.5)
    return df, (r or {}).get("message")

assert A._connect(), "no Angel session"
for sym, frm, to in [("RELIANCE", "2022-11-01 09:15", "2022-12-29 15:30"),
                     ("RELIANCE", "2023-10-01 09:15", "2023-11-29 15:30"),
                     ("BAJFINANCE", "2025-06-11 09:15", "2025-06-19 15:30"),
                     ("RELIANCE", "2026-03-18 09:15", "2026-03-20 15:30")]:
    df, msg = get(sym, frm, to)
    if df.empty:
        print(f"{sym} {frm[:10]}..{to[:10]}: EMPTY ({msg})")
        continue
    daily = df.groupby(df.index.date).agg(open=("Open", "first"), close=("Close", "last"), vol=("Volume", "sum"), bars=("Close", "size"))
    print(f"{sym} {frm[:10]}..{to[:10]}: {len(df)} bars, {df.index.min()} -> {df.index.max()}")
    print(daily.head(8).to_string())
cache = pd.read_pickle("/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m/RELIANCE.pkl")
cache.index = cache.index.tz_convert("Asia/Kolkata")
c = cache[(cache.index >= "2026-03-18") & (cache.index < "2026-03-21")]
print("cached RELIANCE same window:", len(c), "bars; first closes", c["Close"].head(3).tolist(), "vol", c["Volume"].head(3).tolist())
